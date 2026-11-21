"""
Edge Processor
==============
Telemetry -> validation -> primary + shadow inference -> persistence -> alarm lifecycle
-> (only on alarm transitions) maintenance agent.

Guarantees:
- Ground-truth labels are refused: telemetry containing a label key raises LabelLeakageError.
- Every engine checks its own signal/metadata contract (fs, samples, RPM); violations
  mark the recording invalid instead of producing a score.
- Shadow engines are scored and stored for comparison but never drive alarms; a shadow
  failure never affects the primary path.
- The agent is called once per alarm transition (OPENED / ESCALATED / REOPENED),
  not once per anomalous recording.
"""

import logging
import uuid
from typing import Any, Dict, List, Optional

from agent.maintenance_agent import MaintenanceAgent
from agent.schemas import AnomalyEvent, MaintenanceRecommendation
from config.settings import settings
from database.repository import DatabaseRepository
from edge.alarm_manager import BEARING, AlarmManager
from edge.envelope import ENVELOPE_CONTRACT_VERSION
from edge.feature_extractor import EdgeFeatureExtractor
from edge.signal_validator import SignalValidator
from ml.engines import ContractViolation, EnvelopeHealthEngine, InferenceResult
from ml.registry import ModelRegistry

logger = logging.getLogger(__name__)

FORBIDDEN_KEYS = {"ground_truth_label", "label", "labels", "fault_label"}
AGENT_TRANSITIONS = {"OPENED", "ESCALATED", "REOPENED"}


class LabelLeakageError(ValueError):
    pass


