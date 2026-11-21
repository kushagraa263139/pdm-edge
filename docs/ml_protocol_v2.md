# ML Protocol v2 — Pre-registered Evaluation on SCA Case 4

**Status: FROZEN.** This document and `ml/evaluate_sca.py` were committed *before* `test.mat` was used with any v2 code. The git history is the evidence of ordering. Any change after the first evaluation run must be logged in §9 and reported as a deviation.

## 1. Status of the SCA Case 4 test split

SCA Case 4 `test.mat` is a **training-independent evaluation set, not a blind test set.** It was explored before:
- the original baseline development (feature/labels/fault-date inspection), and
- the Stage-1 audit (`docs/current_state_report.md` §7.4), where envelope SNR at BPFI was probed in three hand-picked bands *after looking at test labels*.

Those exploratory audit numbers (AUC 0.977 / 1.000 / 1.000; TP 14/18, FP 1/86) are **leaked results**. They are reported separately (§8) and must never be cited as validation performance. Results produced under this protocol are reported as "training-independent evaluation" with that caveat attached.

## 2. What may use which data

| Decision | Data allowed |
|---|---|
| Filter bank | None (fixed a-priori design, §3) |
| Fault orders | Asset metadata only (`FS.faultFrequencies`) |
| Baseline statistics (median/MAD) | `train.mat` (strategy A) or the first 20 unlabelled test recordings in time order (strategy B) |
| Thresholds (all detectors) | `train.mat` only, via chronological out-of-fold scores |
| Persistence rule | Fixed a priori (2-of-3) |
| Test labels | Metric computation only |

## 3. Signal processing (envelope contract 2.0.0)

`edge/envelope.py`: a fixed bank of 7 octave-wide bands with half-octave spacing, 250 Hz – 3.9 kHz (250–500, 354–707, 500–1000, 707–1414, 1000–2000, 1414–2828, 2000–3900 Hz). It covers the usable spectrum uniformly up to just below Nyquist (4096 Hz). It is **not** selected for detection performance; it necessarily overlaps the bands probed in the audit, because it covers the whole range. Per band: 4th-order Butterworth band-pass (zero-phase) → Hilbert envelope → Hann-windowed spectrum. Per defect order (BPFI 7.06×, BPFO 4.94×, BSF 2.1×, FTF 0.41× shaft speed, shaft speed taken from the recording's RPM): mean over harmonics 1–3 of the peak within ±2 % divided by the median local background within ±20 %.

Band selection from training data alone is not possible in a label-aware way: training data contains no faults, so no training-only criterion can measure fault detectability per band. Taking the max over a fixed bank, with the threshold calibrated on that max statistic, addresses the multiple comparisons without any selection. This is the training-only-compliant alternative to choosing a band.

## 4. Health model v2 (`ml/health_model.py`)

- Per feature: robust z = (log SNR − baseline median) / (1.4826 · MAD).
- Health indicator per order: HI = max over bands. Detection score = max(HI_BPFI, HI_BPFO, HI_BSF). FTF is diagnostic-only (the 7.5 Hz order is close to the 0.5 Hz spectral resolution and to shaft harmonics).
- Attribution = argmax order.
- Threshold: 0.99 quantile of chronological 5-block out-of-fold scores on `train.mat` (target ~1 % false alarms per recording on in-distribution healthy data).

### Bearing-kinematics consistency check (metadata, no labels)
BPFO + BPFI = 4.94 + 7.06 = 12.00 and FTF = BPFO/12 = 0.41, so Z = 12 rolling elements and (d/D)·cos α = 0.177. BSF = 2.1 is reproduced with cos α = 0.766 (α = 40°) and d/D = 0.231: BSF = (1/(2·0.231))·(1 − 0.177²) = 2.10. A 40° contact angle is the "B" suffix of **SKF 7328 BCBM** (angular-contact ball bearing), the designation in the MAT metadata. A cylindrical roller bearing (NU328 E) would not have a contact angle. The metadata kinematics are therefore internally consistent; ball count and diameter have **not** been verified against an SKF catalogue.

## 5. Detectors compared (all thresholds from train only)

| ID | Detector | Baseline | Threshold |
|---|---|---|---|
| V1-IF-default | Shipped IsolationForest (4 time-domain features) | train | 0.0 (as shipped) |
| V1-IF-cal | Same model class/params | train | OOF q0.99 on train |
| KURT-z | Kurtosis robust z | train | OOF q0.99 on train |
| V2-A | Health model v2 | train (post-replacement bearing) | OOF q0.99 on train |
| V2-B | Health model v2, **re-baselined** on test recordings 0–19 (unlabelled, chronological "commissioning window") | test[0:20] | same z-threshold as V2-A |

Strategy B simulates deployment: a new or re-installed bearing is assumed healthy during its commissioning window. It uses test *signals* (never labels) for the baseline. The commissioning window contains two label −1 recordings (indices 6 and 10); they are kept in, because a deployed system would not know about them, and the robust statistics are meant to tolerate them.

## 6. Evaluation sets and metrics

- **E-all:** test labels ∈ {0, 1} (86 normal, 18 fault). Detectors V1-IF-default, V1-IF-cal, KURT-z, V2-A.
- **E-post20:** test indices ≥ 20 with labels ∈ {0, 1}. All five detectors, so that V2-B is compared on identical recordings.
- Per recording: TP, FP, FN, TN, precision, recall (with Wilson 95 % CI), specificity (Wilson 95 % CI), F1, balanced accuracy, ROC-AUC, PR-AUC, false-alarm rate, missed-fault rate.
- Alarm level (2-of-3 persistence over the chronological sequence, unknowns included as unlabelled samples): number of alarm episodes starting on a label-0 recording (false-alarm episodes); detection delay = recordings from fault onset (index 89) to the first active alarm.
- V2 only: fault attribution on detected fault recordings (expected BPFI, since the label says inner ring).
- Label −1 recordings: reported per detector, not scored.
- CPU: mean/p95 latency per recording (signal → score) and peak Python memory (tracemalloc) on this laptop (Intel 12-core, Python 3.12).

## 7. Interpretation rules (fixed in advance)

1. One fault episode on one bearing: recall is a statement about *this* episode (n = 1 for generalisation). No claim of cross-bearing, cross-machine or industrial generalisation follows from SCA alone.
2. Specificity across 86 normal days of a *different* (pre-replacement) bearing assembly is the most informative SCA number, because it measures robustness to the baseline shift.
3. No RUL claims.

## 8. Exploratory (leaked) results — reported separately, not validation

From the Stage-1 audit (`docs/current_state_report.md` §7.4), BPFI SNR in bands chosen after seeing test labels: AUC 0.977 (0.5–1.5 kHz), 1.000 (1–3 kHz), 1.000 (2–4 kHz); a train-p99 threshold in 0.5–1.5 kHz gave TP 14/18, FP 1/86.

## 9. Deviation log
*(empty at freeze)*
