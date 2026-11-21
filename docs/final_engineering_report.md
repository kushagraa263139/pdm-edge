# Final Engineering Report — PdM Edge

Industrial predictive maintenance and agentic decision support for a pump rolling-element bearing.
Final commit series: `68e1c34` (baseline snapshot) … `f0a17ac` (final integration) plus this report.

## 1. Final architecture and data flow

```
SCA Case 4 replay (historical, labelled as such)
  → OPC UA server (Pump_01 model; 16,384-sample ByteString; sequence lock; no labels)
  → edge OPC UA client (atomic snapshot, reconnect with back-off)
  → validation (length, fs, NaN/Inf, flat-line) → model contracts (fs, samples, RPM)
  → PRIMARY: envelope health model v2      SHADOW: Isolation Forest v1 (stored, no authority)
  → alarm manager (open 2-of-3; escalate; acknowledge; resolve after 5 valid normals; reopen; close)
     + sensor data-quality alarm (3 invalid in a row)
  → maintenance agent (background worker; read-only tools; knowledge retrieval; verify; escalate)
  → versioned recommendation → engineer decision (accept / reject / request revision)
  → SQLite with append-only audit tables → FastAPI (REST + Server-Sent Events) → React dashboard
```

All of this runs in one Python process (asyncio loop + one edge worker thread + one agent worker thread). The same edge pipeline also runs split across processes (`scripts/run_simulator.py`, `scripts/run_edge_client.py`); this was verified. Details: `docs/architecture.md`.

## 2. Technologies and reasons

| Choice | Why |
|---|---|
| FastAPI + uvicorn | Async-native: shares one event loop with `asyncua` and the runtime; Pydantic already used; automatic request validation |
| Server-Sent Events | One-way live updates with built-in browser reconnection; no WebSocket protocol or broker needed |
| React 18 + TypeScript + Vite | Maintainable typed component model; static build served by the backend (no Node.js at runtime) |
| Tailwind CSS | Consistent design tokens (dark industrial palette, spacing, typography) without a generic admin template |
| ECharts (tree-shaken) | Handles 16k-point waveforms and spectra with mark lines; strong dark theming |
| Bundled fonts (@fontsource) | Offline-first: the dashboard makes no CDN requests |
| SQLite (WAL) | Single-node edge system of record; concurrent readers; triggers enforce append-only audit |
| In-house BM25 | 10 curated documents; no vector DB, embeddings or network |
| Deterministic orchestrator | Auditable, testable agent workflow; an LLM is optional and verified, never in control |

Not introduced, because nothing required them: message brokers, microservices, an orchestration framework, a vector database, Modbus.

## 3. Dashboard (7 sections, 10 views)

Overview · Live Monitoring · ML Monitoring · Alarms (+ alarm detail) · Maintenance Agent (+ run trace, + recommendation detail) · Governance · System. Every figure comes from the backend; nothing is hard-coded or synthetic. Historical replay is labelled on every page ("Historical replay · SCA Case 4"), and original measurement time is shown separately from processing time. Test fault injection is visibly marked as such. Human actions require a self-declared operator name and show the backend's rule messages (four-eyes, closure prerequisites, etc.). Visual and layout review: all 10 views were rendered with headless Chrome from a live backend after a full replay; defects found there were fixed (see §9).

## 4. Agentic capabilities and tools

Triggers: alarm OPENED / ESCALATED / REOPENED (investigate), RESOLVED (follow-up note), engineer REQUEST_REVISION (re-investigate with the feedback), maintenance VERIFIED (complete accepted work).

Tools (all read-only, allow-listed, each call traced with inputs, outputs and duration): `get_alarm_context`, `get_alarm_recordings`, `get_envelope_evidence`, `compare_models`, `get_score_trend`, `get_time_domain_trend`, `get_data_quality`, `get_alarm_history`, `get_maintenance_history`, `get_baseline_status`, `get_recommendation_history`, `search_knowledge`, `get_knowledge_document`.

