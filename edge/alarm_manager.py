"""
Alarm lifecycle management (condition-assessment layer)
=======================================================
Turns per-recording model outputs into persistent, de-duplicated alarm episodes.

State machine (one non-closed alarm per asset x alarm type):

    (none) --K-of-N detections-->  OPEN
    OPEN          --human ack-->                         ACKNOWLEDGED
    OPEN|ACK      --sustained higher severity-->         OPEN (ESCALATED; re-acknowledgement required)
    OPEN|ACK      --CLEAR_N consecutive valid normals--> RESOLVED   (never on a single normal)
    RESOLVED      --K-of-N detections-->                 OPEN (REOPENED; same alarm, no duplicate)
    RESOLVED      --human close (acknowledged, comment)--> CLOSED   (terminal)

- Detection window: the last N *valid* recordings scored by the CURRENT primary model
  (read from the database, so state survives restarts and replays).
- Invalid recordings (validation/contract failures) never count as normal or anomalous;
  a run of them opens a separate SENSOR_DATA_QUALITY alarm.
- Every observation and every transition is written to append-only tables
  (alarm_observations, alarm_events). The `alarms` row is the current-state projection.
- Severity is never lowered automatically while the alarm is active.
"""

from __future__ import annotations

import uuid
from typing import Dict, List, Optional

from config.clock import utc_now_iso
from config.settings import settings
from database.connection import get_db_connection
from database.repository import DatabaseRepository

BEARING = "BEARING_CONDITION"
SENSOR = "SENSOR_DATA_QUALITY"
RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
ACTIVE_STATES = ("OPEN", "ACKNOWLEDGED", "RESOLVED")


class AlarmError(ValueError):
    pass


