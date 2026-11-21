"""
Draft verifier — applied to every draft (offline or LLM) before anything is stored.
"""

from __future__ import annotations

import json
import re
from typing import Dict, List, Set

from agent.analysis import PRIORITY_RANK

_NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?")


def _numbers_in(obj) -> Set[str]:
    out: Set[str] = set()
    for m in _NUM.findall(json.dumps(obj, default=str)):
        try:
            v = float(m)
        except ValueError:
            continue
        for d in (0, 1, 2, 3, 4):
            out.add(f"{round(v, d):.{d}f}")
    return out


def verify(draft: Dict, severity: str, tools_called: Set[str], evidence_bundle: Dict) -> List[str]:
    """Returns a list of violations (empty = draft accepted)."""
    v: List[str] = []
    p = str(draft.get("recommended_priority", "")).upper()
    if p not in PRIORITY_RANK:
        v.append(f"invalid priority {p!r}")
    elif PRIORITY_RANK[p] < PRIORITY_RANK[severity]:
        v.append(f"priority {p} is below alarm severity {severity}")
    if not draft.get("suggested_inspection_steps"):
        v.append("no inspection steps")
    if not draft.get("hypotheses"):
        v.append("no hypotheses stated")
    for h in draft.get("hypotheses", []):
        if re.search(r"\bconfirmed\b", h, re.I) and not re.search(r"not confirmed", h, re.I):
            v.append(f"hypothesis presented as confirmed: {h[:80]}")
    for e in draft.get("evidence", []):
        if e.get("source_tool") not in tools_called:
            v.append(f"evidence cites a tool that was not called: {e.get('source_tool')}")
    known = _numbers_in(evidence_bundle)
    cited_text = " ".join([e.get("statement", "") for e in draft.get("evidence", [])])
    for m in _NUM.findall(cited_text):
        if m.lstrip("+-") in {"0", "1", "2", "3"}:
            continue
        dec = len(m.split(".")[1]) if "." in m else 0
        if f"{float(m):.{dec}f}" not in known and f"{abs(float(m)):.{dec}f}" not in known:
            v.append(f"evidence cites a number not present in tool outputs: {m}")
    if draft.get("requires_immediate_shutdown") and severity not in ("HIGH", "CRITICAL"):
        v.append("shutdown advice is not consistent with alarm severity")
    return v
