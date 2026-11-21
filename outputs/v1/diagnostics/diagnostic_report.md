# Diagnostic Analysis Report: Feature Discrimination & Operating Regime Investigation

**Target Asset:** Industrial Pump Rolling-Element Bearing (SCA Bearing Dataset, Case 4)  
**Objective:** Investigate whether extracted features distinguish actual bearing faults or primarily reflect the pre- vs post-replacement operating regimes.  
**Analysis Date:** 2026-11-20 18:50:44  

---

## 1. Quantitative Group Summary Across Regimes

The dataset consists of three operational groups (excluding 3 unverified label `-1` records):
1. **Healthy Training ($N=122$):** Post-replacement bearing operations (26 January 2022 to 25 May 2022).
2. **Normal Test ($N=86$):** Pre-replacement bearing healthy operations (25 September 2021 to 06 January 2022).
3. **Faulty Test ($N=18$):** Pre-replacement bearing inner-ring fault episode (07 January 2022 to 23 January 2022).

### Summary Statistics Table

| Feature | Metric | Healthy Training (Post-Repl., N=122) | Normal Test (Pre-Repl., N=86) | Faulty Test (Pre-Repl., N=18) | Train vs TestNorm Shift | TestNorm vs TestFault Shift |
|---|---|:---:|:---:|:---:|:---:|:---:|
| **RMS (m/s²)** | Median (IQR) | **1.5394** (0.1465) | **1.6589** (0.1135) | **1.8449** (0.3205) | **+7.76%** | **+11.21%** |
| | Mean ± Std | 1.5401 ± 0.1958 | 1.8794 ± 1.1272 | 1.9135 ± 0.1747 | +22.03% | +1.81% |
| **Kurtosis** | Median (IQR) | **2.9874** (0.0883) | **3.0224** (0.0731) | **3.2923** (0.4978) | **+1.17%** | **+8.93%** |
| | Mean ± Std | 2.9956 ± 0.1000 | 3.0470 ± 0.1120 | 3.3634 ± 0.2913 | +1.72% | +10.38% |
| **Crest Factor** | Median (IQR) | **4.1020** (0.3440) | **4.2261** (0.5304) | **4.7305** (0.4162) | **+3.03%** | **+11.94%** |
| | Mean ± Std | 4.1416 ± 0.3240 | 4.3171 ± 0.5289 | 4.6888 ± 0.4123 | +4.24% | +8.61% |
| **Peak-to-Peak (m/s²)** | Median (IQR) | **12.1297** (1.3978) | **13.4751** (1.5829) | **16.8870** (5.5782) | **+11.09%** | **+25.32%** |
| | Mean ± Std | 12.2546 ± 1.9031 | 15.8042 ± 12.3136 | 17.4258 ± 3.2740 | +28.97% | +10.26% |

---

## 2. Answers to Specific Diagnostic Questions

### Q1: Which features distinguish healthy training from normal test data?
* **Primary distinguishing features:** **RMS** and **Peak-to-Peak Amplitude**.
* **Empirical Evidence:**
  - The median RMS of normal operating days *before* replacement (Normal Test, 1.6589 m/s²) is **systematically higher** than healthy operating days *after* replacement (Healthy Training, 1.5394 m/s²), representing a highly significant distribution shift (Mann-Whitney $U = 1820.0, p = 1.12 \times 10^{-15}$).
  - Similarly, Peak-to-Peak amplitude median shifts from 12.13 m/s² (Healthy Training) up to 13.48 m/s² in Normal Test (Mann-Whitney $U = 1993.0, p = 2.77 \times 10^{-14}$).
* In contrast, **Kurtosis** remains tightly centered around ~2.99–3.02 in both healthy groups, showing minimal absolute change (+1.17% median shift).
* **Conclusion:** The pre-replacement physical bearing assembly operated at a baseline vibration energy level that was systematically elevated compared to the post-replacement bearing.

---

