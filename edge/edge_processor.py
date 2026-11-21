"""
Edge Processor Module
=====================
Orchestrates signal validation, feature extraction, ML inference, event generation,
and AI maintenance agent invocation on edge gateway.
"""

import logging
from typing import Dict, Any, Optional
import uuid
import numpy as np
from config.settings import settings
from edge.signal_validator import SignalValidator
from edge.feature_extractor import EdgeFeatureExtractor
from ml.inference_engine import MLInferenceEngine
from agent.schemas import AnomalyEvent, MaintenanceRecommendation
from agent.maintenance_agent import MaintenanceAgent
from database.repository import DatabaseRepository

logger = logging.getLogger(__name__)


class EdgeProcessor:
    """
    Coordinates the real-time edge processing pipeline:
    Telemetry -> Validation -> Feature Extraction -> ML Inference -> Anomaly Event -> Maintenance Agent.
    """

    def __init__(
        self,
        validator: Optional[SignalValidator] = None,
        feature_extractor: Optional[EdgeFeatureExtractor] = None,
        inference_engine: Optional[MLInferenceEngine] = None,
        maintenance_agent: Optional[MaintenanceAgent] = None,
        db_repository: Optional[DatabaseRepository] = None
    ):
        self.validator = validator or SignalValidator()
        self.extractor = feature_extractor or EdgeFeatureExtractor()
        self.inference_engine = inference_engine or MLInferenceEngine()
        self.agent = maintenance_agent or MaintenanceAgent()
        self.db = db_repository or DatabaseRepository()

    def process_telemetry(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a single telemetry packet from the sensor simulator or OPC UA client.
        """
        rec_id = telemetry.get("recording_id", f"rec_{uuid.uuid4().hex[:6]}")
        raw_signal = telemetry.get("raw_data")
        sampling_rate = telemetry.get("sampling_rate", float(settings.NOMINAL_SAMPLING_RATE))
        rpm = telemetry.get("rpm", 0.0)
        timestamp = telemetry.get("timestamp", "")
        
        # 1. Signal Validation
        is_valid, error_msg = self.validator.validate(raw_signal, sampling_rate)
        if not is_valid:
            logger.error(f"Validation failed for {rec_id}: {error_msg}")
            self.db.log_system_message("EdgeProcessor", "ERROR", f"{rec_id}: {error_msg}")
            return {
                "success": False,
                "recording_id": rec_id,
                "error": error_msg,
                "status": "VALIDATION_ERROR"
            }
            
        # 2. Feature Extraction
        try:
            features = self.extractor.extract(raw_signal)
            feature_vector = self.extractor.to_feature_vector(features)
        except Exception as e:
            logger.error(f"Feature extraction failed for {rec_id}: {e}")
            self.db.log_system_message("EdgeProcessor", "ERROR", f"Feature extraction: {e}")
            return {
                "success": False,
                "recording_id": rec_id,
                "error": str(e),
                "status": "EXTRACTION_ERROR"
            }
            
        # 3. Machine Learning Inference
        try:
            inference = self.inference_engine.predict(feature_vector)
        except Exception as e:
            logger.error(f"Inference failed for {rec_id}: {e}")
            self.db.log_system_message("EdgeProcessor", "ERROR", f"ML Inference: {e}")
            return {
                "success": False,
                "recording_id": rec_id,
                "error": str(e),
                "status": "INFERENCE_ERROR"
            }
            
        # 4. Database Persistence
        try:
            self.db.save_recording(telemetry)
            self.db.save_features(rec_id, features)
            self.db.save_inference(rec_id, inference)
        except Exception as e:
            logger.warning(f"Database save warning for {rec_id}: {e}")
            
        # 5. Anomaly Event & AI Maintenance Agent Trigger
        event_obj: Optional[AnomalyEvent] = None
        recommendation_obj: Optional[MaintenanceRecommendation] = None
        
        if inference["is_anomaly"]:
            score = inference["anomaly_score"]
            kurt = features.get("Kurtosis", 3.0)
            
            # Categorize severity
            if score > 0.22 or kurt > 3.6:
                severity = "HIGH"
            elif score > 0.10 or kurt > 3.2:
                severity = "MEDIUM"
            else:
                severity = "LOW"
                
            event_id = f"evt_{uuid.uuid4().hex[:8]}"
            evidence = {
                "anomaly_score": score,
                "threshold": inference["threshold"],
                "features": features,
                "rpm": rpm,
                "original_timestamp": timestamp,
                "data_quality": telemetry.get("data_quality", "GOOD")
            }
            
            event_obj = AnomalyEvent(
                event_id=event_id,
                machine_id=settings.MACHINE_ID,
                asset_id=settings.COMPONENT_NAME,
                recording_id=rec_id,
                original_timestamp=timestamp,
                rpm=rpm,
                model_name=inference["model_name"],
                model_version=inference["model_version"],
                feature_contract_version=inference["contract_version"],
                anomaly_score=score,
                threshold=inference["threshold"],
                prediction="ANOMALY",
                extracted_features=features,
                data_quality_status=telemetry.get("data_quality", "GOOD"),
                severity=severity,
                evidence=evidence
            )
            
            # Persist event
            self.db.save_anomaly_event(event_obj)
            logger.warning(f"ANOMALY EVENT GENERATED: {event_id} on {rec_id} (Score: {score:.4f}, Severity: {severity})")
            
            # Invoke Maintenance Agent
            try:
                recommendation_obj = self.agent.generate_recommendation(event_obj)
                self.db.save_recommendation(recommendation_obj)
                logger.info(
                    f"Maintenance recommendation generated: {recommendation_obj.recommendation_id} "
                    f"[{recommendation_obj.recommended_priority}] via {recommendation_obj.source}"
                )
            except Exception as e:
                logger.error(f"Maintenance agent execution failed: {e}")
                self.db.log_system_message("EdgeProcessor", "ERROR", f"Agent error: {e}")
                
        return {
            "success": True,
            "recording_id": rec_id,
            "timestamp": timestamp,
            "rpm": rpm,
            "features": features,
            "inference": inference,
            "is_anomaly": inference["is_anomaly"],
            "event": event_obj.model_dump() if event_obj else None,
            "recommendation": recommendation_obj.model_dump() if recommendation_obj else None
        }
