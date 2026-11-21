"""
Asset-relative bearing health model (contract v2)
=================================================
Turns order-normalised envelope indicators (edge/envelope.py) into calibrated,
explainable health indicators.

    z[feature]  = (log SNR - median_baseline) / (1.4826 * MAD_baseline)
    HI[order]   = max over bands of z[order@band]
    score       = max over DETECTION_ORDERS of HI[order]
    attribution = argmax order

- Baseline statistics are robust (median/MAD) so a few unusual baseline
  recordings do not distort them.
- The decision threshold is in z-units and is calibrated on OUT-OF-FOLD scores of
  healthy baseline data, so it is not an optimistic in-sample quantile.
- `rebaseline()` refits only the baseline statistics (e.g. after a bearing
  replacement / commissioning) and keeps the calibrated threshold.
- The artifact is plain JSON (portable, diff-able, no pickle / library-version lock).
"""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from config.clock import utc_now_iso
from edge.envelope import DEFAULT_BANDS, ENVELOPE_CONTRACT_VERSION

MODEL_NAME = "OrderEnvelopeHealthModel"
MODEL_VERSION = "2.0.0"
DETECTION_ORDERS = ("BPFI", "BPFO", "BSF")
DIAGNOSTIC_ONLY_ORDERS = ("FTF",)
MAD_SCALE = 1.4826
MAD_FLOOR = 1e-3


def _band_keys(order: str) -> List[str]:
    return [f"{order}@{int(lo)}-{int(hi)}" for lo, hi in DEFAULT_BANDS]


def all_feature_keys() -> List[str]:
    keys: List[str] = []
    for o in DETECTION_ORDERS + DIAGNOSTIC_ONLY_ORDERS:
        keys.extend(_band_keys(o))
    return keys


def _matrix(rows: Sequence[Dict[str, float]], keys: Sequence[str]) -> np.ndarray:
    X = np.array([[r[k] for k in keys] for r in rows], dtype=np.float64)
    return np.log(np.clip(X, 1e-6, None))


@dataclass
class BaselineStats:
    median: Dict[str, float]
    scale: Dict[str, float]
    n_recordings: int
    source: str

    @classmethod
    def fit(cls, rows: Sequence[Dict[str, float]], source: str) -> "BaselineStats":
        keys = all_feature_keys()
        L = _matrix(rows, keys)
        med = np.nanmedian(L, axis=0)
        mad = np.nanmedian(np.abs(L - med), axis=0) * MAD_SCALE
        mad = np.maximum(mad, MAD_FLOOR)
        return cls(dict(zip(keys, med.tolist())), dict(zip(keys, mad.tolist())), len(rows), source)


@dataclass
class OrderHealthModel:
    baseline: BaselineStats
    threshold: float = float("nan")
    calibration: Dict = field(default_factory=dict)
    manifest: Dict = field(default_factory=dict)

    # ---------------- scoring ----------------
    def zscores(self, row: Dict[str, float]) -> Dict[str, float]:
        out = {}
        for k in all_feature_keys():
            v = row.get(k, float("nan"))
            out[k] = (np.log(max(v, 1e-6)) - self.baseline.median[k]) / self.baseline.scale[k] if np.isfinite(v) else float("nan")
        return out

    def assess(self, row: Dict[str, float]) -> Dict:
        z = self.zscores(row)
        hi, best_band = {}, {}
        for o in DETECTION_ORDERS + DIAGNOSTIC_ONLY_ORDERS:
            vals = {k: z[k] for k in _band_keys(o) if np.isfinite(z[k])}
            if vals:
                k_best = max(vals, key=vals.get)
                hi[o], best_band[o] = float(vals[k_best]), k_best.split("@")[1]
            else:
                hi[o], best_band[o] = float("nan"), None
        det = {o: hi[o] for o in DETECTION_ORDERS if np.isfinite(hi[o])}
        score = float(max(det.values())) if det else float("nan")
        attribution = max(det, key=det.get) if det else None
        return {
            "score": score,
            "threshold": self.threshold,
            "is_anomaly": bool(np.isfinite(score) and score > self.threshold),
            "health_indicators": hi,
            "dominant_band": best_band,
            "attribution": attribution,
        }

    def score_many(self, rows: Sequence[Dict[str, float]]) -> np.ndarray:
        return np.array([self.assess(r)["score"] for r in rows])

    # ---------------- training ----------------
    @classmethod
    def fit_with_oof_calibration(
        cls,
        rows: Sequence[Dict[str, float]],
        source: str,
        n_blocks: int = 5,
        false_alarm_quantile: float = 0.99,
    ) -> "OrderHealthModel":
        """
        rows must be in chronological order. Splits them into n_blocks contiguous
        blocks; each block is scored by a model whose baseline was fitted on the
        other blocks. The threshold is the requested quantile of the pooled
        out-of-fold scores. The final baseline is fitted on all rows.
        """
        n = len(rows)
        edges = np.linspace(0, n, n_blocks + 1).astype(int)
        oof = np.full(n, np.nan)
        for b in range(n_blocks):
            lo, hi = edges[b], edges[b + 1]
            fit_rows = list(rows[:lo]) + list(rows[hi:])
            m = cls(BaselineStats.fit(fit_rows, f"{source} (fold {b})"))
            oof[lo:hi] = m.score_many(rows[lo:hi])
        threshold = float(np.quantile(oof, false_alarm_quantile))
        model = cls(BaselineStats.fit(rows, source), threshold=threshold)
        model.calibration = {
            "method": f"chronological {n_blocks}-block out-of-fold, q={false_alarm_quantile}",
            "oof_scores": oof.round(4).tolist(),
            "oof_score_median": float(np.median(oof)),
            "oof_score_max": float(np.max(oof)),
            "target_false_alarm_rate": 1 - false_alarm_quantile,
        }
        return model

    def rebaseline(self, rows: Sequence[Dict[str, float]], source: str) -> "OrderHealthModel":
        """New baseline (e.g. post-maintenance commissioning), same calibrated threshold."""
        m = OrderHealthModel(BaselineStats.fit(rows, source), self.threshold, dict(self.calibration), dict(self.manifest))
        m.manifest["baseline_source"] = source
        return m

    # ---------------- persistence ----------------
    def to_dict(self) -> Dict:
        return {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "envelope_contract_version": ENVELOPE_CONTRACT_VERSION,
            "bands": [list(b) for b in DEFAULT_BANDS],
            "detection_orders": list(DETECTION_ORDERS),
            "diagnostic_only_orders": list(DIAGNOSTIC_ONLY_ORDERS),
            "threshold": self.threshold,
            "baseline": self.baseline.__dict__,
            "calibration": self.calibration,
            "manifest": self.manifest,
        }

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "OrderHealthModel":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d["envelope_contract_version"] != ENVELOPE_CONTRACT_VERSION:
            raise ValueError(
                f"Model expects envelope contract {d['envelope_contract_version']}, "
                f"runtime provides {ENVELOPE_CONTRACT_VERSION}"
            )
        if [list(b) for b in DEFAULT_BANDS] != d["bands"]:
            raise ValueError("Filter bank in model artifact does not match runtime filter bank")
        return cls(BaselineStats(**d["baseline"]), d["threshold"], d.get("calibration", {}), d.get("manifest", {}))


def build_manifest(training_file: Path, kinematics: Dict[str, float]) -> Dict:
    import scipy
    h = hashlib.sha256(Path(training_file).read_bytes()).hexdigest()
    return {
        "created_at": utc_now_iso(),
        "training_data": str(Path(training_file).name),
        "training_data_sha256": h,
        "kinematics_orders": kinematics,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
    }
