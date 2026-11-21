"""Tool-using maintenance agent: tools, evidence, verification, LLM gating, revision, escalation, isolation."""

import json

import pytest

from agent.analysis import analyse
from agent.llm import ExternalLLM
from agent.orchestrator import MaintenanceAgent
from agent.schemas import ApprovalDecision
from agent.tools import AgentTools
from agent.verifier import verify
from config.settings import settings
from database.repository import DatabaseRepository
from dataset.loader import SCADatasetLoader
from edge.edge_processor import EdgeProcessor

TABLES = ("recordings", "inferences", "alarms", "alarm_events", "alarm_observations", "recommendations", "approvals",
          "maintenance_records", "baseline_versions", "governance_events", "anomaly_events")


@pytest.fixture(scope="module")
def recs():
    return {r.recording_id: r for r in SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH).get_test_recordings()}


def tel(r):
    return {"recording_id": r.recording_id, "timestamp": r.timestamp, "rpm": r.rpm, "sampling_rate": r.sampling_rate,
            "raw_data": r.raw_data}


@pytest.fixture
def episode(tmp_path, recs):
    """Envelope-primary pipeline that has processed the SCA fault onset (alarm opened and escalated)."""
    proc = EdgeProcessor(db_repository=DatabaseRepository(db_path=tmp_path / "agent.db"))
    assert proc.primary.name == "OrderEnvelopeHealthModel"
    for i in range(80, 100):
        proc.process_telemetry(tel(recs[f"test_{i:03d}"]))
    alarm = proc.alarms.current_alarm("PUMP_01", "BEARING_CONDITION")
    assert alarm is not None
    return proc, alarm


