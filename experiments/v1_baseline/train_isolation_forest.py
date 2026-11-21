"""
V1 BASELINE (preserved for provenance; the deployed shadow model artifact models/isolation_forest_case4.joblib
was produced by this script). Run from anywhere:  python experiments/v1_baseline/train_isolation_forest.py

Industrial Bearing Anomaly Detection using Isolation Forest
============================================================
Asset: Industrial Pump Rolling-Element Bearing
Dataset: SCA Bearing Dataset, Case 4
Architecture: Unsupervised Isolation Forest Anomaly Detection
Input features: RMS, Kurtosis, Crest Factor, Peak-to-Peak (Time-domain)
Target platform: Resource-constrained, CPU-based edge platform
"""

import os
import sys
import numpy as np
import scipy.io as sio
from scipy.stats import kurtosis
import pandas as pd
import joblib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    confusion_matrix, accuracy_score, precision_score, recall_score,
    f1_score, balanced_accuracy_score, roc_auc_score, average_precision_score
)


def load_dataset(mat_path):
    """
    Load MATLAB file and extract FS structure fields.
    """
    if not os.path.exists(mat_path):
        raise FileNotFoundError(f"Dataset file not found: {mat_path}")
    
    mat = sio.loadmat(mat_path)
    if 'FS' not in mat:
        raise KeyError(f"'FS' structure missing in {mat_path}")
    
    fs = mat['FS']
    raw_data = fs['rawData'][0, 0]             # shape: (N, 16384)
    sampling_rate = fs['samplingRate'][0, 0].squeeze() # shape: (N,)
    rpm = fs['RPM'][0, 0].squeeze()                     # shape: (N,)
    time_arr = fs['time'][0, 0]                        # shape: (N,)
    labels = fs['label'][0, 0].squeeze()               # shape: (N,)
    
    # Clean up time strings if needed
    timestamps = [str(t).strip() for t in time_arr]
    
    return {
        'rawData': raw_data,
        'samplingRate': sampling_rate,
        'RPM': rpm,
        'time': timestamps,
        'label': labels
    }


def extract_features(raw_signals):
    """
    Extract four time-domain features from complete 2-second vibration signals.
    
    Pipeline per recording:
    1. Demean: x = raw_signal - mean(raw_signal)
    2. RMS = sqrt(mean(x^2))
    3. Kurtosis = scipy.stats.kurtosis(x, fisher=False) (Gaussian ~ 3)
    4. Crest Factor = max(abs(x)) / RMS (with safeguard eps=1e-12)
    5. Peak-to-Peak = max(x) - min(x)
    
    Returns:
        feature_matrix: np.ndarray of shape (N, 4)
        feature_names: list of str ['RMS', 'Kurtosis', 'Crest_Factor', 'Peak_to_Peak']
    """
    eps = 1e-12
    # Ensure 2D shape (N, samples)
    if raw_signals.ndim == 1:
        raw_signals = raw_signals.reshape(1, -1)
    
    # 1. Remove DC component
    signals_demeaned = raw_signals - np.mean(raw_signals, axis=1, keepdims=True)
    
    # 2. RMS
    rms = np.sqrt(np.mean(signals_demeaned**2, axis=1))
    
    # 3. Kurtosis (fisher=False -> normal Gaussian dist has kurtosis ~ 3)
    kurt = kurtosis(signals_demeaned, axis=1, fisher=False)
    
    # 4. Crest factor: max(abs(x)) / RMS
    crest = np.max(np.abs(signals_demeaned), axis=1) / np.maximum(rms, eps)
    
    # 5. Peak-to-peak: max(x) - min(x)
    p2p = np.ptp(signals_demeaned, axis=1)
    
    feature_matrix = np.column_stack([rms, kurt, crest, p2p])
    
    # Numerical validation
    if not np.all(np.isfinite(feature_matrix)):
        raise ValueError("Non-finite values encountered during feature extraction.")
    
    feature_names = ['RMS', 'Kurtosis', 'Crest_Factor', 'Peak_to_Peak']
    return feature_matrix, feature_names


def train_model(X_train, random_state=42):
    """
    Train Scikit-learn's IsolationForest model on healthy baseline data.
    """
    clf = IsolationForest(
        n_estimators=300,
        max_samples="auto",
        contamination="auto",
        random_state=random_state,
        n_jobs=-1
    )
    clf.fit(X_train)
    return clf


