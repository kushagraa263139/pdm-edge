# ML Results v2 — SCA Case 4, Training-Independent Evaluation

Protocol: `docs/ml_protocol_v2.md`, frozen in commit `7cf7740` before any v2 code touched `test.mat`. One evaluation run; no deviations (§9 of the protocol is empty). Raw outputs: `outputs/v2/sca_evaluation.json` and the per-recording trace `outputs/v2/sca_trace.json`. Reproduce with `python -m ml.train_health_model && python -m ml.evaluate_sca`.

> **Status of these numbers.** SCA Case 4 `test.mat` is training-independent but **not blind**: it was explored during the original development and the Stage-1 audit. Every result below concerns **one inner-ring fault episode on one bearing**. It supports "the method detects this fault, on this asset, under a bearing-replacement shift". It does **not** support claims of cross-bearing, cross-machine or industrial generalisation.

## 1. Per-recording results, E-all (86 normal, 18 fault)

| Detector | TP | FP | FN | TN | Recall [95 % CI] | Specificity [95 % CI] | Precision | F1 | ROC-AUC | PR-AUC |
|---|--:|--:|--:|--:|---|---|--:|--:|--:|--:|
| V1-IF-default (shipped baseline) | 15 | 26 | 3 | 60 | 0.833 [0.61, 0.94] | 0.698 [0.59, 0.78] | 0.366 | 0.508 | 0.825 | 0.430 |
| V1-IF-cal (train-calibrated threshold) | 9 | 7 | 9 | 79 | 0.500 | 0.919 | 0.563 | 0.529 | 0.825 | 0.430 |
| KURT-z (kurtosis only) | 8 | 3 | 10 | 83 | 0.444 | 0.965 | 0.727 | 0.552 | 0.864 | 0.698 |
| **V2-A (envelope health model)** | **18** | **3** | **0** | **83** | **1.000 [0.82, 1.00]** | **0.965 [0.90, 0.99]** | **0.857** | **0.923** | **1.000** | **1.000** |

Exact CIs for every row are in the JSON.

## 2. Alarm level (2-of-3 persistence, chronological)

| Detector | False-alarm episodes | Normal days inside an active alarm | Detection delay after labelled onset |
|---|--:|--:|--:|
| V1-IF-default | 5 | 22 | 4 recordings |
| V1-IF-cal | 1 | 6 | 10 |
| KURT-z | 1 | 1 | 11 |
| **V2-A** | **0** | **0** | **0** |
| V2-B (commissioning baseline) | 2 | 5 | 0 |

## 3. Commissioning-baseline variant (E-post20, test index ≥ 20)

| Detector | TP | FP | FN | TN | Specificity | F1 |
|---|--:|--:|--:|--:|--:|--:|
| V2-A (train baseline) | 18 | 3 | 0 | 65 | 0.956 | 0.923 |
| V2-B (baseline = first 20 unlabelled test recordings) | 18 | 7 | 0 | 61 | 0.897 | 0.837 |

**V2-B is worse than V2-A**, not better. A 20-recording baseline (containing two label −1 recordings) gives noisier median/MAD estimates than 122 recordings, and the z-threshold calibrated for a 122-recording baseline is then too tight. So per-asset re-baselining needs either a longer commissioning window or a threshold calibrated for the window length. That is now a design requirement for the condition-assessment layer. The more important observation: the fault-ratio indicators transferred across the bearing replacement **without** re-baselining (V2-A), which the energy-based v1 features did not.

## 4. Physical plausibility

- **Attribution:** all 18 detected fault recordings are attributed to **BPFI** by both V2 variants. That matches the "inner-ring" label and was not used in any fitting.
- **Dominant band:** 2000–3900 Hz for 15 of 18 fault recordings (1000–2000 Hz for 2, 1414–2828 Hz for 1), consistent with impacts exciting a high-frequency structural resonance.
- **Trend:** the V2-A score rises roughly monotonically over the episode, from 5.5 to 13.5 (threshold 3.86). This supports trend display and degradation-rate reporting. It does **not** support remaining-useful-life estimation (one episode, no failure endpoint).
- **Margin:** max normal score 4.65 against min fault score 4.91. AUC = 1.000 rests on a thin margin and a single episode. Treat it as fragile.

## 5. False alarms, examined (not relabelled)

V2-A's three false alarms are indices 38 (19 Nov 2021), **85 (3 Jan 2022)** and **88 (6 Jan 2022)**. All three are BPFI-attributed. 85 and 88 are 4 and 1 days before the labelled onset (index 89, 7 Jan), and V2-B also flags 84, 85, 87 and 88. **Hypothesis:** the inner-race defect was already producing BPFI-periodic impacts before the labelled onset date, so these may be early detections rather than false alarms. **This is not tested and the labels are not changed.** They are counted as false alarms in every metric above. Index 38 is an isolated BPFI excursion with no persistence (the 2-of-3 rule suppresses it).

## 6. Label −1 recordings

Indices 6, 10 and 82: V2-A and V2-B flag **none** of them. V1-IF-default flags all three; the index 6 and 10 RMS spikes were what drove it.

## 7. CPU / footprint (this laptop: Intel 12-core, Python 3.12)

| | V2 (signal → score) | V1 IF (decision only) |
|---|---|---|
| Latency | 27.4 ms mean, 36.3 ms p95 (7 bands × filtfilt + Hilbert + FFT) | 3.4 ms (features excluded) |
| Peak Python memory | 1.3 MB | — |
| Artifact | 5.8 KB JSON, no pickle, no sklearn dependency | 1.7 MB joblib, sklearn-version-locked |

At one 2-second snapshot per day (or even one per second), 27 ms is negligible for an edge gateway. The figures are from a laptop, not a measurement on IOT2050-class hardware.

## 8. Exploratory results (leaked, from the Stage-1 audit; not validation)

BPFI SNR in bands hand-picked after seeing test labels: AUC 0.977 (0.5–1.5 kHz), 1.000 (1–3 kHz), 1.000 (2–4 kHz); a train-p99 threshold in 0.5–1.5 kHz gave TP 14/18, FP 1/86. These motivated the method; the frozen protocol replaced band selection with a fixed bank and train-only calibration.

## 9. Bearing designation

The metadata kinematics are internally consistent with an angular-contact ball bearing: Z = 12, d/D ≈ 0.231, α = 40° ("B" = 40° in SKF 7328 BCBM). See protocol §4. The paper's NU328 E (cylindrical roller) is inconsistent with a contact-angle-dependent BSF. Not verified against a manufacturer catalogue.

## 10. What this does and does not establish

**Supported:** for this asset and this episode, order-normalised envelope indicators (a) detect all labelled fault recordings with 3/86 per-recording false alarms and no persistent false-alarm episode, (b) attribute the fault to the inner race consistently with the label, (c) are robust to the pre-/post-replacement shift that produced most of the baseline's false alarms, and (d) run cheaply on CPU.

**Not supported:** generalisation to other bearings, fault types (outer race, rolling element), speeds, loads or machines; any RUL estimate; any claim that the 3 false alarms are "really" early detections. Cross-bearing / cross-condition evaluation needs a multi-bearing dataset (Paderborn is the candidate). The licence check is still pending: the official pages returned 404/503 on every attempt.
