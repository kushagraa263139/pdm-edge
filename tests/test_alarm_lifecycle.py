"""Alarm lifecycle: grouping, no duplicates, escalation, resolution (not on one normal), reopen, close."""

import pytest
from database.repository import DatabaseRepository
from edge.alarm_manager import AlarmError, AlarmManager, BEARING, SENSOR


@pytest.fixture
def env(tmp_path):
    db = DatabaseRepository(db_path=tmp_path / "a.db")
    return db, AlarmManager(db, k=2, n=3, clear_n=5, sensor_open_n=3, sensor_clear_n=3)


class Feed:
    def __init__(self, db, am):
        self.db, self.am, self.i = db, am, 0

    def push(self, score=None, valid=True, threshold=1.0):
        rid = f"r{self.i:03d}"; ts = f"2022-01-01T00:{self.i // 60:02d}:{self.i % 60:02d}"; self.i += 1
        self.db.save_recording({"recording_id": rid, "timestamp": ts, "rpm": 1100.0})
        self.db.set_validation_status(rid, "VALID" if valid else "VALIDATION_ERROR")
        res = None
        if valid:
            anom = score > threshold
            sev = None if not anom else ("HIGH" if score > 2.5 else "MEDIUM" if score > 1.5 else "LOW")
            res = {"model_name": "M", "model_version": "1", "score": score, "threshold": threshold,
                   "is_anomaly": anom, "severity": sev, "details": {}}
            self.db.save_inference(rid, res)
        return [t["transition"] for t in self.am.observe("PUMP_01", rid, ts, res, valid)]


def test_single_detection_does_not_open(env):
    f = Feed(*env)
    assert f.push(0.5) == [] and f.push(1.2) == [] and f.push(0.5) == []
    assert env[1].current_alarm("PUMP_01", BEARING) is None


def test_repeated_detections_form_one_alarm(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); assert f.push(1.3) == ["OPENED"]
    for _ in range(10):
        f.push(1.2)
    alarms = am.list_alarms()
    assert len(alarms) == 1                                   # no duplicate alarms for the episode
    a = alarms[0]
    assert a["n_detections"] == 12 and a["n_observations"] == 12
    assert len(am.observations(a["id"])) == 12                # full recording-level history kept


def test_one_normal_does_not_resolve(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    for _ in range(4):
        assert f.push(0.2) == []
    assert am.current_alarm("PUMP_01", BEARING)["state"] == "OPEN"
    assert f.push(0.2) == ["RESOLVED"]                        # 5th consecutive normal


def test_anomaly_interrupting_normals_resets_clear_counter(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    for _ in range(4): f.push(0.2)
    f.push(1.2)
    for _ in range(4): assert f.push(0.2) == []
    assert am.current_alarm("PUMP_01", BEARING)["state"] == "OPEN"


def test_escalation_requires_reack(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    aid = am.current_alarm("PUMP_01", BEARING)["id"]
    am.acknowledge(aid, "Eng. A")
    assert am.get_alarm(aid)["state"] == "ACKNOWLEDGED"
    f.push(3.0); assert f.push(3.0) == ["ESCALATED"]
    a = am.get_alarm(aid)
    assert a["state"] == "OPEN" and a["severity"] == "HIGH" and a["acknowledged_by"] is None
    f.push(1.2); f.push(1.2)
    assert am.get_alarm(aid)["severity"] == "HIGH"            # never lowered automatically


def test_reopen_same_alarm_after_resolution(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    for _ in range(5): f.push(0.2)
    aid = am.current_alarm("PUMP_01", BEARING)["id"]
    f.push(1.2); assert f.push(1.2) == ["REOPENED"]
    assert am.current_alarm("PUMP_01", BEARING)["id"] == aid and am.get_alarm(aid)["reopen_count"] == 1
    assert len(am.list_alarms()) == 1


def test_close_rules(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    aid = am.current_alarm("PUMP_01", BEARING)["id"]
    with pytest.raises(AlarmError):
        am.close(aid, "Eng. A", "bearing replaced, verified")   # not resolved
    for _ in range(5): f.push(0.2)
    with pytest.raises(AlarmError):
        am.close(aid, "Eng. A", "bearing replaced, verified")   # not acknowledged
    am.acknowledge(aid, "Eng. A")
    with pytest.raises(AlarmError):
        am.close(aid, "Eng. A", "ok")                           # justification too short
    am.close(aid, "Eng. A", "bearing replaced, verified by vibration survey")
    assert am.get_alarm(aid)["state"] == "CLOSED"
    events = [e["event_type"] for e in am.events(aid)]
    assert events == ["OPENED", "RESOLVED", "ACKNOWLEDGED", "CLOSED"]
    f.push(1.2); f.push(1.2)                                    # new episode after closure -> new alarm
    assert len(am.list_alarms()) == 2


def test_invalid_recordings_do_not_count_and_raise_sensor_alarm(env):
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    for _ in range(4): f.push(0.2)
    f.push(valid=False); f.push(valid=False)
    t = f.push(valid=False)
    assert "OPENED" in t and am.current_alarm("PUMP_01", SENSOR) is not None
    assert am.current_alarm("PUMP_01", BEARING)["state"] == "OPEN"     # invalid data never clears a bearing alarm
    assert f.push(0.2) == ["RESOLVED"]                                  # 5th VALID normal clears the bearing alarm
    f.push(0.2); assert f.push(0.2) == ["RESOLVED"]                     # 3 valid clear the sensor alarm


def test_alarm_logs_are_append_only(env):
    import sqlite3
    from database.connection import get_db_connection
    db, am = env; f = Feed(db, am)
    f.push(1.2); f.push(1.2)
    conn = get_db_connection(db.db_path)
    for table in ("alarm_events", "alarm_observations"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(f"DELETE FROM {table}")
    conn.close()