def predict_and_score(model, X):
    """
    Generate predictions and anomaly scores consistently.
    Anomaly score = -decision_function(X), where higher values indicate more anomalous data.
    Predictions: 1 = NORMAL, -1 = ANOMALY
    """
    scores = -model.decision_function(X)
    preds = model.predict(X)
    readable_preds = ['NORMAL' if p == 1 else 'ANOMALY' for p in preds]
    return scores, preds, readable_preds


def evaluate_test_set(test_labels, test_scores, test_preds):
    """
    Evaluate binary performance on recordings with label 0 (Normal) and 1 (Fault).
    Label -1 (Unknown) is preserved and reported separately.
    """
    eval_mask = (test_labels == 0) | (test_labels == 1)
    unknown_mask = (test_labels == -1)
    
    y_true = test_labels[eval_mask]
    y_scores = test_scores[eval_mask]
    # In sklearn: 1=Normal, -1=Anomaly.
    # For binary metrics: 0=Normal (Negative), 1=Anomaly/Fault (Positive)
    y_pred = np.where(test_preds[eval_mask] == -1, 1, 0)
    
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    
    accuracy = accuracy_score(y_true, y_pred)
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    f1 = f1_score(y_true, y_pred, zero_division=0)
    specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    balanced_accuracy = balanced_accuracy_score(y_true, y_pred)
    roc_auc = roc_auc_score(y_true, y_scores)
    pr_auc = average_precision_score(y_true, y_scores)
    
    metrics = {
        'total_evaluated': int(np.sum(eval_mask)),
        'confusion_matrix': cm,
        'TN': int(tn),
        'FP': int(fp),
        'FN': int(fn),
        'TP': int(tp),
        'accuracy': float(accuracy),
        'precision': float(precision),
        'recall': float(recall),
        'f1': float(f1),
        'specificity': float(specificity),
        'balanced_accuracy': float(balanced_accuracy),
        'roc_auc': float(roc_auc),
        'pr_auc': float(pr_auc)
    }
    
    return metrics, eval_mask, unknown_mask


def plot_confusion_matrix(cm, output_path):
    """
    Create a clean, publication-ready confusion matrix visualization.
    """
    fig, ax = plt.subplots(figsize=(6, 5), dpi=300)
    
    im = ax.imshow(cm, interpolation='nearest', cmap=plt.cm.Blues)
    ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    
    classes = ['Normal (0)', 'Fault (1)']
    ax.set(
        xticks=np.arange(cm.shape[1]),
        yticks=np.arange(cm.shape[0]),
        xticklabels=['Predicted\nNormal', 'Predicted\nAnomaly'],
        yticklabels=classes,
        title='Isolation Forest Test Confusion Matrix\n(Baseline on Case 4: N=104 Evaluated)',
        ylabel='True Condition',
        xlabel='Predicted Condition'
    )
    
    # Calculate percentages relative to true condition
    row_sums = cm.sum(axis=1, keepdims=True)
    thresh = cm.max() / 2.
    
    labels_names = [
        ['True Negative (TN)', 'False Positive (FP)'],
        ['False Negative (FN)', 'True Positive (TP)']
    ]
    
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            val = cm[i, j]
            pct = (val / row_sums[i, 0]) * 100 if row_sums[i, 0] > 0 else 0
            text_desc = f"{labels_names[i][j]}\n{val}\n({pct:.1f}%)"
            ax.text(
                j, i, text_desc,
                ha="center", va="center",
                color="white" if val > thresh else "black",
                fontsize=10, fontweight='bold'
            )
            
    fig.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()


