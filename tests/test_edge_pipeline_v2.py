"""Edge processor v2: label refusal, primary/shadow, contract checks, agent per alarm transition, promotion gate."""

import json
import numpy as np
import pytest
from config.settings import settings
from dataset.loader import SCADatasetLoader
from database.repository import DatabaseRepository
from edge.edge_processor import EdgeProcessor, LabelLeakageError
from ml.registry import ENV_NAME, IF_NAME, ModelRegistry, PromotionError


@pytest.fixture(scope="module")
def recs():
    return {r.recording_id: r for r in SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH).get_test_recordings()}


@pytest.fixture
def proc(tmp_path):
    return EdgeProcessor(db_repository=DatabaseRepository(db_path=tmp_path / "p.db"))


def tel(r, **kw):
    d = {"recording_id": r.recording_id, "timestamp": r.timestamp, "rpm": r.rpm,
         "sampling_rate": r.sampling_rate, "raw_data": r.raw_data}
    d.update(kw); return d


def test_offline_by_default(proc):
    assert proc.dispatcher.agent.llm.route() is None


def test_labels_are_refused(proc, recs):
    with pytest.raises(LabelLeakageError):
        proc.process_telemetry(tel(recs["test_090"], ground_truth_label=1))


def test_bootstrap_roles_and_shadow_rows(proc, recs):
    # a new registry starts with the validated envelope model as primary (gated by the validation report)
    assert proc.registry.roles()["primary"] == ENV_NAME and proc.registry.roles()["shadows"] == [IF_NAME]
    proc.registry._set_roles(IF_NAME, [ENV_NAME], "TEST", {}); proc.reload_engines()
    res = proc.process_telemetry(tel(recs["test_095"]))
    assert res["inference"]["model_name"] == IF_NAME
    assert res["shadow"][0]["model_name"] == ENV_NAME and res["shadow"][0]["details"]["attribution"] == "BPFI"
    rows = proc.db.query("SELECT role, variant FROM inferences WHERE recording_id='test_095' ORDER BY role")
    assert rows == [{"role": "PRIMARY", "variant": ""}, {"role": "SHADOW", "variant": "bl_initial_train"}]
    assert proc.db.query("SELECT COUNT(*) n FROM envelope_indicators")[0]["n"] == 1


def test_shadow_contract_failure_never_breaks_primary(proc, recs):
    proc.registry._set_roles(IF_NAME, [ENV_NAME], "TEST", {}); proc.reload_engines()
    res = proc.process_telemetry(tel(recs["test_095"], rpm=0.0))   # envelope needs plausible RPM
    assert res["success"] and res["inference"]["model_name"] == IF_NAME and res["shadow"] == []


def test_primary_contract_violation_marks_invalid(tmp_path, recs):
    p = EdgeProcessor(db_repository=DatabaseRepository(db_path=tmp_path / "q.db"))
    p.registry._set_roles(ENV_NAME, [IF_NAME], "TEST", {})
    p.reload_engines()
    res = p.process_telemetry(tel(recs["test_095"], rpm=5000.0))
    assert not res["success"] and res["status"] == "CONTRACT_VIOLATION"


def test_agent_called_per_transition_not_per_anomaly(proc, recs):
    ids = [f"test_{i:03d}" for i in range(92, 106)]
    results = [proc.process_telemetry(tel(recs[i])) for i in ids]
    n_anomalous = sum(r["is_anomaly"] for r in results)
    n_transitions = sum(1 for r in results for t in r["alarm_transitions"] if t["transition"] in ("OPENED", "ESCALATED", "REOPENED"))
    assert all(run["status"] in ("COMPLETED", "ESCALATED") for r in results for run in r["agent_runs"])
    n_recs = proc.db.query("SELECT COUNT(*) n FROM recommendations")[0]["n"]
    assert len(proc.alarms.list_alarms()) == 1
    assert 1 <= n_recs == n_transitions < n_anomalous
    assert all(r["source"] == "OFFLINE_AGENT" for r in proc.db.query("SELECT source FROM recommendations"))


def test_promotion_gate(proc, tmp_path):
    reg = proc.registry
    reg._set_roles(IF_NAME, [ENV_NAME], "TEST", {"reason": "start from v1 primary"})
    eng = reg.build(ENV_NAME)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"passed": True, "candidate": {"model_name": ENV_NAME, "model_version": eng.version,
                   "contract_version": eng.contract_version, "baseline_sha256": "deadbeef"}}))
    with pytest.raises(PromotionError, match="stale"):
        reg.promote(ENV_NAME, "Eng. A", bad)
    failed = tmp_path / "failed.json"; failed.write_text(json.dumps({"passed": False}))
    with pytest.raises(PromotionError, match="did not pass"):
        reg.promote(ENV_NAME, "Eng. A", failed)
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"passed": True, "summary": "ok", "candidate": {
        "model_name": ENV_NAME, "model_version": eng.version, "contract_version": eng.contract_version,
        "baseline_sha256": reg.baselines.active_version()["artifact_sha256"]}}))
    reg.promote(ENV_NAME, "Eng. A", good)
    assert reg.roles() == {**reg.roles(), "primary": ENV_NAME, "shadows": [IF_NAME]}   # IF kept in shadow
    reg.rollback(IF_NAME, "Eng. A", "regression found during shadow review")
    assert reg.roles()["primary"] == IF_NAME
    assert len(reg.history()) == 4


def test_golden_scores_match_frozen_evaluation(proc, recs):
    """Regression: live engines reproduce the frozen protocol-v2 scores (no labels involved)."""
    trace = {t["recording_id"]: t for t in json.loads((settings.OUTPUTS_DIR / "v2" / "sca_trace.json").read_text())}
    env, iff = proc.registry.build(ENV_NAME), proc.registry.build(IF_NAME)
    for rid in ("test_000", "test_038", "test_088", "test_089", "test_106"):
        r = recs[rid]
        assert abs(env.predict(r.raw_data, r.sampling_rate, r.rpm, "PUMP_01").score - trace[rid]["v2a_score"]) <= 6e-4
        assert abs(iff.predict(r.raw_data, r.sampling_rate, r.rpm, "PUMP_01").score - trace[rid]["v1_if_score"]) <= 1e-4


def test_dashboard_queries_show_primary_only(proc, recs):
    proc.process_telemetry(tel(recs["test_095"]))
    assert proc.db.get_latest_status()["model_name"] == proc.primary.name
    assert {r["role"] for r in proc.db.get_recent_inferences()} == {"PRIMARY"}
