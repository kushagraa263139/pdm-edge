"""
Database Connection and Schema Initializer for SQLite
=====================================================
"""

import sqlite3
import os
from pathlib import Path
import logging
from config.settings import settings

logger = logging.getLogger(__name__)


def get_db_connection(db_path: Path = settings.DATABASE_PATH) -> sqlite3.Connection:
    """Returns a SQLite connection with dictionary-like row factory."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    return conn


def _add_column(cursor, table: str, column: str, ddl: str) -> None:
    cols = {r[1] for r in cursor.execute(f"PRAGMA table_info({table});").fetchall()}
    if column not in cols:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl};")


def _append_only(cursor, table: str) -> None:
    cursor.executescript(f"""
    CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table}
        BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
    CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table}
        BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
    """)


def _upgrade_v2(cursor) -> None:
    """Schema v2: multi-model inference (primary/shadow), alarms, maintenance, baselines, registry."""
    # Inferences: role + variant (baseline version) so primary and shadow results and
    # results under different baselines coexist; nothing is overwritten across versions.
    _add_column(cursor, "inferences", "role", "TEXT DEFAULT 'PRIMARY'")
    _add_column(cursor, "inferences", "variant", "TEXT DEFAULT ''")
    _add_column(cursor, "inferences", "threshold", "REAL")
    _add_column(cursor, "inferences", "severity", "TEXT")
    _add_column(cursor, "inferences", "contract_version", "TEXT")
    _add_column(cursor, "inferences", "details_json", "TEXT")
    cursor.executescript("""
    DELETE FROM inferences WHERE id NOT IN (
        SELECT MAX(id) FROM inferences GROUP BY recording_id, model_name, model_version, variant
    );
    DROP INDEX IF EXISTS ux_inferences_rec_model;
    CREATE UNIQUE INDEX IF NOT EXISTS ux_inferences_rec_model_variant
        ON inferences(recording_id, model_name, model_version, variant);
    """)
    _add_column(cursor, "anomaly_events", "alarm_id", "TEXT")
    _add_column(cursor, "anomaly_events", "transition", "TEXT")
    _add_column(cursor, "recommendations", "alarm_id", "TEXT")
    _add_column(cursor, "recordings", "validation_status", "TEXT DEFAULT 'VALID'")

    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS envelope_indicators (
        recording_id TEXT NOT NULL,
        contract_version TEXT NOT NULL,
        indicators_json TEXT NOT NULL,
        computed_at TEXT NOT NULL,
        PRIMARY KEY (recording_id, contract_version)
    );

    CREATE TABLE IF NOT EXISTS alarms (
        id TEXT PRIMARY KEY,
        asset_id TEXT NOT NULL,
        alarm_type TEXT NOT NULL,
        state TEXT NOT NULL,                  -- OPEN | ACKNOWLEDGED | RESOLVED | CLOSED
        severity TEXT NOT NULL,
        max_severity TEXT NOT NULL,
        model_name TEXT,
        model_version TEXT,
        opened_at TEXT NOT NULL,
        first_recording_id TEXT NOT NULL,
        first_measurement_ts TEXT,
        last_recording_id TEXT,
        last_measurement_ts TEXT,
        n_observations INTEGER DEFAULT 0,
        n_detections INTEGER DEFAULT 0,
        consecutive_normals INTEGER DEFAULT 0,
        reopen_count INTEGER DEFAULT 0,
        peak_score REAL,
        acknowledged_by TEXT,
        acknowledged_at TEXT,
        resolved_at TEXT,
        closed_by TEXT,
        closed_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_alarms_state ON alarms(asset_id, alarm_type, state);

    CREATE TABLE IF NOT EXISTS alarm_observations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        alarm_id TEXT NOT NULL,
        recording_id TEXT NOT NULL,
        measurement_ts TEXT,
        score REAL,
        is_anomaly INTEGER,
        severity TEXT,
        observed_at TEXT NOT NULL,
        FOREIGN KEY (alarm_id) REFERENCES alarms(id)
    );

    CREATE TABLE IF NOT EXISTS alarm_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        alarm_id TEXT NOT NULL,
        event_type TEXT NOT NULL,             -- OPENED | ESCALATED | ACKNOWLEDGED | RESOLVED | REOPENED | CLOSED
        from_state TEXT,
        to_state TEXT,
        severity TEXT,
        actor TEXT NOT NULL,
        recording_id TEXT,
        comment TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (alarm_id) REFERENCES alarms(id)
    );

    CREATE TABLE IF NOT EXISTS maintenance_records (
        id TEXT PRIMARY KEY,
        asset_id TEXT NOT NULL,
        maintenance_type TEXT NOT NULL,
        description TEXT,
        performed_at TEXT NOT NULL,           -- on the measurement timeline
        status TEXT NOT NULL,                 -- REPORTED | VERIFIED
        reported_by TEXT NOT NULL,
        reported_at TEXT NOT NULL,
        verified_by TEXT,
        verified_at TEXT,
        related_alarm_id TEXT
    );

    CREATE TABLE IF NOT EXISTS baseline_versions (
        id TEXT PRIMARY KEY,
        model_name TEXT NOT NULL,
        asset_id TEXT NOT NULL,
        status TEXT NOT NULL,                 -- CANDIDATE | REJECTED_QC | ACTIVE | RETIRED | DECLINED
        artifact_path TEXT NOT NULL,
        artifact_sha256 TEXT NOT NULL,
        n_recordings INTEGER NOT NULL,
        source TEXT NOT NULL,
        maintenance_id TEXT,
        parent_version TEXT,
        quality_json TEXT,
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        approved_by TEXT,
        approved_at TEXT
    );

    -- Generic append-only governance log for maintenance, baselines and model roles.
    CREATE TABLE IF NOT EXISTS governance_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entity_type TEXT NOT NULL,            -- MAINTENANCE | BASELINE | MODEL_ROLE
        entity_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        actor TEXT NOT NULL,
        details_json TEXT,
        created_at TEXT NOT NULL
    );
    """)
    for t in ("alarm_events", "alarm_observations", "governance_events"):
        _append_only(cursor, t)
    _upgrade_v3(cursor)


