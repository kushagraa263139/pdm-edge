"""
Pre-registered SCA Case 4 evaluation (see docs/ml_protocol_v2.md).

    python -m ml.evaluate_sca --dry-run   # code-path check: uses TRAIN data + fake labels, never opens test.mat
    python -m ml.evaluate_sca             # the real, frozen evaluation (writes outputs/v2/)
"""

import argparse
import json
import time
import tracemalloc
from typing import Dict, List

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score

from config.assets import get_kinematics
from config.settings import settings
from dataset.loader import SCADatasetLoader
from edge.envelope import extract_order_indicators
from ml.health_model import OrderHealthModel
from ml.sca_features import indicators_for

V1_FEATS = ["RMS", "Kurtosis", "Crest_Factor", "Peak_to_Peak"]
OUT_DIR = settings.OUTPUTS_DIR / "v2"
COMMISSIONING_N = 20
FAULT_ONSET_IDX = 89
Q = 0.99


# ----------------------------------------------------------------- helpers
def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))


def per_recording_metrics(y: np.ndarray, s: np.ndarray, flag: np.ndarray) -> Dict:
    tp = int(((flag == 1) & (y == 1)).sum()); fp = int(((flag == 1) & (y == 0)).sum())
    fn = int(((flag == 0) & (y == 1)).sum()); tn = int(((flag == 0) & (y == 0)).sum())
    rec = tp / (tp + fn) if tp + fn else float("nan")
    spec = tn / (tn + fp) if tn + fp else float("nan")
    prec = tp / (tp + fp) if tp + fp else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if (tp and np.isfinite(prec)) else 0.0
    return {
        "TP": tp, "FP": fp, "FN": fn, "TN": tn,
        "precision": round(prec, 4) if np.isfinite(prec) else None,
        "recall": round(rec, 4), "recall_ci95": wilson(tp, tp + fn),
        "specificity": round(spec, 4), "specificity_ci95": wilson(tn, tn + fp),
        "f1": round(f1, 4), "balanced_accuracy": round((rec + spec) / 2, 4),
        "false_alarm_rate": round(1 - spec, 4), "missed_fault_rate": round(1 - rec, 4),
        "roc_auc": round(float(roc_auc_score(y, s)), 4),
        "pr_auc": round(float(average_precision_score(y, s)), 4),
    }


def alarm_level(flags_seq: np.ndarray, labels_seq: np.ndarray, start: int) -> Dict:
    """2-of-3 persistence over the chronological sequence from `start` on."""
    active = np.zeros_like(flags_seq)
    for i in range(start, len(flags_seq)):
        win = flags_seq[max(start, i - 2): i + 1]
        active[i] = int(win.sum() >= 2)
    episodes_fa, i = 0, start
    while i < len(active):
        if active[i] and (i == start or not active[i - 1]) and labels_seq[i] == 0:
            episodes_fa += 1
        i += 1
    onset_hits = np.where(active[FAULT_ONSET_IDX:] == 1)[0] if len(active) > FAULT_ONSET_IDX else []
    delay = int(onset_hits[0]) if len(onset_hits) else None
    normal_days_in_alarm = int(((active == 1) & (labels_seq == 0))[start:].sum())
    return {"false_alarm_episodes": episodes_fa, "detection_delay_recordings": delay,
            "normal_recordings_in_active_alarm": normal_days_in_alarm}


def oof_scores(rows: List[Dict], fit_score, n_blocks: int = 5) -> np.ndarray:
    n = len(rows); edges = np.linspace(0, n, n_blocks + 1).astype(int); out = np.full(n, np.nan)
    for b in range(n_blocks):
        lo, hi = edges[b], edges[b + 1]
        out[lo:hi] = fit_score(rows[:lo] + rows[hi:], rows[lo:hi])
    return out


def X(rows): return np.array([[r[k] for k in V1_FEATS] for r in rows])


def if_fit_score(fit_rows, score_rows):
    m = IsolationForest(n_estimators=300, max_samples="auto", contamination="auto", random_state=42, n_jobs=-1)
    m.fit(X(fit_rows)); return -m.decision_function(X(score_rows))


def kurt_fit_score(fit_rows, score_rows):
    k = np.array([r["Kurtosis"] for r in fit_rows]); med = np.median(k)
    mad = max(np.median(np.abs(k - med)) * 1.4826, 1e-6)
    return (np.array([r["Kurtosis"] for r in score_rows]) - med) / mad


