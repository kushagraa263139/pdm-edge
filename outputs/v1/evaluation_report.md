# Isolation Forest Baseline Evaluation Report
**Project:** Industrial Predictive Maintenance Internship at Incedo  
**Component:** Industrial Pump Rolling-Element Bearing (SCA Bearing Dataset, Case 4)  
**Algorithm:** Unsupervised Isolation Forest Anomaly Detection  
**Target Platform:** Resource-constrained CPU-based Edge Platform  
**Report Generation Date:** 2026-11-20 18:37:56  

---

## 1. Executive Summary

This report documents the implementation, execution, and empirical evaluation of an **initial baseline Isolation Forest model** for rolling-element bearing anomaly detection on the SCA Case 4 dataset. The model learns healthy baseline dynamics strictly from unlabelled recordings taken after bearing replacement, and is evaluated on chronologically preceding historical operations before bearing replacement.

### Key Metrics Summary (N=104 Evaluated Test Recordings)

| Metric | Baseline Result | Industrial Context & Meaning |
|---|---:|---|
| **True Negatives (TN)** | **60** | Normal recordings correctly identified as healthy |
| **False Positives (FP)** | **26** | False alarms raised on normal operating days |
| **False Negatives (FN)** | **3** | Faulty recordings missed (all 3 occurred at early fault onset) |
| **True Positives (TP)** | **15** | Confirmed fault recordings successfully flagged |
| **Accuracy** | **0.7212** (72.12%) | Overall classification accuracy on binary test subset |
| **Sensitivity / Recall** | **0.8333** (83.33%) | Detected 15 of 18 faulty recordings |
| **Specificity** | **0.6977** (69.77%) | Correctly identified 60 of 86 normal recordings |
| **Precision** | **0.3659** (36.59%) | Proportion of raised alarms that were genuine faults |
| **F1-Score** | **0.5085** | Harmonic mean of precision and recall |
| **Balanced Accuracy** | **0.7655** (76.55%) | Unweighted mean of sensitivity and specificity |
| **ROC-AUC** | **0.8249** | Continuous ranking ability across all potential decision thresholds |
| **PR-AUC (Avg Precision)** | **0.4300** | Precision-Recall curve integral for positive fault class |

---

## 2. Dataset Verification and Contract

### Training File (`Dataset/train.mat`)
- **Number of recordings:** 122
- **Raw data dimensions:** 122 × 16,384 (float64)
- **Sampling rate:** 8,192 Hz (Duration per recording: exactly 2.0 seconds)
- **Labels:** 100% Label 0 (Normal healthy operations post-replacement)
- **Recording timeline:** 26 January 2022 to 25 May 2022 (approx. 23 hours median interval)
- **RPM Range:** 1,095.30 to 1,160.78 RPM

### Testing File (`Dataset/test.mat`)
- **Number of recordings:** 107
- **Raw data dimensions:** 107 × 16,384 (float64)
- **Sampling rate:** 8,192 Hz (Duration per recording: exactly 2.0 seconds)
- **Recording timeline:** 25 September 2021 to 23 January 2022 (pre-replacement operations)
- **RPM Range:** 1,055.62 to 1,160.80 RPM
- **Label breakdown:**
  - Label 0 (Normal): 86 recordings (25 September 2021 – 06 January 2022)
  - Label 1 (Inner-ring fault episode): 18 recordings (07 January 2022 – 23 January 2022)
  - Label -1 (Unknown / Unverified): 3 recordings (Non-zero RPM readings)

---

## 3. Feature Engineering Specification

To ensure low computational latency on CPU-based edge gateways, exactly four scalar time-domain statistical features are extracted from each 2-second recording.

### Mathematical Formulation
For each recording, the DC / mean component is removed prior to feature calculation:
`x = raw_signal - mean(raw_signal)`

1. **Root Mean Square (RMS):**
   `RMS = sqrt(mean(x^2))`
2. **Kurtosis:**
   Calculated using `scipy.stats.kurtosis(x, fisher=False)`, preserving Pearson's kurtosis where a Gaussian distribution equals ~3.0:
   `Kurtosis = mean((x - mean(x))^4) / (mean((x - mean(x))^2))^2`
3. **Crest Factor:**
   Ratio of peak excursion to signal RMS, protected against division by zero using eps = 1e-12:
   `Crest Factor = max(|x|) / max(RMS, 1e-12)`
4. **Peak-to-Peak Amplitude:**
   `Peak-to-Peak = max(x) - min(x)`

### Extracted Feature Matrix Properties

| Split | Shape | RMS [Min, Mean, Max] | Kurtosis [Min, Mean, Max] | Crest Factor [Min, Mean, Max] | Peak-to-Peak [Min, Mean, Max] |
|---|---|---|---|---|---|
| **Train (Healthy)** | 122 × 4 | [1.1834, 1.5401, 2.9992] | [2.8177, 2.9956, 3.6244] | [3.5437, 4.1416, 5.3026] | [9.3028, 12.2546, 28.2102] |
| **Test (Full)** | 107 × 4 | [1.4196, 1.9428, 11.2987] | [2.9305, 3.1049, 3.8378] | [3.6849, 4.3843, 7.0904] | [10.0363, 16.5294, 118.4316] |

*All extracted values are strictly finite without NaNs or infinities. RPM is excluded from the feature matrix to avoid speed bias and is preserved as metadata.*

---

