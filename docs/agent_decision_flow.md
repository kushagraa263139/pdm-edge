# Agentic Intelligence and Decision Support Flow

## 1. Predictive vs. Prescriptive vs. Agentic Intelligence

In industrial artificial intelligence, distinguishing between these three tiers is critical for system safety and real-world adoption:

| Intelligence Tier | Core Question | Underlying Technology | Output in this System | Physical Authority |
|---|---|---|---|---|
| **Predictive** | *"Is the machine deviating from healthy baseline?"* | Machine Learning (Isolation Forest) | Continuous Anomaly Score (e.g. +0.22) & binary flag (`ANOMALY`) | None (Statistical metric only) |
| **Prescriptive** | *"What physical actions should be taken?"* | Expert Rules & Knowledge Base | Recommended priority (e.g. `HIGH`) and inspection checklist | None (Advisory guidance) |
| **Agentic** | *"How do we reason over evidence, uncertainty, and human approvals?"* | Multi-Source Context + LLM Reasoning + Fallback | Synthesized narrative, evidence justification, uncertainty constraints, and approval state management | **Zero Direct Control** (Strictly decision-support) |

---

## 2. Safety Bounds & Guardrails

The AI Maintenance Agent operates under strict industrial safety constraints:

1. **No Actuator Access:** The agent has zero direct interface with PLCs, SCADA switches, variable frequency drives, or motor starters. It cannot trip or start the machine.
2. **Fact vs. Hypothesis Separation:** The prompt structure explicitly forces the agent to differentiate measured sensor values (e.g., *Kurtosis = 3.84*) from diagnostic hypotheses (e.g., *possible inner-ring spall*).
3. **No Hallucinated Kinematics:** The agent is explicitly prohibited from claiming exact bearing geometry formulas (e.g., BPFI = 129.4 Hz) because the underlying dataset possesses designation discrepancies.
4. **Deterministic Fallback Guarantee:** If external LLM API endpoints (Gemini / OpenAI) are unreachable or unconfigured, the system never fails or halts. It automatically routes the anomaly through the local, deterministic engineering rules engine.

---

## 3. Human-in-the-Loop (HITL) Workflow

```mermaid
flowchart TD
    A["AnomalyEvent Detected<br>(Score > 0.0)"] --> B["AI Maintenance Agent Generates Recommendation"]
    B --> C["Database State: PENDING APPROVAL"]
    C --> D{"Maintenance Engineer Review"}
    D -->|"ACCEPT"| E["Status: ACCEPTED<br>Work Order Signed Off<br>Audit Trail Committed"]
    D -->|"REJECT"| F["Status: REJECTED<br>Reason Recorded (e.g. Process Transient)<br>Audit Trail Committed"]
    D -->|"REQUEST REVISION"| G["Status: REVISION_REQUESTED<br>Engineer Feedback Logged<br>Audit Trail Committed"]
```

All human decisions require signing with a Reviewer ID and technical justification comments, ensuring full compliance with ISO 55000 / OSHA maintenance audit requirements.
