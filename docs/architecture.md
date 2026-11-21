# Architecture

One Python process (FastAPI + asyncio) hosts the live pipeline, the agent worker, the HTTP API and the built dashboard. SQLite is the system of record. No message broker, no microservices. The edge pipeline can also run as separate processes over a real network (`scripts/run_simulator.py` + `scripts/run_edge_client.py`).

```mermaid
flowchart LR
  subgraph Plant side
    SIM[Replay simulator<br/>SCA Case 4 test.mat<br/>historical, labelled as such] --> SRV[OPC UA server<br/>Pump_01 model<br/>ByteString waveform + sequence lock]
  end
  subgraph Edge runtime (server/runtime.py)
    CLI[OPC UA client<br/>atomic snapshot, reconnect] --> VAL[Validation<br/>length / fs / NaN / flat-line]
    VAL --> P[Primary engine<br/>envelope health model v2]
    VAL --> S[Shadow engine<br/>Isolation Forest v1]
    P --> AM[Alarm manager<br/>2-of-3 open, 5 normals resolve,<br/>escalate / reopen / close]
    VAL -- invalid --> AM
    AM -- OPENED / ESCALATED / REOPENED / RESOLVED --> AG[Maintenance agent<br/>background worker]
  end
  SRV -- opc.tcp --> CLI
  AG -- read-only tools --> DB[(SQLite<br/>append-only audit tables)]
  P & S & AM --> DB
  KB[(knowledge/*.md<br/>BM25)] --> AG
  DB --> API[FastAPI /api + SSE /api/stream]
  API --> UI[React dashboard<br/>frontend/dist]
  UI -- signed human actions --> API
  API --> GOV[Services: approvals, alarm ack/close,<br/>maintenance, baselines, model registry]
  GOV --> DB
```

## Layers

| Layer | Module | Responsibility |
|---|---|---|
| Data source | `dataset/loader.py`, `sensor_simulator/simulator.py` | Replays the 107 SCA Case 4 test recordings in time order; replay stops at the end of the record. |
| Industrial protocol | `industrial_protocol/` | OPC UA server/client; 16,384 float64 samples as one ByteString; sequence-locked consistent snapshots; no labels on the wire. |
| Edge acquisition | `server/runtime.py` | Detects new snapshots, reconnects with back-off, processes on a dedicated worker thread, persists replay position, test-only fault injection. |
| Signal processing | `edge/signal_validator.py`, `edge/feature_extractor.py`, `edge/envelope.py` | Validation; v1 time-domain features; order-normalised envelope indicators over a fixed 7-band bank. |
| Models | `ml/engines.py`, `ml/health_model.py` | One `InferenceEngine` interface; each engine checks its own input contract and declares score direction and threshold. |
| Model governance | `ml/registry.py`, `ml/baseline_manager.py` | Primary/shadow roles, gated promotion and rollback; maintenance-gated, four-eyes baseline versions with SHA-256 integrity. |
| Condition assessment | `edge/alarm_manager.py` | Persistent, de-duplicated alarm episodes plus sensor data-quality alarms. |
| Agent | `agent/` | Tool-using investigation workflow (see `docs/agent.md`). |
| Persistence | `database/` | SQLite in WAL mode; current-state tables plus append-only logs enforced by triggers. |
| API / UI | `server/api.py`, `server/services.py`, `frontend/` | REST + SSE; all state changes go through `Services` into the authoritative component. |

## Key guarantees and where they are enforced

| Guarantee | Enforcement |
|---|---|
| Labels never reach inference or the agent | Not on the OPC UA model; `EdgeProcessor` raises `LabelLeakageError`; replay labels are stored only as evaluation annotations, never in the live path (E2E test asserts no label in any live recording). |
| Envelope model drives alarms; IF is shadow | `ModelRegistry` roles; alarm window filters by the primary model; shadow failures are logged and never affect primary. |
| Model failures isolated | Contract violations and engine exceptions mark the recording invalid (`CONTRACT_VIOLATION` / `INFERENCE_ERROR`); no fake score is stored. |
| Alarm rules authoritative | Only `AlarmManager` changes alarm state; the agent has no code path to it. |
| No automatic re-baselining | `BaselineManager`: verified maintenance, ≥ 30 healthy post-maintenance recordings, QC, approval by a second person. |
| Immutable audit trail | Triggers block UPDATE/DELETE on `approvals`, `alarm_events`, `alarm_observations`, `governance_events`, `agent_steps`, `recommendation_events`. |
| Offline-first | External LLM only with `EXTERNAL_LLM_ENABLED=true` + explicit provider + key; dashboard fonts and assets are bundled (no CDN). |

## Data model (main tables)

`recordings`, `features`, `inferences` (role PRIMARY/SHADOW, variant = baseline version), `envelope_indicators`, `alarms`, `alarm_observations`*, `alarm_events`*, `anomaly_events` (condition events that trigger the agent), `agent_runs`, `agent_steps`*, `recommendations` (versioned, with parent link), `recommendation_events`*, `approvals`*, `maintenance_records`, `baseline_versions`, `governance_events`*, `runtime_state`, `system_logs`. (* = append-only.)