def _upgrade_v3(cursor) -> None:
    """Schema v3: tool-using agent runs/steps, versioned recommendations, recommendation workflow log."""
    for col, ddl in (("version", "INTEGER DEFAULT 1"), ("parent_id", "TEXT"), ("confidence", "TEXT"),
                     ("requires_engineer_review", "INTEGER DEFAULT 0"), ("escalation_reason", "TEXT"),
                     ("agent_run_id", "TEXT"), ("hypotheses_json", "TEXT"), ("evidence_json", "TEXT"),
                     ("reviewer_feedback", "TEXT")):
        _add_column(cursor, "recommendations", col, ddl)
    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS runtime_state (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS agent_runs (
        id TEXT PRIMARY KEY,
        alarm_id TEXT,
        trigger TEXT NOT NULL,               -- OPENED | ESCALATED | REOPENED | RESOLVED | REVISION_REQUESTED | MAINTENANCE_VERIFIED
        trigger_recording_id TEXT,
        engine TEXT NOT NULL,                -- OFFLINE | GEMINI | OPENAI
        status TEXT NOT NULL,                -- RUNNING | COMPLETED | ESCALATED | FAILED
        confidence TEXT,
        conclusion TEXT,
        recommendation_id TEXT,
        error TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_agent_runs_alarm ON agent_runs(alarm_id);

    CREATE TABLE IF NOT EXISTS agent_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        seq INTEGER NOT NULL,
        step_type TEXT NOT NULL,             -- TRIGGER | TOOL | ANALYSIS | DRAFT | VERIFY | REVISE | ESCALATE | ACTION
        name TEXT,
        input_json TEXT,
        output_json TEXT,
        summary TEXT NOT NULL,
        ok INTEGER DEFAULT 1,
        duration_ms REAL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_steps(run_id, seq);

    CREATE TABLE IF NOT EXISTS recommendation_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recommendation_id TEXT NOT NULL,
        event_type TEXT NOT NULL,            -- CREATED | SUPERSEDED | REVIEW_DECISION | WORKFLOW_COMPLETED | NOTE
        actor TEXT NOT NULL,
        details_json TEXT,
        created_at TEXT NOT NULL
    );
    """)
    for t in ("agent_steps", "recommendation_events"):
        _append_only(cursor, t)


def init_database(db_path: Path = settings.DATABASE_PATH):
    """Initializes tables and indexes for the industrial PDM system."""
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    
    schema_sql = """
    CREATE TABLE IF NOT EXISTS machines (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        asset_type TEXT NOT NULL,
        bearing_model TEXT NOT NULL,
        rated_rpm REAL DEFAULT 1150.0,
        location TEXT DEFAULT 'Building 4, Pumping Bay A',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS recordings (
        id TEXT PRIMARY KEY,
        machine_id TEXT NOT NULL,
        original_timestamp TEXT NOT NULL,
        processed_at TEXT NOT NULL,
        rpm REAL NOT NULL,
        sampling_rate REAL NOT NULL,
        sample_count INTEGER NOT NULL,
        -- Replay-only evaluation annotation joined from the dataset by recording id.
        -- NULL for live data. Never transmitted by the sensor/OPC UA layer.
        ground_truth_label INTEGER,
        data_quality TEXT DEFAULT 'GOOD',
        FOREIGN KEY (machine_id) REFERENCES machines(id)
    );

    CREATE TABLE IF NOT EXISTS features (
        recording_id TEXT PRIMARY KEY,
        rms REAL NOT NULL,
        kurtosis REAL NOT NULL,
        crest_factor REAL NOT NULL,
        peak_to_peak REAL NOT NULL,
        extraction_version TEXT NOT NULL,
        calculated_at TEXT NOT NULL,
        FOREIGN KEY (recording_id) REFERENCES recordings(id)
    );

    CREATE TABLE IF NOT EXISTS inferences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recording_id TEXT NOT NULL,
        model_name TEXT NOT NULL,
        model_version TEXT NOT NULL,
        anomaly_score REAL NOT NULL,
        prediction_code INTEGER NOT NULL,
        is_anomaly INTEGER NOT NULL,
        predicted_condition TEXT NOT NULL,
        inferred_at TEXT NOT NULL,
        FOREIGN KEY (recording_id) REFERENCES recordings(id)
    );

    CREATE TABLE IF NOT EXISTS anomaly_events (
        id TEXT PRIMARY KEY,
        recording_id TEXT NOT NULL,
        machine_id TEXT NOT NULL,
        severity TEXT NOT NULL,
        anomaly_score REAL NOT NULL,
        evidence_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (recording_id) REFERENCES recordings(id),
        FOREIGN KEY (machine_id) REFERENCES machines(id)
    );

    CREATE TABLE IF NOT EXISTS recommendations (
        id TEXT PRIMARY KEY,
        event_id TEXT NOT NULL,
        source TEXT NOT NULL,
        priority TEXT NOT NULL,
        summary TEXT NOT NULL,
        evidence_summary TEXT NOT NULL,
        inspection_steps_json TEXT NOT NULL,
        uncertainty_and_limitations TEXT NOT NULL,
        requires_immediate_shutdown INTEGER DEFAULT 0,
        status TEXT DEFAULT 'PENDING',
        created_at TEXT NOT NULL,
        FOREIGN KEY (event_id) REFERENCES anomaly_events(id)
    );

    CREATE TABLE IF NOT EXISTS approvals (
        id TEXT PRIMARY KEY,
        recommendation_id TEXT NOT NULL,
        decision TEXT NOT NULL,
        reviewer TEXT NOT NULL,
        decision_timestamp TEXT NOT NULL,
        comments TEXT,
        revised_priority TEXT,
        FOREIGN KEY (recommendation_id) REFERENCES recommendations(id)
    );

    CREATE TABLE IF NOT EXISTS system_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        component TEXT NOT NULL,
        level TEXT NOT NULL,
        message TEXT NOT NULL,
        timestamp TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE INDEX IF NOT EXISTS idx_recordings_timestamp ON recordings(original_timestamp);
    CREATE INDEX IF NOT EXISTS idx_inferences_anomaly ON inferences(is_anomaly);
    CREATE INDEX IF NOT EXISTS idx_recommendations_status ON recommendations(status);
    """
    
    # WAL: concurrent readers (API) while the edge worker and agent thread write.
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.executescript(schema_sql)

    # --- Integrity upgrades (idempotent; also applied to pre-existing databases) ---
    # Approvals are an append-only audit log: no row may be changed or removed.
    _append_only(cursor, "approvals")
    _upgrade_v2(cursor)
    conn.commit()
    conn.close()
    logger.info(f"Database schema initialized successfully at {db_path}")
