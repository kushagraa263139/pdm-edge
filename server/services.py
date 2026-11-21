"""
Application services: the only place where API requests change state.
Every write goes through the authoritative component (AlarmManager, BaselineManager,
ModelRegistry, repository approval log) so its rules and audit trail always apply.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from agent.knowledge import KnowledgeBase
from agent.llm import ExternalLLM
from agent.schemas import ApprovalDecision
from agent.tools import AgentTools
from config.settings import settings
from database.repository import DatabaseRepository
from server.runtime import Runtime

V2_DIR = settings.OUTPUTS_DIR / "v2"
VALIDATION_REPORT = V2_DIR / "pipeline_validation.json"


def _j(s: Optional[str]):
    return json.loads(s) if s else None


class Services:
    def __init__(self, db: DatabaseRepository, runtime: Runtime):
        self.db, self.rt = db, runtime
        self.alarms = runtime.processor.alarms
        self.registry = runtime.processor.registry
        self.baselines = self.registry.baselines
        self.kb = KnowledgeBase()

    # ------------------------------------------------------------ reads
    def overview(self) -> Dict:
        latest = self.db.query(
            """SELECT i.recording_id, i.anomaly_score, i.threshold, i.is_anomaly, i.severity, i.model_name, i.details_json,
                      r.original_timestamp, r.processed_at, r.rpm FROM inferences i JOIN recordings r ON r.id = i.recording_id
               WHERE i.role = 'PRIMARY' ORDER BY r.processed_at DESC LIMIT 1""")
        alarms = self.db.query("SELECT state, alarm_type, severity, COUNT(*) n FROM alarms GROUP BY state, alarm_type, severity")
        escalations = self.db.query("SELECT COUNT(*) n FROM alarm_events WHERE event_type = 'ESCALATED'")[0]["n"]
        recent = self.db.query(
            """SELECT i.recording_id, r.original_timestamp, r.processed_at, i.anomaly_score, i.threshold, i.severity, i.details_json
               FROM inferences i JOIN recordings r ON r.id = i.recording_id
               WHERE i.role = 'PRIMARY' AND i.is_anomaly = 1 ORDER BY r.processed_at DESC LIMIT 8""")
        for r in recent:
            d = _j(r.pop("details_json")) or {}
            r["attribution"] = d.get("attribution")
        pending = self.db.query("SELECT COUNT(*) n FROM recommendations WHERE status IN ('PENDING','REVISION_REQUESTED')")[0]["n"]
        review = self.db.query("SELECT COUNT(*) n FROM recommendations WHERE status = 'PENDING' AND requires_engineer_review = 1")[0]["n"]
        counts = self.db.query("""SELECT COUNT(*) n, SUM(CASE WHEN validation_status = 'VALID' THEN 1 ELSE 0 END) valid
                                  FROM recordings""")[0]
        lt = latest[0] if latest else None
        if lt:
            lt["details"] = _j(lt.pop("details_json"))
        return {"asset": {"id": settings.MACHINE_ID, "name": settings.ASSET_NAME, "component": settings.COMPONENT_NAME},
                "latest": lt, "alarm_counts": alarms, "escalation_events": escalations, "recent_detections": recent,
                "recommendations_pending": pending, "recommendations_needing_review": review,
                "recordings": counts, "roles": self.registry.roles(), "runtime": self.rt.status(),
                "active_alarms": self.alarms.list_alarms(include_closed=False)}

    def telemetry_history(self, limit: int = 300) -> List[Dict]:
        rows = self.db.query(
            """SELECT r.id recording_id, r.original_timestamp, r.processed_at, r.rpm, r.validation_status,
                      f.rms, f.kurtosis, f.crest_factor, f.peak_to_peak
               FROM recordings r LEFT JOIN features f ON f.recording_id = r.id
               ORDER BY r.processed_at DESC LIMIT ?""", (limit,))
        rows.reverse()
        ids = [r["recording_id"] for r in rows]
        if not ids:
            return []
        inf = self.db.query(f"SELECT recording_id, role, model_name, anomaly_score, threshold, is_anomaly, severity, details_json "
                            f"FROM inferences WHERE recording_id IN ({','.join('?' * len(ids))})", tuple(ids))
        by: Dict[str, Dict] = {}
        for i in inf:
            d = _j(i["details_json"]) or {}
            by.setdefault(i["recording_id"], {})[i["role"].lower()] = {
                "model": i["model_name"], "score": i["anomaly_score"], "threshold": i["threshold"],
                "is_anomaly": bool(i["is_anomaly"]), "severity": i["severity"],
                "health_indicators": d.get("health_indicators"), "attribution": d.get("attribution")}
        for r in rows:
            r.update(by.get(r["recording_id"], {}))
        return rows

    def models(self) -> Dict:
        primary, shadows = self.rt.processor.primary, self.rt.processor.shadows
        def eng(e):
            return {"name": e.name, "version": e.version, "contract_version": e.contract_version, "threshold": e.threshold,
                    "baseline_version": getattr(e, "baseline_version", None), "score_direction": "higher_is_more_anomalous"}
        live = self.db.query(
            """SELECT p.recording_id, p.is_anomaly pa, s.is_anomaly sa FROM inferences p JOIN inferences s
               ON s.recording_id = p.recording_id AND s.role = 'SHADOW' WHERE p.role = 'PRIMARY'""")
        agree = {"n": len(live), "both_anomalous": sum(1 for r in live if r["pa"] and r["sa"]),
                 "primary_only": sum(1 for r in live if r["pa"] and not r["sa"]),
                 "shadow_only": sum(1 for r in live if r["sa"] and not r["pa"]),
                 "both_normal": sum(1 for r in live if not r["pa"] and not r["sa"])}
        evaluation = json.loads((V2_DIR / "sca_evaluation.json").read_text(encoding="utf-8")) if (V2_DIR / "sca_evaluation.json").exists() else None
        validation = json.loads(VALIDATION_REPORT.read_text(encoding="utf-8")) if VALIDATION_REPORT.exists() else None
        return {"primary": eng(primary), "shadows": [eng(s) for s in shadows], "roles": self.registry.roles(),
                "registry_history": [{**h, "details": _j(h.pop("details_json"))} for h in self.registry.history()],
                "live_agreement": agree, "frozen_evaluation": evaluation,
                "validation_report": {k: validation[k] for k in ("passed", "summary", "checks", "parity", "candidate",
                                                                 "shadow_agreement_per_recording", "note")} if validation else None}

    def alarm_detail(self, alarm_id: str) -> Dict:
        a = self.alarms.get_alarm(alarm_id)
        if a is None:
            raise KeyError(alarm_id)
        recs = self.db.query("SELECT id, version, status, priority, confidence, requires_engineer_review, created_at, source "
                             "FROM recommendations WHERE alarm_id = ? ORDER BY created_at DESC", (alarm_id,))
        runs = self.db.query("SELECT id, trigger, engine, status, confidence, started_at, finished_at, recommendation_id "
                             "FROM agent_runs WHERE alarm_id = ? ORDER BY started_at DESC", (alarm_id,))
        return {"alarm": a, "events": self.alarms.events(alarm_id), "observations": self.alarms.observations(alarm_id),
                "recommendations": recs, "agent_runs": runs}

    def recommendations(self, status: Optional[str] = None, limit: int = 100) -> List[Dict]:
        where, params = ("WHERE r.status = ?", (status,)) if status else ("", ())
        rows = self.db.query(f"""SELECT r.*, a.severity alarm_severity, a.state alarm_state FROM recommendations r
                                 LEFT JOIN alarms a ON a.id = r.alarm_id {where} ORDER BY r.created_at DESC LIMIT ?""",
                             (*params, limit))
        return [self._rec(r) for r in rows]

    def recommendation_detail(self, rec_id: str) -> Dict:
        rows = self.db.query("SELECT r.*, a.severity alarm_severity, a.state alarm_state FROM recommendations r "
                             "LEFT JOIN alarms a ON a.id = r.alarm_id WHERE r.id = ?", (rec_id,))
        if not rows:
            raise KeyError(rec_id)
        return {"recommendation": self._rec(rows[0]),
                "events": [{**e, "details": _j(e.pop("details_json"))} for e in
                           self.db.query("SELECT * FROM recommendation_events WHERE recommendation_id = ? ORDER BY id", (rec_id,))],
                "approvals": self.db.query("SELECT * FROM approvals WHERE recommendation_id = ? ORDER BY decision_timestamp", (rec_id,))}

    @staticmethod
    def _rec(r: Dict) -> Dict:
        r["inspection_steps"] = _j(r.pop("inspection_steps_json")) or []
        r["hypotheses"] = _j(r.pop("hypotheses_json")) or []
        r["evidence"] = _j(r.pop("evidence_json")) or []
        r["requires_engineer_review"] = bool(r["requires_engineer_review"])
        return r

    def agent_runs(self, limit: int = 100) -> List[Dict]:
        return self.db.query("SELECT r.*, (SELECT COUNT(*) FROM agent_steps s WHERE s.run_id = r.id AND s.step_type = 'TOOL') n_tools "
                             "FROM agent_runs r ORDER BY started_at DESC LIMIT ?", (limit,))

    def agent_run_detail(self, run_id: str) -> Dict:
        run = self.db.query("SELECT * FROM agent_runs WHERE id = ?", (run_id,))
        if not run:
            raise KeyError(run_id)
        steps = self.db.query("SELECT * FROM agent_steps WHERE run_id = ? ORDER BY seq", (run_id,))
        for s in steps:
            s["input"], s["output"] = _j(s.pop("input_json")), _j(s.pop("output_json"))
        return {"run": run[0], "steps": steps}

    def agent_status(self) -> Dict:
        tools = AgentTools(self.db, self.kb).registry
        return {"llm": ExternalLLM().status(), "dispatcher": self.rt.status()["agent"],
                "tools": [{"name": k, "permission": v["permission"], "description": v["description"]} for k, v in tools.items()],
                "knowledge_documents": sorted({c.doc_id: c.title for c in self.kb.chunks}.items()),
                "permitted_autonomous_actions": [
                    "Run read-only investigations with the listed tools",
                    "Create recommendation versions and supersede its own earlier pending versions",
                    "Escalate uncertain or high-severity cases for engineer review",
                    "Add follow-up notes; mark accepted recommendations COMPLETED after verified maintenance"],
                "requires_engineer": [
                    "Acknowledge / close alarms", "Accept / reject recommendations (authorise maintenance work)",
                    "Verify maintenance", "Approve, decline or roll back baselines", "Promote or roll back models"],
                "never": ["Control pumps, motors, PLCs or any actuator", "Lower alarm severity", "Edit audit records"]}

    def governance(self) -> Dict:
        return {"baselines": [{**b, "quality": _j(b.pop("quality_json"))} for b in self.baselines.versions()],
                "maintenance": self.db.query("SELECT * FROM maintenance_records ORDER BY reported_at DESC"),
                "events": [{**e, "details": _j(e.pop("details_json"))} for e in
                           self.db.query("SELECT * FROM governance_events ORDER BY id DESC LIMIT 200")],
                "roles": self.registry.roles(),
                "baseline_policy": {"min_recordings": self.baselines.min_recordings,
                                    "max_oof_false_alarm_rate": self.baselines.max_oof_fa},
                "validation_report_available": VALIDATION_REPORT.exists()}

    def system(self) -> Dict:
        db_ok, integrity, size = True, None, None
        try:
            integrity = self.db.query("SELECT 1 AS ok")[0]["ok"] == 1
            size = Path(self.db.db_path).stat().st_size
        except Exception as e:
            db_ok, integrity = False, str(e)
        tables = {}
        for t in ("recordings", "inferences", "alarms", "alarm_events", "recommendations", "approvals", "agent_runs",
                  "agent_steps", "governance_events", "system_logs"):
            try:
                tables[t] = self.db.query(f"SELECT COUNT(*) n FROM {t}")[0]["n"]
            except Exception:
                tables[t] = None
        logs = []
        try:
            logs = self.db.query("SELECT * FROM system_logs ORDER BY id DESC LIMIT 100")
        except Exception:
            pass
        return {"runtime": self.rt.status(), "database": {"ok": db_ok, "reachable": integrity, "path": str(self.db.db_path),
                                                          "size_bytes": size, "tables": tables},
                "llm": ExternalLLM().status(), "logs": logs}

    # ------------------------------------------------------------ writes (human actions)
    def acknowledge(self, alarm_id: str, actor: str, comment: Optional[str]) -> Dict:
        self.alarms.acknowledge(alarm_id, actor, comment)
        self.rt.bus.publish("alarm", {"alarm_id": alarm_id, "transition": "ACKNOWLEDGED", "actor": actor})
        return self.alarms.get_alarm(alarm_id)

    def close(self, alarm_id: str, actor: str, comment: str) -> Dict:
        self.alarms.close(alarm_id, actor, comment)
        self.rt.bus.publish("alarm", {"alarm_id": alarm_id, "transition": "CLOSED", "actor": actor})
        return self.alarms.get_alarm(alarm_id)

    def decide(self, rec_id: str, actor: str, decision: str, comments: Optional[str]) -> Dict:
        if decision == "REQUEST_REVISION" and not (comments and comments.strip()):
            raise ValueError("A revision request must say what should be revised")
        rec = self.db.query("SELECT alarm_id, event_id FROM recommendations WHERE id = ?", (rec_id,))
        if not rec:
            raise KeyError(rec_id)
        self.db.save_approval(ApprovalDecision(recommendation_id=rec_id, decision=decision, reviewer=actor, comments=comments))
        if decision == "REQUEST_REVISION":
            self.rt.dispatcher.submit(trigger="REVISION_REQUESTED", alarm_id=rec[0]["alarm_id"], event_id=rec[0]["event_id"],
                                      parent_recommendation_id=rec_id)
        self.rt.bus.publish("recommendation", {"recommendation_id": rec_id, "decision": decision, "actor": actor})
        return self.recommendation_detail(rec_id)

    def record_maintenance(self, maintenance_type: str, performed_at: str, actor: str, description: str,
                           related_alarm_id: Optional[str]) -> Dict:
        mid = self.baselines.record_maintenance(maintenance_type, performed_at, actor, description, related_alarm_id)
        self.rt.bus.publish("governance", {"maintenance_id": mid, "event": "REPORTED"})
        return self.baselines.maintenance(mid)

    def verify_maintenance(self, mid: str, actor: str, comment: str) -> Dict:
        self.baselines.verify_maintenance(mid, actor, comment)
        self.rt.dispatcher.submit(trigger="MAINTENANCE_VERIFIED", maintenance_id=mid)
        self.rt.bus.publish("governance", {"maintenance_id": mid, "event": "VERIFIED"})
        return self.baselines.maintenance(mid)

    def propose_baseline(self, mid: str, actor: str) -> Dict:
        r = self.baselines.propose_baseline(mid, actor)
        self.rt.bus.publish("governance", {"baseline": r["version_id"], "event": r["status"]})
        return r

    def approve_baseline(self, vid: str, actor: str, comment: str) -> Dict:
        self.baselines.approve_baseline(vid, actor, comment)
        self.rt.processor.reload_engines()
        self.rt.bus.publish("governance", {"baseline": vid, "event": "ACTIVE"})
        return self.baselines.active_version()

    def decline_baseline(self, vid: str, actor: str, reason: str) -> Dict:
        self.baselines.decline_baseline(vid, actor, reason)
        self.rt.bus.publish("governance", {"baseline": vid, "event": "DECLINED"})
        return {"declined": vid}

    def rollback_baseline(self, vid: str, actor: str, reason: str) -> Dict:
        self.baselines.rollback_baseline(vid, actor, reason)
        self.rt.processor.reload_engines()
        self.rt.bus.publish("governance", {"baseline": vid, "event": "ROLLED_BACK"})
        return self.baselines.active_version()

    def promote(self, name: str, actor: str) -> Dict:
        self.registry.promote(name, actor, VALIDATION_REPORT)
        self.rt.processor.reload_engines()
        self.rt.bus.publish("governance", {"model": name, "event": "PROMOTED"})
        return self.registry.roles()

    def rollback_model(self, name: str, actor: str, reason: str) -> Dict:
        self.registry.rollback(name, actor, reason)
        self.rt.processor.reload_engines()
        self.rt.bus.publish("governance", {"model": name, "event": "ROLLED_BACK"})
        return self.registry.roles()
