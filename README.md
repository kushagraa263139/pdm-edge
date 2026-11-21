# Industrial Agentic Predictive Maintenance System

An end-to-end industrial predictive maintenance (PdM) and agentic decision-support prototype for an industrial pump rolling-element bearing.

This system demonstrates the full telemetry journey: from real-world high-frequency vibration replay, through OPC UA industrial communication, edge signal validation, statistical feature extraction, unsupervised machine learning anomaly detection, structured event dispatching, and AI maintenance agent reasoning, culminating in a human-in-the-loop approval workflow and live monitoring dashboard.

---

## 1. Why Predictive Maintenance & The Industrial Use Case

In heavy process industries (power generation, chemical refining, water distribution), unpredicted feedwater pump failures cause catastrophic downtime, safety hazards, and millions in lost production. Traditional maintenance relies on:
- **Reactive Maintenance:** Run-to-failure, resulting in emergency secondary damage.
- **Preventive Maintenance:** Fixed-interval replacement, discarding healthy components prematurely.

**Predictive Maintenance (PdM)** uses continuous vibration monitoring to detect degradation in advance. Rolling-element bearings are the primary failure point in centrifugal pumps. As an inner-ring or outer-ring defect emerges, microscopic surface spalls create repetitive mechanical shocks that elevate vibration kurtosis and crest factor long before catastrophic thermal seizure occurs.

### Target Asset Specification
- **Industrial Machine:** Centrifugal Feedwater Pump (`PUMP_01`)
- **Monitored Component:** Rolling-Element Bearing
- **Dataset:** Mendeley Data SCA Bearing Dataset Version 2 (Case 4)
- **Deployment Platform:** Resource-constrained CPU-based industrial edge gateway (e.g. Siemens IOT2050 / Advantech UNO).

---

## 2. Dataset Structure, Exploration & Scientific Limitations

The system uses authentic industrial vibration data from Case 4:
- **`dataset/train.mat`:** 122 recordings (26 January 2022 to 25 May 2022). All healthy baseline operation (100% Label 0).
- **`dataset/test.mat`:** 107 recordings (25 September 2021 to 23 January 2022).
  - 86 normal healthy recordings (Label 0).
  - 18 consecutive faulty recordings (Label 1, inner-ring fault episode from 07 to 23 January 2022).
  - 3 unverified recordings (Label -1, ambiguous non-zero RPM readings preserved separately).
- **Sampling Parameters:** 8,192 Hz sampling rate; 16,384 samples per recording (exactly 2.0 seconds duration).
- **Measurement Interval:** Approximately once per day, not continuous 24/7 stream.

### Critical Limitations to Acknowledge
1. **Chronological Inversion & Physical Domain Shift:** The test period preceded the training period chronologically. The bearing was replaced between 23 and 26 January 2022. Because the model was trained exclusively on the post-replacement bearing, the historical bearing's slightly higher baseline vibration results in false alarms on historical normal data.
2. **Single Fault Incident:** The 18 faulty test recordings represent 18 daily snapshots of **one continuous degradation episode**, not 18 independent bearing failures. High recall on this episode does not prove generalization across disparate machines.
3. **Exploratory Retrospective Nature:** Signal boundaries and fault dates were inspected during initial development.
4. **Bearing Designation Discrepancy:** The research paper notes SKF NU328 E (cylindrical roller), while MATLAB metadata indicates SKF7328 BCBM (angular contact ball). Kinematic defect frequency claims (e.g. exact BPFI) cannot be definitively validated.

---

## 3. System Architecture & Intelligence Hierarchy

The architecture differentiates between three evolutionary tiers of intelligence:
1. **Predictive Intelligence (Isolation Forest):** Identifies statistical deviations from healthy baseline envelope.
2. **Prescriptive Intelligence (Decision Engine):** Formulates recommended inspection steps and priority levels.
3. **Agentic Intelligence (Maintenance Assistant):** Coordinates multi-source evidence, separates measured facts from hypotheses, articulates uncertainty, and manages human approval state.

