"""
Order-normalised envelope analysis for rolling-element bearings
================================================================
Edge-side, CPU-only signal processing (NumPy/SciPy). One recording -> a small set
of physically interpretable bearing-defect indicators.

For each band of a FIXED, a-priori filter bank and for each characteristic
defect order (BPFI, BPFO, BSF, FTF as multiples of shaft speed):

    1. band-pass the demeaned signal (4th-order Butterworth, zero-phase)
    2. envelope = |hilbert(x_band)|, demeaned
    3. Hann-windowed amplitude spectrum of the envelope
    4. for harmonics h = 1..3 of f_o = order * RPM / 60:
           peak = max |S| within +/- tol of h*f_o
           bg   = median |S| in a local window around h*f_o, excluding the peak zone
       SNR = mean_h(peak / bg)

The ratio to the local spectral background makes the indicator largely
insensitive to overall vibration energy (which shifts with mounting, load and
component replacement), while remaining sensitive to periodic impacts at the
defect frequency.

The filter bank is fixed by design (half-octave-spaced octave bands from 250 Hz
to just below Nyquist) and is NOT tuned on any labelled data.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.signal import butter, hilbert, sosfiltfilt

ENVELOPE_CONTRACT_VERSION = "2.0.0"

# Fixed a-priori bank: octave-wide bands, centres spaced by half an octave.
DEFAULT_BANDS: Tuple[Tuple[float, float], ...] = (
    (250.0, 500.0),
    (354.0, 707.0),
    (500.0, 1000.0),
    (707.0, 1414.0),
    (1000.0, 2000.0),
    (1414.0, 2828.0),
    (2000.0, 3900.0),
)

N_HARMONICS = 3
PEAK_TOL_REL = 0.02       # +/-2 % speed/slip tolerance around each harmonic
BG_HALF_WIDTH_REL = 0.20  # +/-20 % local background window


@dataclass(frozen=True)
class BearingKinematics:
    """Defect frequencies as multiples of shaft rotational frequency."""
    BPFI: float
    BPFO: float
    BSF: float
    FTF: float

    def orders(self) -> Dict[str, float]:
        return {"BPFI": self.BPFI, "BPFO": self.BPFO, "BSF": self.BSF, "FTF": self.FTF}


@lru_cache(maxsize=32)
def _sos(low: float, high: float, fs: float):
    return butter(4, [low, high], btype="band", fs=fs, output="sos")


def envelope_spectrum(x: np.ndarray, fs: float, band: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """Amplitude spectrum of the Hilbert envelope of x band-passed to `band`."""
    x = np.asarray(x, dtype=np.float64)
    xb = sosfiltfilt(_sos(band[0], band[1], fs), x - x.mean())
    env = np.abs(hilbert(xb))
    env -= env.mean()
    spec = np.abs(np.fft.rfft(env * np.hanning(env.size)))
    freqs = np.fft.rfftfreq(env.size, 1.0 / fs)
    return freqs, spec


def order_snr(freqs: np.ndarray, spec: np.ndarray, f_order: float,
              n_harmonics: int = N_HARMONICS) -> float:
    """Mean peak-to-local-background ratio over the first harmonics of f_order."""
    df = freqs[1] - freqs[0]
    ratios: List[float] = []
    for h in range(1, n_harmonics + 1):
        c = h * f_order
        tol = max(PEAK_TOL_REL * c, 1.5 * df)
        half = max(BG_HALF_WIDTH_REL * c, 10 * df)
        peak_zone = (freqs >= c - tol) & (freqs <= c + tol)
        bg_zone = (freqs >= c - half) & (freqs <= c + half) & ~peak_zone & (freqs > 0)
        if not peak_zone.any() or bg_zone.sum() < 3 or c + tol >= freqs[-1]:
            continue
        bg = float(np.median(spec[bg_zone]))
        ratios.append(float(spec[peak_zone].max()) / max(bg, 1e-12))
    return float(np.mean(ratios)) if ratios else float("nan")


def extract_order_indicators(
    x: np.ndarray,
    fs: float,
    rpm: float,
    kinematics: BearingKinematics,
    bands: Sequence[Tuple[float, float]] = DEFAULT_BANDS,
) -> Dict[str, float]:
    """
    Returns {"<ORDER>@<lo>-<hi>": SNR, ...} for every order x band, plus
    "shaft_hz". Requires a positive, plausible RPM.
    """
    if not np.isfinite(rpm) or rpm <= 0:
        raise ValueError(f"Order analysis needs a positive RPM, got {rpm}")
    fr = rpm / 60.0
    out: Dict[str, float] = {"shaft_hz": fr}
    for band in bands:
        if band[1] >= fs / 2:
            raise ValueError(f"Band {band} exceeds Nyquist for fs={fs}")
        freqs, spec = envelope_spectrum(x, fs, band)
        for name, mult in kinematics.orders().items():
            out[f"{name}@{int(band[0])}-{int(band[1])}"] = order_snr(freqs, spec, mult * fr)
    return out
