# Current-State Engineering Report — Stage 1 & 2 Audit

**Scope:** Independent audit of the existing Industrial PdM + Agentic Decision-Support prototype.
**Method:** Every module was read; the test suite, end-to-end OPC UA demo and dashboard were executed; all reported metrics were recomputed from raw `.mat` files. Claims below are tagged **[verified]** (executed/recomputed during this audit) or **[read]** (established from code inspection only).
**Baseline snapshot:** git commit `68e1c34` ("Baseline snapshot before audit"). Original database backed up before any execution.

---

## 1. The problem being solved

Detect developing rolling-element bearing faults on an industrial pump from short daily vibration snapshots, turn that detection into an evidence-backed maintenance recommendation, and keep a human engineer as the mandatory decision-maker with a full audit trail. The edge target is a CPU-only gateway; the eventual goal is an architecture that generalises across machines and sensor types.

The real engineering question is therefore **not** "classify 107 recordings" but:

> *Given a stream of vibration snapshots from an asset whose healthy baseline shifts over time (e.g. after maintenance), raise few, early, physically-explainable alarms, and help an engineer decide what to inspect.*

That framing matters for every judgement below.

---

## 2. Architecture as actually implemented

```mermaid
flowchart TD
    subgraph Offline["Offline (manual scripts)"]
        TR[train_isolation_forest.py<br/>own loader + own feature code] --> ART[(isolation_forest_case4.joblib<br/>pickled with sklearn 1.9.1)]
        TR --> CSV[outputs/*.csv, *.png, evaluation_report.md]
        CSV --> DIAG[run_diagnostics.py<br/>stats hard-coded in report text]
    end

    subgraph PathA["Path A — main.py --mode demo (the only path that uses OPC UA)"]
        L[SCADatasetLoader<br/>test.mat / train.mat] --> SIM[SensorSimulator<br/>transition_demo = test[85:98]]
        SIM --> SRV[OPC UA Server<br/>9 vars + 128 KB ByteString<br/>Status = ground-truth label]
        SRV --> CLI[OPC UA Client<br/>9 independent reads, no snapshot]
        CLI --> EP
    end

    subgraph PathB["Path B — Streamlit dashboard (bypasses OPC UA entirely)"]
        DSIM[SensorSimulator in-process<br/>shared across all sessions] --> EP
    end

    EP[EdgeProcessor] --> V[SignalValidator<br/>length / fs / NaN / flat]
    V --> FX[EdgeFeatureExtractor<br/>RMS, Kurtosis, Crest, P2P]
    FX --> ML[MLInferenceEngine<br/>score = −decision_function, >0 ⇒ ANOMALY]
    ML --> DB[(SQLite)]
    ML -->|every anomalous recording| EV[AnomalyEvent<br/>severity rules #1]
    EV --> AG{MaintenanceAgent}
    AG -->|key present| LLM[Gemini / OpenAI<br/>single prompt → JSON, no tools]
    AG -->|no key / error| FB[DeterministicFallback<br/>severity rules #2]
    LLM --> REC[Recommendation PENDING]
    FB --> REC
    REC --> DB
    DB --> UI[Dashboard: ACCEPT / REJECT / REQUEST_REVISION]
    UI -->|status := decision string| DB
```

### Trace of one recording (demo path) [verified]
1. `SensorSimulator.get_next_recording()` returns a `VibrationRecording` from `test.mat`.
2. `IndustrialOPCUAServer.publish_recording()` writes 8 scalar nodes and a 131,072-byte ByteString, one write at a time. The `Status` node carries the **ground-truth label** ("NORMAL"/"FAULT").
3. `IndustrialOPCUAClient.read_telemetry()` performs 9 sequential reads and `np.frombuffer`. The ground-truth label is **not** forwarded.
4. `EdgeProcessor.process_telemetry()` → validate → 4 features → IsolationForest → persists recording/features/inference.
5. If `score > 0`: an `AnomalyEvent` is built, persisted, and the agent is called **synchronously, once per anomalous recording**.
6. The agent sends one prompt to Gemini (a key is present in `.env`, so **the demo really calls Gemini**) or falls back to rules; the recommendation is stored as `PENDING`.
7. The demo auto-approves the newest pending recommendation as "Eng. Kushagra".

