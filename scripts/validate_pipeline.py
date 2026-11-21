"""
End-to-end OPC UA pipeline validation and shadow comparison
===========================================================
Streams every SCA Case 4 test recording, in time order, through:
    OPC UA server -> OPC UA client -> EdgeProcessor (primary + shadow) -> alarms -> offline agent
twice, on scratch databases:
    run A: current roles   (IsolationForest PRIMARY, envelope SHADOW)
    run B: promoted roles  (envelope PRIMARY, IsolationForest SHADOW)

Checks (all must pass for a promotion-eligible report):
  1. Waveform received over OPC UA is bit-identical to the source (SHA-256 per recording).
  2. Sampling rate, sample count, RPM and recording id arrive unchanged; snapshot sequence is even.
  3. No ground-truth label is present in any telemetry packet handed to the edge.
  4. Envelope scores equal the frozen offline evaluation (outputs/v2/sca_trace.json) and
     IsolationForest scores equal the shipped-model scores -> same signal/feature contract.
  5. Score direction, threshold, model version, contract version and baseline version are as declared.
  6. Every recording is processed; no exceptions.

Labels are used ONLY afterwards, in this report, to describe the alarm episodes of each run.
This is integration evidence, not new model validation (same data as the frozen evaluation).

    python scripts/validate_pipeline.py            # writes outputs/v2/pipeline_validation.json
"""

import asyncio
import hashlib
import json
import logging
import shutil
import sys
import tempfile
import time
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

import numpy as np  # noqa: E402

from config.settings import settings  # noqa: E402
from dataset.loader import SCADatasetLoader  # noqa: E402
from database.repository import DatabaseRepository  # noqa: E402
from edge.edge_processor import FORBIDDEN_KEYS, EdgeProcessor  # noqa: E402
from industrial_protocol.opcua_client import IndustrialOPCUAClient  # noqa: E402
from industrial_protocol.opcua_server import IndustrialOPCUAServer  # noqa: E402
from ml.registry import ENV_NAME, IF_NAME  # noqa: E402

logging.basicConfig(level=logging.WARNING)
OUT = settings.OUTPUTS_DIR / "v2" / "pipeline_validation.json"
ENDPOINT = "opc.tcp://127.0.0.1:4850/freeopcua/validation/"


async def run(recs, primary: str, workdir: Path):
    db = DatabaseRepository(db_path=workdir / f"run_{primary}.db")
    proc = EdgeProcessor(db_repository=db)
    shadows = [n for n in (IF_NAME, ENV_NAME) if n != primary]
    proc.registry._set_roles(primary, shadows, "VALIDATION_SCRIPT", {"reason": "scratch validation run"})
    proc.reload_engines()
    assert proc.dispatcher.agent.llm.route() is None, "external LLM must be disabled during validation"

    server = IndustrialOPCUAServer(endpoint=ENDPOINT); await server.init(); await server.start()
    client = IndustrialOPCUAClient(endpoint=ENDPOINT); await client.connect(retry_count=5, retry_delay=0.5)
    per, failures, t0 = [], [], time.perf_counter()
    try:
        for r in recs:
            await server.publish_recording(r)
            tel = await client.read_telemetry()
            chk = {
                "recording_id": tel["recording_id"] == r.recording_id,
                "waveform_bit_identical": hashlib.sha256(tel["raw_data"].tobytes()).hexdigest()
                                          == hashlib.sha256(np.asarray(r.raw_data, np.float64).tobytes()).hexdigest(),
                "sampling_rate": tel["sampling_rate"] == float(r.sampling_rate),
                "sample_count": tel["sample_count"] == len(r.raw_data) == settings.SAMPLES_PER_RECORDING,
                "rpm": tel["rpm"] == float(r.rpm),
                "even_sequence": tel["sequence_number"] % 2 == 0,
                "no_label_on_wire": not (FORBIDDEN_KEYS & set(tel)) and tel["status"] in ("RUNNING", "STOPPED"),
            }
            res = proc.process_telemetry(tel)
            chk["processed"] = bool(res["success"])
            scores = {res["inference"]["model_name"]: res["inference"]["anomaly_score"]} if res["success"] else {}
            for s in res.get("shadow", []):
                scores[s["model_name"]] = s["score"]
            per.append({"recording_id": r.recording_id, "checks": chk, "scores": scores,
                        "transitions": res.get("alarm_transitions", [])})
            if not all(chk.values()):
                failures.append({"recording_id": r.recording_id, "failed": [k for k, v in chk.items() if not v]})
    finally:
        await client.disconnect(); await server.stop()
    elapsed = time.perf_counter() - t0
    eng = {e.name: e for e in [proc.primary] + proc.shadows}
    alarms = proc.alarms.list_alarms()
    for a in alarms:
        a["events"] = [{k: e[k] for k in ("event_type", "to_state", "severity", "recording_id")} for e in proc.alarms.events(a["id"])]
    n_recs = db.query("SELECT COUNT(*) n FROM recommendations")[0]["n"]
    return {"per": per, "failures": failures, "elapsed_s": round(elapsed, 2), "engines": eng,
            "alarms": alarms, "n_recommendations": n_recs, "db": db}


