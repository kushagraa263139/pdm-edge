"""
Offline recommendation composer (default engine)
================================================
Builds the structured draft from analysis findings and retrieved knowledge. Inspection
steps are taken from the retrieved knowledge-base sections, with citations, so the
recommendation reflects what was actually retrieved.
"""

from __future__ import annotations

from typing import Dict, List

from agent.analysis import LOCATION

GENERIC_STEPS = [
    "Confirm the reading with a portable analyser at the bearing housing (velocity spectrum and envelope spectrum).",
    "Check plant logs for process changes at the alarm time (load, valve position, cavitation, speed changes).",
]


ACTION_SECTIONS = ("confirmation", "actions", "response", "handling")


def _bullets(text: str) -> List[str]:
    return [line.strip()[2:].strip() for line in text.splitlines() if line.strip().startswith("- ")]


def _cite(hit: Dict) -> str:
    return f"[KB: {hit['doc_id']} / {hit['section']}]"


def compose(analysis: Dict, knowledge: List[Dict], dq_knowledge: List[Dict], feedback: str = "",
            feedback_knowledge: List[Dict] = ()) -> Dict:
    attr, sev = analysis["attribution"], analysis["severity"]
    steps: List[str] = []
    cited: List[str] = []

    def take(hit: Dict, limit: int = 4):
        if any(k in hit["section"].lower() for k in ACTION_SECTIONS):
            for b in _bullets(hit["text"])[:limit]:
                steps.append(f"{b} {_cite(hit)}")
            cited.append(f"{hit['doc_id']} / {hit['section']}")

    for hit in dq_knowledge[:1]:  # data quality first: verify the measurement before acting on it
        steps.append(f"Verify sensor mounting, cabling and acquisition before acting on this alarm {_cite(hit)}")
        cited.append(f"{hit['doc_id']} / {hit['section']}")
    for hit in knowledge:
        # fault-mode documents are used only when they match the attributed defect order
        if hit.get("category") == "fault_mode" and hit.get("fault_order") != attr:
            continue
        take(hit)
    for hit in feedback_knowledge:  # the angle the engineer asked for
        if hit.get("category") == "fault_mode" and hit.get("fault_order") != attr:
            continue
        take(hit, limit=3)
    steps.extend(s for s in GENERIC_STEPS if s not in steps)
    seen, uniq = set(), []
    for st in steps:
        key = st.split(" [KB:")[0]
        if key not in seen:
            seen.add(key)
            uniq.append(st)
    steps = uniq[:10]

    if attr in LOCATION:
        hypotheses = [f"HYPOTHESIS (not confirmed): periodic impacts at the {attr} order are consistent with a developing "
                      f"{LOCATION[attr]} defect."]
    else:
        hypotheses = ["HYPOTHESIS (not confirmed): statistical deviation from the healthy baseline without a localised defect order."]
    if analysis["contradictions"]:
        hypotheses.append("ALTERNATIVE (not excluded): " + "; ".join(analysis["contradictions"]) + ".")
    if feedback:
        fb_docs = ", ".join(sorted({h["title"] for h in feedback_knowledge})) or "no matching knowledge found"
        hypotheses.append(f"ALTERNATIVE (raised by engineer, not excluded): {feedback.rstrip('.')}. "
                          f"Relevant knowledge retrieved: {fb_docs}.")

    trend_txt = {"RISING": "and the score is rising", "FALLING": "and the score is falling",
                 "STABLE": "and the score is stable"}.get(analysis["trend"], "")
    summary = (f"{sev}-priority bearing condition alarm, {trend_txt}. "
               f"{hypotheses[0]} Confidence {analysis['confidence']}. "
               f"Recommended: non-intrusive inspection to confirm; any maintenance work requires engineer authorisation.")
    if feedback:
        summary += f" Revised in response to engineer feedback: \"{feedback}\"."

    uncertainty = ("Envelope model validated on ONE inner-race fault episode of ONE bearing (SCA Case 4); detection and "
                   "attribution are not proven for other fault types, speeds, loads or machines. Severity bands are heuristic. "
                   "The model can under-detect lubrication problems that raise the noise floor uniformly. "
                   "Physical confirmation is required.")
    return {
        "recommended_priority": sev,
        "summary": summary,
        "evidence": [{"statement": f["statement"], "source_tool": f["tool"]} for f in analysis["findings"]],
        "hypotheses": hypotheses,
        "suggested_inspection_steps": steps or list(GENERIC_STEPS),
        "uncertainty_and_limitations": uncertainty,
        "requires_immediate_shutdown": False,
        "knowledge_cited": cited,
    }
