"""
Deterministic (offline) recommendation engine
=============================================
Default engine. Runs with no network access and produces the same
MaintenanceRecommendation schema as the optional external LLM path.

- Priority = the alarm severity assigned by the condition-assessment layer
  (single source of truth; this engine does not re-derive severity).
- Evidence lists only measured values present in the event.
- Hypotheses are labelled as such and derived from the envelope attribution.
"""

import uuid
from typing import Dict, List

from agent.schemas import AnomalyEvent, MaintenanceRecommendation
from config.clock import utc_now_iso

LOCATION = {
    "BPFI": "inner race",
    "BPFO": "outer race",
    "BSF": "rolling elements",
}

COMMON_STEPS = [
    "Confirm the reading with a portable analyser at the bearing housing (velocity spectrum and envelope/demodulated spectrum).",
    "Check lubrication: grease condition, discoloration, metallic particles, correct quantity and relubrication interval.",
    "Measure bearing housing temperature (infrared) and compare with the opposite bearing and recent history.",
    "Check plant logs for process changes at the alarm time (load, valve throttling, cavitation, speed changes).",
]

LOCATION_STEPS: Dict[str, List[str]] = {
    "BPFI": ["Look for BPFI peaks with shaft-speed (1x) sidebands in the envelope spectrum; this sideband pattern is typical of an inner-race defect rotating through the load zone.",
             "If confirmed and trending upward, plan bearing replacement at the next opportunity; consider oil/grease debris analysis meanwhile."],
    "BPFO": ["Look for BPFO peaks and harmonics without 1x sidebands in the envelope spectrum (typical of a stationary outer-race defect).",
             "Check housing fit and mounting for outer-ring creep or distortion."],
    "BSF": ["Look for 2xBSF components with cage-frequency (FTF) sidebands in the envelope spectrum (typical of rolling-element damage).",
            "Increase monitoring frequency; rolling-element defects can progress irregularly."],
}


class DeterministicFallbackEngine:
    """Offline, rule-based recommendation generator."""

    @classmethod
    def generate_recommendation(cls, event: AnomalyEvent) -> MaintenanceRecommendation:
        ev = event.evidence or {}
        env = ev.get("envelope") or {}
        alarm = ev.get("alarm") or {}
        attribution = env.get("attribution")
        hi = env.get("health_indicators") or {}
        priority = event.severity
        f = event.extracted_features

        facts = [f"{event.model_name} v{event.model_version} score {event.anomaly_score:.3f} "
                 f"(threshold {event.threshold:.3f}, higher = more anomalous)."]
        if alarm:
            facts.append(f"Alarm {alarm.get('id')} {ev.get('transition', '')}: {alarm.get('n_detections')} anomalous "
                         f"of {alarm.get('n_observations')} observed recordings since {alarm.get('first_measurement_ts')}.")
        if hi:
            parts = ", ".join(f"{k} {v:.1f}" for k, v in hi.items() if v == v)
            facts.append(f"Envelope health indicators (robust z vs. baseline {env.get('baseline_version')}): {parts}; "
                         f"strongest order {attribution} in band {(env.get('dominant_band') or {}).get(attribution)} Hz.")
        for s in ev.get("shadow_models", []):
            facts.append(f"Shadow model {s['name']} v{s['version']}: score {s['score']:.3f} "
                         f"(threshold {s['threshold']:.3f}) -> {'ANOMALY' if s['is_anomaly'] else 'NORMAL'}.")
        facts.append(f"Time-domain: RMS {f.get('RMS', float('nan')):.3f} m/s², kurtosis {f.get('Kurtosis', float('nan')):.2f}, "
                     f"crest factor {f.get('Crest_Factor', float('nan')):.2f}, at {event.rpm:.1f} RPM.")

        if attribution in LOCATION:
            hypothesis = (f"HYPOTHESIS (not confirmed): the periodic-impact pattern at the {attribution} order is "
                          f"consistent with a developing {LOCATION[attribution]} defect.")
            steps = LOCATION_STEPS[attribution] + COMMON_STEPS
        else:
            hypothesis = ("HYPOTHESIS (not confirmed): statistical deviation from the healthy baseline; "
                          "the model output does not localise a defect.")
            steps = list(COMMON_STEPS)

        summary = (f"{priority}-priority bearing condition alarm on {event.machine_id}. {hypothesis} "
                   f"Recommended: schedule a non-intrusive inspection; no automatic action is taken.")

        if env:
            uncertainty = ("The envelope model was validated on ONE inner-race fault episode of ONE bearing (SCA Case 4): "
                           "detection and attribution are not proven for other fault types, speeds, loads or machines. "
                           "Severity bands are heuristic threshold multiples and are not validated. "
                           "Physical confirmation (handheld envelope analysis, debris analysis, inspection) is required.")
        else:
            uncertainty = ("The Isolation Forest flags statistical deviation of 4 time-domain features from its training "
                           "baseline; it does not localise defects and is sensitive to operating-regime shifts. "
                           "Physical confirmation is required.")

        return MaintenanceRecommendation(
            recommendation_id=f"rec_{uuid.uuid4().hex[:10]}",
            event_id=event.event_id,
            machine_id=event.machine_id,
            source="DETERMINISTIC_FALLBACK",
            recommended_priority=priority,
            summary=summary,
            evidence_summary=" ".join(facts),
            suggested_inspection_steps=steps,
            uncertainty_and_limitations=uncertainty,
            requires_immediate_shutdown=False,
            status="PENDING",
            created_at=utc_now_iso(),
            alarm_id=event.alarm_id,
        )