Workflow: gather → analyse (findings, contradictions, confidence) → widen evidence if insufficient or contradictory → retrieve knowledge (category-scoped; documents read for engineer feedback) → draft (offline composer, or opt-in LLM with the same schema) → verify (priority ≥ alarm severity, numbers traceable to tool outputs, cited tools actually called, no hypothesis stated as fact) → escalate when warranted → create version N+1 and supersede its own older pending versions.

Autonomy boundary: the agent acts without approval for read-only work, recommendation versions, escalation, notes, and completing accepted work after an engineer verified the maintenance. Engineers alone acknowledge/close alarms, accept/reject recommendations, verify maintenance, approve baselines and change model roles. No code path exists for equipment control, lowering severity or editing audit records. Details: `docs/agent.md`.

## 5. Primary and shadow models

- **Primary:** order-normalised envelope health model v2 (fixed 7-band bank, BPFI/BPFO/BSF SNR, robust z vs the active baseline, out-of-fold threshold 3.86). Frozen evaluation on SCA Case 4: 18/18 fault recordings, 3/86 false alarms, 0 persistent false-alarm episodes. This is one fault episode on one bearing.
- **Shadow:** original Isolation Forest v1, unchanged; scored on every recording; never drives alarms. Over the same replay with the IF as primary, its single alarm opened on 25 Sep 2021 (a normal day) and never closed.
- **Integration evidence:** `outputs/v2/pipeline_validation.json` (regenerated with the final code). 107 recordings × 2 role configurations over OPC UA; waveforms bit-identical (SHA-256); envelope scores equal the frozen evaluation within 5.0e-4 (trace rounding) and IF within 4.9e-5; thresholds, versions and score direction verified. The E2E test also re-checks parity for all 107 live scores.

## 6. Alarm and baseline governance

Alarms: one non-closed alarm per asset × type; full observation history; never resolved by a single normal; escalation requires re-acknowledgement; closure requires RESOLVED + acknowledgement + a ≥ 10-character justification; reopening reuses the same alarm; invalid data neither counts nor clears; sensor data-quality alarms are separate.
Baselines: never automatic. Maintenance REPORTED → VERIFIED by a different person → proposal needs ≥ 30 valid post-maintenance recordings outside alarm episodes and an out-of-fold false-alarm QC ≤ 5 % → approval by a different person than the proposer → previous version RETIRED (kept) → rollback with reason. Artifacts are immutable JSON with SHA-256 verified on load.
Model roles: append-only events; promotion requires a passing validation report for the exact model, contract and baseline; rollback in one step. A new database bootstraps the envelope model as primary only if that report passes the same checks.

## 7. Database and audit design

SQLite in WAL mode. Current-state tables (`alarms`, `recommendations`, `baseline_versions`, `maintenance_records`, `runtime_state`, …) plus append-only logs enforced by triggers: `approvals`, `alarm_events`, `alarm_observations`, `governance_events`, `agent_steps`, `recommendation_events`. Inferences are unique per (recording, model, version, baseline variant), so a replay re-scores in place, while primary/shadow results and different baselines coexist. Labels from the dataset are stored only as replay evaluation annotations, never in the live path.

The pre-release production database (prototype data, including simulated approvals written by demo scripts during development) was archived unchanged to `database/archive/` with an explanatory README. The fresh production database now holds only the 2 bootstrap governance events. Demos refuse the production database.

## 8. Security and offline-first behaviour

- External LLM calls need `EXTERNAL_LLM_ENABLED=true`, `LLM_PROVIDER=gemini|openai` and a key. With the existing `.env` (`LLM_PROVIDER=auto` + key) the system stays offline; this was verified. LLM drafts receive only already-gathered evidence and pass the same verifier.
- The dashboard loads no external resources.
- **Not secured:** no user authentication (operator identity is self-declared), OPC UA security mode None, API bound to localhost by default without TLS. These are required before any networked deployment.

## 9. Testing (all executed)

**Automated: 56 tests, all passing** (`python -m pytest tests`, 119 s, run in isolation on the final code).

