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
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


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
    
    cursor.executescript(schema_sql)

    # --- Integrity upgrades (idempotent; also applied to pre-existing databases) ---
    # One inference per (recording, model, version): replaying a recording re-scores
    # the same physical measurement and must not create duplicate trend points.
    cursor.executescript("""
    DELETE FROM inferences WHERE id NOT IN (
        SELECT MAX(id) FROM inferences GROUP BY recording_id, model_name, model_version
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_inferences_rec_model
        ON inferences(recording_id, model_name, model_version);

    -- Approvals are an append-only audit log: no row may be changed or removed.
    CREATE TRIGGER IF NOT EXISTS trg_approvals_no_update
        BEFORE UPDATE ON approvals
        BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
    CREATE TRIGGER IF NOT EXISTS trg_approvals_no_delete
        BEFORE DELETE ON approvals
        BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
    """)
    conn.commit()
    conn.close()
    logger.info(f"Database schema initialized successfully at {db_path}")
