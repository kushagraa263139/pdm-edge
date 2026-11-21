# Paderborn (KAt) Cross-Bearing Experiment — Design Only

**Status: DESIGN. No Paderborn data has been downloaded or used.** Licence and permission must be cleared first (§1).

## 1. Licence and permission (official source)
From https://mb.uni-paderborn.de/en/kat/research/bearing-datacenter: "The data is licensed under the Creative Commons Attribution-NonCommercial 4.0 International Licence … Non-commercial academic use of the data is permitted, but a citation of the source is required … For commercial use, please contact the author."

This project is associated with an industrial internship, so it must **not** be assumed to be non-commercial academic use. **Precondition:** obtain written permission from the dataset authors (KAt, Paderborn University) covering (a) use in this company project and (b) any distribution of artifacts derived from the data (baselines, thresholds, reports). Until then no download, no derived artifacts, and no Paderborn numbers in project deliverables.

Required citation: Lessmeier, C.; Kimotho, J. K.; Zimmer, D.; Sextro, W. (2016), "Condition Monitoring of Bearing Damage in Electromechanical Drive Systems by Using Motor Current Signals of Electric Motors: A Benchmark Data Set for Data-Driven Classification", PHM Society European Conference, Bilbao; plus author, institution and a link to the KAt-DataCenter.

## 2. What the official documentation states
Source: the official pages and the linked paper (PHME16 PDF on mb.uni-paderborn.de). Items marked *derived* are calculated by us.
- **Bearings:** ball bearing 6203 (FAG in the example sheet): 8 rolling elements, element diameter 6.75 mm, pitch circle 28.55 mm, nominal pressure angle 0°.
- **States:** 6 healthy (K001–K006); 12 artificial damages (KA01, KA03, KA05–KA09 outer ring; KI01, KI03, KI05, KI07, KI08 inner ring; made by EDM, drilling or electric engraver; extent 1–2); 14 real damages from accelerated lifetime tests (KA04, KA15, KA16, KA22, KA30 outer ring; KI04, KI14, KI16, KI17, KI18, KI21 inner ring; KB23, KB24, KB27 combined; pitting or indentations; extent 1–3).
- **Operating conditions:** N15_M07_F10 (1500 rpm, 0.7 Nm, 1000 N), N09_M07_F10 (900 rpm), N15_M01_F10 (0.1 Nm), N15_M07_F04 (400 N).
- **Measurements:** 20 × 4 s per setting. Vibration from a piezo accelerometer at the bearing housing, **64 kHz**. Files are `N15_M07_F10_KA01_1.mat`-style MATLAB files.
- **Confound noted in the paper:** the healthy bearings have different run-in histories (Table 7, e.g. K001 > 50 h, K006 16 h).

*Derived defect orders* (0° contact angle, d/D = 6.75/28.55 = 0.2364, Z = 8): BPFO = 4(1 − 0.2364) = **3.05×**, BPFI = 4(1 + 0.2364) = **4.95×**, FTF = 0.5(1 − 0.2364) = **0.382×**, BSF = (28.55 / (2·6.75))(1 − 0.2364²) = **2.00×**. At 1500 rpm: BPFO 76 Hz, BPFI 124 Hz. These become a new `config/assets.json` entry; the code is already parameterised by asset.

## 3. Questions the experiment can answer (and cannot)
| Question | Answerable? |
|---|---|
| Does the frozen SCA method (fixed bank, robust z, OOF threshold) detect **real** damage on bearings never seen in the baseline? | Yes (leave-bearing-out) |
| Does attribution (BPFI vs BPFO) match the documented damage ring? | Yes (IR/OR labels; KB combined reported separately) |
| Does the threshold hold across speed / torque / radial-force changes? | Yes (cross-condition split) |
| Cross-**machine** or industrial generalisation | **No.** One lab test rig; motor-driven; different bearing type and mounting from SCA. |
| Degradation / RUL | **No.** Stationary damage states, not run-to-failure. |

## 4. Signal contract alignment
The edge contract is 8192 Hz × 16384 samples (2 s). Paderborn: 64 kHz × 4 s.
- Anti-alias resample with `scipy.signal.resample_poly(x, 16, 125)` (64000 · 16/125 = 8192 exactly). Its built-in FIR low-pass removes content above 4096 Hz.
- Each 4 s measurement → **2 non-overlapping 2 s windows**. Windows from the same measurement, and all measurements of the same bearing, are always in the same fold (grouping unit = bearing).
- RPM comes from the documented setting (1500 / 900). If the measured speed signal is available, use its per-measurement mean and record the deviation.
- Same fixed filter bank (250 Hz – 3.9 kHz), no re-tuning. Accepted consequence: impacts that excite resonances above 4 kHz are invisible, exactly as they would be on the 8192 Hz edge device.

## 5. Protocol (to be frozen and committed before any data is opened)
1. **Baseline/threshold data:** healthy bearings only. Leave-one-healthy-bearing-out: fit robust baseline statistics on 5 healthy bearings; calibrate the threshold as the 0.99 quantile of grouped out-of-fold scores (group = bearing); score the held-out healthy bearing (→ specificity across *bearings*).
2. **Damage evaluation:** score all 14 real-damage bearings with the baseline and threshold from all 6 healthy bearings (the damaged bearings never enter the baseline). The 12 artificial-damage bearings are a separate, secondary table, never pooled with the real ones.
3. **Conditions:** (a) per-condition: baseline and threshold from healthy data of the same condition; (b) **cross-condition:** baseline and threshold from N15_M07_F10 healthy data only, evaluated on the other three conditions (tests robustness of the order-normalised indicators to speed/load changes).
4. **Metrics:** per bearing (primary unit: a bearing is "detected" if ≥ 2 of its first 3 measurements alarm, i.e. our 2-of-3 rule) and per window. Recall by damage location / extent / mode; healthy-bearing false-alarm rate with Wilson CIs at n = 6 bearings (which will be wide; say so); ROC-AUC across bearings; attribution confusion (IR / OR / BSF) on detected bearings.
5. **Comparators:** V1 IsolationForest retrained on Paderborn healthy data (same protocol), kurtosis-z, envelope v2. No deep models unless the simple models clearly fail, and then only under the same grouping.
6. **Freeze:** this protocol and the evaluation script are committed before the first data access; deviations are logged.

## 6. Interpretation limits fixed in advance
- n = 6 healthy bearings, so specificity across bearings is coarse.
- A lab rig with a different bearing type (6203, 0° contact angle) from SCA (7328 BCBM, 40° contact angle): success shows the **method** transfers across bearings and conditions on one rig. It does not show **models** transfer across machines; per-asset baselining remains necessary.
- No result on Paderborn changes the SCA conclusions, and the two datasets are never pooled.
