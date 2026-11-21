# PdM Edge — Industrial Predictive Maintenance & Agentic Decision Support

Condition monitoring for an industrial pump's rolling-element bearing, from vibration snapshot to engineer decision:

**historical replay → OPC UA → edge validation → envelope-analysis model (primary) + Isolation Forest (shadow) → persistent alarms → tool-using maintenance agent → engineer approval → append-only audit trail → web dashboard.**

Runs on a CPU-only machine, fully offline by default. Data: SCA Bearing Dataset v2, Case 4 (real pulp-and-paper mill pump), **replayed**; the system is not connected to a live sensor.

> Evidence status: the primary model was evaluated under a frozen, pre-registered protocol on **one fault episode of one bearing** (18/18 fault recordings detected, 3/86 false alarms; see `docs/ml_results_v2.md`). That supports the method on this asset; it is not proof of generalisation to other bearings or machines.

---

## Quick start

Prerequisites: Python 3.10+ (tested 3.12), Node.js 18+ (only to build the dashboard; not needed at runtime).

```bash
pip install -r requirements.txt          # runtime
pip install -r requirements-dev.txt      # tests + v1 experiment scripts (optional)
cd frontend && npm install && npm run build && cd ..   # builds frontend/dist (served by the backend)

python main.py serve                     # http://127.0.0.1:8000
```

Open the dashboard, **enter your name in the top bar** (it signs every human action), go to **Live Monitoring** and press **Start replay**.

To keep the production audit database clean, run demos against a scratch database:

```bash
DATABASE_PATH=outputs/demo/ui.db python main.py serve          # bash
$env:DATABASE_PATH="outputs/demo/ui.db"; python main.py serve  # PowerShell
python main.py demo --steps 30 --start 80                      # headless replay into outputs/demo/demo.db
```

## Commands

| Command | Purpose |
|---|---|
| `python main.py serve [--port 8000] [--autostart]` | API + live pipeline + dashboard in one process |
| `python main.py demo [--steps N] [--start I] [--db PATH]` | Headless end-to-end replay on a scratch DB (refuses the production DB) |
| `python main.py test` | Full automated test suite (unit, integration, end-to-end; ~3 min) |
| `python main.py validate` | OPC UA pipeline validation report, the evidence required for model promotion |
| `python main.py train` / `python main.py evaluate` | Retrain the envelope model on `train.mat` / rerun the frozen SCA evaluation |
| `python -m ml.registry status\|promote\|rollback` | Model roles from the command line |
| `python scripts/run_simulator.py` + `python scripts/run_edge_client.py --endpoint ...` | Split deployment (plant side / edge side as separate processes) |
| `cd frontend && npm run dev` | Dashboard dev server on :5173 (proxies `/api` to :8000) |

## Dashboard

| Page | Content |
|---|---|
| Overview | Machine condition (from alarm state), health score vs threshold, alarm/escalation/recommendation counts, score trend, active alarms, recent detections, system health, primary-model evaluation |
| Live Monitoring | Replay control (clearly labelled historical replay), test fault injection, waveform, envelope spectrum with BPFI/BPFO/BSF/FTF markers, features, health-indicator and time-domain trends |
| ML Monitoring | Primary vs shadow (versions, thresholds, contracts), normalised live score comparison, live agreement matrix, frozen evaluation table, validation-gate checks, registry history |
| Alarms | Episode list; detail with lifecycle stepper, observations, append-only event log, acknowledgement and closure (mandatory justification), linked agent runs and recommendations |
| Maintenance Agent | Recommendations, investigation history, tool registry and authority matrix, LLM boundary, knowledge search; run trace; recommendation detail with evidence/hypotheses/cited steps and engineer decision |
| Governance | Active baseline, versions with QC, maintenance records and verification, propose/approve/decline/rollback, model promote/rollback, governance audit log |
| System | OPC UA, simulator, edge, agent worker, database and LLM status; runtime errors and system log |

