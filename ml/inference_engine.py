"""
Machine Learning Inference Engine for Bearing Anomaly Detection
==============================================================
Runs offline-pretrained Isolation Forest model on edge hardware.
"""

import os
from pathlib import Path
import logging
from typing import Dict, Any, Optional
import numpy as np
import joblib
from config.settings import settings
from ml.contract import ModelContract

logger = logging.getLogger(__name__)


class MLInferenceEngine:
    """Loads and evaluates the pretrained Isolation Forest model."""

    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = Path(model_path or settings.MODEL_PATH)
        self.model = None
        self.model_contract = ModelContract
        self._load_model()

    def _load_model(self):
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Model artifact missing at {self.model_path}. "
                "Ensure train_isolation_forest.py was executed to create models/isolation_forest_case4.joblib"
            )
        try:
            self.model = joblib.load(str(self.model_path))
            logger.info(f"Loaded ML model from {self.model_path} (Type: {type(self.model).__name__})")
        except Exception as e:
            logger.error(f"Failed to deserialize model artifact from {self.model_path}: {e}")
            raise

    def predict(self, feature_vector: np.ndarray) -> Dict[str, Any]:
        """
        Runs inference on a (1, 4) feature vector.
        
        Returns structured inference output:
        - anomaly_score: float (-decision_function, higher = more anomalous)
        - prediction: int (1 = NORMAL, -1 = ANOMALY)
        - is_anomaly: bool (anomaly_score > 0.0)
        - predicted_condition: str ("NORMAL" or "ANOMALY")
        - model_name: str
        - model_version: str
        """
        if self.model is None:
            raise RuntimeError("Model is not loaded.")
            
        feat = np.asarray(feature_vector, dtype=np.float64)
        if feat.ndim == 1:
            feat = feat.reshape(1, -1)
            
        if feat.shape[1] != len(self.model_contract.INPUT_FEATURES):
            raise ValueError(
                f"Expected {len(self.model_contract.INPUT_FEATURES)} features, got {feat.shape[1]}"
            )
            
        # Anomaly score convention: -decision_function(X)
        raw_df = float(self.model.decision_function(feat)[0])
        anomaly_score = -raw_df
        raw_pred = int(self.model.predict(feat)[0])
        
        is_anomaly = anomaly_score > self.model_contract.ANOMALY_THRESHOLD
        condition_str = "ANOMALY" if is_anomaly else "NORMAL"
        
        return {
            "anomaly_score": round(anomaly_score, 4),
            "raw_decision_function": round(raw_df, 4),
            "prediction_code": raw_pred,
            "is_anomaly": is_anomaly,
            "predicted_condition": condition_str,
            "model_name": self.model_contract.MODEL_NAME,
            "model_version": self.model_contract.MODEL_VERSION,
            "contract_version": self.model_contract.CONTRACT_VERSION,
            "threshold": self.model_contract.ANOMALY_THRESHOLD
        }
