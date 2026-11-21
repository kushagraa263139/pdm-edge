"""
Unit Tests for Edge Signal Validation, Feature Extraction, and ML Inference
===========================================================================
"""

import pytest
import numpy as np
from config.settings import settings
from edge.signal_validator import SignalValidator
from edge.feature_extractor import EdgeFeatureExtractor


def test_signal_validator_valid():
    validator = SignalValidator(expected_samples=16384, expected_rate=8192.0)
    signal = np.random.randn(16384)
    is_valid, err = validator.validate(signal, 8192.0)
    assert is_valid is True
    assert err is None


def test_signal_validator_invalid_samples():
    validator = SignalValidator(expected_samples=16384, expected_rate=8192.0)
    signal = np.random.randn(1000)
    is_valid, err = validator.validate(signal, 8192.0)
    assert is_valid is False
    assert "Invalid sample count" in err


def test_signal_validator_nan_values():
    validator = SignalValidator(expected_samples=16384, expected_rate=8192.0)
    signal = np.random.randn(16384)
    signal[10] = np.nan
    is_valid, err = validator.validate(signal, 8192.0)
    assert is_valid is False
    assert "non-finite" in err


def test_signal_validator_dead_sensor():
    validator = SignalValidator(expected_samples=16384, expected_rate=8192.0)
    signal = np.zeros(16384)
    is_valid, err = validator.validate(signal, 8192.0)
    assert is_valid is False
    assert "flat" in err


def test_feature_extraction_properties():
    # Synthetic sinusoidal test waveform
    t = np.linspace(0, 2.0, 16384, endpoint=False)
    signal = 2.0 * np.sin(2 * np.pi * 50 * t) + 1.0  # DC offset of 1.0
    
    features = EdgeFeatureExtractor.extract(signal)
    assert "RMS" in features
    assert "Kurtosis" in features
    assert "Crest_Factor" in features
    assert "Peak_to_Peak" in features
    
    # Pure sine wave has theoretical RMS = Amplitude / sqrt(2) = 2.0 / 1.414 ~ 1.414
    assert np.isclose(features["RMS"], 2.0 / np.sqrt(2), atol=0.05)
    # Pure sine wave theoretical kurtosis = 1.5
    assert np.isclose(features["Kurtosis"], 1.5, atol=0.05)
    # Peak to Peak = 4.0
    assert np.isclose(features["Peak_to_Peak"], 4.0, atol=0.05)


def test_isolation_forest_engine_contract_and_direction():
    from ml.engines import ContractViolation, IsolationForestEngine
    engine = IsolationForestEngine()
    rng = np.random.default_rng(0)
    healthy = rng.normal(0, 1.5, 16384)
    r = engine.predict(healthy, 8192.0, 1100.0, "PUMP_01")
    assert r.score_direction == "higher_is_more_anomalous" and r.is_anomaly == (r.score > r.threshold)
    spiky = healthy.copy(); spiky[::400] += 40.0
    assert engine.predict(spiky, 8192.0, 1100.0, "PUMP_01").score > r.score
    with pytest.raises(ContractViolation):
        engine.predict(healthy, 4096.0, 1100.0, "PUMP_01")
