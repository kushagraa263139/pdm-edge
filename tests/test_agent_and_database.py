"""
Unit Tests for AI Maintenance Agent, Fallback, Database, and Human Approval
===========================================================================
"""

import pytest
import os
from pathlib import Path
from agent.schemas import AnomalyEvent, MaintenanceRecommendation, ApprovalDecision
from agent.fallback_engine import DeterministicFallbackEngine
from agent.maintenance_agent import MaintenanceAgent
from database.repository import DatabaseRepository


@pytest.fixture
def temp_db(tmp_path):
    db_file = tmp_path / "test_pdm.db"
    return DatabaseRepository(db_path=db_file)


def test_deterministic_fallback_engine():
    event = AnomalyEvent(
        event_id="evt_test_001",
        recording_id="rec_test_089",
        original_timestamp="2022-01-07T03:00:16",
        rpm=1140.0,
        anomaly_score=0.25,
        severity="HIGH",   # severity is now assigned by the alarm layer; the engine adopts it
        extracted_features={
            "RMS": 2.1,
            "Kurtosis": 3.7,
            "Crest_Factor": 4.9,
            "Peak_to_Peak": 19.5
        }
    )
    rec = DeterministicFallbackEngine.generate_recommendation(event)
    assert rec.event_id == "evt_test_001"
    assert rec.recommended_priority in ["HIGH", "CRITICAL"]
    assert rec.source == "DETERMINISTIC_FALLBACK"
    assert len(rec.suggested_inspection_steps) >= 3
    assert rec.requires_immediate_shutdown is False
    assert "Uncertainty" in rec.uncertainty_and_limitations or len(rec.uncertainty_and_limitations) > 10


def test_maintenance_agent_graceful_fallback():
    # Force agent to use fallback by providing dummy instance with no keys
    agent = MaintenanceAgent()
    agent.gemini_key = ""
    agent.openai_key = ""
    
    event = AnomalyEvent(
        event_id="evt_test_002",
        recording_id="rec_test_090",
        original_timestamp="2022-01-08T02:00:00",
        rpm=1135.0,
        anomaly_score=0.18,
        extracted_features={"RMS": 1.9, "Kurtosis": 3.4, "Crest_Factor": 4.6, "Peak_to_Peak": 17.0}
    )
    rec = agent.generate_recommendation(event)
    assert rec.status == "PENDING"
    assert rec.source == "DETERMINISTIC_FALLBACK"


def test_database_and_approval_workflow(temp_db):
    # 1. Save Recording
    rec_dict = {
        "recording_id": "test_rec_100",
        "timestamp": "2022-01-10T00:00:00",
        "rpm": 1150.0,
        "sampling_rate": 8192.0,
        "sample_count": 16384,
        "ground_truth_label": 1
    }
    temp_db.save_recording(rec_dict)
    
    # 2. Save Features
    features = {"RMS": 2.0, "Kurtosis": 3.5, "Crest_Factor": 4.8, "Peak_to_Peak": 18.0}
    temp_db.save_features("test_rec_100", features)
    
    # 3. Save Inference
    inf = {
        "model_name": "IsolationForest",
        "model_version": "1.0.0",
        "anomaly_score": 0.22,
        "prediction_code": -1,
        "is_anomaly": True,
        "predicted_condition": "ANOMALY"
    }
    temp_db.save_inference("test_rec_100", inf)
    
    # 4. Save Event
    evt = AnomalyEvent(
        event_id="evt_100",
        recording_id="test_rec_100",
        original_timestamp="2022-01-10T00:00:00",
        rpm=1150.0,
        anomaly_score=0.22,
        extracted_features=features
    )
    temp_db.save_anomaly_event(evt)
    
    # 5. Save Recommendation
    rec = MaintenanceRecommendation(
        recommendation_id="rec_100",
        event_id="evt_100",
        recommended_priority="HIGH",
        summary="Inner raceway defect suspected.",
        evidence_summary="Kurtosis 3.5",
        suggested_inspection_steps=["Handheld vibration check"],
        uncertainty_and_limitations="Requires physical inspection"
    )
    temp_db.save_recommendation(rec)
    
    # Verify pending list has 1 item
    pending = temp_db.get_pending_recommendations()
    assert len(pending) == 1
    assert pending[0]["id"] == "rec_100"
    
    # 6. Human Approval Action
    approval = ApprovalDecision(
        approval_id="appr_001",
        recommendation_id="rec_100",
        decision="ACCEPT",
        reviewer="Eng. TestReviewer",
        comments="Approved for routine shutdown inspection."
    )
    temp_db.save_approval(approval)
    
    # Verify pending list is now empty
    pending_after = temp_db.get_pending_recommendations()
    assert len(pending_after) == 0
    
    # Verify all recommendations list shows status ACCEPT
    all_recs = temp_db.get_all_recommendations()
    assert len(all_recs) == 1
    assert all_recs[0]["status"] == "ACCEPTED"
    assert all_recs[0]["reviewer"] == "Eng. TestReviewer"
