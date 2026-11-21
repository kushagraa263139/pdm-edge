"""
Machine Learning Model Contract Specification
"""

from typing import List
from config.settings import settings


class ModelContract:
    MODEL_NAME: str = "IsolationForest"
    MODEL_VERSION: str = settings.MODEL_VERSION
    CONTRACT_VERSION: str = settings.FEATURE_CONTRACT_VERSION
    INPUT_FEATURES: List[str] = ["RMS", "Kurtosis", "Crest_Factor", "Peak_to_Peak"]
    ANOMALY_THRESHOLD: float = settings.ANOMALY_THRESHOLD
    
    # Contract: Anomaly score = -decision_function(X)
    # Score > 0.0 -> Anomaly (-1 in sklearn)
    # Score <= 0.0 -> Normal (1 in sklearn)
