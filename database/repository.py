"""
Database Repository for CRUD and Audit Operations
"""

import json
from config.clock import utc_now_iso
from datetime import datetime
from typing import List, Dict, Any, Optional
import sqlite3
from config.settings import settings
from database.connection import get_db_connection, init_database
from agent.schemas import AnomalyEvent, MaintenanceRecommendation, ApprovalDecision


DECISION_TO_STATUS = {
    "ACCEPT": "ACCEPTED",
    "REJECT": "REJECTED",
    "REQUEST_REVISION": "REVISION_REQUESTED",
}


class DatabaseRepository:
    """Encapsulates all database persistence and audit-trail operations."""

    def __init__(self, db_path=settings.DATABASE_PATH):
        self.db_path = db_path
        init_database(self.db_path)
        self.seed_machine()

    def seed_machine(self):
        """Seeds initial machine record if not already present."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO machines (id, name, asset_type, bearing_model, rated_rpm, location)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    settings.MACHINE_ID,
                    settings.ASSET_NAME,
                    settings.COMPONENT_NAME,
                    settings.BEARING_DESIGNATION,
                    1150.0,
                    "Industrial Feedwater Bay 01"
                )
            )
        conn.close()

    def save_recording(self, rec: Dict[str, Any]):
        """Saves a recording record. Prevents duplicates using stable ID."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT INTO recordings (
                    id, machine_id, original_timestamp, processed_at, rpm,
                    sampling_rate, sample_count, ground_truth_label, data_quality
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    processed_at = excluded.processed_at,
                    rpm = excluded.rpm,
                    sampling_rate = excluded.sampling_rate,
                    sample_count = excluded.sample_count,
                    data_quality = excluded.data_quality,
                    ground_truth_label = COALESCE(excluded.ground_truth_label, recordings.ground_truth_label);
                """,
                (
                    rec["recording_id"],
                    settings.MACHINE_ID,
                    rec["timestamp"],
                    utc_now_iso(),
                    rec["rpm"],
                    rec.get("sampling_rate", 8192.0),
                    rec.get("sample_count", 16384),
                    rec.get("ground_truth_label"),  # None for live / OPC UA data
                    rec.get("data_quality", "GOOD")
                )
            )
        conn.close()

    def set_ground_truth(self, recording_id: str, label: Optional[int]):
        """Attach a replay evaluation label (from the dataset, not the sensor)."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                "UPDATE recordings SET ground_truth_label = ? WHERE id = ?;",
                (label, recording_id),
            )
        conn.close()

    def save_features(self, recording_id: str, features: Dict[str, float]):
        """Saves extracted feature set."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO features (
                    recording_id, rms, kurtosis, crest_factor, peak_to_peak,
                    extraction_version, calculated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    recording_id,
                    features["RMS"],
                    features["Kurtosis"],
                    features["Crest_Factor"],
                    features["Peak_to_Peak"],
                    settings.FEATURE_CONTRACT_VERSION,
                    utc_now_iso()
                )
            )
        conn.close()

    def save_inference(self, recording_id: str, inference: Dict[str, Any], role: str = "PRIMARY", variant: str = ""):
        """
        Saves one model's inference for a recording. (recording, model, version, variant)
        is unique: a replay re-scores the same measurement in place, while primary/shadow
        models and different baseline versions keep separate rows.
        """
        details = inference.get("details")
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT INTO inferences (
                    recording_id, model_name, model_version, anomaly_score,
                    prediction_code, is_anomaly, predicted_condition, inferred_at,
                    role, variant, threshold, severity, contract_version, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(recording_id, model_name, model_version, variant) DO UPDATE SET
                    anomaly_score = excluded.anomaly_score,
                    prediction_code = excluded.prediction_code,
                    is_anomaly = excluded.is_anomaly,
                    predicted_condition = excluded.predicted_condition,
                    inferred_at = excluded.inferred_at,
                    role = excluded.role,
                    threshold = excluded.threshold,
                    severity = excluded.severity,
                    contract_version = excluded.contract_version,
                    details_json = excluded.details_json;
                """,
                (
                    recording_id,
                    inference["model_name"],
                    inference["model_version"],
                    inference.get("anomaly_score", inference.get("score")),
                    inference.get("prediction_code", -1 if inference["is_anomaly"] else 1),
                    1 if inference["is_anomaly"] else 0,
                    inference.get("predicted_condition", "ANOMALY" if inference["is_anomaly"] else "NORMAL"),
                    utc_now_iso(),
                    role,
                    variant,
                    inference.get("threshold"),
                    inference.get("severity"),
                    inference.get("contract_version"),
                    json.dumps(details, default=str) if details is not None else None,
                )
            )
        conn.close()

    def save_envelope_indicators(self, recording_id: str, contract_version: str, indicators: Dict[str, float]):
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """INSERT INTO envelope_indicators (recording_id, contract_version, indicators_json, computed_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(recording_id, contract_version) DO UPDATE SET
                       indicators_json = excluded.indicators_json, computed_at = excluded.computed_at;""",
                (recording_id, contract_version, json.dumps(indicators), utc_now_iso()),
            )
        conn.close()

    def set_validation_status(self, recording_id: str, status: str):
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute("UPDATE recordings SET validation_status = ? WHERE id = ?;", (status, recording_id))
        conn.close()

    def query(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        """Read-only helper for services in this package (SELECT only)."""
        if not sql.lstrip().upper().startswith("SELECT"):
            raise ValueError("query() is read-only")
        conn = get_db_connection(self.db_path)
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        conn.close()
        return rows

    def save_anomaly_event(self, event: AnomalyEvent):
        """Saves structured anomaly event."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO anomaly_events (
                    id, recording_id, machine_id, severity, anomaly_score, evidence_json, created_at,
                    alarm_id, transition
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    event.event_id,
                    event.recording_id,
                    event.machine_id,
                    event.severity,
                    event.anomaly_score,
                    json.dumps(event.evidence, default=str),
                    event.processing_timestamp,
                    event.alarm_id,
                    event.transition,
                )
            )
        conn.close()

    def save_recommendation(self, rec: MaintenanceRecommendation, actor: str = "AGENT"):
        """Insert a new recommendation version (never overwrites an existing id) and log CREATED."""
        conn = get_db_connection(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO recommendations (
                        id, event_id, source, priority, summary, evidence_summary,
                        inspection_steps_json, uncertainty_and_limitations,
                        requires_immediate_shutdown, status, created_at, alarm_id,
                        version, parent_id, confidence, requires_engineer_review, escalation_reason,
                        agent_run_id, hypotheses_json, evidence_json, reviewer_feedback
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        rec.recommendation_id, rec.event_id, rec.source, rec.recommended_priority,
                        rec.summary, rec.evidence_summary, json.dumps(rec.suggested_inspection_steps),
                        rec.uncertainty_and_limitations, 1 if rec.requires_immediate_shutdown else 0,
                        rec.status, rec.created_at, rec.alarm_id, rec.version, rec.parent_id,
                        rec.confidence, 1 if rec.requires_engineer_review else 0, rec.escalation_reason,
                        rec.agent_run_id, json.dumps(rec.hypotheses),
                        json.dumps([e.model_dump() for e in rec.evidence]), rec.reviewer_feedback,
                    )
                )
                self._rec_event(conn, rec.recommendation_id, "CREATED", actor,
                                {"version": rec.version, "parent_id": rec.parent_id, "priority": rec.recommended_priority,
                                 "confidence": rec.confidence, "source": rec.source})
        finally:
            conn.close()

    @staticmethod
    def _rec_event(conn, rec_id: str, event_type: str, actor: str, details: Dict[str, Any]):
        conn.execute(
            "INSERT INTO recommendation_events (recommendation_id, event_type, actor, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?)", (rec_id, event_type, actor, json.dumps(details, default=str), utc_now_iso()))

    def set_recommendation_status(self, rec_id: str, new_status: str, actor: str, event_type: str,
                                  details: Dict[str, Any], expected_status: Optional[str] = None):
        """Workflow status change with an append-only event. Optional optimistic check on the current status."""
        conn = get_db_connection(self.db_path)
        try:
            with conn:
                if expected_status is not None:
                    cur = conn.execute("UPDATE recommendations SET status = ? WHERE id = ? AND status = ?",
                                       (new_status, rec_id, expected_status))
                else:
                    cur = conn.execute("UPDATE recommendations SET status = ? WHERE id = ?", (new_status, rec_id))
                if cur.rowcount != 1:
                    raise ValueError(f"Recommendation {rec_id} not in expected status {expected_status}")
                self._rec_event(conn, rec_id, event_type, actor, details)
        finally:
            conn.close()

    def save_approval(self, approval: ApprovalDecision):
        """Records a human approval or rejection in the audit trail."""
        new_status = DECISION_TO_STATUS[approval.decision]
        conn = get_db_connection(self.db_path)
        try:
            with conn:
                row = conn.execute(
                    "SELECT status FROM recommendations WHERE id = ?;", (approval.recommendation_id,)
                ).fetchone()
                if row is None:
                    raise ValueError(f"Unknown recommendation {approval.recommendation_id}")
                if row["status"] != "PENDING":
                    raise ValueError(
                        f"Recommendation {approval.recommendation_id} is already {row['status']}; "
                        "decisions can only be recorded on PENDING recommendations."
                    )
                # Append-only audit record (plain INSERT: a duplicate id is an error, never an overwrite)
                conn.execute(
                    """
                    INSERT INTO approvals (
                        id, recommendation_id, decision, reviewer, decision_timestamp,
                        comments, revised_priority
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        approval.approval_id,
                        approval.recommendation_id,
                        approval.decision,
                        approval.reviewer,
                        approval.decision_timestamp,
                        approval.comments,
                        approval.revised_priority
                    )
                )
                conn.execute(
                    "UPDATE recommendations SET status = ?, reviewer_feedback = COALESCE(?, reviewer_feedback) WHERE id = ?;",
                    (new_status, approval.comments if approval.decision == "REQUEST_REVISION" else None,
                     approval.recommendation_id))
                self._rec_event(conn, approval.recommendation_id, "REVIEW_DECISION", approval.reviewer,
                                {"decision": approval.decision, "comments": approval.comments,
                                 "approval_id": approval.approval_id})
        finally:
            conn.close()

    def get_pending_recommendations(self) -> List[Dict[str, Any]]:
        """Fetches recommendations awaiting human approval."""
        conn = get_db_connection(self.db_path)
        rows = conn.execute(
            """
            SELECT r.*, e.recording_id, e.anomaly_score, rec.original_timestamp, rec.rpm
            FROM recommendations r
            JOIN anomaly_events e ON r.event_id = e.id
            JOIN recordings rec ON e.recording_id = rec.id
            WHERE r.status = 'PENDING'
            ORDER BY r.created_at DESC;
            """
        ).fetchall()
        result = [dict(row) for row in rows]
        for item in result:
            if "inspection_steps_json" in item and item["inspection_steps_json"]:
                item["inspection_steps"] = json.loads(item["inspection_steps_json"])
        conn.close()
        return result

    def get_all_recommendations(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Fetches all recommendations with their approval status."""
        conn = get_db_connection(self.db_path)
        rows = conn.execute(
            """
            SELECT r.*, e.recording_id, e.anomaly_score, rec.original_timestamp, rec.rpm,
                   a.reviewer, a.decision_timestamp as approval_time, a.comments as approval_comments
            FROM recommendations r
            JOIN anomaly_events e ON r.event_id = e.id
            JOIN recordings rec ON e.recording_id = rec.id
            LEFT JOIN approvals a ON a.id = (
                SELECT a2.id FROM approvals a2 WHERE a2.recommendation_id = r.id
                ORDER BY a2.decision_timestamp DESC LIMIT 1
            )
            ORDER BY r.created_at DESC
            LIMIT ?;
            """,
            (limit,)
        ).fetchall()
        result = [dict(row) for row in rows]
        for item in result:
            if "inspection_steps_json" in item and item["inspection_steps_json"]:
                item["inspection_steps"] = json.loads(item["inspection_steps_json"])
        conn.close()
        return result

    def get_recent_inferences(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Fetches inference timeline for dashboard visualization."""
        conn = get_db_connection(self.db_path)
        rows = conn.execute(
            """
            SELECT inf.*, r.original_timestamp, r.rpm, r.ground_truth_label,
                   f.rms, f.kurtosis, f.crest_factor, f.peak_to_peak
            FROM inferences inf
            JOIN recordings r ON inf.recording_id = r.id
            LEFT JOIN features f ON inf.recording_id = f.recording_id
            WHERE inf.role = 'PRIMARY'
            ORDER BY inf.inferred_at DESC
            LIMIT ?;
            """,
            (limit,)
        ).fetchall()
        # Most recent N, returned oldest-first for plotting
        result = [dict(row) for row in reversed(rows)]
        conn.close()
        return result

    def get_latest_status(self) -> Optional[Dict[str, Any]]:
        """Fetches the most recent processing status."""
        conn = get_db_connection(self.db_path)
        row = conn.execute(
            """
            SELECT inf.*, r.original_timestamp, r.rpm, r.ground_truth_label,
                   f.rms, f.kurtosis, f.crest_factor, f.peak_to_peak
            FROM inferences inf
            JOIN recordings r ON inf.recording_id = r.id
            LEFT JOIN features f ON inf.recording_id = f.recording_id
            WHERE inf.role = 'PRIMARY'
            ORDER BY inf.inferred_at DESC
            LIMIT 1;
            """
        ).fetchone()
        res = dict(row) if row else None
        conn.close()
        return res

    def log_system_message(self, component: str, level: str, message: str):
        """Records system logs and errors."""
        conn = get_db_connection(self.db_path)
        with conn:
            conn.execute(
                """
                INSERT INTO system_logs (component, level, message)
                VALUES (?, ?, ?);
                """,
                (component, level, message)
            )
        conn.close()