Run result: 13 recordings in 25.5 s; 7 Gemini calls; 7 pending recommendations (one per anomalous day, no alarm grouping).

---

## 3. What is genuinely implemented

| Capability | Status | Evidence |
|---|---|---|
| Real Case 4 replay (train/test `.mat`) | ✅ Works | Loader tests pass; 122/107 recordings, labels 86/18/3 [verified] |
| OPC UA server/client with ByteString waveform | ✅ Works | Roundtrip test passes; demo ran end-to-end [verified] |
| Signal validation (length, fs, NaN/Inf, flatline) | ✅ Works | Unit tests [verified] |
| 4-feature extraction, train/edge parity | ✅ Works | Max abs diff 9.6e-14 between training and edge code [verified] |
| IsolationForest inference | ✅ Works | Reproduces reported CM exactly [verified] |
| Single-shot LLM recommendation + fallback | ✅ Works | Gemini responses observed; fallback tested [verified] |
| SQLite persistence of all stages | ✅ Works (with defects, §6) | Tables populated [verified] |
| Streamlit dashboard with approval forms | ✅ Renders, no exceptions | Headless `AppTest` run [verified] |
| Test suite | ✅ 14/14 pass **once `asyncua` + `pytest-asyncio` are installed** | Neither was installed; `pytest-asyncio` is not in `requirements.txt` [verified] |

## 4. Partially implemented

| Capability | Gap |
|---|---|
| Human-in-the-loop | ACCEPT/REJECT stored. **REQUEST_REVISION is a dead end**: the status is set and the item leaves the queue; nothing regenerates. |
| Audit trail | Exists, but is **mutable**: `INSERT OR REPLACE` on approvals, IDs derived from the wall-clock second (`appr_%Y%m%d%H%M%S`) collide; the "immutable" claim in docs is false. |
| Severity / priority | Two independent hard-coded rule sets (edge processor vs fallback) and the LLM's free-text priority, which can contradict both (observed: event MEDIUM → LLM LOW). |
| Dashboard "live" monitoring | Runs the pipeline in-process, skipping OPC UA; the simulator is a process-wide singleton shared by all browser sessions. |
| Model management | Single pickle, no manifest; trained under sklearn 1.9.1 but runs under 1.5.2 here (`InconsistentVersionWarning`). |
| Diagnostic report | Statistics are correct when recomputed, but they are pasted as literals into the report template, not computed by the script — not reproducible. |

## 5. Missing (described as intended, but no code exists)

Searches for retrieval, tools, traces, knowledge or revision logic return nothing outside a comment and a radio button.

- Tool-using agent (history retrieval, anomaly retrieval, feature comparison) — **absent**.
- Maintenance-knowledge retrieval — **absent**.
- Agent activity traces — **absent**.
- Recommendation revision from reviewer feedback — **absent**.
- Alarm lifecycle (open → acknowledged → closed), deduplication, persistence logic — **absent**.
- Baseline management after maintenance (re-baselining) — **absent**, despite being the root cause of most false alarms.
- Sensor-health monitoring beyond the four validator checks (clipping, saturation, RPM plausibility) — **absent**.
- Frequency-domain / envelope analysis — **absent**.
- OPC UA security (the server logs "password may get transferred in plaintext") — **absent**.
- Structured logging (`system_logs` table has 0 rows in the shipped DB) — **effectively absent**.

---

## 6. Defects found during execution