| Suite | Tests | Covers |
|---|---:|---|
| test_e2e_system | 1 | Full replay over real OPC UA + API + background agent; 107/107 scored by both models; parity with frozen evaluation; one alarm at onset (test_088), escalated to HIGH; acknowledge / resolve / reopen / re-ack / close with rule rejections (409/422); flat-line injection → sensor alarm open/resolve; revision loop → v+1 citing the engineer's alternative; accept → second decision refused; maintenance four-eyes → verification → accepted recommendation COMPLETED; baseline proposal (CANDIDATE, 76 recordings, QC 1.3 %) → self-approval refused → approval → hot reload → rollback; model rollback/promotion with engine reload; OPC UA outage + reconnect; NaN/short/RPM-0 rejections; model crash → INFERENCE_ERROR; simulated DB write failure → reported, no partial writes, recovery; audit tables reject DELETE; **restart on the same DB** preserves alarms, recommendations, roles, governance log and replay position |
| test_live_stream | 1 | Real uvicorn server: SSE content type, initial status event, processing event after a step |
| test_agent | 11 | Tools read-only (row counts unchanged), allow-list, evidence ↔ called tools, knowledge citations, no unrelated fault-mode steps, priority ≥ severity, supersession, agent never takes human actions, verifier rejections, LLM gating (flag + provider + key), bad LLM draft → offline replacement, valid LLM draft same schema (fake LLM, no network), revision with feedback, escalation rules, tool failure isolated, maintenance-verified workflow |
| test_alarm_lifecycle | 9 | Lifecycle rules, append-only logs, sensor alarm |
| test_baseline_governance | 7 | Maintenance gating, four-eyes, minimum data, pre-maintenance exclusion, QC rejection, versions, rollback, tamper detection |
| test_edge_pipeline_v2 | 9 | Label refusal, roles, shadow isolation, contract violations, agent per transition, promotion gate, golden scores, primary-only dashboard queries |
| test_integrity_fixes | 6 | Append-only approvals, no double decisions, unique ids, no duplicate inferences, recency query, OPC UA snapshot/no label |
| others | 12 | Dataset, simulator, validation, features, IF engine contract, OPC UA round-trip, approval workflow |

**Executed end-to-end runs (not unit tests):** `python main.py validate` (passed); `python main.py demo` (alarm at onset, offline recommendations, production DB refused); live server with full replay + fault injection + human workflow via HTTP; split-process simulator + edge client over OPC UA; first start on a fresh production DB.

**Defects found and fixed during this final stage (rerun after each fix):** agent crash on threshold-0 ratio (failure was contained, as designed); fresh registry bootstrapping the wrong primary; replay looping back in time, and a finished/running race; attribution shown for normal recordings; resolved sensor alarm treated as active (every investigation widened, MEDIUM confidence); knowledge retrieval citing the wrong document, missing the engineer's topic, and mixing unrelated fault modes (fixed with category scoping, a document tool, stemming); HIGH confidence on only 2 detections; unhandled generic primary-model exception; stale attribute in the validation script; dashboard legend colours, clipped labels, grid overflow pushing panels off-screen, overlapping panel headers, and a promote button offering an action the gate could never allow.

**Not automated / limitations of the tests:**
- Dashboard rendering was checked by headless-Chrome screenshots and visual review, not by automated UI assertions.
- The browser's "backend lost" banner was verified only by code inspection: headless Chrome cannot finish a render while the event stream retries against a dead backend.
- The external LLM path was tested with a fake LLM; **no real Gemini/OpenAI call was made in the final stage** (offline policy).
- The database-failure test simulates a write error, not disk-full or file corruption.
- One E2E run failed with a timeout while competing for CPU with other heavy jobs; the per-step wait was widened, and the suite passes in isolation. Timing sensitivity under heavy load remains.

## 10. Remaining limitations and risks

