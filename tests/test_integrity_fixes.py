"""Regression tests for the Stage-1 audit defects (D2-D6, audit trail)."""

import sqlite3
import numpy as np
import pytest
from agent.schemas import AnomalyEvent, MaintenanceRecommendation, ApprovalDecision
from database.repository import DatabaseRepository
from database.connection import get_db_connection
from industrial_protocol.opcua_server import IndustrialOPCUAServer
from industrial_protocol.opcua_client import IndustrialOPCUAClient
from dataset.loader import VibrationRecording


INF = {"model_name": "IF", "model_version": "1", "anomaly_score": 0.1,
       "prediction_code": -1, "is_anomaly": True, "predicted_condition": "ANOMALY"}


def _seed(db, rid="r1"):
    db.save_recording({"recording_id": rid, "timestamp": "2022-01-10T00:00:00", "rpm": 1100.0})
    db.save_inference(rid, INF)
    db.save_anomaly_event(AnomalyEvent(event_id=f"e_{rid}", recording_id=rid, original_timestamp="t",
                                       rpm=1100.0, anomaly_score=0.1, extracted_features={"RMS": 1.0}))
    db.save_recommendation(MaintenanceRecommendation(
        recommendation_id=f"rec_{rid}", event_id=f"e_{rid}", summary="s", evidence_summary="e",
        suggested_inspection_steps=["x"], uncertainty_and_limitations="u"))


@pytest.fixture
def db(tmp_path):
    return DatabaseRepository(db_path=tmp_path / "t.db")


def test_approvals_are_append_only(db):
    _seed(db)
    db.save_approval(ApprovalDecision(recommendation_id="rec_r1", decision="REJECT", reviewer="A"))
    conn = get_db_connection(db.db_path)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE approvals SET decision='ACCEPT'")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM approvals")
    conn.close()


def test_second_decision_on_closed_recommendation_rejected(db):
    _seed(db)
    db.save_approval(ApprovalDecision(recommendation_id="rec_r1", decision="REQUEST_REVISION", reviewer="A"))
    assert db.get_all_recommendations()[0]["status"] == "REVISION_REQUESTED"
    with pytest.raises(ValueError):
        db.save_approval(ApprovalDecision(recommendation_id="rec_r1", decision="ACCEPT", reviewer="B"))


def test_approval_ids_do_not_collide():
    ids = {ApprovalDecision(recommendation_id="r", decision="ACCEPT", reviewer="A").approval_id for _ in range(100)}
    assert len(ids) == 100


def test_replay_does_not_duplicate_inferences_and_keeps_label(db):
    _seed(db)
    db.set_ground_truth("r1", 1)
    db.save_recording({"recording_id": "r1", "timestamp": "2022-01-10T00:00:00", "rpm": 1100.0})
    db.save_inference("r1", INF)
    rows = db.get_recent_inferences()
    assert len(rows) == 1 and rows[0]["ground_truth_label"] == 1


def test_recent_inferences_returns_newest(db):
    for i in range(5):
        db.save_recording({"recording_id": f"r{i}", "timestamp": "t", "rpm": 1100.0})
        db.save_inference(f"r{i}", INF)
    assert [r["recording_id"] for r in db.get_recent_inferences(limit=2)] == ["r3", "r4"]


@pytest.mark.asyncio
async def test_opcua_does_not_leak_ground_truth_and_uses_snapshot():
    ep = "opc.tcp://127.0.0.1:4842/freeopcua/integrity/"
    server = IndustrialOPCUAServer(endpoint=ep)
    await server.init(); await server.start()
    client = IndustrialOPCUAClient(endpoint=ep)
    try:
        await client.connect(retry_count=5, retry_delay=0.5)
        rec = VibrationRecording("test_090", "test", 90, np.random.randn(16384), 8192.0, 1100.0, "t", 1)
        await server.publish_recording(rec)
        t = await client.read_telemetry()
        assert t["status"] == "RUNNING"            # not "FAULT"
        assert "ground_truth_label" not in t
        assert t["sequence_number"] % 2 == 0 and t["sequence_number"] > 0
    finally:
        await client.disconnect(); await server.stop()