```
[Real Vibration Replay] (16,384 samples @ 8192 Hz)
          │
          ▼
[OPC UA Server (asyncua)] (128 KB ByteString Waveform Payload)
          │
          ▼
[Edge OPC UA Client] (Deserialization & Signal Validation)
          │
          ▼
[Edge Feature Extractor] (Demean -> RMS, Kurtosis, Crest Factor, P2P)
          │
          ▼
[Pretrained ML Inference] (IsolationForest: Score = -decision_function)
          │
      ┌───┴────────────────────────┐
      ▼ (Score <= 0.0)             ▼ (Score > 0.0)
[Normal Telemetry Logged]   [AnomalyEvent Generated (JSON)]
                                   │
                                   ▼
                    [AI Maintenance Agent / Fallback]
                    (Evidence Synthesis & Inspection Steps)
                                   │
                                   ▼
                    [MaintenanceRecommendation Created]
                                   │
                                   ▼
                    [Human-in-the-Loop Review in Dashboard]
                    (Engineer Kushagra: ACCEPT / REJECT)
                                   │
                                   ▼
                    [SQLite Audit Trail Database]
```

---

## 4. OPC UA Information Model & Waveform Transfer Design

Instead of creating 16,384 individual scalar nodes (which would cause address space bloat, network latency, and edge CPU thrashing), the system transmits the 16,384 float64 samples as a single **128 KB binary `ByteString`** in compliance with IEC 62541 and VDMA Condition Monitoring companion specifications:

```
IndustrialPlant
 └── Pump_01
      ├── Status                  (String: 'NORMAL' | 'FAULT' | 'STANDBY')
      ├── RPM                     (Double: e.g. 1100.5)
      ├── Timestamp               (String: ISO 8601 UTC)
      ├── RecordingID             (String: e.g. 'test_089')
      ├── SamplingRate            (Double: 8192.0 Hz)
      ├── VibrationSampleCount    (Int32: 16384)
      ├── SensorHealth            (String: 'OK')
      ├── DataQuality             (String: 'GOOD')
      └── VibrationPayload        (ByteString: 16,384 float64 binary buffer)
```
- **Edge CPU Deserialization:** Sub-millisecond zero-copy unpacking using `np.frombuffer(payload_bytes, dtype=np.float64)`.

---

## 5. Machine Learning & Feature Engineering Contract

- **Feature Preprocessing:** The DC/mean bias is subtracted from the raw 2-second vibration signal:
  `x = raw_signal - mean(raw_signal)`
- **Extracted Features (Contract v1.0.0):**
  1. **RMS:** $\sqrt{\text{mean}(x^2)}$
  2. **Kurtosis:** `scipy.stats.kurtosis(x, fisher=False)` (Gaussian baseline $\approx 3.0$)
  3. **Crest Factor:** $\max(|x|) / \max(\text{RMS}, 10^{-12})$
  4. **Peak-to-Peak:** $\max(x) - \min(x)$
- **Pretrained Isolation Forest Configuration:**
  - `n_estimators = 300`, `max_samples = "auto"`, `contamination = "auto"`, `random_state = 42`
  - Fitted exclusively on 122 healthy post-replacement recordings.
  - Anomaly score: $-\text{decision\_function}(X)$. Score $> 0.0$ flags anomaly.

---

## 6. AI Maintenance Agent & Safety Guardrails

- **LLM Integration:** Compatible with Google Gemini (`google-genai`) and OpenAI (`openai`) via environment variables (`GEMINI_API_KEY` or `OPENAI_API_KEY`).
- **Deterministic Fallback Engine:** If external LLM APIs are unreachable or unconfigured, the system automatically routes the anomaly through the local, deterministic engineering rules engine.
- **Safety Constraints:**
  - **No Actuator Control:** The agent has zero direct interface with PLCs, breakers, or motor starters. It cannot stop or start machinery.
  - **Strict Fact vs. Hypothesis Separation:** The agent must quote actual sensor values before stating diagnostic possibilities.

---

## 7. Database Schema & Audit Trail

The system maintains a fully relational SQLite database (`database/pdm_system.db`):
- `machines`: Asset registry and operational ratings.
- `recordings`: Telemetry index with stable unique IDs (`test_089`).
- `features`: Calculated time-domain features.
- `inferences`: Model predictions and continuous anomaly scores.
- `anomaly_events`: Structured incident records.
- `recommendations`: AI-generated maintenance advisories (Status: `PENDING`).
- `approvals`: Human reviewer decisions (`ACCEPT`, `REJECT`, `REQUEST_REVISION`), reviewer name, timestamp, and comments.
- `system_logs`: Edge validation and system error tracking.