| # | Defect | Impact | Evidence |
|---|---|---|---|
| D1 | `main.py` prints emoji; on a cp1252 Windows console/pipe the demo **crashes on the first anomaly** (`UnicodeEncodeError`). | Demo fails on default Windows setups | [verified] |
| D2 | OPC UA path drops `ground_truth_label`; all 9 fault recordings stored with label 0. | DB-based evaluation and dashboards silently wrong | [verified] in demo DB |
| D3 | OPC UA `Status` node publishes the dataset's ground truth as if the sensor knew it. | Scientifically misleading; label leakage channel | [read] `opcua_server.py` |
| D4 | Client reads 9 nodes separately; metadata and payload can come from different recordings (torn read). No sequence counter. | Silent data corruption at higher publish rates | [read] |
| D5 | `get_recent_inferences` orders `ASC LIMIT 100` → after 100 rows the dashboard shows the **oldest** 100. | Timeline freezes | [read] |
| D6 | Replays create duplicate inference rows (up to 3 per recording in shipped DB). | Distorted trends | [verified] |
| D7 | Agent is called per anomalous recording; no grouping → recommendation flood, LLM cost, reviewer fatigue. | 7 recommendations for one episode | [verified] |
| D8 | LLM output not validated: priority not enum-checked, numbers not checked against evidence, empty step lists accepted. The prompt invites hypotheses ("periodic impulses") that no implemented analysis can support. | Unsupported claims reach the engineer | [verified] Gemini output |
| D9 | Fallback summary says "deviates **significantly**" even for score 0.009. | Misleading text | [read] |
| D10 | `LLM_MODEL_NAME` defaults differ (`settings.py` vs `.env.example`); OpenAI model hard-coded; `openai` package not installed. | Configuration drift | [verified] |
| D11 | `dataset` vs `Dataset` resolved by a `sys.modules` alias hack in two places. | Breaks on case-sensitive filesystems / other entry points | [read] |
| D12 | Evaluation report template hard-codes counts ("15 of 18", "60 of 86"). | Report becomes wrong if retrained | [read] |
| D13 | Reviewer identity is a free-text field pre-filled with a real name. | No accountability | [read] |
| D14 | `transition_demo` docstring says 85–95, code uses `[85:98]`. | Minor | [read] |

---

## 7. Machine-learning assessment

### 7.1 Reported metrics reproduce exactly [verified]
Shipped artifact **and** a fresh retrain under sklearn 1.5.2: TN 60 / FP 26 / FN 3 / TP 15, ROC-AUC 0.8249, AP 0.4300; 16/122 (13.1 %) of its *own healthy training data* are flagged.

### 7.2 The model adds nothing over a single raw feature [verified]

| Detector (test, labels 0/1) | ROC-AUC |
|---|---:|
| IsolationForest (4 features) | 0.825 |
| Kurtosis alone | **0.864** |
| RMS alone | 0.850 |
| Peak-to-peak alone | 0.808 |
| Crest factor alone | 0.769 |

RMS and P2P are nearly collinear (r = 0.983), so the forest effectively sees two dimensions, and the dominant one (energy) is the one most affected by the bearing replacement.

### 7.3 The threshold is uncalibrated
`contamination="auto"` puts the cut at score 0, which by construction flags ~13 % of healthy days. On a once-a-day snapshot that is **roughly one false alarm per week on a healthy machine** before any domain shift. The 26 test false alarms follow directly from this plus the pre-/post-replacement energy shift.

### 7.4 The decisive overlooked asset: fault-frequency metadata [verified, exploratory]
`test.mat` contains `FS.faultFrequencies` with shaft-order multipliers **FTF 0.41×, BSF 2.1×, BPFO 4.94×, BPFI 7.06×**. The project currently states kinematic analysis "cannot be validated"; the metadata, however, gives exactly what order-normalised envelope analysis needs.

