# Maintenance Agent

A deterministic, auditable workflow that uses tools, with an optional external LLM drafting step. Code: `agent/`.

## Workflow (`agent/orchestrator.py`)

| Step | What happens | Recorded as |
|---|---|---|
| TRIGGER | Alarm OPENED / ESCALATED / REOPENED → investigate; RESOLVED → follow-up note; engineer REQUEST_REVISION → re-investigate with the feedback; maintenance VERIFIED → complete accepted work | `agent_runs`, step 1 |
| GATHER | 11 read-only tools: alarm context, alarm recordings, envelope evidence, primary vs shadow comparison, score trend, time-domain trend, data quality, alarm history, maintenance history, baseline status, recommendation history | one `TOOL` step per call with inputs, outputs and duration |
| ANALYSE | Findings, contradictions, confidence (HIGH/MEDIUM/LOW) and escalation decision (`agent/analysis.py`) | `ANALYSIS` |
| REVISE (evidence) | If evidence is insufficient or contradictory: re-gather with a 120-recording window and re-analyse | `REVISE` + second `ANALYSIS` |
| RETRIEVE | Category-scoped BM25 search of `knowledge/` (fault mode matching the attributed order, degradation guidance, data quality); for engineer feedback, search and then read the matching documents (`get_knowledge_document`) | `TOOL` |
| DRAFT | Offline composer (default) or opt-in external LLM. Same JSON schema; inspection steps cite the retrieved sections | `DRAFT` |
| VERIFY | Priority ≥ alarm severity; every number in evidence traceable to tool outputs; cited tools were actually called; hypotheses not stated as facts; shutdown advice consistent with severity. A failed LLM draft is replaced by the offline composer | `VERIFY` (+ `REVISE`) |
| ESCALATE | LOW confidence; HIGH/CRITICAL severity without HIGH confidence; reopened ≥ 2×; ≥ 2 revision requests | `ESCALATE`, `requires_engineer_review` |
| ACTION | Create recommendation version N+1 (parent link); supersede own earlier pending versions | `ACTION`, `recommendation_events` |

Confidence is capped at MEDIUM until at least 3 anomalous recordings exist.

## Authority

| The agent does autonomously | Requires an engineer | Never (no code path) |
|---|---|---|
| Read-only investigations; create and supersede its own recommendations; escalate; add notes; mark ACCEPTED work COMPLETED after an engineer VERIFIED the maintenance | Acknowledge/close alarms; accept/reject recommendations (authorises work); verify maintenance; approve/decline/roll back baselines; promote/roll back models | Control equipment; lower severity; edit audit records |

## LLM boundary

`agent/llm.py`: `route()` is non-None only when `EXTERNAL_LLM_ENABLED=true` and `LLM_PROVIDER` is `gemini` or `openai` and the key is set. The LLM receives only the evidence bundle the tools already gathered, and its draft passes the same verifier. The offline composer always works without network access.

## Knowledge base

`knowledge/*.md`: defect frequencies and envelope signatures, degradation stages, inner/outer race and rolling-element/cage defects, lubrication, sensor and data-quality failures, alarm policy, baseline procedure, PUMP_01 asset notes. The documents are curated general engineering guidance, not vendor-specific procedures; review them against site practice before relying on them operationally.

## Transparency

The dashboard shows each run's trace (trigger, tools with inputs/outputs, analysis summary, verification result, escalation, actions) and each recommendation's evidence with its source tool, the hypotheses, knowledge-cited steps, the version chain and the workflow history. These are records of actions taken and evidence used, not hidden reasoning.
