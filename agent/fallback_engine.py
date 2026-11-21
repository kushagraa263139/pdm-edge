"""
Deterministic Fallback Recommendation Engine
=============================================
Rule-based maintenance recommendation engine that guarantees full system
operation when external LLM APIs are unreachable or unconfigured.
"""

from config.clock import utc_now_iso
from typing import List, Dict, Any
from datetime import datetime
import uuid
from agent.schemas import AnomalyEvent, MaintenanceRecommendation


class DeterministicFallbackEngine:
    """Produces engineering-grounded maintenance recommendations without external APIs."""

    @classmethod
    def generate_recommendation(cls, event: AnomalyEvent) -> MaintenanceRecommendation:
        score = event.anomaly_score
        features = event.extracted_features
        rms = features.get("RMS", 0.0)
        kurt = features.get("Kurtosis", 3.0)
        crest = features.get("Crest_Factor", 4.0)
        p2p = features.get("Peak_to_Peak", 12.0)
        
        # 1. Determine Priority
        if score > 0.22 or kurt > 3.6 or rms > 2.2:
            priority = "HIGH"
        elif score > 0.10 or kurt > 3.2 or crest > 4.5:
            priority = "MEDIUM"
        else:
            priority = "LOW"
            
        # 2. Formulate Evidence Summary
        evidence_lines = []
        evidence_lines.append(f"Model Anomaly Score: {score:.4f} (Threshold: {event.threshold}).")
        if kurt > 3.1:
            evidence_lines.append(
                f"Kurtosis is elevated at {kurt:.2f} (Gaussian baseline ~3.0), indicating impulsive mechanical shocks."
            )
        if crest > 4.3:
            evidence_lines.append(
                f"Crest Factor is elevated at {crest:.2f}, confirming sharp transient impacts relative to signal RMS."
            )
        if rms > 1.8:
            evidence_lines.append(f"Vibration RMS is elevated at {rms:.2f} m/s² relative to historical healthy levels.")
        evidence_lines.append(f"Peak-to-Peak amplitude is {p2p:.2f} m/s² at operating speed {event.rpm:.1f} RPM.")
        
        evidence_summary = " ".join(evidence_lines)
        
        # 3. Formulate Suggested Inspection Steps
        inspection_steps = [
            "Perform portable handheld spectrum inspection across bearing housing to inspect high-frequency impact demodulation.",
            "Inspect bearing lubricant condition (check for discoloration, metal particulate ingress, or grease starvation).",
            "Measure bearing housing temperature using infrared thermography to identify frictional overheating.",
            "Verify pump drive shaft alignment, coupling integrity, and baseplate mounting bolt tightness.",
            "Check plant operational logs for simultaneous cavitation events, discharge valve throttling, or process transients."
        ]
        
        # 4. Formulate Summary
        if score > 0.22:
            degree = "strongly"
        elif score > 0.10:
            degree = "moderately"
        else:
            degree = "marginally"
        summary = (
            f"Vibration anomaly detected on {event.machine_id} bearing (Score: {score:.4f}, Kurtosis: {kurt:.2f}). "
            f"Vibration profile deviates {degree} from the healthy baseline the model was trained on. "
            f"Recommended Action: Schedule a {priority.lower()}-priority non-intrusive mechanical inspection."
        )
        
        # 5. Formulate Uncertainty & Limitations
        uncertainty = (
            "Model is an unsupervised Isolation Forest trained on 122 healthy post-replacement recordings. "
            "It detects statistical distribution deviations rather than diagnosing a specific failure mode. "
            "A high anomaly score indicates deviation from baseline dynamics, but physical confirmation requires "
            "oil debris analysis or narrowband acoustic demodulation."
        )
        
        rec_id = f"rec_{uuid.uuid4().hex[:10]}"
        
        return MaintenanceRecommendation(
            recommendation_id=rec_id,
            event_id=event.event_id,
            machine_id=event.machine_id,
            source="DETERMINISTIC_FALLBACK",
            recommended_priority=priority,
            summary=summary,
            evidence_summary=evidence_summary,
            suggested_inspection_steps=inspection_steps,
            uncertainty_and_limitations=uncertainty,
            requires_immediate_shutdown=False,
            status="PENDING",
            created_at=utc_now_iso()
        )