class AlarmManager:
    def __init__(self, db: DatabaseRepository,
                 k: int = settings.ALARM_OPEN_K, n: int = settings.ALARM_OPEN_N,
                 clear_n: int = settings.ALARM_CLEAR_CONSECUTIVE_NORMALS,
                 sensor_open_n: int = settings.SENSOR_ALARM_CONSECUTIVE_INVALID,
                 sensor_clear_n: int = settings.SENSOR_ALARM_CLEAR_CONSECUTIVE_VALID):
        if not (1 <= k <= n):
            raise ValueError("Require 1 <= K <= N")
        self.db, self.k, self.n, self.clear_n = db, k, n, clear_n
        self.sensor_open_n, self.sensor_clear_n = sensor_open_n, sensor_clear_n

    # ------------------------------------------------------------ queries
    def get_alarm(self, alarm_id: str) -> Optional[Dict]:
        rows = self.db.query("SELECT * FROM alarms WHERE id = ?", (alarm_id,))
        return rows[0] if rows else None

    def current_alarm(self, asset_id: str, alarm_type: str) -> Optional[Dict]:
        rows = self.db.query(
            f"SELECT * FROM alarms WHERE asset_id = ? AND alarm_type = ? AND state IN {ACTIVE_STATES} "
            "ORDER BY opened_at DESC LIMIT 1", (asset_id, alarm_type))
        return rows[0] if rows else None

    def list_alarms(self, include_closed: bool = True, limit: int = 100) -> List[Dict]:
        where = "" if include_closed else f"WHERE state IN {ACTIVE_STATES}"
        return self.db.query(f"SELECT * FROM alarms {where} ORDER BY opened_at DESC LIMIT ?", (limit,))

    def events(self, alarm_id: str) -> List[Dict]:
        return self.db.query("SELECT * FROM alarm_events WHERE alarm_id = ? ORDER BY id", (alarm_id,))

    def observations(self, alarm_id: str) -> List[Dict]:
        return self.db.query("SELECT * FROM alarm_observations WHERE alarm_id = ? ORDER BY id", (alarm_id,))

    def _window(self, asset_id: str, model_name: str, model_version: str, variant: str) -> List[Dict]:
        rows = self.db.query(
            """SELECT i.recording_id, i.is_anomaly, i.severity, i.anomaly_score, r.original_timestamp
               FROM inferences i JOIN recordings r ON r.id = i.recording_id
               WHERE r.machine_id = ? AND i.model_name = ? AND i.model_version = ? AND i.variant = ?
                 AND r.validation_status = 'VALID'
               ORDER BY r.processed_at DESC, i.id DESC LIMIT ?""",
            (asset_id, model_name, model_version, variant, self.n))
        return list(reversed(rows))

    def _sustained_severity(self, window: List[Dict]) -> Optional[str]:
        """Highest severity reached by >= K recordings of the window."""
        best = None
        for sev, rank in sorted(RANK.items(), key=lambda kv: kv[1]):
            if sum(1 for w in window if w["is_anomaly"] and RANK.get(w["severity"] or "", 0) >= rank) >= self.k:
                best = sev
        return best

    # ------------------------------------------------------------ writes
    def _event(self, conn, alarm_id, event_type, from_state, to_state, severity, actor, recording_id=None, comment=None):
        conn.execute(
            """INSERT INTO alarm_events (alarm_id, event_type, from_state, to_state, severity, actor,
                                         recording_id, comment, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (alarm_id, event_type, from_state, to_state, severity, actor, recording_id, comment, utc_now_iso()))

    def _observe(self, conn, alarm_id, recording_id, ts, score, is_anomaly, severity):
        conn.execute(
            """INSERT INTO alarm_observations (alarm_id, recording_id, measurement_ts, score, is_anomaly,
                                               severity, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (alarm_id, recording_id, ts, score, None if is_anomaly is None else int(is_anomaly), severity, utc_now_iso()))

    # ------------------------------------------------------------ main entry
    def observe(self, asset_id: str, recording_id: str, measurement_ts: str,
                result: Optional[Dict], valid: bool) -> List[Dict]:
        """
        Call once per processed recording, AFTER its inference (if any) has been saved.
        `result` is the primary model's InferenceResult dict (None if invalid).
        Returns the list of alarm transitions caused by this recording.
        """
        transitions = self._observe_sensor(asset_id, recording_id, measurement_ts, valid)
        if valid and result is not None:
            transitions += self._observe_bearing(asset_id, recording_id, measurement_ts, result)
        return transitions

    def _observe_bearing(self, asset_id, recording_id, ts, result) -> List[Dict]:
        variant = (result.get("details") or {}).get("baseline_version", "") or ""
        window = self._window(asset_id, result["model_name"], result["model_version"], variant)
        n_anom = sum(1 for w in window if w["is_anomaly"])
        sustained = self._sustained_severity(window)
        alarm = self.current_alarm(asset_id, BEARING)
        score, anomalous, sev = result["score"], bool(result["is_anomaly"]), result.get("severity")
        out: List[Dict] = []
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                if alarm is None:
                    if n_anom >= self.k and sustained:
                        alarm_id = f"alm_{uuid.uuid4().hex[:12]}"
                        first = next(w for w in window if w["is_anomaly"])
                        conn.execute(
                            """INSERT INTO alarms (id, asset_id, alarm_type, state, severity, max_severity,
                                   model_name, model_version, opened_at, first_recording_id, first_measurement_ts,
                                   last_recording_id, last_measurement_ts, n_observations, n_detections,
                                   consecutive_normals, peak_score)
                               VALUES (?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (alarm_id, asset_id, BEARING, sustained, sustained, result["model_name"],
                             result["model_version"], utc_now_iso(), first["recording_id"], first["original_timestamp"],
                             recording_id, ts, len(window), n_anom, 0 if anomalous else 1,
                             max(w["anomaly_score"] for w in window)))
                        for w in window:  # the evidence that opened the alarm
                            self._observe(conn, alarm_id, w["recording_id"], w["original_timestamp"],
                                          w["anomaly_score"], bool(w["is_anomaly"]), w["severity"])
                        self._event(conn, alarm_id, "OPENED", None, "OPEN", sustained, "SYSTEM", recording_id,
                                    f"{n_anom} of last {len(window)} valid recordings anomalous")
                        out.append({"alarm_id": alarm_id, "transition": "OPENED", "severity": sustained})
                    return out

                aid, state = alarm["id"], alarm["state"]
                self._observe(conn, aid, recording_id, ts, score, anomalous, sev)
                consec = 0 if anomalous else alarm["consecutive_normals"] + 1
                conn.execute(
                    """UPDATE alarms SET n_observations = n_observations + 1, n_detections = n_detections + ?,
                           consecutive_normals = ?, last_recording_id = ?, last_measurement_ts = ?,
                           peak_score = MAX(COALESCE(peak_score, ?), ?) WHERE id = ?""",
                    (int(anomalous), consec, recording_id, ts, score, score, aid))

                if state in ("OPEN", "ACKNOWLEDGED"):
                    if sustained and RANK[sustained] > RANK[alarm["severity"]]:
                        conn.execute(
                            """UPDATE alarms SET state = 'OPEN', severity = ?, max_severity = ?,
                                   acknowledged_by = NULL, acknowledged_at = NULL WHERE id = ?""",
                            (sustained, sustained, aid))
                        self._event(conn, aid, "ESCALATED", state, "OPEN", sustained, "SYSTEM", recording_id,
                                    f"severity {alarm['severity']} -> {sustained}; re-acknowledgement required")
                        out.append({"alarm_id": aid, "transition": "ESCALATED", "severity": sustained})
                    elif consec >= self.clear_n:
                        conn.execute("UPDATE alarms SET state = 'RESOLVED', resolved_at = ? WHERE id = ?",
                                     (utc_now_iso(), aid))
                        self._event(conn, aid, "RESOLVED", state, "RESOLVED", alarm["severity"], "SYSTEM",
                                    recording_id, f"{consec} consecutive valid normal recordings")
                        out.append({"alarm_id": aid, "transition": "RESOLVED", "severity": alarm["severity"]})
                elif state == "RESOLVED" and n_anom >= self.k and sustained:
                    new_sev = sustained if RANK[sustained] > RANK[alarm["max_severity"]] else alarm["max_severity"]
                    conn.execute(
                        """UPDATE alarms SET state = 'OPEN', severity = ?, max_severity = ?, consecutive_normals = 0,
                               reopen_count = reopen_count + 1, resolved_at = NULL,
                               acknowledged_by = NULL, acknowledged_at = NULL WHERE id = ?""",
                        (new_sev, new_sev, aid))
                    self._event(conn, aid, "REOPENED", "RESOLVED", "OPEN", new_sev, "SYSTEM", recording_id,
                                f"{n_anom} of last {len(window)} valid recordings anomalous after resolution")
                    out.append({"alarm_id": aid, "transition": "REOPENED", "severity": new_sev})
        finally:
            conn.close()
        return out

    def _observe_sensor(self, asset_id, recording_id, ts, valid) -> List[Dict]:
        need = max(self.sensor_open_n, self.sensor_clear_n)
        recent = self.db.query(
            "SELECT id, validation_status FROM recordings WHERE machine_id = ? ORDER BY processed_at DESC LIMIT ?",
            (asset_id, need))
        statuses = [r["validation_status"] for r in recent]
        alarm = self.current_alarm(asset_id, SENSOR)
        out: List[Dict] = []
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                if alarm is None:
                    if len(statuses) >= self.sensor_open_n and all(s != "VALID" for s in statuses[:self.sensor_open_n]):
                        aid = f"alm_{uuid.uuid4().hex[:12]}"
                        conn.execute(
                            """INSERT INTO alarms (id, asset_id, alarm_type, state, severity, max_severity, opened_at,
                                   first_recording_id, first_measurement_ts, last_recording_id, last_measurement_ts,
                                   n_observations, n_detections)
                               VALUES (?, ?, ?, 'OPEN', 'MEDIUM', 'MEDIUM', ?, ?, ?, ?, ?, ?, ?)""",
                            (aid, asset_id, SENSOR, utc_now_iso(), recent[self.sensor_open_n - 1]["id"], ts,
                             recording_id, ts, self.sensor_open_n, self.sensor_open_n))
                        self._event(conn, aid, "OPENED", None, "OPEN", "MEDIUM", "SYSTEM", recording_id,
                                    f"{self.sensor_open_n} consecutive invalid recordings")
                        out.append({"alarm_id": aid, "transition": "OPENED", "severity": "MEDIUM", "alarm_type": SENSOR})
                    return out
                aid, state = alarm["id"], alarm["state"]
                self._observe(conn, aid, recording_id, ts, None, not valid, None)
                conn.execute("UPDATE alarms SET n_observations = n_observations + 1, n_detections = n_detections + ?, "
                             "last_recording_id = ?, last_measurement_ts = ? WHERE id = ?",
                             (int(not valid), recording_id, ts, aid))
                clear = len(statuses) >= self.sensor_clear_n and all(s == "VALID" for s in statuses[:self.sensor_clear_n])
                if state in ("OPEN", "ACKNOWLEDGED") and clear:
                    conn.execute("UPDATE alarms SET state = 'RESOLVED', resolved_at = ? WHERE id = ?", (utc_now_iso(), aid))
                    self._event(conn, aid, "RESOLVED", state, "RESOLVED", "MEDIUM", "SYSTEM", recording_id,
                                f"{self.sensor_clear_n} consecutive valid recordings")
                    out.append({"alarm_id": aid, "transition": "RESOLVED", "alarm_type": SENSOR})
                elif state == "RESOLVED" and not valid:
                    conn.execute("UPDATE alarms SET state = 'OPEN', reopen_count = reopen_count + 1, resolved_at = NULL, "
                                 "acknowledged_by = NULL, acknowledged_at = NULL WHERE id = ?", (aid,))
                    self._event(conn, aid, "REOPENED", "RESOLVED", "OPEN", "MEDIUM", "SYSTEM", recording_id,
                                "invalid recording after resolution")
                    out.append({"alarm_id": aid, "transition": "REOPENED", "alarm_type": SENSOR})
        finally:
            conn.close()
        return out

    # ------------------------------------------------------------ human actions
    def acknowledge(self, alarm_id: str, actor: str, comment: Optional[str] = None) -> None:
        if not actor or not actor.strip():
            raise AlarmError("Acknowledgement requires a reviewer identity")
        alarm = self.get_alarm(alarm_id)
        if alarm is None:
            raise AlarmError(f"Unknown alarm {alarm_id}")
        if alarm["state"] == "CLOSED":
            raise AlarmError("Alarm is closed")
        if alarm["acknowledged_at"]:
            raise AlarmError(f"Alarm already acknowledged by {alarm['acknowledged_by']}")
        new_state = "ACKNOWLEDGED" if alarm["state"] == "OPEN" else alarm["state"]
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                conn.execute("UPDATE alarms SET state = ?, acknowledged_by = ?, acknowledged_at = ? WHERE id = ?",
                             (new_state, actor.strip(), utc_now_iso(), alarm_id))
                self._event(conn, alarm_id, "ACKNOWLEDGED", alarm["state"], new_state, alarm["severity"],
                            actor.strip(), None, comment)
        finally:
            conn.close()

    def close(self, alarm_id: str, actor: str, comment: str) -> None:
        if not actor or not actor.strip():
            raise AlarmError("Closure requires a reviewer identity")
        if not comment or len(comment.strip()) < 10:
            raise AlarmError("Closure requires a justification comment (>= 10 characters)")
        alarm = self.get_alarm(alarm_id)
        if alarm is None:
            raise AlarmError(f"Unknown alarm {alarm_id}")
        if alarm["state"] != "RESOLVED":
            raise AlarmError(f"Only RESOLVED alarms can be closed (alarm is {alarm['state']}); "
                             f"the condition must first clear for {self.clear_n} consecutive valid recordings")
        if not alarm["acknowledged_at"]:
            raise AlarmError("Alarm must be acknowledged before it can be closed")
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                conn.execute("UPDATE alarms SET state = 'CLOSED', closed_by = ?, closed_at = ? WHERE id = ?",
                             (actor.strip(), utc_now_iso(), alarm_id))
                self._event(conn, alarm_id, "CLOSED", "RESOLVED", "CLOSED", alarm["severity"], actor.strip(), None, comment)
        finally:
            conn.close()
