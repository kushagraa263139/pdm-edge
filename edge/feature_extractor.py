"""
Edge Feature Extraction Module
==============================
Calculates time-domain features from demeaned 2-second vibration signals.
Feature contract: [RMS, Kurtosis, Crest_Factor, Peak_to_Peak]
"""

from typing import Dict, Any, List
import numpy as np
from scipy.stats import kurtosis
from config.settings import settings


class EdgeFeatureExtractor:
    """Extracts scalar vibration features under Contract Version 1.0.0."""

    CONTRACT_VERSION = settings.FEATURE_CONTRACT_VERSION
    FEATURE_NAMES = settings.FEATURE_NAMES

    @classmethod
    def extract(cls, raw_signal: np.ndarray) -> Dict[str, float]:
        """
        Extract features from raw vibration waveform.
        
        Steps:
        1. Demean: x = raw_signal - mean(raw_signal)
        2. RMS: sqrt(mean(x^2))
        3. Kurtosis: scipy.stats.kurtosis(x, fisher=False)
        4. Crest Factor: max(abs(x)) / max(RMS, 1e-12)
        5. Peak-to-Peak: max(x) - min(x)
        """
        eps = 1e-12
        signal = np.asarray(raw_signal, dtype=np.float64)
        
        # 1. Remove DC bias
        x = signal - np.mean(signal)
        
        # 2. RMS
        rms = float(np.sqrt(np.mean(x ** 2)))
        
        # 3. Kurtosis (fisher=False -> Gaussian ~ 3.0)
        kurt = float(kurtosis(x, fisher=False))
        
        # 4. Crest Factor
        crest = float(np.max(np.abs(x)) / max(rms, eps))
        
        # 5. Peak-to-Peak
        p2p = float(np.ptp(x))
        
        return {
            "RMS": rms,
            "Kurtosis": kurt,
            "Crest_Factor": crest,
            "Peak_to_Peak": p2p
        }

    @classmethod
    def to_feature_vector(cls, features_dict: Dict[str, float]) -> np.ndarray:
        """Converts feature dictionary to ordered numpy vector matching model contract."""
        return np.array([[features_dict[name] for name in cls.FEATURE_NAMES]], dtype=np.float64)