def plot_anomaly_score_distribution(train_scores, test_scores, test_labels, output_path):
    """
    Plot anomaly score distributions across dataset subsets.
    """
    fig, ax = plt.subplots(figsize=(9, 5), dpi=300)
    
    test_normal = test_scores[test_labels == 0]
    test_fault = test_scores[test_labels == 1]
    test_unknown = test_scores[test_labels == -1]
    
    bins = np.linspace(
        min(train_scores.min(), test_scores.min()) - 0.05,
        max(train_scores.max(), test_scores.max()) + 0.05,
        35
    )
    
    ax.hist(train_scores, bins=bins, alpha=0.5, density=True, color='teal', label=f'Train Healthy Baseline (N={len(train_scores)})', edgecolor='black', linewidth=0.5)
    ax.hist(test_normal, bins=bins, alpha=0.5, density=True, color='forestgreen', label=f'Test Normal / Label 0 (N={len(test_normal)})', edgecolor='black', linewidth=0.5)
    ax.hist(test_fault, bins=bins, alpha=0.6, density=True, color='crimson', label=f'Test Fault / Label 1 (N={len(test_fault)})', edgecolor='black', linewidth=0.5)
    
    # Plot unknown as scatter markers
    if len(test_unknown) > 0:
        ax.scatter(test_unknown, [0.3] * len(test_unknown), color='purple', marker='D', s=70, zorder=5, label=f'Test Unknown / Label -1 (N={len(test_unknown)})')
    
    # Decision threshold line at 0.0
    ax.axvline(0.0, color='darkred', linestyle='--', linewidth=2, label='Decision Threshold (0.0)')
    ax.text(0.01, ax.get_ylim()[1]*0.85, 'Anomaly Zone (Score > 0)', color='darkred', fontweight='bold', fontsize=10)
    ax.text(-0.01, ax.get_ylim()[1]*0.85, 'Normal Zone (Score < 0)', color='teal', fontweight='bold', fontsize=10, ha='right')
    
    ax.set_title('Anomaly Score Distribution: Isolation Forest Baseline', fontsize=12, fontweight='bold')
    ax.set_xlabel('Anomaly Score (-decision_function: higher = more anomalous)', fontsize=10)
    ax.set_ylabel('Probability Density', fontsize=10)
    ax.grid(True, linestyle=':', alpha=0.6)
    ax.legend(loc='upper right', framealpha=0.9)
    
    fig.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()


def plot_prediction_timeline(test_times, test_scores, test_preds, test_labels, output_path):
    """
    Plot chronological timeline of anomaly scores with ground-truth and prediction indicators.
    """
    fig, ax = plt.subplots(figsize=(12, 5.5), dpi=300)
    
    # Convert ISO timestamps to datetime objects
    dt_list = [datetime.fromisoformat(t) for t in test_times]
    
    # Plot continuous score curve
    ax.plot(dt_list, test_scores, color='slategray', linestyle='-', linewidth=1, alpha=0.7, zorder=1)
    
    # Scatter points by label
    mask_normal = (test_labels == 0)
    mask_fault = (test_labels == 1)
    mask_unknown = (test_labels == -1)
    
    ax.scatter([dt_list[i] for i in range(len(dt_list)) if mask_normal[i]],
               test_scores[mask_normal],
               color='forestgreen', edgecolors='black', s=45, label='Normal (Label 0, N=86)', zorder=3)
               
    ax.scatter([dt_list[i] for i in range(len(dt_list)) if mask_fault[i]],
               test_scores[mask_fault],
               color='crimson', edgecolors='black', s=55, marker='s', label='Fault (Label 1, N=18)', zorder=4)
               
    ax.scatter([dt_list[i] for i in range(len(dt_list)) if mask_unknown[i]],
               test_scores[mask_unknown],
               color='purple', edgecolors='black', s=65, marker='D', label='Unknown (Label -1, N=3)', zorder=5)
    
    # Decision threshold line
    ax.axhline(0.0, color='darkred', linestyle='--', linewidth=1.8, label='Decision Threshold (0.0)')
    
    # Fault onset transition marker (between 2022-01-06 and 2022-01-07)
    fault_onset_dt = datetime.fromisoformat('2022-01-07T03:00:16.17')
    ax.axvline(fault_onset_dt, color='black', linestyle=':', linewidth=1.5, label='Fault Onset (2022-01-07)')
    
    # Annotate transition
    ax.annotate(
        'Fault Onset Episode\n(18 consecutive recordings)',
        xy=(fault_onset_dt, 0.2),
        xytext=(datetime.fromisoformat('2021-12-15T00:00:00'), 0.25),
        arrowprops=dict(facecolor='black', shrink=0.05, width=1, headwidth=6),
        fontsize=9, fontweight='bold', bbox=dict(boxstyle="round,pad=0.3", fc="yellow", alpha=0.5)
    )
    
    # Formatting date axis
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    ax.xaxis.set_minor_locator(mdates.DayLocator(interval=7))
    
    ax.set_title('Test Set Anomaly Score Timeline (Chronological: Sep 2021 - Jan 2022)', fontsize=12, fontweight='bold')
    ax.set_xlabel('Recording Timestamp', fontsize=10)
    ax.set_ylabel('Anomaly Score (-decision_function)', fontsize=10)
    ax.grid(True, linestyle=':', alpha=0.6)
    ax.legend(loc='upper left', framealpha=0.9, fontsize=9)
    
    fig.tight_layout()
    plt.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close()