### Q2: Which features distinguish normal test from faulty test data?
* **Primary distinguishing features:** **Kurtosis**, **Crest Factor**, and **Peak-to-Peak Amplitude**.
* **Empirical Evidence:**
  - **Kurtosis** surges from a median of 3.0224 (Normal Test) to 3.2923 (Faulty Test), with a peak of 3.8378 (Mann-Whitney $U = 211.0, p = 1.34 \times 10^{-6}$). Elevated kurtosis is the classic physical hallmark of periodic spalling shocks in bearing raceways.
  - **Crest Factor** increases from a median of 4.2261 to 4.7305 (Mann-Whitney $U = 357.0, p = 3.45 \times 10^{-4}$), reflecting sharp vibration peaks relative to the underlying RMS.
  - **Peak-to-Peak Amplitude** increases by +25.32% in median value (13.48 m/s² to 16.89 m/s², $p = 4.24 \times 10^{-5}$).
* RMS also shows an upward shift (median 1.66 to 1.84 m/s²), but because the historical normal RMS already had high baseline variance (with individual readings reaching 1.77 m/s² and one extreme spike at 11.30 m/s²), RMS alone has substantial overlap between early fault days and normal days.

---

### Q3: Whether the model appears to be detecting fault characteristics or operating-regime differences?
* **The model is detecting a composite of BOTH mechanisms, which explains its specific pattern of successes and errors:**
  1. **Fault Characteristics Detection:** The model successfully flagged 15 of 18 faulty recordings because once the defect became pronounced (from 10 January 2022 onwards), Kurtosis, Crest Factor, and Peak-to-Peak all exceeded the normal boundary learned from healthy training data.
  2. **Operating-Regime Confounding:** The model incurred **26 false alarms out of 86 normal recordings (30.2% false alarm rate)** on historical healthy data. Because Healthy Training was fitted exclusively on the quieter post-replacement bearing (median RMS = 1.54 m/s²), the pre-replacement bearing's naturally higher vibration level (median RMS = 1.66 m/s²) caused the model to mistake normal pre-replacement operations for anomalies.
  3. **Early-Stage Blindspot:** During the first 3 days of fault inception (7–9 January 2022), the fault had not yet produced large impulsive spikes (Kurtosis remained 2.98–3.05). Because its energy (RMS 1.64–1.77 m/s²) looked indistinguishable from the pre-replacement normal baseline, the model missed all 3 early recordings.

---

### Q4: Why the current evaluation cannot establish independent prospective fault-detection performance?
The current experimental setup cannot establish prospective, production-grade validity for four fundamental methodological reasons:

1. **Chronological Inversion & Replacement Confounding:** In a genuine deployment, an anomaly detector is trained on historical data ($t < t_0$) and tested on future data ($t > t_0$). Here, the test data preceded the training data ($t_{test} < t_{train}$), and a physical component replacement occurred at the boundary ($t_{boundary} = 23-26\text{ Jan } 2022$). The model's baseline does not represent the machine state that generated the test data.
2. **Pseudoreplication (Single Fault Episode):** The 18 test fault recordings are consecutive daily measurements of **one continuous degradation incident**, not 18 independent bearing failures. Measuring 18 points along one failure trajectory provides no statistical evidence about how the model would perform on a different bearing, a different fault type (e.g., outer ring or ball spall), or under varying operational conditions.
3. **Exploratory Leakage:** The evaluation is exploratory and retrospective. Signal boundaries, transition dates, and defect characteristics were inspected prior to model configuration.
4. **Extreme Multicollinearity:** The correlation heatmap demonstrates that RMS and Peak-to-Peak share an almost perfect linear dependency ($r = 0.983$), while Kurtosis and Crest Factor share substantial correlation ($r = 0.630$). The effective dimensionality of the feature space is approximately 2 rather than 4, limiting the orthogonal information available to isolate faults from baseline drift.

---

## 3. Generated Diagnostic Artifacts

All generated files are saved in `outputs/diagnostics/`:
* `outputs/diagnostics/feature_boxplots_all.png` (2x2 grid comparing all three groups across all 4 features)
* `outputs/diagnostics/boxplot_rms.png`
* `outputs/diagnostics/boxplot_kurtosis.png`
* `outputs/diagnostics/boxplot_crest_factor.png`
* `outputs/diagnostics/boxplot_peak_to_peak.png`
* `outputs/diagnostics/chronological_anomaly_scores_test.png` (Timeline marking Normal, Fault, Unknown, threshold 0.0, and replacement boundary)
* `outputs/diagnostics/feature_correlation_heatmap.png` (Pearson correlation heatmap of the 4 features)
* `outputs/diagnostics/diagnostic_report.md` (This document)