def describe_alarms(alarms, labels):
    out = []
    for a in alarms:
        if a["alarm_type"] != "BEARING_CONDITION":
            out.append({"id": a["id"], "type": a["alarm_type"], "state": a["state"]}); continue
        first = int(a["first_recording_id"].split("_")[1])
        out.append({"id": a["id"], "state": a["state"], "max_severity": a["max_severity"],
                    "first_recording": a["first_recording_id"], "first_label": int(labels[first]),
                    "n_detections": a["n_detections"], "n_observations": a["n_observations"],
                    "reopen_count": a["reopen_count"], "events": [e["event_type"] for e in a["events"]]})
    return out


async def main():
    recs = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH).get_test_recordings()
    labels = np.array([r.ground_truth_label for r in recs])     # report-only annotation
    trace = {t["recording_id"]: t for t in json.loads((settings.OUTPUTS_DIR / "v2" / "sca_trace.json").read_text())}
    work = Path(tempfile.mkdtemp(prefix="pdm_validation_"))
    try:
        A = await run(recs, IF_NAME, work)
        B = await run(recs, ENV_NAME, work)

        parity = {"envelope_max_abs_diff_vs_frozen_eval": 0.0, "if_max_abs_diff_vs_shipped": 0.0}
        for run_ in (A, B):
            for p in run_["per"]:
                t = trace[p["recording_id"]]
                if ENV_NAME in p["scores"]:
                    parity["envelope_max_abs_diff_vs_frozen_eval"] = max(parity["envelope_max_abs_diff_vs_frozen_eval"],
                                                                         abs(p["scores"][ENV_NAME] - t["v2a_score"]))
                if IF_NAME in p["scores"]:
                    parity["if_max_abs_diff_vs_shipped"] = max(parity["if_max_abs_diff_vs_shipped"],
                                                               abs(p["scores"][IF_NAME] - t["v1_if_score"]))
        env_eng, if_eng = B["engines"][ENV_NAME], B["engines"][IF_NAME]
        declared = {
            "envelope_threshold_matches_artifact": abs(env_eng.threshold - json.loads(
                (settings.MODELS_DIR / "health_model_v2.json").read_text())["threshold"]) < 1e-12,
            "envelope_baseline_version": env_eng.baseline_version == "bl_initial_train",
            "if_threshold_zero": if_eng.threshold == 0.0,
            # higher = more anomalous: every stored decision must equal (score > threshold)
            "score_direction_consistent": all(
                run_["db"].query("SELECT COUNT(*) n FROM inferences WHERE is_anomaly != (anomaly_score > threshold)")[0]["n"] == 0
                for run_ in (A, B)),
            "fs_contract": env_eng.expected_fs == if_eng.expected_fs == float(settings.NOMINAL_SAMPLING_RATE),
        }
        checks = {
            "all_transport_checks": not A["failures"] and not B["failures"],
            # trace is rounded to 3 (envelope) / 4 (IF) decimals; live scores to 4
            "envelope_score_parity": parity["envelope_max_abs_diff_vs_frozen_eval"] <= 6e-4,
            "if_score_parity": parity["if_max_abs_diff_vs_shipped"] <= 1e-4,
            **declared,
        }
        passed = all(checks.values())
        bm_sha = B["db"].query("SELECT artifact_sha256 FROM baseline_versions WHERE status='ACTIVE'")[0]["artifact_sha256"]
        flags = lambda run_, name: [int(p["scores"].get(name, -1e9) > run_["engines"][name].threshold) for p in run_["per"]]
        fa, fb = np.array(flags(A, ENV_NAME)), np.array(flags(A, IF_NAME))
        m = np.isin(labels, [0, 1])
        report = {
            "passed": passed,
            "summary": (f"{len(recs)} recordings x 2 runs over OPC UA; transport/contract/parity checks "
                        f"{'PASSED' if passed else 'FAILED'}"),
            "checks": checks, "parity": parity,
            "candidate": {"model_name": ENV_NAME, "model_version": env_eng.version,
                          "contract_version": env_eng.contract_version, "baseline_sha256": bm_sha},
            "runs": {
                "A_IF_primary": {"elapsed_s": A["elapsed_s"], "failures": A["failures"],
                                 "alarms": describe_alarms(A["alarms"], labels), "recommendations": A["n_recommendations"]},
                "B_envelope_primary": {"elapsed_s": B["elapsed_s"], "failures": B["failures"],
                                       "alarms": describe_alarms(B["alarms"], labels), "recommendations": B["n_recommendations"]},
            },
            "shadow_agreement_per_recording": {
                "both_anomalous": int(((fa == 1) & (fb == 1))[m].sum()),
                "envelope_only": int(((fa == 1) & (fb == 0))[m].sum()),
                "if_only": int(((fa == 0) & (fb == 1))[m].sum()),
                "both_normal": int(((fa == 0) & (fb == 0))[m].sum()),
            },
            "note": "Integration evidence on the same SCA data as the frozen evaluation; not new model validation.",
        }
        OUT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("passed", "summary", "checks", "parity", "shadow_agreement_per_recording")}, indent=1))
        for k, v in report["runs"].items():
            print(f"\n{k}: {v['elapsed_s']} s, recommendations={v['recommendations']}")
            for a in v["alarms"]:
                print("  ", a)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