def counts(db):
    return {t: db.query(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in TABLES}


# --------------------------------------------------------------------------- tools
def test_tools_are_allow_listed_and_read_only(episode):
    proc, alarm = episode
    tools = AgentTools(proc.db)
    before = counts(proc.db)
    ids = [r["recording_id"] for r in tools.call("get_alarm_recordings", alarm_id=alarm["id"])["recordings"]]
    for name, kw in [("get_alarm_context", {"alarm_id": alarm["id"]}), ("get_envelope_evidence", {"recording_ids": ids}),
                     ("compare_models", {"recording_ids": ids}), ("get_score_trend", {"asset_id": "PUMP_01"}),
                     ("get_data_quality", {"asset_id": "PUMP_01"}), ("get_baseline_status", {"asset_id": "PUMP_01"}),
                     ("search_knowledge", {"query": "inner race"}), ("get_knowledge_document", {"doc_id": "inner_race_defect"})]:
        tools.call(name, **kw)
    assert counts(proc.db) == before
    assert all(t["permission"] == "READ" for t in tools.registry.values())
    with pytest.raises(PermissionError):
        tools.call("execute_sql", sql="DELETE FROM alarms")
    with pytest.raises(ValueError):
        proc.db.query("DELETE FROM alarms")


# --------------------------------------------------------------------------- investigation
def test_investigation_evidence_traces_to_tools_and_knowledge(episode):
    proc, alarm = episode
    runs = proc.db.query("SELECT * FROM agent_runs ORDER BY started_at")
    assert runs and all(r["status"] in ("COMPLETED", "ESCALATED") and r["engine"] == "OFFLINE" for r in runs)
    rec = proc.db.query("SELECT * FROM recommendations WHERE status = 'PENDING'")[0]
    steps = proc.db.query("SELECT step_type, name FROM agent_steps WHERE run_id = ? ORDER BY seq", (rec["agent_run_id"],))
    called = {s["name"] for s in steps if s["step_type"] == "TOOL"}
    assert {"get_alarm_context", "get_envelope_evidence", "compare_models", "search_knowledge"} <= called
    assert [s["step_type"] for s in steps][0] == "TRIGGER" and "VERIFY" in [s["step_type"] for s in steps]
    evidence = json.loads(rec["evidence_json"])
    assert evidence and all(e["source_tool"] in called for e in evidence)
    assert any("BPFI" in e["statement"] for e in evidence)
    steps_txt = json.loads(rec["inspection_steps_json"])
    assert any("[KB: inner_race_defect" in s for s in steps_txt)
    assert not any("cage" in s.lower() for s in steps_txt)          # unrelated fault-mode docs are not mixed in
    rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
    a = proc.alarms.get_alarm(alarm["id"])
    assert rank[rec["priority"]] >= rank[a["severity"]]              # never below alarm severity
    old = proc.db.query("SELECT status FROM recommendations WHERE id != ?", (rec["id"],))
    assert all(o["status"] == "SUPERSEDED" for o in old)             # one live recommendation per alarm


def test_agent_never_takes_human_actions(episode):
    proc, alarm = episode
    actors = {e["actor"] for e in proc.db.query("SELECT actor FROM alarm_events")}
    assert actors <= {"SYSTEM"}
    assert proc.db.query("SELECT COUNT(*) n FROM approvals")[0]["n"] == 0
    assert proc.alarms.get_alarm(alarm["id"])["acknowledged_by"] is None


# --------------------------------------------------------------------------- verifier
def test_verifier_catches_bad_drafts():
    bundle = {"tools": {"x": {"score": 5.493}}}
    good = {"recommended_priority": "HIGH", "evidence": [{"statement": "score 5.493", "source_tool": "get_alarm_context"}],
            "hypotheses": ["HYPOTHESIS (not confirmed): inner race"], "suggested_inspection_steps": ["inspect"]}
    assert verify(good, "MEDIUM", {"get_alarm_context"}, bundle) == []
    assert any("below alarm severity" in v for v in verify({**good, "recommended_priority": "LOW"}, "MEDIUM", {"get_alarm_context"}, bundle))
    assert any("not present" in v for v in verify({**good, "evidence": [{"statement": "score 9.871", "source_tool": "get_alarm_context"}]},
                                                  "MEDIUM", {"get_alarm_context"}, bundle))
    assert any("not called" in v for v in verify(good, "MEDIUM", set(), bundle))
    assert any("confirmed" in v for v in verify({**good, "hypotheses": ["Confirmed inner race spall"]}, "MEDIUM", {"get_alarm_context"}, bundle))


# --------------------------------------------------------------------------- LLM gating
def test_external_llm_requires_flag_provider_and_key(monkeypatch):
    from config import settings as s
    llm = ExternalLLM()
    monkeypatch.setattr(llm, "gemini_key", "a-real-looking-key")
    for enabled, provider, expect in [(False, "gemini", None), (True, "auto", None), (True, "offline", None), (True, "gemini", "gemini")]:
        llm.enabled, llm.provider = enabled, provider
        assert llm.route() == expect
    llm.gemini_key = ""
    assert llm.route() is None                                       # enabled + provider but no key -> offline
    assert ExternalLLM().enabled is False or s.EXTERNAL_LLM_ENABLED  # default config is offline


class FakeLLM(ExternalLLM):
    def __init__(self, draft):
        super().__init__()
        self._draft, self.calls = draft, 0
        self.enabled, self.provider, self.gemini_key = True, "gemini", "fake-key-123"

    def draft(self, bundle):  # no network
        self.calls += 1
        return self._draft


def _rerun(proc, alarm, llm):
    agent = MaintenanceAgent(proc.db, llm=llm)
    return agent.handle(trigger="ESCALATED", alarm_id=alarm["id"])


def test_bad_llm_draft_is_rejected_and_replaced_offline(episode):
    proc, alarm = episode
    bad = {"recommended_priority": "LOW", "summary": "x", "hypotheses": ["Confirmed inner race spall"],
           "evidence": [{"statement": "RMS was 99.99", "source_tool": "made_up_tool"}],
           "suggested_inspection_steps": ["x"], "uncertainty_and_limitations": "x"}
    llm = FakeLLM(bad)
    res = _rerun(proc, alarm, llm)
    assert llm.calls == 1 and res["status"] in ("COMPLETED", "ESCALATED")
    rec = proc.db.query("SELECT source FROM recommendations WHERE id = ?", (res["recommendation_id"],))[0]
    assert rec["source"] == "OFFLINE_AGENT"
    steps = proc.db.query("SELECT step_type, ok, summary FROM agent_steps WHERE run_id = ?", (res["run_id"],))
    assert any(s["step_type"] == "VERIFY" and not s["ok"] for s in steps)
    assert any(s["step_type"] == "REVISE" and "offline" in s["summary"].lower() for s in steps)


def test_valid_llm_draft_uses_same_schema(episode):
    proc, alarm = episode
    sev = proc.alarms.get_alarm(alarm["id"])["severity"]
    good = {"recommended_priority": sev, "summary": "LLM summary",
            "evidence": [{"statement": "Inner-race order dominates the envelope evidence.", "source_tool": "get_envelope_evidence"}],
            "hypotheses": ["HYPOTHESIS (not confirmed): developing inner race defect."],
            "suggested_inspection_steps": ["Handheld envelope measurement at the housing."],
            "uncertainty_and_limitations": "Single episode.", "requires_immediate_shutdown": False}
    res = _rerun(proc, alarm, FakeLLM(good))
    rec = proc.db.query("SELECT source, priority FROM recommendations WHERE id = ?", (res["recommendation_id"],))[0]
    assert rec["source"] == "AI_AGENT_GEMINI" and rec["priority"] == sev


# --------------------------------------------------------------------------- revision, escalation, workflow
def test_revision_request_produces_new_version_using_feedback(episode):
    proc, alarm = episode
    rec = proc.db.query("SELECT id, version, event_id FROM recommendations WHERE status = 'PENDING'")[0]
    proc.db.save_approval(ApprovalDecision(recommendation_id=rec["id"], decision="REQUEST_REVISION", reviewer="Test Engineer",
                                           comments="Include lubrication condition as an alternative cause"))
    res = proc.dispatcher.submit(trigger="REVISION_REQUESTED", alarm_id=alarm["id"], event_id=rec["event_id"],
                                 parent_recommendation_id=rec["id"])
    new = proc.db.query("SELECT * FROM recommendations WHERE id = ?", (res["recommendation_id"],))[0]
    assert new["version"] == rec["version"] + 1 and new["parent_id"] == rec["id"] and new["status"] == "PENDING"
    assert proc.db.query("SELECT status FROM recommendations WHERE id = ?", (rec["id"],))[0]["status"] == "SUPERSEDED"
    hyp = " ".join(json.loads(new["hypotheses_json"]))
    assert "lubrication" in hyp.lower()
    assert any("lubrication_issues" in s for s in json.loads(new["inspection_steps_json"]))
    tools = [s["name"] for s in proc.db.query("SELECT name FROM agent_steps WHERE run_id = ? AND step_type = 'TOOL'", (res["run_id"],))]
    assert "get_knowledge_document" in tools


def test_escalation_rules():
    def ev(consistency, sev="HIGH", invalid=0.0, n_anom=6, stale=False):
        return {
            "get_alarm_context": {"alarm": {"id": "a", "severity": sev, "state": "OPEN", "reopen_count": 0}},
            "get_alarm_recordings": {"n": 8, "n_anomalous": n_anom, "recordings": []},
            "get_envelope_evidence": {"available": True, "dominant_attribution": "BPFI", "attribution_consistency": consistency,
                                      "attribution_counts": {"BPFI": n_anom}, "n_anomalous": n_anom, "mean_health_indicators": {"BPFI": 6.0}},
            "compare_models": {"n_compared": 0},
            "get_score_trend": {"direction": "RISING", "n": 10, "slope_per_recording": 0.3, "latest_score": 8.0, "latest_over_threshold": 2.1},
            "get_data_quality": {"invalid_fraction": invalid, "n_recent": 30, "open_sensor_alarms": [{"id": "s"}] if invalid else []},
            "get_baseline_status": {"active": {"id": "b", "n_recordings": 122}, "possibly_stale": stale},
            "get_alarm_history": {"previous_bearing_alarms": []},
            "get_recommendation_history": {"recommendations": [], "decisions": []},
        }
    strong = analyse(ev(1.0))
    assert strong["confidence"] == "HIGH" and not strong["escalate"]
    weak = analyse(ev(0.5, invalid=0.3, stale=True))
    assert weak["confidence"] == "LOW" and weak["escalate"] and weak["contradictions"]
    early = analyse(ev(1.0, n_anom=2))
    assert early["confidence"] == "MEDIUM" and early["escalate"]   # HIGH severity without high confidence


def test_agent_failure_is_isolated(episode, monkeypatch):
    proc, alarm = episode
    agent = proc.dispatcher.agent

    def boom(name, **kw):
        raise RuntimeError("simulated tool outage")
    monkeypatch.setattr(agent.tools, "call", boom)
    res = agent.handle(trigger="ESCALATED", alarm_id=alarm["id"])
    assert res["status"] == "FAILED"
    run = proc.db.query("SELECT status, error FROM agent_runs WHERE id = ?", (res["run_id"],))[0]
    assert run["status"] == "FAILED" and "simulated tool outage" in run["error"]
    assert proc.alarms.get_alarm(alarm["id"])["state"] in ("OPEN", "ACKNOWLEDGED")   # alarm untouched


def test_verified_maintenance_completes_accepted_recommendation(episode):
    proc, alarm = episode
    rec = proc.db.query("SELECT id FROM recommendations WHERE status = 'PENDING'")[0]
    proc.db.save_approval(ApprovalDecision(recommendation_id=rec["id"], decision="ACCEPT", reviewer="Test Engineer"))
    bm = proc.registry.baselines
    mid = bm.record_maintenance("BEARING_REPLACEMENT", "2022-01-25T00:00:00", "Tech A", related_alarm_id=alarm["id"])
    bm.verify_maintenance(mid, "Eng B")
    res = proc.dispatcher.submit(trigger="MAINTENANCE_VERIFIED", maintenance_id=mid)
    assert res["status"] == "COMPLETED"
    assert proc.db.query("SELECT status FROM recommendations WHERE id = ?", (rec["id"],))[0]["status"] == "COMPLETED"
    ev = proc.db.query("SELECT event_type, actor FROM recommendation_events WHERE recommendation_id = ? ORDER BY id", (rec["id"],))
    assert [e["event_type"] for e in ev][-1] == "WORKFLOW_COMPLETED"
