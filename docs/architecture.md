# Industrial Predictive Maintenance & Agentic Decision Support Architecture

## 1. System Overview & Philosophy

Modern industrial predictive maintenance (PdM) often fails when treating anomaly detection as an isolated data science exercise. A production-grade system requires bridging the gap between high-frequency machine vibration and executive maintenance actions.

This architecture demonstrates a complete **End-to-End Edge-to-Agent Framework** structured around three distinct evolutionary levels of machine intelligence:

```mermaid
flowchart LR
    A["Predictive Intelligence<br>(Isolation Forest)<br><i>'Something is abnormal'</i>"] --> B["Prescriptive Intelligence<br>(Decision Engine)<br><i>'What should be done'</i>"]
    B --> C["Agentic Intelligence<br>(Autonomous Assistant)<br><i>'Coordinating Evidence & Approvals'</i>"]
```

### Definitions & Intelligence Hierarchy
1. **Predictive Intelligence:** Unsupervised statistical isolation of anomalous machine vibration using time-domain signal processing and machine learning (Isolation Forest). Detects *that* the physical asset is deviating from its learned healthy envelope.
2. **Prescriptive Intelligence:** Translates statistical anomalies into physical engineering actions (e.g., checking lubrication, acoustic demodulation, infrared thermography). Specifies *what* corrective inspections should be performed and assigns appropriate priority.
3. **Agentic Intelligence:** Synthesizes multi-source context (vibration metrics, rotational speed, operational history, component geometry limitations), reasons about uncertainty, distinguishes measured facts from speculative hypotheses, and coordinates the human approval workflow before logging immutable audit records.

---

## 2. End-to-End Data Flow Architecture

The data pipeline progresses from sensor acquisition to human sign-off without ever giving the AI agent direct actuator control over industrial machinery:

```mermaid
sequenceDiagram
    autonumber
    participant Sim as Sensor Simulator (Case 4 Replay)
    participant OPC as OPC UA Server (asyncua)
    participant Client as Edge Client & Validator
    participant Ext as Feature Extractor
    participant ML as Isolation Forest Model
    participant Agent as AI Maintenance Agent
    participant DB as SQLite Audit Trail
    participant Human as Maintenance Engineer (Dashboard)

    Sim->>OPC: Publish 2s Recording (16,384 samples via ByteString)
    OPC->>Client: Ingest Telemetry & Unpack Waveform
    Client->>Client: Validate Signal Length (16,384) & Rate (8,192 Hz)
    Client->>Ext: Demean & Extract RMS, Kurtosis, Crest Factor, P2P
    Ext->>ML: Evaluate 4D Feature Vector
    ML-->>Client: Anomaly Score (-decision_function) & Prediction
    Client->>DB: Persist Recording, Features & Inference
    alt Score > 0.0 (Anomaly Detected)
        Client->>Client: Generate AnomalyEvent (JSON)
        Client->>DB: Persist AnomalyEvent
        Client->>Agent: Request Decision Support Recommendation
        Agent->>Agent: Reason on Evidence & Synthesize Inspection Steps
        Agent->>DB: Persist MaintenanceRecommendation (Status: PENDING)
        DB-->>Human: Alert Rendered in Streamlit UI
        Human->>DB: Review Evidence & Submit Decision (ACCEPT / REJECT)
        DB-->>DB: Update Status & Commit Immutable Audit Record
    else Score <= 0.0 (Normal)
        Client->>DB: Log Normal Operation
    end
```

---

## 3. Component Breakdown

### A. Sensor Simulator (`sensor_simulator/`)
- Replays authentic high-frequency vibration recordings from Mendeley Data SCA Case 4.
- 16,384 samples per recording at 8,192 Hz (2.0-second duration).
- Exposes flexible playback modes:
  - `transition_demo`: Replays normal operations (Recordings 85–88) transitioning into inner raceway fault onset (Recordings 89–98).
  - `healthy_only`: Normal operating days (Label 0).
  - `faulty_only`: Fault episode days (Label 1).
  - `chronological`: Complete timeline from September 2021 to January 2022.

### B. Industrial Communication Layer (`industrial_protocol/`)
- Built with `asyncua` following IEC 62541 standards.
- Exposes the `IndustrialPlant/Pump_01` namespace.
- High-efficiency binary transfer: sends 16,384 float64 samples as a single 128 KB `ByteString`, eliminating the memory and protocol overhead of 16,384 individual scalar nodes.

### C. Edge Processing Layer (`edge/`)
- **Signal Validator (`signal_validator.py`):** Ensures sample count equals 16,384, sampling frequency equals 8,192 Hz, and checks for non-finite values (NaN/Inf) or flatline signals.
- **Feature Extractor (`feature_extractor.py`):** Demeans the raw waveform and computes 4 time-domain scalar features:
  - RMS (Broadband kinetic energy)
  - Pearson Kurtosis ($fisher=False$, Gaussian $\approx 3.0$)
  - Crest Factor ($\max(|x|) / \max(\text{RMS}, 10^{-12})$)
  - Peak-to-Peak Amplitude ($\max(x) - \min(x)$)

### D. Machine Learning Inference Engine (`ml/`)
- Pretrained `IsolationForest` (300 estimators) fitted exclusively on 122 post-replacement healthy recordings.
- Scoring Convention: $\text{Anomaly Score} = -\text{decision\_function}(X)$.
  - Score $\le 0.0 \implies$ `NORMAL`
  - Score $> 0.0 \implies$ `ANOMALY`
- Output contract versioned under Version 1.0.0.

### E. AI Maintenance Agent & Fallback Engine (`agent/`)
- Ingests structured `AnomalyEvent` objects.
- Queries Google Gemini or OpenAI with strict JSON schemas.
- If no external API keys are configured, the **`DeterministicFallbackEngine`** executes locally, applying deterministic vibration engineering rules.
- **Safety Boundary:** Strictly decision-support. Never attempts direct machine control.

### F. Human-in-the-Loop & Audit Trail (`database/`)
- SQLite database (`database/pdm_system.db`) tracking:
  - Machines, Recordings, Extracted Features, Inferences, Anomaly Events, Recommendations, and Approvals.
- Full auditable traceability: Who reviewed the event, when it was approved or rejected, and technical comments.

### G. Interactive Dashboard (`dashboard/`)
- Streamlit application displaying real-time machine KPI metrics, interactive 16,384-sample waveform viewer, historical anomaly timeline, pending approval queues, and complete audit history.