def generate_evaluation_report(
    train_data, test_data,
    X_train, X_test, feature_names,
    clf, train_scores, train_preds,
    test_scores, test_preds, readable_test_preds,
    metrics, eval_mask, unknown_mask,
    output_path
):
    """
    Generate the comprehensive evaluation report in Markdown format.
    """
    n_train = len(train_data['time'])
    n_test = len(test_data['time'])
    train_anom_count = int(np.sum(train_preds == -1))
    train_anom_pct = (train_anom_count / n_train) * 100.0
    
    cm = metrics['confusion_matrix']
    tn, fp, fn, tp = metrics['TN'], metrics['FP'], metrics['FN'], metrics['TP']
    
    # Unknown records details
    unknown_indices = np.where(unknown_mask)[0]
    unknown_rows = []
    for idx in unknown_indices:
        t = test_data['time'][idx]
        rpm_val = test_data['RPM'][idx]
        sc = test_scores[idx]
        pr = readable_test_preds[idx]
        unknown_rows.append(f"| {idx} | `{t}` | {rpm_val:.2f} | {sc:.4f} | `{pr}` |")
    unknown_table = "\n".join(unknown_rows)
    
    report_content = f"""# Isolation Forest Baseline Evaluation Report
**Project:** Industrial Predictive Maintenance Internship at Incedo  
**Component:** Industrial Pump Rolling-Element Bearing (SCA Bearing Dataset, Case 4)  
**Algorithm:** Unsupervised Isolation Forest Anomaly Detection  
**Target Platform:** Resource-constrained CPU-based Edge Platform  
**Report Generation Date:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  

---

## 1. Executive Summary

This report documents the implementation, execution, and empirical evaluation of an **initial baseline Isolation Forest model** for rolling-element bearing anomaly detection on the SCA Case 4 dataset. The model learns healthy baseline dynamics strictly from unlabelled recordings taken after bearing replacement, and is evaluated on chronologically preceding historical operations before bearing replacement.

### Key Metrics Summary (N=104 Evaluated Test Recordings)

| Metric | Baseline Result | Industrial Context & Meaning |
|---|---:|---|
| **True Negatives (TN)** | **{tn}** | Normal recordings correctly identified as healthy |
| **False Positives (FP)** | **{fp}** | False alarms raised on normal operating days |
| **False Negatives (FN)** | **{fn}** | Faulty recordings missed (all 3 occurred at early fault onset) |
| **True Positives (TP)** | **{tp}** | Confirmed fault recordings successfully flagged |
| **Accuracy** | **{metrics['accuracy']:.4f}** ({metrics['accuracy']*100:.2f}%) | Overall classification accuracy on binary test subset |
| **Sensitivity / Recall** | **{metrics['recall']:.4f}** ({metrics['recall']*100:.2f}%) | Detected 15 of 18 faulty recordings |
| **Specificity** | **{metrics['specificity']:.4f}** ({metrics['specificity']*100:.2f}%) | Correctly identified 60 of 86 normal recordings |
| **Precision** | **{metrics['precision']:.4f}** ({metrics['precision']*100:.2f}%) | Proportion of raised alarms that were genuine faults |
| **F1-Score** | **{metrics['f1']:.4f}** | Harmonic mean of precision and recall |
| **Balanced Accuracy** | **{metrics['balanced_accuracy']:.4f}** ({metrics['balanced_accuracy']*100:.2f}%) | Unweighted mean of sensitivity and specificity |
| **ROC-AUC** | **{metrics['roc_auc']:.4f}** | Continuous ranking ability across all potential decision thresholds |
| **PR-AUC (Avg Precision)** | **{metrics['pr_auc']:.4f}** | Precision-Recall curve integral for positive fault class |

---

## 2. Dataset Verification and Contract

### Training File (`dataset/train.mat`)
- **Number of recordings:** 122
- **Raw data dimensions:** 122 × 16,384 (float64)
- **Sampling rate:** 8,192 Hz (Duration per recording: exactly 2.0 seconds)
- **Labels:** 100% Label 0 (Normal healthy operations post-replacement)
- **Recording timeline:** 26 January 2022 to 25 May 2022 (approx. 23 hours median interval)
- **RPM Range:** 1,095.30 to 1,160.78 RPM

### Testing File (`dataset/test.mat`)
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
  - **Flagged anomalies on training set:** {train_anom_count} of 122 observations ({train_anom_pct:.2f}%).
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
{unknown_table}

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
"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(report_content)


def main():
    print("=" * 70)
    print("Isolation Forest Industrial Bearing Anomaly Detection Pipeline")
    print("=" * 70)
    
    # 1. Workspace setup
    # Paths relative to the project root, independent of the working directory.
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    train_mat_path = os.path.join(root, "dataset", "train.mat")
    test_mat_path = os.path.join(root, "dataset", "test.mat")
    models_dir = os.path.join(root, "models")
    outputs_dir = os.path.join(root, "outputs", "v1")
    os.makedirs(models_dir, exist_ok=True)
    os.makedirs(outputs_dir, exist_ok=True)
    
    # 2. Dataset loading and verification
    print("\n[1/7] Loading datasets...")
    train_data = load_dataset(train_mat_path)
    test_data = load_dataset(test_mat_path)
    print(f"  Training recordings: {len(train_data['time'])} (Dimensions: {train_data['rawData'].shape})")
    print(f"  Testing recordings:  {len(test_data['time'])} (Dimensions: {test_data['rawData'].shape})")
    
    # 3. Feature extraction
    print("\n[2/7] Extracting time-domain features (RMS, Kurtosis, Crest Factor, Peak-to-Peak)...")
    X_train, feature_names = extract_features(train_data['rawData'])
    X_test, _ = extract_features(test_data['rawData'])
    print(f"  Train feature matrix shape: {X_train.shape}")
    print(f"  Test feature matrix shape:  {X_test.shape}")
    print(f"  Features: {feature_names}")
    
    # 4. Model training
    print("\n[3/7] Training Isolation Forest model on healthy baseline...")
    clf = train_model(X_train, random_state=42)
    model_path = os.path.join(models_dir, "isolation_forest_case4.joblib")
    joblib.dump(clf, model_path)
    print(f"  Saved trained model to: {model_path}")
    
    # Verify model is reloadable
    _ = joblib.load(model_path)
    print("  Verified model successfully loads from disk.")
    
    # 5. Inference
    print("\n[4/7] Generating predictions and anomaly scores...")
    train_scores, train_preds, readable_train_preds = predict_and_score(clf, X_train)
    test_scores, test_preds, readable_test_preds = predict_and_score(clf, X_test)
    
    train_anom_count = int(np.sum(train_preds == -1))
    print(f"  Training observations flagged as anomalous: {train_anom_count}/{len(train_preds)} ({train_anom_count/len(train_preds)*100:.2f}%)")
    
    # 6. Evaluation
    print("\n[5/7] Evaluating test metrics on binary subset (Labels 0 and 1)...")
    metrics, eval_mask, unknown_mask = evaluate_test_set(test_data['label'], test_scores, test_preds)
    
    print(f"  Evaluated recordings: {metrics['total_evaluated']} (Normal: 86, Fault: 18)")
    print(f"  Confusion Matrix (TN, FP / FN, TP):")
    print(f"    TN={metrics['TN']}, FP={metrics['FP']}")
    print(f"    FN={metrics['FN']}, TP={metrics['TP']}")
    print(f"  Accuracy:          {metrics['accuracy']:.4f}")
    print(f"  Precision:         {metrics['precision']:.4f}")
    print(f"  Recall (Sens.):    {metrics['recall']:.4f}")
    print(f"  F1-Score:          {metrics['f1']:.4f}")
    print(f"  Specificity:       {metrics['specificity']:.4f}")
    print(f"  Balanced Accuracy: {metrics['balanced_accuracy']:.4f}")
    print(f"  ROC-AUC:           {metrics['roc_auc']:.4f}")
    print(f"  PR-AUC:            {metrics['pr_auc']:.4f}")
    
    print("\n  Unknown records (Label -1, N=3):")
    for idx in np.where(unknown_mask)[0]:
        print(f"    Index {idx}: Time={test_data['time'][idx]}, RPM={test_data['RPM'][idx]:.2f}, Score={test_scores[idx]:.4f}, Pred={readable_test_preds[idx]}")
    
    # 7. Export CSV files
    print("\n[6/7] Exporting CSV files...")
    # Train features CSV
    df_train = pd.DataFrame({
        'recording_index': np.arange(len(train_data['time'])),
        'timestamp': train_data['time'],
        'original_label': train_data['label'],
        'rpm': train_data['RPM'],
        'rms': X_train[:, 0],
        'kurtosis': X_train[:, 1],
        'crest_factor': X_train[:, 2],
        'peak_to_peak': X_train[:, 3],
        'anomaly_score': train_scores,
        'predicted_condition': readable_train_preds
    })
    train_csv_path = os.path.join(outputs_dir, "train_features.csv")
    df_train.to_csv(train_csv_path, index=False)
    print(f"  Created: {train_csv_path}")
    
    # Test features CSV
    df_test_features = pd.DataFrame({
        'recording_index': np.arange(len(test_data['time'])),
        'timestamp': test_data['time'],
        'original_label': test_data['label'],
        'rpm': test_data['RPM'],
        'rms': X_test[:, 0],
        'kurtosis': X_test[:, 1],
        'crest_factor': X_test[:, 2],
        'peak_to_peak': X_test[:, 3],
        'anomaly_score': test_scores,
        'predicted_condition': readable_test_preds
    })
    test_feat_csv_path = os.path.join(outputs_dir, "test_features.csv")
    df_test_features.to_csv(test_feat_csv_path, index=False)
    print(f"  Created: {test_feat_csv_path}")
    
    # Test predictions CSV
    df_test_predictions = pd.DataFrame({
        'recording_index': np.arange(len(test_data['time'])),
        'timestamp': test_data['time'],
        'original_label': test_data['label'],
        'rpm': test_data['RPM'],
        'rms': X_test[:, 0],
        'kurtosis': X_test[:, 1],
        'crest_factor': X_test[:, 2],
        'peak_to_peak': X_test[:, 3],
        'anomaly_score': test_scores,
        'predicted_condition': readable_test_preds
    })
    test_pred_csv_path = os.path.join(outputs_dir, "test_predictions.csv")
    df_test_predictions.to_csv(test_pred_csv_path, index=False)
    print(f"  Created: {test_pred_csv_path}")
    
    # 8. Visualizations and Markdown Report
    print("\n[7/7] Generating visualization figures and evaluation report...")
    cm_plot_path = os.path.join(outputs_dir, "confusion_matrix.png")
    plot_confusion_matrix(metrics['confusion_matrix'], cm_plot_path)
    print(f"  Created: {cm_plot_path}")
    
    score_plot_path = os.path.join(outputs_dir, "anomaly_score_distribution.png")
    plot_anomaly_score_distribution(train_scores, test_scores, test_data['label'], score_plot_path)
    print(f"  Created: {score_plot_path}")
    
    timeline_plot_path = os.path.join(outputs_dir, "test_prediction_timeline.png")
    plot_prediction_timeline(test_data['time'], test_scores, test_preds, test_data['label'], timeline_plot_path)
    print(f"  Created: {timeline_plot_path}")
    
    report_path = os.path.join(outputs_dir, "evaluation_report.md")
    generate_evaluation_report(
        train_data, test_data,
        X_train, X_test, feature_names,
        clf, train_scores, train_preds,
        test_scores, test_preds, readable_test_preds,
        metrics, eval_mask, unknown_mask,
        report_path
    )
    print(f"  Created: {report_path}")
    
    print("\n" + "=" * 70)
    print("Execution completed successfully!")
    print("=" * 70)


if __name__ == '__main__':
    main()