class EdgeProcessor:
    def __init__(self, db_repository: Optional[DatabaseRepository] = None,
                 maintenance_agent: Optional[MaintenanceAgent] = None,
                 validator: Optional[SignalValidator] = None,
                 asset_id: str = settings.MACHINE_ID):
        self.db = db_repository or DatabaseRepository()
        self.validator = validator or SignalValidator()
        self.agent = maintenance_agent or MaintenanceAgent()
        self.registry = ModelRegistry(self.db)
        self.alarms = AlarmManager(self.db)
        self.asset_id = asset_id
        self.reload_engines()

    def reload_engines(self) -> None:
        """(Re)build engines from the registry and the ACTIVE baseline (after promotion/approval/rollback)."""
        self.primary, self.shadows = self.registry.engines()

    # ------------------------------------------------------------------
    def process_telemetry(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        leaked = FORBIDDEN_KEYS & set(telemetry)
        if leaked:
            raise LabelLeakageError(f"Telemetry must not contain ground-truth labels: {sorted(leaked)}")

        rec_id = telemetry.get("recording_id") or f"rec_{uuid.uuid4().hex[:8]}"
        signal = telemetry.get("raw_data")
        fs = float(telemetry.get("sampling_rate", settings.NOMINAL_SAMPLING_RATE))
        rpm = float(telemetry.get("rpm", 0.0))
        ts = telemetry.get("timestamp", "")
        base = {"recording_id": rec_id, "timestamp": ts, "rpm": rpm, "sampling_rate": fs,
                "sample_count": 0 if signal is None else len(signal),
                "data_quality": telemetry.get("data_quality", "GOOD")}

        ok, err = self.validator.validate(signal, fs)
        if not ok:
            return self._invalid(base, "VALIDATION_ERROR", err)
        try:
            primary_res = self.primary.predict(signal, fs, rpm, self.asset_id)
        except ContractViolation as e:
            return self._invalid(base, "CONTRACT_VIOLATION", str(e))

        shadow_res: List[InferenceResult] = []
        for eng in self.shadows:
            try:
                shadow_res.append(eng.predict(signal, fs, rpm, self.asset_id))
            except Exception as e:  # shadow failures are logged, never propagated
                logger.warning(f"Shadow engine {eng.name} failed on {rec_id}: {e}")
                self.db.log_system_message("EdgeProcessor", "WARNING", f"shadow {eng.name} {rec_id}: {e}")

        features = EdgeFeatureExtractor.extract(signal)
        self.db.save_recording(base)
        self.db.set_validation_status(rec_id, "VALID")
        self.db.save_features(rec_id, features)
        for res, role in [(primary_res, "PRIMARY")] + [(r, "SHADOW") for r in shadow_res]:
            d = res.to_dict()
            indicators = d["details"].pop("indicators", None)
            if indicators is not None:
                self.db.save_envelope_indicators(rec_id, ENVELOPE_CONTRACT_VERSION, indicators)
            self.db.save_inference(rec_id, d, role=role, variant=d["details"].get("baseline_version", "") or "")

        p = primary_res.to_dict()
        transitions = self.alarms.observe(self.asset_id, rec_id, ts, p, valid=True)

        event, recommendation = None, None
        for t in transitions:
            if t["transition"] in AGENT_TRANSITIONS and t.get("alarm_type", BEARING) == BEARING:
                event, recommendation = self._consult_agent(t, rec_id, ts, rpm, primary_res, shadow_res, features)

        return {
            "success": True, "status": "OK", "recording_id": rec_id, "timestamp": ts, "rpm": rpm,
            "features": features,
            "inference": {"anomaly_score": primary_res.score, "threshold": primary_res.threshold,
                          "is_anomaly": primary_res.is_anomaly,
                          "predicted_condition": "ANOMALY" if primary_res.is_anomaly else "NORMAL",
                          "model_name": primary_res.model_name, "model_version": primary_res.model_version,
                          "severity": primary_res.severity, "details": primary_res.details},
            "shadow": [r.to_dict() for r in shadow_res],
            "is_anomaly": primary_res.is_anomaly,
            "alarm_transitions": transitions,
            "event": event.model_dump() if event else None,
            "recommendation": recommendation.model_dump() if recommendation else None,
        }

    # ------------------------------------------------------------------
    def _invalid(self, base: Dict, status: str, err: str) -> Dict[str, Any]:
        rec_id = base["recording_id"]
        logger.error(f"{status} for {rec_id}: {err}")
        self.db.log_system_message("EdgeProcessor", "ERROR", f"{rec_id} {status}: {err}")
        try:
            self.db.save_recording(base)
            self.db.set_validation_status(rec_id, status)
        except Exception as e:
            logger.warning(f"Could not persist invalid recording {rec_id}: {e}")
        transitions = self.alarms.observe(self.asset_id, rec_id, base["timestamp"], None, valid=False)
        return {"success": False, "status": status, "recording_id": rec_id, "error": err,
                "is_anomaly": False, "alarm_transitions": transitions}

    def _consult_agent(self, t: Dict, rec_id: str, ts: str, rpm: float, primary: InferenceResult,
                       shadows: List[InferenceResult], features: Dict[str, float]):
        alarm = self.alarms.get_alarm(t["alarm_id"])
        env = next((r for r in [primary] + shadows if r.model_name == EnvelopeHealthEngine.name), None)
        evidence = {
            "alarm": {k: alarm[k] for k in ("id", "state", "severity", "first_recording_id", "first_measurement_ts",
                                            "n_observations", "n_detections", "reopen_count", "peak_score")},
            "transition": t["transition"],
            "primary_model": {"name": primary.model_name, "version": primary.model_version,
                              "score": primary.score, "threshold": primary.threshold,
                              "score_direction": primary.score_direction},
            "shadow_models": [{"name": r.model_name, "version": r.model_version, "score": r.score,
                               "threshold": r.threshold, "is_anomaly": r.is_anomaly} for r in shadows],
            "time_domain_features": features,
            "rpm": rpm,
        }
        if env is not None:
            evidence["envelope"] = {k: env.details.get(k) for k in
                                    ("health_indicators", "attribution", "dominant_band", "baseline_version", "shaft_hz")}
        event = AnomalyEvent(
            event_id=f"evt_{uuid.uuid4().hex[:8]}", machine_id=self.asset_id, asset_id=settings.COMPONENT_NAME,
            recording_id=rec_id, original_timestamp=ts, rpm=rpm, model_name=primary.model_name,
            model_version=primary.model_version, feature_contract_version=primary.contract_version,
            anomaly_score=primary.score, threshold=primary.threshold, extracted_features=features,
            severity=t["severity"], evidence=evidence, alarm_id=t["alarm_id"], transition=t["transition"])
        self.db.save_anomaly_event(event)
        try:
            rec: MaintenanceRecommendation = self.agent.generate_recommendation(event)
            rec.alarm_id = t["alarm_id"]
            self.db.save_recommendation(rec)
            return event, rec
        except Exception as e:
            logger.error(f"Maintenance agent failed for alarm {t['alarm_id']}: {e}")
            self.db.log_system_message("EdgeProcessor", "ERROR", f"agent {t['alarm_id']}: {e}")
            return event, None
