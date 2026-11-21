"""
Maintenance-aware baseline management for the envelope health model
====================================================================
The healthy baseline is NEVER rebuilt automatically. The governed sequence is:

  1. record_maintenance()        technician reports work (e.g. BEARING_REPLACEMENT)   -> REPORTED
  2. verify_maintenance()        a DIFFERENT person verifies completion               -> VERIFIED
  3. propose_baseline()          only for VERIFIED maintenance, only with >= BASELINE_MIN_RECORDINGS
                                 valid post-maintenance recordings that are not inside an active
                                 alarm; runs a quality check (out-of-fold false-alarm rate)
                                                                                      -> CANDIDATE | REJECTED_QC
  4. approve_baseline()          a DIFFERENT person than the proposer approves        -> ACTIVE
                                 (previous ACTIVE -> RETIRED; never deleted)
  5. rollback_baseline()         re-activate a RETIRED version, with a reason

Every version is stored as an immutable JSON artifact with a SHA-256 recorded in the
database; it is verified on load. Every step writes an append-only governance event.
The calibrated z-threshold is carried over unchanged; only the baseline statistics change.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from config.clock import utc_now_iso
from config.settings import settings
from database.connection import get_db_connection
from database.repository import DatabaseRepository
from edge.envelope import ENVELOPE_CONTRACT_VERSION
from ml.health_model import MODEL_NAME, OrderHealthModel

INITIAL_ARTIFACT = settings.MODELS_DIR / "health_model_v2.json"
INITIAL_ID = "bl_initial_train"


class GovernanceError(ValueError):
    pass


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class BaselineManager:
    def __init__(self, db: DatabaseRepository, asset_id: str = settings.MACHINE_ID,
                 baselines_dir: Optional[Path] = None,
                 min_recordings: int = settings.BASELINE_MIN_RECORDINGS,
                 max_oof_fa: float = settings.BASELINE_MAX_OOF_FALSE_ALARM_RATE):
        self.db, self.asset_id = db, asset_id
        if baselines_dir is None:
            # Production DB -> models/baselines; any other DB (tests, scratch) keeps its artifacts beside it.
            same = Path(db.db_path).resolve() == Path(settings.DATABASE_PATH).resolve()
            baselines_dir = settings.BASELINES_DIR if same else Path(db.db_path).parent / "baselines"
        self.dir = Path(baselines_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.min_recordings, self.max_oof_fa = min_recordings, max_oof_fa
        self._bootstrap()

    # ------------------------------------------------------------ helpers
    def _gov(self, conn, entity_type, entity_id, event_type, actor, details=None):
        conn.execute(
            "INSERT INTO governance_events (entity_type, entity_id, event_type, actor, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (entity_type, entity_id, event_type, actor, json.dumps(details or {}, default=str), utc_now_iso()))

    @staticmethod
    def _require_actor(actor: str):
        if not actor or not actor.strip():
            raise GovernanceError("A named actor is required")
        return actor.strip()

    def _bootstrap(self):
        """Register the frozen-protocol training baseline as the first ACTIVE version (once)."""
        if self.db.query("SELECT id FROM baseline_versions WHERE asset_id = ? AND model_name = ?",
                         (self.asset_id, MODEL_NAME)):
            return
        dst = self.dir / f"{INITIAL_ID}.json"
        if not dst.exists():
            dst.write_bytes(INITIAL_ARTIFACT.read_bytes())
        m = OrderHealthModel.load(dst)
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute(
                """INSERT INTO baseline_versions (id, model_name, asset_id, status, artifact_path, artifact_sha256,
                       n_recordings, source, quality_json, created_by, created_at, approved_by, approved_at)
                   VALUES (?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (INITIAL_ID, MODEL_NAME, self.asset_id, str(dst), _sha256(dst), m.baseline.n_recordings,
                 m.baseline.source, json.dumps(m.calibration.get("method")), "SYSTEM_BOOTSTRAP",
                 utc_now_iso(), "SYSTEM_BOOTSTRAP (frozen protocol v2, commit 7cf7740)", utc_now_iso()))
            self._gov(conn, "BASELINE", INITIAL_ID, "BOOTSTRAPPED_ACTIVE", "SYSTEM_BOOTSTRAP",
                      {"artifact": str(dst)})
        conn.close()

    # ------------------------------------------------------------ queries
    def versions(self) -> List[Dict]:
        return self.db.query("SELECT * FROM baseline_versions WHERE asset_id = ? ORDER BY created_at", (self.asset_id,))

    def active_version(self) -> Dict:
        rows = self.db.query("SELECT * FROM baseline_versions WHERE asset_id = ? AND model_name = ? AND status = 'ACTIVE'",
                             (self.asset_id, MODEL_NAME))
        if len(rows) != 1:
            raise GovernanceError(f"Expected exactly one ACTIVE baseline, found {len(rows)}")
        return rows[0]

    def load_active(self) -> (OrderHealthModel, str):
        v = self.active_version()
        return self.load_version(v["id"]), v["id"]

    def load_version(self, version_id: str) -> OrderHealthModel:
        v = self.db.query("SELECT * FROM baseline_versions WHERE id = ?", (version_id,))[0]
        path = Path(v["artifact_path"])
        if _sha256(path) != v["artifact_sha256"]:
            raise GovernanceError(f"Baseline artifact {path} has been modified (SHA-256 mismatch)")
        return OrderHealthModel.load(path)

    def maintenance(self, maintenance_id: str) -> Optional[Dict]:
        rows = self.db.query("SELECT * FROM maintenance_records WHERE id = ?", (maintenance_id,))
        return rows[0] if rows else None

    # ------------------------------------------------------------ maintenance
    def record_maintenance(self, maintenance_type: str, performed_at: str, reported_by: str,
                           description: str = "", related_alarm_id: Optional[str] = None) -> str:
        reported_by = self._require_actor(reported_by)
        mid = f"mnt_{uuid.uuid4().hex[:10]}"
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute(
                """INSERT INTO maintenance_records (id, asset_id, maintenance_type, description, performed_at,
                       status, reported_by, reported_at, related_alarm_id)
                   VALUES (?, ?, ?, ?, ?, 'REPORTED', ?, ?, ?)""",
                (mid, self.asset_id, maintenance_type, description, performed_at, reported_by, utc_now_iso(),
                 related_alarm_id))
            self._gov(conn, "MAINTENANCE", mid, "REPORTED", reported_by,
                      {"type": maintenance_type, "performed_at": performed_at})
        conn.close()
        return mid

    def verify_maintenance(self, maintenance_id: str, verified_by: str, comment: str = "") -> None:
        verified_by = self._require_actor(verified_by)
        m = self.maintenance(maintenance_id)
        if m is None:
            raise GovernanceError(f"Unknown maintenance record {maintenance_id}")
        if m["status"] != "REPORTED":
            raise GovernanceError(f"Maintenance {maintenance_id} is already {m['status']}")
        if verified_by == m["reported_by"]:
            raise GovernanceError("Four-eyes rule: maintenance must be verified by someone other than the reporter")
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute("UPDATE maintenance_records SET status = 'VERIFIED', verified_by = ?, verified_at = ? WHERE id = ?",
                         (verified_by, utc_now_iso(), maintenance_id))
            self._gov(conn, "MAINTENANCE", maintenance_id, "VERIFIED", verified_by, {"comment": comment})
        conn.close()

    # ------------------------------------------------------------ baseline proposal
    def eligible_recordings(self, maintenance_id: str) -> List[Dict]:
        """Valid post-maintenance recordings with stored indicators, excluding any inside an alarm episode."""
        m = self.maintenance(maintenance_id)
        rows = self.db.query(
            """SELECT r.id, r.original_timestamp, e.indicators_json
               FROM recordings r JOIN envelope_indicators e
                    ON e.recording_id = r.id AND e.contract_version = ?
               WHERE r.machine_id = ? AND r.validation_status = 'VALID' AND r.original_timestamp > ?
                 AND r.id NOT IN (SELECT o.recording_id FROM alarm_observations o
                                  JOIN alarms a ON a.id = o.alarm_id
                                  WHERE a.alarm_type = 'BEARING_CONDITION' AND o.is_anomaly = 1)
               ORDER BY r.original_timestamp""",
            (ENVELOPE_CONTRACT_VERSION, self.asset_id, m["performed_at"]))
        return rows

    def propose_baseline(self, maintenance_id: str, requested_by: str) -> Dict:
        requested_by = self._require_actor(requested_by)
        m = self.maintenance(maintenance_id)
        if m is None:
            raise GovernanceError(f"Unknown maintenance record {maintenance_id}")
        if m["status"] != "VERIFIED":
            raise GovernanceError("Baseline recalibration requires VERIFIED maintenance completion")
        rows = self.eligible_recordings(maintenance_id)
        if len(rows) < self.min_recordings:
            raise GovernanceError(
                f"Insufficient post-maintenance healthy observations: {len(rows)} < {self.min_recordings} required")
        indicators = [json.loads(r["indicators_json"]) for r in rows]
        active_model, active_id = self.load_active()

        # Quality check: score each chronological block with a baseline fitted on the other blocks,
        # using the carried-over threshold; the resulting false-alarm rate must be acceptable.
        n_blocks = 5
        edges = np.linspace(0, len(indicators), n_blocks + 1).astype(int)
        oof = []
        for b in range(n_blocks):
            fit = indicators[:edges[b]] + indicators[edges[b + 1]:]
            fold = active_model.rebaseline(fit, "qc fold")
            oof.extend(fold.score_many(indicators[edges[b]:edges[b + 1]]).tolist())
        oof = np.array(oof)
        oof_fa = float(np.mean(oof > active_model.threshold))
        quality = {"n_recordings": len(rows), "oof_false_alarm_rate": round(oof_fa, 4),
                   "max_allowed": self.max_oof_fa, "threshold": active_model.threshold,
                   "first_recording": rows[0]["id"], "last_recording": rows[-1]["id"],
                   "passed": oof_fa <= self.max_oof_fa}

        vid = f"bl_{uuid.uuid4().hex[:10]}"
        cand = active_model.rebaseline(indicators, f"post-maintenance {maintenance_id}: {len(rows)} recordings "
                                                   f"{rows[0]['original_timestamp']}..{rows[-1]['original_timestamp']}")
        cand.manifest.update({"baseline_version": vid, "parent_version": active_id,
                              "recording_ids": [r["id"] for r in rows]})
        path = self.dir / f"{vid}.json"
        cand.save(path)
        status = "CANDIDATE" if quality["passed"] else "REJECTED_QC"
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute(
                """INSERT INTO baseline_versions (id, model_name, asset_id, status, artifact_path, artifact_sha256,
                       n_recordings, source, maintenance_id, parent_version, quality_json, created_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (vid, MODEL_NAME, self.asset_id, status, str(path), _sha256(path), len(rows), cand.baseline.source,
                 maintenance_id, active_id, json.dumps(quality), requested_by, utc_now_iso()))
            self._gov(conn, "BASELINE", vid, f"PROPOSED_{status}", requested_by, quality)
        conn.close()
        return {"version_id": vid, "status": status, "quality": quality}

    # ------------------------------------------------------------ approval / rollback
    def approve_baseline(self, version_id: str, approved_by: str, comment: str = "") -> None:
        approved_by = self._require_actor(approved_by)
        v = self.db.query("SELECT * FROM baseline_versions WHERE id = ?", (version_id,))
        if not v:
            raise GovernanceError(f"Unknown baseline {version_id}")
        v = v[0]
        if v["status"] != "CANDIDATE":
            raise GovernanceError(f"Only CANDIDATE baselines can be approved (status {v['status']})")
        if approved_by == v["created_by"]:
            raise GovernanceError("Four-eyes rule: the proposer cannot approve their own baseline")
        self.load_version(version_id)  # integrity check before activation
        self._activate(version_id, approved_by, "APPROVED_ACTIVE", {"comment": comment})

    def decline_baseline(self, version_id: str, actor: str, reason: str) -> None:
        actor = self._require_actor(actor)
        conn = get_db_connection(self.db.db_path)
        with conn:
            cur = conn.execute("UPDATE baseline_versions SET status = 'DECLINED' WHERE id = ? AND status = 'CANDIDATE'",
                               (version_id,))
            if cur.rowcount != 1:
                raise GovernanceError("Only CANDIDATE baselines can be declined")
            self._gov(conn, "BASELINE", version_id, "DECLINED", actor, {"reason": reason})
        conn.close()

    def rollback_baseline(self, to_version_id: str, actor: str, reason: str) -> None:
        actor = self._require_actor(actor)
        if not reason or len(reason.strip()) < 10:
            raise GovernanceError("Rollback requires a reason (>= 10 characters)")
        v = self.db.query("SELECT * FROM baseline_versions WHERE id = ?", (to_version_id,))
        if not v or v[0]["status"] != "RETIRED":
            raise GovernanceError("Rollback target must be a RETIRED (previously active) baseline")
        self.load_version(to_version_id)
        self._activate(to_version_id, actor, "ROLLED_BACK_ACTIVE", {"reason": reason})

    def _activate(self, version_id: str, actor: str, event: str, details: Dict) -> None:
        current = self.active_version()
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute("UPDATE baseline_versions SET status = 'RETIRED' WHERE id = ?", (current["id"],))
            conn.execute("UPDATE baseline_versions SET status = 'ACTIVE', approved_by = COALESCE(approved_by, ?), "
                         "approved_at = COALESCE(approved_at, ?) WHERE id = ?", (actor, utc_now_iso(), version_id))
            self._gov(conn, "BASELINE", current["id"], "RETIRED", actor, {"replaced_by": version_id})
            self._gov(conn, "BASELINE", version_id, event, actor, details)
        conn.close()