## Configuration (`.env`, see `.env.example`)

| Variable | Default | Meaning |
|---|---|---|
| `EXTERNAL_LLM_ENABLED` | `false` | Must be `true` **and** `LLM_PROVIDER=gemini\|openai` **and** a key set before any data leaves the machine |
| `LLM_PROVIDER` | `offline` | `offline`, `gemini`, `openai` (anything else = offline) |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | empty | Only used when enabled; install `requirements-llm.txt` |
| `DATABASE_PATH` | `database/pdm_system.db` | Production audit database |
| `OPCUA_ENDPOINT` | `opc.tcp://127.0.0.1:4840/freeopcua/server/` | OPC UA endpoint |
| `SIMULATION_INTERVAL_SEC` | `2.0` | Default replay interval |

Alarm and baseline parameters (`ALARM_OPEN_K/N`, `ALARM_CLEAR_CONSECUTIVE_NORMALS`, `BASELINE_MIN_RECORDINGS`, …) are in `config/settings.py`; bearing kinematics per asset in `config/assets.json`.

## Repository layout

```
agent/            tool-using maintenance agent (tools, analysis, composer, verifier, LLM, orchestrator, dispatcher)
config/           settings, asset registry (bearing kinematics), clock
database/         SQLite schema + repository (append-only audit tables)
dataset/          SCA Case 4 train.mat / test.mat + loader
edge/             validation, features, envelope analysis, alarm manager, edge processor
industrial_protocol/  OPC UA server and client
ml/               engines, envelope health model, registry, baseline governance, training/evaluation
server/           FastAPI app, live runtime, application services
frontend/         React + TypeScript + Tailwind + ECharts dashboard
knowledge/        curated maintenance knowledge base (Markdown)
scripts/          pipeline validation, split-deployment simulator / edge client
experiments/v1_baseline/  original Isolation Forest training + diagnostics (provenance of the shadow model)
models/           v1 IF artifact, v2 health model, versioned baselines
outputs/          v1 and v2 evaluation results (frozen evidence)
docs/             architecture, agent, ML protocol/results, OPC UA design, Paderborn design, history/
tests/            unit, integration, end-to-end
```

## Documentation

- `docs/architecture.md`: components, data flow, guarantees, data model
- `docs/agent.md`: agent workflow, tools, authority, LLM boundary
- `docs/ml_protocol_v2.md` / `docs/ml_results_v2.md`: frozen protocol and results (with leaked exploratory results reported separately)
- `docs/opcua_design.md`: information model, sequence lock, security note
- `docs/paderborn_experiment_design.md`: cross-bearing experiment, blocked on dataset permission
- `docs/final_engineering_report.md`: final handover report
- `docs/history/`: audit and stage reports

## Troubleshooting

| Symptom | Fix |
|---|---|
| `{"detail":"Dashboard not built..."}` at `/` | `cd frontend && npm install && npm run build` |
| "OPC UA down" / port in use | Another process uses 4840; set `OPCUA_ENDPOINT` to a free port |
| Buttons say "Enter your name in the top bar first" | Every human action is signed; type your name in the top bar |
| Replay stops at 107/107 | By design: historical replay ends with the record. Use **Restart sequence** |
| `InconsistentVersionWarning` from scikit-learn | The v1 shadow artifact was pickled with scikit-learn 1.9.1; scores are verified identical, but pin or re-serialise before deployment |
| External LLM not used although a key is set | Also set `EXTERNAL_LLM_ENABLED=true` and `LLM_PROVIDER=gemini` or `openai` (intentional opt-in) |

## Data and licences

SCA Bearing Dataset v2 (Mendeley Data, `https://data.mendeley.com/datasets/tdn96mkkpt/2`); check its licence before redistribution. The Paderborn KAt dataset (CC BY-NC 4.0) is **not** included or used; see the experiment design for the permission requirement.
