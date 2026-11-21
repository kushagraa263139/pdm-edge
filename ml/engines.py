"""
Inference engines behind one interface
======================================
Every model the edge can run implements `InferenceEngine`. The edge processor,
alarm layer, database and agent depend only on `InferenceResult`, so a model can
be swapped, shadowed or promoted without touching the rest of the pipeline.

Each engine declares its input contract (sampling rate, sample count, RPM need),
score direction and threshold, and checks them on every call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from config.assets import get_kinematics, load_assets
from config.settings import settings
from edge.envelope import ENVELOPE_CONTRACT_VERSION, extract_order_indicators
from edge.feature_extractor import EdgeFeatureExtractor

SCORE_DIRECTION = "higher_is_more_anomalous"


class ContractViolation(ValueError):
    """Input does not satisfy the model's declared signal/metadata contract."""


@dataclass
class InferenceResult:
    model_name: str
    model_version: str
    contract_version: str
    score: float
    threshold: float
    is_anomaly: bool
    severity: Optional[str]                 # None when not anomalous
    score_direction: str = SCORE_DIRECTION
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {**self.__dict__}


class InferenceEngine:
    name: str
    version: str
    contract_version: str
    expected_fs: float = float(settings.NOMINAL_SAMPLING_RATE)
    expected_samples: int = settings.SAMPLES_PER_RECORDING
    needs_rpm: bool = False

    def check_contract(self, signal: np.ndarray, fs: float, rpm: float, asset_id: str) -> None:
        if abs(fs - self.expected_fs) > 1e-6:
            raise ContractViolation(f"{self.name}: sampling rate {fs} != contract {self.expected_fs}")
        if len(signal) != self.expected_samples:
            raise ContractViolation(f"{self.name}: {len(signal)} samples != contract {self.expected_samples}")
        if self.needs_rpm:
            lo, hi = load_assets()[asset_id]["rpm_plausible_range"]
            if not (np.isfinite(rpm) and lo <= rpm <= hi):
                raise ContractViolation(f"{self.name}: RPM {rpm} outside plausible range [{lo}, {hi}] for {asset_id}")

    def predict(self, signal: np.ndarray, fs: float, rpm: float, asset_id: str) -> InferenceResult:  # pragma: no cover
        raise NotImplementedError


# ---------------------------------------------------------------- v1 benchmark
class IsolationForestEngine(InferenceEngine):
    """Original 4-feature IsolationForest, preserved unchanged as a benchmark."""
    name = "IsolationForest"
    version = "1.0.0"
    contract_version = "1.0.0"

    def __init__(self, model_path: Optional[Path] = None):
        import joblib
        self.model = joblib.load(str(model_path or settings.MODEL_PATH))
        self.threshold = 0.0

    @staticmethod
    def _severity(score: float, kurt: float) -> str:
        # Severity rules carried over verbatim from the v1 edge processor.
        if score > 0.22 or kurt > 3.6:
            return "HIGH"
        if score > 0.10 or kurt > 3.2:
            return "MEDIUM"
        return "LOW"

    def predict(self, signal, fs, rpm, asset_id):
        self.check_contract(signal, fs, rpm, asset_id)
        feats = EdgeFeatureExtractor.extract(signal)
        X = EdgeFeatureExtractor.to_feature_vector(feats)
        score = float(-self.model.decision_function(X)[0])
        anomalous = score > self.threshold
        return InferenceResult(
            self.name, self.version, self.contract_version, score, self.threshold, anomalous,
            self._severity(score, feats["Kurtosis"]) if anomalous else None,
            details={"features": feats},
        )


# ---------------------------------------------------------------- v2 candidate
class EnvelopeHealthEngine(InferenceEngine):
    """Order-normalised envelope health model (contract 2.0.0) with a managed baseline."""
    name = "OrderEnvelopeHealthModel"
    contract_version = ENVELOPE_CONTRACT_VERSION
    needs_rpm = True
    # Severity bands are threshold multiples. They are heuristic: chosen after the
    # SCA evaluation and NOT validated. They affect alarm escalation, never detection.
    SEVERITY_MULTIPLES = (("HIGH", 2.5), ("MEDIUM", 1.5), ("LOW", 1.0))

    def __init__(self, model, baseline_version: str):
        from ml.health_model import MODEL_VERSION
        self.model = model
        self.version = MODEL_VERSION
        self.baseline_version = baseline_version
        self.threshold = float(model.threshold)

    def severity(self, score: float) -> Optional[str]:
        for label, mult in self.SEVERITY_MULTIPLES:
            if score > mult * self.threshold:
                return label
        return None

    def predict(self, signal, fs, rpm, asset_id):
        self.check_contract(signal, fs, rpm, asset_id)
        ind = extract_order_indicators(signal, fs, rpm, get_kinematics(asset_id))
        a = self.model.assess(ind)
        return InferenceResult(
            self.name, self.version, self.contract_version, float(a["score"]), self.threshold,
            a["is_anomaly"], self.severity(a["score"]) if a["is_anomaly"] else None,
            details={"health_indicators": a["health_indicators"], "attribution": a["attribution"],
                     "dominant_band": a["dominant_band"], "baseline_version": self.baseline_version,
                     "shaft_hz": ind["shaft_hz"], "indicators": ind},
        )
