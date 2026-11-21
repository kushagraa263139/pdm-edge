"""
Evidence analysis: tool outputs -> findings, contradictions, confidence, escalation decision.
Deterministic and explainable; every finding names the tool output it came from.
"""

from __future__ import annotations

from typing import Dict, List

PRIORITY_RANK = {"ADVISORY": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
LOCATION = {"BPFI": "inner race", "BPFO": "outer race", "BSF": "rolling elements", "FTF": "cage"}


def analyse(ev: Dict[str, Dict], k_open: int = 2) -> Dict:
    alarm = ev["get_alarm_context"]["alarm"]
    recs = ev["get_alarm_recordings"]
    env = ev["get_envelope_evidence"]
    cmp_ = ev["compare_models"]
    trend = ev["get_score_trend"]
    dq = ev["get_data_quality"]
    base = ev["get_baseline_status"]
    hist = ev["get_alarm_history"]
    rh = ev["get_recommendation_history"]

    findings: List[Dict] = []
    contradictions: List[str] = []
    points = 0

    persistence = recs["n_anomalous"] / recs["n"] if recs["n"] else 0.0
    findings.append({"tool": "get_alarm_recordings",
                     "statement": f"{recs['n_anomalous']} of {recs['n']} recordings observed by alarm {alarm['id']} were anomalous "
                                  f"(persistence {persistence:.2f})."})
    if persistence >= 0.6:
        points += 1

    attribution = env.get("dominant_attribution")
    consistency = env.get("attribution_consistency")
    if env.get("available") and attribution:
        findings.append({"tool": "get_envelope_evidence",
                         "statement": f"Dominant fault order {attribution} ({LOCATION.get(attribution, '?')}) in "
                                      f"{env['attribution_counts'][attribution]} of {env['n_anomalous']} anomalous recordings "
                                      f"(consistency {consistency:.2f}); mean health indicators "
                                      f"{', '.join(f'{k} {v:.1f}' for k, v in env['mean_health_indicators'].items())}."})
        if consistency >= 0.8:
            points += 1
        elif consistency < 0.6:
            contradictions.append(f"fault-order attribution is inconsistent across the episode (consistency {consistency:.2f})")
    else:
        contradictions.append("no envelope attribution available for the alarm recordings; the defect cannot be localised")

    if trend["direction"] != "INSUFFICIENT_DATA":
        ratio = trend.get("latest_over_threshold")
        findings.append({"tool": "get_score_trend",
                         "statement": f"Primary score trend over the last {trend['n']} valid recordings is {trend['direction']} "
                                      f"(slope {trend['slope_per_recording']:+.4f}/recording); latest score {trend['latest_score']:.3f}"
                                      + (f" = {ratio:.2f}x threshold." if ratio is not None else ".")})
        if trend["direction"] == "RISING" or (trend["latest_over_threshold"] or 0) >= 1.5:
            points += 1
        if trend["direction"] == "FALLING" and alarm["state"] in ("OPEN", "ACKNOWLEDGED") and persistence < 0.5:
            contradictions.append("score trend is falling while the alarm is active")

    if cmp_["n_compared"]:
        findings.append({"tool": "compare_models",
                         "statement": f"Shadow model {cmp_['shadow']['model']} agreed with the primary on "
                                      f"{cmp_['agreement_rate']:.2f} of {cmp_['n_compared']} recordings "
                                      f"({cmp_['shadow_anomalous_count']} shadow-anomalous)."})

    inv = dq.get("invalid_fraction") or 0.0
    findings.append({"tool": "get_data_quality",
                     "statement": f"{inv:.2f} of the last {dq['n_recent']} recordings failed validation; "
                                  f"{len(dq['open_sensor_alarms'])} open sensor data-quality alarm(s)."})
    if inv == 0 and not dq["open_sensor_alarms"]:
        points += 1
    elif inv > 0.1 or dq["open_sensor_alarms"]:
        contradictions.append("sensor data quality is degraded around the alarm")

    if base.get("active"):
        findings.append({"tool": "get_baseline_status",
                         "statement": f"Active baseline {base['active']['id']} ({base['active']['n_recordings']} recordings); "
                                      f"{'STALE: verified maintenance since baseline' if base['possibly_stale'] else 'no verified maintenance since it was created'}."})
        if base["possibly_stale"]:
            contradictions.append("verified maintenance occurred after the active baseline was created (baseline may be stale)")
        else:
            points += 1

    prev = hist["previous_bearing_alarms"]
    if prev:
        findings.append({"tool": "get_alarm_history",
                         "statement": f"{len(prev)} previous bearing alarm episode(s) on this asset; most recent opened {prev[0]['opened_at']}."})

    revision_requests = [d for d in rh["decisions"] if d["decision"] == "REQUEST_REVISION"]
    if revision_requests:
        findings.append({"tool": "get_recommendation_history",
                         "statement": f"Engineer requested revision {len(revision_requests)} time(s); latest feedback: "
                                      f"\"{revision_requests[-1]['comments']}\"."})

    if len(contradictions) >= 2 or points <= 1:
        confidence = "LOW"
    elif points >= 4 and not contradictions and recs["n_anomalous"] >= 3:
        confidence = "HIGH"
    else:
        confidence = "MEDIUM"
    if recs["n_anomalous"] < 3:
        findings.append({"tool": "get_alarm_recordings",
                         "statement": f"Only {recs['n_anomalous']} anomalous recordings so far; confidence is capped until more evidence accumulates."})

    # Escalation rules (explicit): any one triggers engineer review of the case.
    reasons = []
    if confidence == "LOW":
        reasons.append("low confidence: " + ("; ".join(contradictions) if contradictions else "too little supporting evidence"))
    if alarm["severity"] in ("HIGH", "CRITICAL") and confidence != "HIGH":
        reasons.append(f"{alarm['severity']} severity without high-confidence evidence")
    if (alarm["reopen_count"] or 0) >= 2:
        reasons.append(f"alarm reopened {alarm['reopen_count']} times")
    if len(revision_requests) >= 2:
        reasons.append("repeated engineer revision requests")

    return {"findings": findings, "contradictions": contradictions, "evidence_points": points,
            "confidence": confidence, "escalate": bool(reasons),
            "escalation_reasons": reasons, "attribution": attribution, "severity": alarm["severity"],
            "trend": trend["direction"], "insufficient": recs["n_anomalous"] < k_open or not env.get("available")}