1. **Model validity:** one fault episode, one bearing, thin margin (4.65 vs 4.91). No cross-bearing evidence until Paderborn permission (`docs/paderborn_experiment_design.md`).
2. Alarm parameters (2-of-3, 5 normals) and severity bands (1.5×/2.5× threshold) are judgement calls, not validated.
3. Baseline governance is tested, but re-baselining has not been validated on genuine post-maintenance field data. The z-threshold is carried over, not recalibrated for window size.
4. OPC UA exposes the latest value only: an edge process that is down or slower than the publisher misses snapshots (observed when the split-deployment edge joined late). Production needs buffering (historical access or an edge-side queue).
5. Processing order, not measurement time, defines the alarm window; backfilled or out-of-order data is not handled.
6. `INFERENCE_ERROR` counts toward the sensor data-quality alarm (labelled "sensor data quality" although the cause may be the model).
7. Security: no authentication or roles, no OPC UA security, no TLS (see §8).
8. Single-node SQLite; no replication or backup policy.
9. The knowledge base is curated general guidance, not site procedures; it must be reviewed by maintenance engineering.
10. The v1 shadow artifact was pickled with scikit-learn 1.9.1 and runs on 1.5.2 (scores verified identical); pin or re-serialise.
11. Bearing designation (SKF 7328 BCBM vs NU328 E) has not been verified against a catalogue.

## 11. Removed, moved and archived

**Removed:** `dashboard/` (Streamlit app), `scripts/run_dashboard.py`, `scripts/run_opcua_server.py` (superseded by the runtime and the simulator script), `ml/inference_engine.py` and `ml/contract.py` (superseded by `ml/engines.py`), `agent/maintenance_agent.py` and `agent/fallback_engine.py` (superseded by the orchestrator, composer and LLM client), `docs/agent_decision_flow.md` (superseded by `docs/agent.md`), unused `SensorSimulator.run_stream/stop`, unused settings (`OPCUA_HOST`, `OPCUA_PORT`, `ANOMALY_THRESHOLD`, `MODEL_VERSION`, `ACCELERATED_REPLAY`, `RECORDING_DURATION_SEC`, the two bearing-designation fields, replaced by `BEARING_DESIGNATION`), and an unmeasured benchmark table in `docs/opcua_design.md`.
**Dependencies:** removed `streamlit` and the explicit `cryptography` pin (an `asyncua` dependency); moved `matplotlib`/`pandas` to `requirements-dev.txt` (v1 experiments only) and `google-genai`/`openai` to the optional `requirements-llm.txt`; added `fastapi`, `uvicorn`, `pytest-asyncio`, `httpx`.
**Moved (preserved):** v1 training/diagnostics → `experiments/v1_baseline/`; v1 outputs → `outputs/v1/`; audit and stage reports → `docs/history/`.
**Archived:** pre-release production DB → `database/archive/` (unchanged).
**Kept:** datasets, all v1/v2 evaluation results, frozen protocol and results, models and baselines, validation report, git history.

## 12. Commands

```bash
# install
pip install -r requirements.txt
pip install -r requirements-dev.txt            # tests, v1 experiments
cd frontend && npm install && npm run build && cd ..

# configure (optional): copy .env.example to .env; external LLM stays off unless explicitly enabled
# run
python main.py serve                           # http://127.0.0.1:8000 (production DB)
DATABASE_PATH=outputs/demo/ui.db python main.py serve    # demo on a scratch DB (bash)
python main.py demo --steps 30 --start 80      # headless replay, scratch DB

# verify
python main.py test                            # 56 automated tests
python main.py validate                        # OPC UA validation report (promotion gate)
python main.py train && python main.py evaluate   # reproduce the envelope model and frozen evaluation
python -m ml.registry status
```

## 13. What could not be tested here

| Item | Needs |
|---|---|
| Real accelerometer acquisition (mounting, IEPE power, cabling, clipping, aliasing) | Physical sensor and DAQ |
| Real plant OPC UA servers (vendor information models, security policies, certificates, network latency and outages) | Plant/PLC OPC UA endpoint |
| Performance on edge hardware (IOT2050-class CPU, memory, thermal) | Target gateway; laptop figures only (27 ms per recording) |
| Detection on other bearings, fault types, speeds and loads | Paderborn (written permission) or site data |
| Re-baselining after a real bearing replacement | Post-maintenance field data |
| Real external LLM behaviour and latency | Explicit opt-in, API key and network approval |
| Multi-user operation with authentication and roles | Identity provider / access control |
| Long-duration soak (days to weeks of continuous operation) | Extended run or real data stream |
| Maintenance knowledge appropriate to the site | Review by maintenance engineering |
