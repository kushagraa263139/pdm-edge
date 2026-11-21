# Stage Report — Alarm Layer, Baseline Governance, Envelope-Model Integration

Commits: `2205383` (implementation), followed by the dashboard fix and these docs. Everything below was executed on this laptop; numbers are copied from the actual runs.

## 1. What was implemented

| Requirement | Implementation | Where |
|---|---|---|
| Offline by default; external LLM opt-in only | External calls only if `EXTERNAL_LLM_ENABLED=true` **and** `LLM_PROVIDER=gemini`/`openai` **and** a key is set. Any other value (incl. the existing `.env` `LLM_PROVIDER=auto`) means offline. Both paths emit the same `MaintenanceRecommendation` schema; the LLM may not set priority below the alarm severity. | `agent/maintenance_agent.py`, `config/settings.py`, `.env.example` |
| Persistent alarm episodes, no duplicates | One non-closed alarm per asset × type. Opens on 2-of-3 valid detections. Later detections are added to the same alarm as observations. | `edge/alarm_manager.py` |
| Open / escalate / acknowledge / resolve / close | OPEN → ACKNOWLEDGED (human) → RESOLVED (only after **5 consecutive valid normals**) → CLOSED (human, must be acknowledged, justification ≥ 10 chars). Escalation on sustained higher severity returns the alarm to OPEN and requires re-acknowledgement. Detection after RESOLVED **reopens the same alarm**. Severity is never lowered automatically. | same |
| Full recording-level history | Every inference (primary and shadow) is kept per recording; every observation and transition goes to append-only `alarm_observations` / `alarm_events` (DB triggers block UPDATE/DELETE). | `database/connection.py` |
| Sensor/data quality | Invalid recordings (validation or contract failure) never count as normal or anomalous. 3 in a row open a separate `SENSOR_DATA_QUALITY` alarm. | `edge/alarm_manager.py` |
| No automatic re-baselining | Sequence: maintenance REPORTED → VERIFIED by a **different person** → proposal only with ≥ 30 valid post-maintenance recordings outside alarm episodes, with an out-of-fold false-alarm QC (≤ 5 %) → CANDIDATE → approval by someone **other than the proposer** → ACTIVE. The previous version is RETIRED, never deleted. Rollback re-activates a retired version with a reason. Artifacts are immutable JSON with a SHA-256 verified on load. | `ml/baseline_manager.py` |
| Shadow mode and gated promotion | `InferenceEngine` interface; IF v1 and envelope v2 both run on every recording. Roles are append-only governance events. Promotion requires a passing validation report matching the exact model version, contract and baseline SHA-256; the previous primary stays in shadow; rollback command. | `ml/engines.py`, `ml/registry.py` |
| Contract verification | Each engine checks fs (8192), samples (16384) and, for envelope, RPM plausibility (900–1300 for PUMP_01). Score direction is declared, and decisions are verified as `score > threshold`. | `ml/engines.py` |
| No labels at inference | `EdgeProcessor` raises `LabelLeakageError` if telemetry carries any label key. Replay labels are attached afterwards as an evaluation annotation (`set_ground_truth`). | `edge/edge_processor.py` |
| Agent per alarm transition | Called on OPENED / ESCALATED / REOPENED only. The offline engine adopts the alarm severity (one source of truth), lists measured facts, labels hypotheses, and picks inspection steps by attributed defect location. | `edge/edge_processor.py`, `agent/fallback_engine.py` |

## 2. Test results (actual)

`python -m pytest -q tests` → **45 passed** (was 20). New suites:
- `test_alarm_lifecycle.py` (9): single detection does not open; one alarm per episode with full observation history; one normal does not resolve; interrupted normals reset the clear counter; escalation requires re-ack and never de-escalates; reopen reuses the same alarm; close rules; invalid data neither counts nor clears and raises a sensor alarm; logs are append-only.
- `test_baseline_governance.py` (7): bootstrap; no proposal without verified maintenance; four-eyes on verification and approval; insufficient data refused; pre-maintenance data excluded; full cycle with retirement and rollback; tampered artifact rejected (SHA-256); QC rejects an unhealthy window. These use the real post-replacement SCA recordings as post-maintenance data (maintenance dated 2022-01-25, between test and train periods).
- `test_edge_pipeline_v2.py` (9): offline by default; labels refused; primary/shadow rows; shadow contract failure does not affect primary; primary contract violation marks the recording invalid; agent calls = alarm transitions < anomalous recordings; promotion gate (stale and failed reports refused, IF kept in shadow, rollback); golden scores equal the frozen evaluation; dashboard queries show the primary only.

