"""
Edge Signal Validation Module
=============================
Validates data integrity, sample length, sampling frequency, and numerical validity.
"""

from typing import Tuple, Optional
import numpy as np
from config.settings import settings


class SignalValidator:
    """Validates raw high-frequency vibration signals on the edge."""

    def __init__(
        self,
        expected_samples: int = settings.SAMPLES_PER_RECORDING,
        expected_rate: float = float(settings.NOMINAL_SAMPLING_RATE)
    ):
        self.expected_samples = expected_samples
        self.expected_rate = expected_rate

    def validate(self, raw_signal: np.ndarray, sampling_rate: float) -> Tuple[bool, Optional[str]]:
        """
        Validates signal integrity.
        
        Returns:
            (is_valid, error_message)
        """
        if raw_signal is None or len(raw_signal) == 0:
            return False, "Signal payload is empty or missing."

        if len(raw_signal) != self.expected_samples:
            return False, f"Invalid sample count: expected {self.expected_samples}, received {len(raw_signal)}."

        if abs(sampling_rate - self.expected_rate) > 1.0:
            return False, f"Invalid sampling rate: expected {self.expected_rate} Hz, received {sampling_rate} Hz."

        if not np.all(np.isfinite(raw_signal)):
            return False, "Signal contains non-finite values (NaN or Inf)."

        # Check for constant or dead sensor reading
        if np.ptp(raw_signal) < 1e-9:
            return False, "Sensor reading is completely flat (potential sensor freeze or disconnection)."

        return True, None