## 4. Isolation Forest Model Architecture & Training

The anomaly detector uses `sklearn.ensemble.IsolationForest` configured for edge reproducibility:

```python
IsolationForest(
    n_estimators=300,
    max_samples="auto",
    contamination="auto",
    random_state=42,
    n_jobs=-1
)
```

- **Training data:** Fitted exclusively on the 122 healthy post-replacement recordings.
- **Labels supplied:** None (strictly unsupervised).
- **Decision threshold:** Default Scikit-learn offset (threshold = 0.0).
- **Continuous score contract:**
  `Anomaly Score = -decision_function(X)`
  - Score <= 0.0 -> `NORMAL`
  - Score > 0.0 -> `ANOMALY`
- **Training Baseline Behaviour:**
  - **Flagged anomalies on training set:** 16 of 122 observations (13.11%).
  - This is expected behavior with `contamination='auto'`, reflecting natural variations in the baseline envelope.

---

## 5. Empirical Test Results & Evaluation Analysis

### Confusion Matrix on Binary Subset (N=104)

```
                     Predicted NORMAL    Predicted ANOMALY
Actual NORMAL (0)           60                  26          (N=86)
Actual FAULT (1)             3                  15          (N=18)
```

- **Correctly Identified Normal Recordings (TN):** 60 / 86 (69.77% Specificity)
- **False Alarms (FP):** 26 / 86 (30.23% False Alarm Rate)
- **Detected Faulty Recordings (TP):** 15 / 18 (83.33% Sensitivity / Recall)
- **Missed Fault Recordings (FN):** 3 / 18 (16.67% Miss Rate)

### Analysis of Missed Fault Recordings (False Negatives)
The three missed fault recordings correspond precisely to the first three consecutive days of the fault episode:
1. **Index 89 (`2022-01-07T03:00:16.17`):** Score = -0.0791 | RMS = 1.7120 | Kurtosis = 2.9865
2. **Index 90 (`2022-01-08T02:00:08.66`):** Score = -0.0341 | RMS = 1.7666 | Kurtosis = 2.9811
3. **Index 91 (`2022-01-09T01:00:09.65`):** Score = -0.0897 | RMS = 1.6394 | Kurtosis = 3.0549

**Diagnostic Insight:**  
On the first three days following fault inception, the inner-ring spall had not yet induced high-energy structural impacts. The vibration amplitude (RMS ~1.64–1.77 m/s²) remained within the historical variance of normal post-replacement operations (which reached up to 2.99 m/s²).  
Once the defect propagated (from Index 92 / 10 January 2022 onward), the model achieved **100% detection (15 out of 15 remaining recordings)**, with anomaly scores surging up to +0.29.

### Unknown / Unverified Recordings (Label -1)
As required by the specification, the three ambiguous recordings with label `-1` were excluded from binary metric calculation and evaluated separately:

| Recording Index | Timestamp | RPM | Anomaly Score | Model Prediction |
|:---:|:---:|:---:|:---:|:---:|
| 6 | `2021-10-19T20:26:58.32` | 1087.55 | 0.2817 | `ANOMALY` |
| 10 | `2021-10-23T11:08:35.88` | 1076.08 | 0.2733 | `ANOMALY` |
| 82 | `2021-12-31T21:58:29.16` | 1055.62 | 0.1388 | `ANOMALY` |

**Observation:**  
All three recordings possess operating speeds between 1,055 and 1,088 RPM (non-zero). Because their vibration profiles exhibit anomalous characteristics relative to the post-replacement baseline, the model flagged all three as **ANOMALY**.

---

## 6. Generated Visualizations

1. **Confusion Matrix Plot:** `outputs/confusion_matrix.png`  
   Displays class counts, false alarm rate, and true fault detection rates.
2. **Score Distribution Plot:** `outputs/anomaly_score_distribution.png`  
   Displays probability density functions for baseline healthy data vs test normal and fault data, marking the 0.0 decision threshold.
3. **Chronological Prediction Timeline:** `outputs/test_prediction_timeline.png`  
   Plots four months of daily readings, highlighting the normal operational regime, the 3 ambiguous recordings, and the single fault episode onset on 7 January 2022.

---

## 7. Critical Engineering Limitations & Validity Constraints

To ensure rigorous industrial assessment, the following limitations must be recognized:

1. **Small Sample Size:** The model is trained on only 122 recording-level feature vectors.
2. **Single Fault Episode:** The test file contains 18 consecutive daily readings from one single failure event, not 18 independent bearing failures. High recall reflects detection of this one episode.
3. **Chronological Inversion & Physical Domain Shift:** Test data (Sep 2021 – Jan 2022) chronologically precedes training data (Jan 2022 – May 2022). The physical bearing was replaced in January 2022; differences in mounting, internal clearance, and alignment likely contribute to the 26 false alarms on historical normal data.
4. **Non-continuous High-Frequency Data:** Measurements represent 2 seconds per day (0.002% duty cycle), not continuous monitoring. Transient events between recordings are not captured.
5. **No Blind Validation:** Exploratory data analysis preceded model selection.
6. **Bearing Designation Discrepancy:** Divergence between paper (SKF NU328 E) and metadata (SKF7328 BCBM) precludes kinematic defect frequency claims.
7. **Asset-Specific Model:** This model is an asset-level baseline and cannot be assumed to generalize across distinct pumps or operational loads without retraining.