Defects the new tests and checks caught during this stage (all fixed):
1. **Rounded score stored vs unrounded decision.** test_019's IF score was stored as 0.0 but flagged anomalous. Scores are now stored at full precision.
2. **Circular import** (`edge/__init__` → processor → registry → `edge`). Package init made import-free.
3. **Dashboard showed the shadow model's score** after shadow rows were introduced. Queries are now filtered to PRIMARY, and the threshold is no longer hard-coded.
4. A migration ordering hazard where the old dedup would have deleted shadow rows. Dedup now includes `variant`.

## 3. End-to-end OPC UA validation (`scripts/validate_pipeline.py`)

All 107 SCA test recordings, in time order, server → client → edge → alarms → offline agent, twice on scratch DBs: run A (IF primary, envelope shadow) and run B (envelope primary, IF shadow). **Result: PASSED.**

| Check | Result |
|---|---|
| Waveform bit-identical after OPC UA (SHA-256, 214 transfers) | all pass |
| fs, sample count, RPM, recording id unchanged; even snapshot sequence | all pass |
| No label key in any telemetry; Status only RUNNING/STOPPED | all pass |
| Envelope score vs frozen evaluation | max |Δ| 5.0e-4 (trace rounded to 3 dp) |
| IF score vs shipped model | max |Δ| 4.9e-5 (trace rounded to 4 dp) |
| Threshold = artifact (3.8599), baseline `bl_initial_train`, IF threshold 0.0 | pass |
| Every stored decision == (score > threshold) | pass (after fix 1) |

Alarm-level behaviour on the same data (labels used only to describe the outcome):

| | Run A: IF primary | Run B: envelope primary |
|---|---|---|
| Bearing alarms | 1, opened at **test_001 (25 Sep 2021, labelled normal)**, reopened 3 ×, never closed, spans all 107 recordings | 1, opened at test_089 with first anomalous recording **test_088 (labelled normal, 1 day before labelled onset)**, escalated LOW → MEDIUM → HIGH |
| Alarms during the 3.5 normal months | effectively continuous | none |
| Agent recommendations | 5 | 3 |

Per-recording agreement (labels 0/1): both anomalous 16, envelope-only 5, IF-only 25, both normal 58.

This is **integration evidence on the same data as the frozen evaluation**, not new validation.

## 4. Promotion

After the 45 tests and the validation report passed, the envelope model was promoted on the production DB through the gate (`python -m ml.registry promote …`). Governance log:
1. `BOOTSTRAPPED_ACTIVE bl_initial_train` (SYSTEM_BOOTSTRAP)
2. `ROLES_SET` primary IsolationForest, shadow envelope (SYSTEM_BOOTSTRAP)
3. `ROLES_SET` primary envelope, shadow IsolationForest. Actor recorded as *"Claude (automated; authorized by project owner instruction of 2026-11-21 …)"*.

It remains a **candidate-grade** primary in the sense of your assessment: IF stays in shadow on every recording, and `python -m ml.registry rollback IsolationForest --actor … --reason …` restores it in one step. **Recommendation:** a named engineer should re-confirm or roll back this promotion; an automated actor should not be the final signatory.

The demo (`python main.py --mode demo`) and the dashboard were re-run on the promoted configuration. An isolated detection (test_085) did not open an alarm, the alarm opened once at 088/089, escalated once in the first 13 recordings, and every recommendation came from the offline engine.

## 5. Remaining limitations
1. **Model validity unchanged:** one fault episode, one bearing, thin margin (4.65 vs 4.91). Cross-bearing evidence waits for Paderborn permission (`docs/paderborn_experiment_design.md`).
2. **Alarm parameters are judgement calls, not validated:** 2-of-3 opening, 5 normals to resolve (5 days at SCA's daily cadence), severity bands at 1.5× / 2.5× threshold (set after seeing SCA scores; they affect escalation only, never detection).
3. **Re-baselining is governed but not validated on real post-maintenance data.** Min 30 recordings and the QC limit are design choices informed by the V2-B result; the z-threshold is carried over, not recalibrated for window length.
4. **No UI yet** for acknowledge/close, maintenance records, baseline approval or rollback. These exist as Python APIs (and a CLI for model roles) and are exercised by tests. That is the next UI stage.
5. **Ordering:** the detection window uses processing order; late or out-of-order (backfilled) recordings are not handled.
6. **Single-process SQLite;** no locking for multiple concurrent edge writers.
7. **The demo writes a simulated approval** (`DEMO_SCRIPT (simulated reviewer)`) into whichever DB it uses. Run demos with `DATABASE_PATH=<scratch.db>` to keep the production audit trail clean. The production DB also still holds 7 legacy IF-era recommendations from before this stage.
8. **IF v1 artifact** was pickled with scikit-learn 1.9.1 and runs under 1.5.2 (warning kept visible). Scores reproduce exactly, but the shadow benchmark should be re-serialised or pinned.
9. **OPC UA has no security** (no certificates/user auth): unchanged.
10. **Agent:** still template (offline) or single-shot LLM. Tool use, evidence verification and the revision loop are the next agent stage.
