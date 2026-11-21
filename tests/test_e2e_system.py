"""
End-to-end system test (scratch database, real OPC UA, real API, background agent worker).

Replays the full SCA Case 4 test record through simulator -> OPC UA -> edge -> primary + shadow
-> alarms -> agent, then drives every human workflow through the HTTP API exactly as the
dashboard does, injects failures, and finally restarts the application on the same database.
"""

import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from server.api import create_app

ENV, IF = "OrderEnvelopeHealthModel", "IsolationForest"
EP = "opc.tcp://127.0.0.1:4890/freeopcua/e2e/"


def wait(pred, timeout=240.0, every=0.2, what="condition"):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return
        time.sleep(every)
    raise AssertionError(f"timed out waiting for {what}")


def step(c, rt):
    pub = c.post("/api/runtime/step")
    assert pub.status_code == 200, pub.text
    rid = pub.json()["recording_id"]
    wait(lambda: rt.latest and rt.latest["recording_id"] == rid, 90, what=f"processing of {rid}")
    rt.dispatcher.drain(60)
    return rt.latest


def bearing(c):
    return [a for a in c.get("/api/alarms").json() if a["alarm_type"] == "BEARING_CONDITION"]


def sensor(c):
    return [a for a in c.get("/api/alarms").json() if a["alarm_type"] == "SENSOR_DATA_QUALITY"]