# ----------------------------------------------------------------- main
def main(dry_run: bool):
    train_rows = json.loads((OUT_DIR / "train_indicators.json").read_text(encoding="utf-8"))
    loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)

    if dry_run:
        recs = sorted(loader.get_train_recordings(), key=lambda r: r.timestamp)
        test_rows = indicators_for(recs)
        y_all = np.zeros(len(test_rows), dtype=int)
        y_all[int(len(y_all) * 0.8):] = 1          # fake labels, code-path check only
        y_all[[3, 7]] = -1
        global FAULT_ONSET_IDX; FAULT_ONSET_IDX = int(len(y_all) * 0.8)
    else:
        recs = loader.get_test_recordings()          # file order is chronological (verified in audit)
        test_rows = indicators_for(recs)
        y_all = np.array([r.ground_truth_label for r in recs])

    # ---- calibrations: TRAIN ONLY
    v2a = OrderHealthModel.load(settings.MODELS_DIR / "health_model_v2.json")
    v2b = v2a.rebaseline(test_rows[:COMMISSIONING_N], f"commissioning window: first {COMMISSIONING_N} recordings")

    if_full = IsolationForest(n_estimators=300, max_samples="auto", contamination="auto", random_state=42, n_jobs=-1).fit(X(train_rows))
    th_if_cal = float(np.quantile(oof_scores(train_rows, if_fit_score), Q))
    th_kurt = float(np.quantile(oof_scores(train_rows, kurt_fit_score), Q))

    import joblib
    if_shipped = joblib.load(settings.MODEL_PATH)

    scores = {
        "V1-IF-default": (-if_shipped.decision_function(X(test_rows)), 0.0),
        "V1-IF-cal": (-if_full.decision_function(X(test_rows)), th_if_cal),
        "KURT-z": (kurt_fit_score(train_rows, test_rows), th_kurt),
        "V2-A": (v2a.score_many(test_rows), v2a.threshold),
        "V2-B": (v2b.score_many(test_rows), v2b.threshold),
    }

    results = {"mode": "DRY_RUN (train data, fake labels)" if dry_run else "SCA Case 4 test.mat — training-independent evaluation",
               "thresholds": {k: round(v[1], 4) for k, v in scores.items()},
               "E_all": {}, "E_post20": {}, "alarm_level": {}, "unknown_label_flags": {}}
    idx = np.arange(len(y_all))
    m_all = np.isin(y_all, [0, 1]); m_post = m_all & (idx >= COMMISSIONING_N)
    for name, (s, th) in scores.items():
        flag = (s > th).astype(int)
        if name != "V2-B":
            results["E_all"][name] = per_recording_metrics(y_all[m_all], s[m_all], flag[m_all])
        results["E_post20"][name] = per_recording_metrics(y_all[m_post], s[m_post], flag[m_post])
        start = COMMISSIONING_N if name == "V2-B" else 0
        results["alarm_level"][name] = alarm_level(flag, y_all, start)
        results["unknown_label_flags"][name] = {int(i): bool(flag[i]) for i in idx[y_all == -1]}

    # ---- V2 attribution & per-recording trace
    trace = []
    for i, r in enumerate(test_rows):
        a, b = v2a.assess(r), v2b.assess(r)
        trace.append({"index": i, "recording_id": r["recording_id"], "timestamp": r["timestamp"], "label": int(y_all[i]),
                      "rpm": r["rpm"], "v1_if_score": round(float(scores["V1-IF-default"][0][i]), 4),
                      "v2a_score": round(a["score"], 3), "v2a_attr": a["attribution"], "v2a_HI": {k: round(v, 2) for k, v in a["health_indicators"].items()},
                      "v2b_score": round(b["score"], 3), "v2b_attr": b["attribution"]})
    for key, prefix, model in (("V2-A", "v2a", v2a), ("V2-B", "v2b", v2b)):
        det = [t for t in trace if t["label"] == 1 and t[f"{prefix}_score"] > model.threshold]
        attrs = [t[f"{prefix}_attr"] for t in det]
        results.setdefault("attribution_on_detected_faults", {})[key] = {o: attrs.count(o) for o in sorted(set(attrs))}

    # ---- CPU benchmark (signal -> v2 score), on the first 30 recordings
    kin = get_kinematics("PUMP_01"); lat = []
    tracemalloc.start()
    for r in recs[:30]:
        t0 = time.perf_counter()
        v2a.assess(extract_order_indicators(r.raw_data, r.sampling_rate, r.rpm, kin))
        lat.append((time.perf_counter() - t0) * 1e3)
    peak = tracemalloc.get_traced_memory()[1] / 1e6; tracemalloc.stop()
    t0 = time.perf_counter()
    for r in test_rows[:30]: if_shipped.decision_function(X([r]))
    if_ms = (time.perf_counter() - t0) / 30 * 1e3
    results["cpu_benchmark"] = {"v2_signal_to_score_ms_mean": round(float(np.mean(lat)), 2),
                                "v2_signal_to_score_ms_p95": round(float(np.percentile(lat, 95)), 2),
                                "v2_peak_python_memory_MB": round(peak, 2),
                                "v1_if_decision_ms_per_call": round(if_ms, 2),
                                "v2_artifact_bytes": (settings.MODELS_DIR / "health_model_v2.json").stat().st_size,
                                "v1_artifact_bytes": settings.MODEL_PATH.stat().st_size}

    suffix = "_dryrun" if dry_run else ""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"sca_evaluation{suffix}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (OUT_DIR / f"sca_trace{suffix}.json").write_text(json.dumps(trace, indent=1), encoding="utf-8")
    print(json.dumps({k: results[k] for k in ("mode", "thresholds")}, indent=1))
    for ev in ("E_all", "E_post20"):
        print(f"\n== {ev}")
        for n, m in results[ev].items():
            print(f"{n:14s} TP {m['TP']:>2} FP {m['FP']:>2} FN {m['FN']:>2} TN {m['TN']:>2} | rec {m['recall']:.3f} spec {m['specificity']:.3f} "
                  f"prec {m['precision']} F1 {m['f1']:.3f} AUC {m['roc_auc']:.3f} AP {m['pr_auc']:.3f}")
    print("\n== alarm level (2-of-3)"); [print(f"{n:14s} {v}") for n, v in results["alarm_level"].items()]
    print("\n== attribution", results["attribution_on_detected_faults"])
    print("== unknown flags", results["unknown_label_flags"])
    print("== cpu", results["cpu_benchmark"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true")
    main(ap.parse_args().dry_run)