---

## 8. Installation & Setup

### Prerequisites
- Python 3.10 – 3.14 on Windows, Linux, or macOS.
- CPU-only execution (No GPU required).

### Installation
```powershell
# Clone or navigate to workspace
cd <path-to>\MniProject

# Install required dependencies
pip install -r requirements.txt
```

### Offline-first operation (default)
The system runs fully offline with the deterministic recommendation engine. External LLMs are used **only** when
`EXTERNAL_LLM_ENABLED=true` **and** `LLM_PROVIDER=gemini` (or `openai`) **and** an API key are all set; enabling this sends
alarm evidence to the provider. See `docs/stage_alarm_integration_report.md`.

### Model, alarms and governance (v2)
- Primary model: order-normalised envelope health model (`docs/ml_protocol_v2.md`, `docs/ml_results_v2.md`); the original
  IsolationForest runs in shadow on every recording. Roles: `python -m ml.registry status|promote|rollback`.
- Pipeline validation over OPC UA (required for promotion): `python scripts/validate_pipeline.py`.
- Retrain/evaluate v2 reproducibly: `python -m ml.train_health_model` then `python -m ml.evaluate_sca`.
- Alarms are persistent episodes (open/escalate/acknowledge/resolve/close); baselines change only through verified
  maintenance + approval (`ml/baseline_manager.py`).
- Run demos against a scratch database to keep the production audit trail clean, e.g. `DATABASE_PATH=demo.db python main.py --mode demo`.

### Environment Configuration (Optional for LLM)
Copy `.env.example` to `.env`:
```powershell
cp .env.example .env
```
Edit `.env` to supply an API key (optional):
```env
GEMINI_API_KEY=your_gemini_api_key_here
# or
OPENAI_API_KEY=your_openai_api_key_here
```
*Note: If no API key is provided, the system executes normally using the built-in Deterministic Fallback Engine.*

---

## 9. How to Run the System

### A. Run the Complete Live Demonstration
Executes the orchestrated end-to-end pipeline (OPC UA Server + Edge Client + Real Case 4 Replay + AI Agent + Human Approval):
```powershell
python main.py --mode demo --steps 8
```

### B. Launch the Interactive Monitoring Dashboard
Opens the Streamlit monitoring and human-approval interface:
```powershell
streamlit run dashboard/app.py
# or
python main.py --mode dashboard
```

### C. Run Individual Services (for Debugging & Modular Testing)
- **Start OPC UA Server only:** `python main.py --mode server` (or `python scripts/run_opcua_server.py`)
- **Start Sensor Simulator only:** `python main.py --mode simulator` (or `python scripts/run_simulator.py`)
- **Start Edge Processor Client only:** `python main.py --mode edge` (or `python scripts/run_edge_client.py`)

### D. Run Automated Test Suite
Executes all unit and integration tests (45 at the time of writing):
```powershell
python -m pytest -v tests
# or
python main.py --mode test
```

---

## 10. Implemented vs. Planned Capabilities

| Capability | Current Prototype Status | Future Planned Phase |
|---|:---:|:---:|
| Real Case 4 Vibration Replay | ✅ Fully Implemented | Physical accelerometer fieldbus input |
| OPC UA ByteString Binary Transfer | ✅ Fully Implemented | TLS X.509 Certificate Authentication |
| Signal Validation & Demean Processing | ✅ Fully Implemented | Dynamic adaptive thresholding |
| 4D Feature Extraction Contract | ✅ Fully Implemented | High-frequency envelope/BPFI demodulation |
| Offline Pretrained Isolation Forest | ✅ Fully Implemented | Online incremental drift adaptation |
| Structured Anomaly Event Schema | ✅ Fully Implemented | Cloud Kafka / MQTT event bus export |
| AI Agent with Fallback Engine | ✅ Fully Implemented | Multi-agent LangGraph coordination |
| Human-in-the-Loop Sign-off | ✅ Fully Implemented | CMMS (SAP PM / IBM Maximo) work-order sync |
| Streamlit Monitoring Dashboard | ✅ Fully Implemented | Grafana / Angular production HMI |