@pytest.mark.timeout(900) if hasattr(pytest.mark, "timeout") else (lambda f: f)
def test_end_to_end_system(tmp_path):
    db_path = tmp_path / "e2e.db"
    assert db_path.resolve() != settings.DATABASE_PATH.resolve()
    app = create_app(db_path=db_path, opcua_endpoint=EP, autostart=False)
    with TestClient(app) as c:
        rt = app.state.rt
        h = c.get("/api/health").json()
        assert h["ok"] and h["opcua_connected"]                                   # 1-2: simulator + OPC UA up

        # ---- dashboard is served by the same process (the SSE stream is tested against a real
        #      uvicorn server in test_live_stream.py; TestClient buffers infinite streams)
        assert c.get("/").status_code == 200 and "PdM Edge" in c.get("/").text

        # ---- full historical replay
        assert c.post("/api/runtime/config", json={"mode": "chronological", "interval_s": 0.2}).status_code == 200
        c.post("/api/runtime/start")
        wait(lambda: c.get("/api/runtime").json()["replay"]["finished"], 400, 1.0, "end of replay")
        wait(lambda: rt.processed >= 107, 60, what="all recordings processed")
        rt.dispatcher.drain(120)
        st = c.get("/api/runtime").json()
        assert st["replay"]["running"] is False and st["edge"]["processed"] == 107 and st["edge"]["invalid"] == 0
        assert st["errors_recent"] == []

        db = rt.db
        # 4: no ground truth anywhere in the live path
        assert db.query("SELECT COUNT(*) n FROM recordings WHERE ground_truth_label IS NOT NULL")[0]["n"] == 0
        # 5/7: both models scored every recording; shadow stored separately
        roles = db.query("SELECT role, model_name, COUNT(*) n FROM inferences GROUP BY role, model_name")
        assert {(r["role"], r["model_name"], r["n"]) for r in roles} == {("PRIMARY", ENV, 107), ("SHADOW", IF, 107)}
        # frozen evaluation consistency: live scores == frozen protocol scores for all 107 recordings
        trace = {t["recording_id"]: t for t in json.loads((settings.OUTPUTS_DIR / "v2" / "sca_trace.json").read_text())}
        live = {r["recording_id"]: r for r in db.query("SELECT recording_id, model_name, anomaly_score FROM inferences")
                if r["model_name"] == ENV}
        assert len(live) == 107
        assert max(abs(live[k]["anomaly_score"] - trace[k]["v2a_score"]) for k in live) <= 6e-4
        # 6: the envelope model drives alarms -> one bearing alarm at the fault onset
        b = bearing(c)
        assert len(b) == 1 and b[0]["model_name"] == ENV and b[0]["first_recording_id"] == "test_088"
        assert b[0]["max_severity"] == "HIGH" and b[0]["state"] == "OPEN"
        alarm_id = b[0]["id"]
        ev_types = [e["event_type"] for e in c.get(f"/api/alarms/{alarm_id}").json()["events"]]
        assert ev_types[0] == "OPENED" and "ESCALATED" in ev_types
        # 10-12: agent investigated with tools, evidence reflected, severity respected, offline
        runs = c.get("/api/agent/runs").json()
        assert runs and all(r["status"] in ("COMPLETED", "ESCALATED") and r["engine"] == "OFFLINE" and r["n_tools"] >= 10 for r in runs)
        pend = c.get("/api/recommendations?status=PENDING").json()
        assert len(pend) == 1 and pend[0]["priority"] == "HIGH" and pend[0]["evidence"]
        assert c.get("/api/agent/status").json()["llm"]["active_route"] is None                     # 13

        # ---- 8: alarm lifecycle through the API
        r = c.post(f"/api/alarms/{alarm_id}/close", json={"actor": "E2E Engineer A", "comment": "closing an active alarm"})
        assert r.status_code == 409                                                                  # not resolved
        assert c.post(f"/api/alarms/{alarm_id}/acknowledge", json={"actor": "E2E Engineer A"}).json()["state"] == "ACKNOWLEDGED"
        assert c.post(f"/api/alarms/{alarm_id}/acknowledge", json={"actor": "E2E Engineer A"}).status_code == 409

        # 9: invalid sensor data -> data-quality alarm; it never clears the bearing alarm
        c.post("/api/runtime/config", json={"mode": "healthy_only"}); c.post("/api/runtime/reset")
        c.post("/api/runtime/inject", json={"fault_type": "FLATLINE", "count": 3})
        for _ in range(3):
            v = step(c, rt)
            assert not v["valid"] and v["test_injection"] == "FLATLINE"
        assert sensor(c)[0]["state"] == "OPEN" and bearing(c)[0]["state"] == "ACKNOWLEDGED"
        for _ in range(5):                                       # 5 valid normals: resolves both
            assert step(c, rt)["valid"]
        assert sensor(c)[0]["state"] == "RESOLVED" and bearing(c)[0]["state"] == "RESOLVED"
        # reopening: fault-labelled data again -> same alarm reopens (and needs re-ack)
        c.post("/api/runtime/config", json={"mode": "faulty_only"}); c.post("/api/runtime/reset")
        for _ in range(3):
            step(c, rt)
        b = bearing(c)
        assert len(b) == 1 and b[0]["id"] == alarm_id and b[0]["state"] == "OPEN" and b[0]["reopen_count"] == 1
        c.post("/api/runtime/config", json={"mode": "healthy_only"}); c.post("/api/runtime/reset")
        for _ in range(5):
            step(c, rt)
        assert bearing(c)[0]["state"] == "RESOLVED"
        assert c.post(f"/api/alarms/{alarm_id}/close", json={"actor": "E2E Engineer A", "comment": "bearing replaced, verified"}).status_code == 409  # not re-acked
        c.post(f"/api/alarms/{alarm_id}/acknowledge", json={"actor": "E2E Engineer A"})
        assert c.post(f"/api/alarms/{alarm_id}/close", json={"actor": "E2E Engineer A", "comment": "short"}).status_code == 422
        closed = c.post(f"/api/alarms/{alarm_id}/close", json={"actor": "E2E Engineer A", "comment": "Bearing replaced under test WO; verified by survey"})
        assert closed.json()["state"] == "CLOSED"
        assert [e["event_type"] for e in c.get(f"/api/alarms/{alarm_id}").json()["events"]][-1] == "CLOSED"

        # ---- 15: recommendation workflow, revision loop, approvals stored
        rec = c.get("/api/recommendations?status=PENDING").json()[0]
        assert c.post(f"/api/recommendations/{rec['id']}/decision", json={"actor": "E2E Engineer A", "decision": "REQUEST_REVISION"}).status_code == 409
        c.post(f"/api/recommendations/{rec['id']}/decision",
               json={"actor": "E2E Engineer A", "decision": "REQUEST_REVISION", "comments": "Include lubrication condition as an alternative cause"})
        rt.dispatcher.drain(60)
        new = [r for r in c.get("/api/recommendations?status=PENDING").json() if r["parent_id"] == rec["id"]]
        assert len(new) == 1 and new[0]["version"] == rec["version"] + 1 and "lubrication" in " ".join(new[0]["hypotheses"]).lower()
        ok = c.post(f"/api/recommendations/{new[0]['id']}/decision", json={"actor": "E2E Engineer A", "decision": "ACCEPT"})
        assert ok.json()["recommendation"]["status"] == "ACCEPTED"
        assert c.post(f"/api/recommendations/{new[0]['id']}/decision", json={"actor": "E2E Engineer B", "decision": "REJECT"}).status_code == 409
        assert db.query("SELECT COUNT(*) n FROM approvals")[0]["n"] == 2

        # ---- 17: maintenance verification and baseline governance
        m = c.post("/api/maintenance", json={"actor": "E2E Technician", "maintenance_type": "BEARING_REPLACEMENT",
                                             "performed_at": "2021-10-25T00:00:00", "related_alarm_id": alarm_id}).json()
        assert c.post("/api/baselines/propose", json={"actor": "E2E Engineer B", "maintenance_id": m["id"]}).status_code == 409
        assert c.post(f"/api/maintenance/{m['id']}/verify", json={"actor": "E2E Technician"}).status_code == 409     # four-eyes
        assert c.post(f"/api/maintenance/{m['id']}/verify", json={"actor": "E2E Engineer B"}).json()["status"] == "VERIFIED"
        rt.dispatcher.drain(60)
        assert db.query("SELECT status FROM recommendations WHERE id = ?", (new[0]["id"],))[0]["status"] == "COMPLETED"
        prop = c.post("/api/baselines/propose", json={"actor": "E2E Engineer B", "maintenance_id": m["id"]}).json()
        print("E2E baseline proposal:", prop["status"], prop["quality"])
        assert prop["status"] in ("CANDIDATE", "REJECTED_QC") and prop["quality"]["n_recordings"] >= 30
        if prop["status"] == "CANDIDATE":
            assert c.post(f"/api/baselines/{prop['version_id']}/approve", json={"actor": "E2E Engineer B"}).status_code == 409
            act = c.post(f"/api/baselines/{prop['version_id']}/approve", json={"actor": "E2E Engineer C"}).json()
            assert act["id"] == prop["version_id"] and rt.processor.primary.baseline_version == prop["version_id"]
            rb = c.post("/api/baselines/bl_initial_train/rollback", json={"actor": "E2E Engineer C", "reason": "e2e rollback check"})
            assert rb.json()["id"] == "bl_initial_train" and rt.processor.primary.baseline_version == "bl_initial_train"
        else:
            assert c.post(f"/api/baselines/{prop['version_id']}/approve", json={"actor": "E2E Engineer C"}).status_code == 409

        # ---- 18: model rollback and promotion through the gate
        assert c.post("/api/models/rollback", json={"actor": "E2E Engineer C", "name": IF, "reason": "e2e rollback check"}).json()["primary"] == IF
        assert rt.processor.primary.name == IF
        assert c.post("/api/models/promote", json={"actor": "E2E Engineer C", "name": ENV}).json()["primary"] == ENV
        assert rt.processor.primary.name == ENV and [s.name for s in rt.processor.shadows] == [IF]

        # ---- failure scenarios
        # OPC UA outage: server down, edge reconnects and continues
        c.portal.call(rt.simulate_opcua_outage, 1.5)
        wait(lambda: rt.server_up, 20, what="server restart")
        c.post("/api/runtime/config", json={"mode": "chronological"}); c.post("/api/runtime/reset")
        v = step(c, rt)
        assert v["valid"] and rt.client_connected and rt.reconnects >= 1
        # invalid waveforms of every kind are rejected, never scored
        for fault in ("NAN_VALUES", "SHORT_PAYLOAD", "RPM_ZERO"):
            c.post("/api/runtime/inject", json={"fault_type": fault, "count": 1})
            v = step(c, rt)
            assert not v["valid"] and v["validation_status"] in ("VALIDATION_ERROR", "CONTRACT_VIOLATION")
        # model inference failure: isolated, recorded as INFERENCE_ERROR
        real_predict = rt.processor.primary.predict
        rt.processor.primary.predict = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("simulated model crash"))
        v = step(c, rt)
        assert not v["valid"] and v["validation_status"] == "INFERENCE_ERROR"
        rt.processor.primary.predict = real_predict
        # database failure: write fails, runtime survives, nothing half-written
        before = db.query("SELECT COUNT(*) n FROM inferences")[0]["n"]
        real_save = rt.processor.db.save_recording
        rt.processor.db.save_recording = lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O error (simulated)"))
        pub = c.post("/api/runtime/step").json()
        wait(lambda: any("disk I/O" in e["message"] for e in rt.errors), 20, what="db failure to be reported")
        rt.processor.db.save_recording = real_save
        assert db.query("SELECT COUNT(*) n FROM inferences")[0]["n"] == before
        assert step(c, rt)["valid"]                                                     # recovers
        # audit tables cannot be altered
        conn = sqlite3.connect(db_path)
        for t in ("approvals", "alarm_events", "governance_events", "agent_steps", "recommendation_events"):
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute(f"DELETE FROM {t}")
        conn.close()
        snapshot = {
            "alarms": c.get("/api/alarms").json(), "recs": c.get("/api/recommendations").json(),
            "roles": c.get("/api/governance").json()["roles"], "position": c.get("/api/runtime").json()["replay"]["position"],
            "n_events": db.query("SELECT COUNT(*) n FROM governance_events")[0]["n"],
        }

    # ---- 19: restart on the same database: state persists
    app2 = create_app(db_path=db_path, opcua_endpoint=EP, autostart=False)
    with TestClient(app2) as c2:
        assert c2.get("/api/alarms").json() == snapshot["alarms"]
        assert [r["id"] for r in c2.get("/api/recommendations").json()] == [r["id"] for r in snapshot["recs"]]
        assert c2.get("/api/governance").json()["roles"]["primary"] == snapshot["roles"]["primary"] == ENV
        assert c2.get("/api/runtime").json()["replay"]["position"] == snapshot["position"]
        assert app2.state.rt.db.query("SELECT COUNT(*) n FROM governance_events")[0]["n"] == snapshot["n_events"]
        assert app2.state.rt.processor.primary.name == ENV