Exploratory probe: band-pass → Hilbert envelope → spectrum → peak/background ratio at 1–3 × the order frequency (speed-normalised using the recording's RPM):

| Band | BPFI AUC | BPFO AUC | BSF AUC | First 3 fault days (BPFI SNR) | Normal median |
|---|---:|---:|---:|---|---:|
| 0.5–1.5 kHz | 0.977 | 0.780 | 0.488 | 2.4, 2.5, 2.4 | 2.11 |
| 1–3 kHz | **1.000** | 0.936 | — | 3.4, 3.8, 3.7 | 2.26 |
| 2–4 kHz | **1.000** | 0.865 | — | 4.8, 4.5, 5.5 | 2.47 |

With a threshold set **only** from training data (p99 of train BPFI SNR, 0.5–1.5 kHz): **TP 14/18, FP 1/86**, against the baseline's TP 15/18, FP 26/86.

What this shows:
- **Physical corroboration of the labels.** The fault is labelled inner-ring; BPFI separates strongly, BSF not at all. That is the signature an inner-race defect should produce, and it is the first evidence in this project that the model is detecting a *fault* rather than a *regime*.
- **Robustness to the replacement shift.** Train and normal-test BPFI medians match (2.11 vs 2.11). A ratio to local spectral background is largely insensitive to the overall energy change that drives the baseline's false alarms.
- **Earlier detection.** In the higher bands, the three early fault days the forest missed are already above every normal recording.

What it does **not** show:
- The bands in the table above were chosen *after* looking at test results. The AUC = 1.000 rows are **leaked** and must not be reported as performance. Band selection must be redone from training data only (e.g. kurtogram / spectral-kurtosis on unlabelled healthy data, or a pre-registered band).
- It is **one fault episode on one bearing** (n = 1 for generalisation). It proves the method can work here, not that it generalises.

### 7.5 Scientific limitations already documented correctly
The README's limitations (chronological inversion, single episode, exploratory leakage, bearing-designation discrepancy) are accurate and honestly stated. That is a real strength of the existing work. The metadata names `SKF7328 BCBM` (angular-contact ball bearing), consistent with a BSF multiplier existing; the NU328 E (cylindrical roller) designation in the paper remains unresolved.

---

## 8. What works reliably
- Data loading, OPC UA ByteString transfer, validation, feature parity, and inference are correct and tested.
- The fallback guarantees the pipeline never blocks on the LLM.
- Safety boundary: there is genuinely no actuator interface anywhere in the code.
- Documentation of limitations is unusually candid.

## 9. What could prevent industrial deployment
1. **False-alarm rate** (~30 % of normal days, ~13 % even on in-distribution healthy days): engineers would stop reading the alarms within weeks.
2. **No baseline management**: every bearing replacement would require a manual retrain, with no workflow for it.
3. **One recommendation per anomalous snapshot**: alarm flooding; no alarm lifecycle.
4. **External LLM calls from the edge** carrying asset data; many plants are air-gapped. The LLM must be optional and its output verified.
5. **Mutable audit trail** and free-text identity: fails any compliance review.
6. **Unsecured OPC UA** (no certificates, no user auth).
7. **Model artifact without manifest/version pinning**: unreproducible deployments.
8. **UI runs the pipeline in-process**: not separable into edge and HMI tiers.

---

## 10. Ranked weaknesses (Stage 2)

Scoring 1–5 (5 = highest impact / relevance / validity concern / effort / risk).

| Rank | Weakness | Tech impact | Industrial relevance | Scientific validity | Effort | Risk if ignored |
|---:|---|:-:|:-:|:-:|:-:|:-:|
| 1 | Detector uses energy-dominated features, uncalibrated threshold → regime shift = false alarms | 5 | 5 | 5 | 3 | 5 |
| 2 | Generalisation is unmeasurable with one asset / one episode | 4 | 5 | 5 | 4 | 5 |
| 3 | No condition-assessment layer (persistence, hysteresis, alarm grouping, re-baselining) | 5 | 5 | 3 | 2 | 4 |
| 4 | Agent is a single prompt; no tools, retrieval, verification, revision | 4 | 4 | 3 | 3 | 3 |
| 5 | Audit trail mutable; revision loop dead | 3 | 5 | 2 | 1 | 4 |
| 6 | Data-integrity defects (D2–D6) | 3 | 4 | 4 | 1 | 3 |
| 7 | No model registry / manifest / reproducible pipeline | 3 | 4 | 3 | 2 | 3 |
| 8 | UI couples to the pipeline; not an operator workflow | 3 | 4 | 1 | 3 | 2 |
| 9 | OPC UA security, structured logging | 2 | 4 | 1 | 2 | 2 |

Items 5–6 are cheap and should be fixed immediately. Items 1–3 are the core of the project.

---

## 11. Proposed technical direction (Stage 3, for review before implementation)

### 11.1 Machine learning: physics-informed hybrid, not a bigger model
1. **Signal processing first.** Add an order-normalised envelope-analysis stage (BPFI/BPFO/BSF/FTF SNRs, spectral kurtosis, band energies) alongside the time-domain features, parameterised by bearing-kinematics multipliers from an asset registry. That makes the pipeline reusable across bearings and speeds. It is cheap on CPU: one FFT of 16 k samples per recording.
2. **Asset-relative health indicators.** Express each indicator relative to the asset's *own* healthy baseline (robust z-score against a rolling or post-maintenance reference window). Re-baselining after a recorded maintenance event addresses the replacement shift directly.
3. **Detector.** A simple, calibrated novelty detector over those indicators (e.g. robust Mahalanobis distance, or IsolationForest/OCSVM on the new features), with thresholds set from healthy data at a chosen false-alarm budget. Deep models (1D-CNN, autoencoder) will be benchmarked but adopted only if they beat this on leave-bearing-out evaluation; with this data volume they are unlikely to.
4. **Diagnosis.** A fault-mode attribution step (which characteristic order dominates), which gives the agent *evidence* instead of guesses.
5. **Trend, not RUL.** Health-indicator slope and time-above-threshold are supportable. RUL estimates are not, with one episode, and will not be claimed for SCA. If added, they will be evaluated only on run-to-failure data.

### 11.2 Dataset strategy: SCA stays the industrial testbed; a second dataset measures generalisation
SCA Case 4 is the only real-industry data here and should remain the external, never-trained-on test set. It cannot measure generalisation, so a dataset with many **independent bearings** is required:

| Dataset | Why / why not |
|---|---|
| **Paderborn (KAt) — primary candidate** | 32 bearings (healthy, artificial **and real accelerated-lifetime damage**), 4 speed/load/radial-force conditions, so **leave-bearing-out** validation is possible; inner- and outer-race damage. 64 kHz must be anti-alias resampled to 8192 Hz to match the edge contract. Multi-GB download; licence must be confirmed before redistribution. |
| XJTU-SY / IMS — secondary | Run-to-failure: good for validating trend/early-warning behaviour chronologically. Few bearings. |
| CWRU | Seeded EDM faults, few physical bearings, well-documented leakage problems. Useful only as a sanity check, never as evidence of generalisation. |
| FEMTO-ST | RUL challenge data; fault types unlabelled. Lower priority. |

Datasets will **not** be pooled. Each is evaluated under its own protocol, with features order-normalised and resampled to a common 8192 Hz / 2 s contract, so that the same edge pipeline runs on all of them.

### 11.3 Data flow: add a condition-assessment layer
`features → indicators → detector score → **Condition Assessor** (N-of-M persistence, hysteresis, per-asset alarm state machine, sensor-health gating) → **Alarm** (open/updated/cleared) → agent`. The agent is invoked per alarm, not per snapshot. Also: atomic OPC UA snapshot (sequence counter written last, verified first), removal of ground truth from the sensor model, a model registry with a manifest (feature-contract hash, thresholds, library versions, training-data hash), and structured JSON logging.

### 11.4 Agent: explicit, auditable workflow with allow-listed read-only tools
A deterministic orchestrator (small explicit state machine; no heavyweight framework needed) with LLM function-calling over read-only tools: `get_alarm`, `get_recent_indicators`, `compare_to_baseline`, `get_similar_past_alarms`, `search_maintenance_kb` (local BM25 over a curated markdown knowledge base; no vector DB needed at this scale), `get_maintenance_history`. Structured output is then checked by a **verifier**: every numeric claim must match tool evidence, and priority comes from an enum and is bounded by the assessor's severity. A deterministic path produces the same structure offline. The revision loop takes reviewer feedback, generates a new recommendation version linked to its parent, and records an append-only trace of tool calls and results (actions and evidence, not chain-of-thought).

### 11.5 UI: operator workflow
Organise the dashboard around the alarm, not the snapshot: fleet/asset health → active alarms → alarm investigation (indicator trends vs baseline, envelope spectrum with fault-order markers, waveform, agent evidence and trace) → approval/revision → history. Replay must be labelled as replay. Separate the UI from processing via a small API layer so the edge pipeline runs independently.

### 11.6 Proposed order of work
1. Quick fixes D1–D6, D9–D11, plus an append-only audit trail (low effort, high trust gain).
2. ML on SCA with strict train-only calibration; then Paderborn leave-bearing-out evaluation.
3. Condition assessor and alarm lifecycle; model registry.
4. Agent tools, verifier and revision loop.
5. UI redesign.
6. End-to-end verification, benchmarks, documentation.
