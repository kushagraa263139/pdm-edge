"""
Maintenance agent — tool-using, auditable investigation workflow
================================================================

    TRIGGER  (alarm OPENED / ESCALATED / REOPENED / RESOLVED, engineer REQUEST_REVISION,
              verified maintenance)
    GATHER   read-only tools (agent/tools.py), each call recorded with inputs/outputs
    ANALYSE  deterministic findings, contradictions, confidence (agent/analysis.py)
    REVISE   if evidence is insufficient or contradictory: gather more (wider window), re-analyse
    DRAFT    offline composer (default) or opt-in external LLM, same schema
    VERIFY   priority >= alarm severity, numbers traceable to tool outputs, cited tools called,
             hypotheses not presented as facts; failed LLM drafts fall back to the offline composer
    ESCALATE low confidence / high severity without strong evidence / repeated reopen or revision
    ACTION   permitted writes only (below)

Permitted autonomous writes: create a recommendation version; supersede its own earlier
PENDING/REVISION_REQUESTED recommendations for the same alarm; flag escalation; add workflow
notes; mark ACCEPTED recommendations COMPLETED after an engineer has VERIFIED the
related maintenance.
NOT permitted (no code path exists): acknowledging or closing alarms, changing alarm severity,
accepting/rejecting recommendations, verifying maintenance, approving baselines, promoting
models, editing audit tables, or any equipment control.

The trace records actions, inputs, outputs and short summaries, not hidden reasoning.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Dict, List, Optional

from agent.analysis import PRIORITY_RANK, analyse
from agent.composer import compose
from agent.llm import ExternalLLM
from agent.schemas import EvidenceItem, MaintenanceRecommendation
from agent.tools import AgentTools
from agent.verifier import verify
from config.clock import utc_now_iso
from database.connection import get_db_connection
from database.repository import DatabaseRepository

logger = logging.getLogger(__name__)
ACTOR = "AGENT"
INVESTIGATE = {"OPENED", "ESCALATED", "REOPENED", "REVISION_REQUESTED"}


class _Trace:
    def __init__(self, db: DatabaseRepository, run_id: str):
        self.db, self.run_id, self.seq = db, run_id, 0

    def step(self, step_type: str, name: Optional[str], summary: str, inp=None, out=None, ok=True, ms=None):
        self.seq += 1
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                conn.execute(
                    "INSERT INTO agent_steps (run_id, seq, step_type, name, input_json, output_json, summary, ok, duration_ms, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self.run_id, self.seq, step_type, name, json.dumps(inp, default=str) if inp is not None else None,
                     json.dumps(out, default=str)[:20000] if out is not None else None, summary, int(ok),
                     None if ms is None else round(ms, 2), utc_now_iso()))
        finally:
            conn.close()


class MaintenanceAgent:
    def __init__(self, db: DatabaseRepository, asset_id: str = "PUMP_01", tools: Optional[AgentTools] = None,
                 llm: Optional[ExternalLLM] = None):
        self.db, self.asset_id = db, asset_id
        self.tools = tools or AgentTools(db)
        self.llm = llm or ExternalLLM()

    # ------------------------------------------------------------------ public
    def handle(self, trigger: str, alarm_id: Optional[str] = None, event_id: Optional[str] = None,
               recording_id: Optional[str] = None, maintenance_id: Optional[str] = None,
               parent_recommendation_id: Optional[str] = None) -> Dict:
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        engine = (self.llm.route() or "offline").upper()
        self._run_insert(run_id, alarm_id, trigger, recording_id, engine)
        trace = _Trace(self.db, run_id)
        trace.step("TRIGGER", trigger, f"Investigation triggered by {trigger}" + (f" on alarm {alarm_id}" if alarm_id else ""),
                   {"alarm_id": alarm_id, "event_id": event_id, "recording_id": recording_id,
                    "maintenance_id": maintenance_id, "parent_recommendation_id": parent_recommendation_id})
        try:
            if trigger in INVESTIGATE:
                result = self._investigate(trace, run_id, trigger, alarm_id, event_id, parent_recommendation_id)
            elif trigger == "RESOLVED":
                result = self._follow_up_resolved(trace, alarm_id)
            elif trigger == "MAINTENANCE_VERIFIED":
                result = self._follow_up_maintenance(trace, maintenance_id)
            else:
                raise ValueError(f"Unknown trigger {trigger}")
            self._run_finish(run_id, result["status"], result.get("confidence"), result["conclusion"],
                             result.get("recommendation_id"), None)
            return {"run_id": run_id, **result}
        except Exception as e:  # tool/agent failure: recorded, never propagated into the alarm pipeline
            logger.exception("Agent run %s failed", run_id)
            trace.step("ACTION", "fail", f"Run failed: {e}", ok=False)
            self._run_finish(run_id, "FAILED", None, f"Agent run failed: {e}", None, str(e))
            self.db.log_system_message("Agent", "ERROR", f"{run_id} {trigger} {alarm_id}: {e}")
            return {"run_id": run_id, "status": "FAILED", "error": str(e)}

    # ------------------------------------------------------------------ workflows
    def _tool(self, trace: _Trace, called: set, name: str, **kw) -> Dict:
        t0 = time.perf_counter()
        try:
            out = self.tools.call(name, **kw)
        except Exception as e:
            trace.step("TOOL", name, f"{name} failed: {e}", kw, None, ok=False, ms=(time.perf_counter() - t0) * 1e3)
            raise
        called.add(name)
        trace.step("TOOL", name, self._summarise_tool(name, out), kw, out, ms=(time.perf_counter() - t0) * 1e3)
        return out

    def _gather(self, trace, called, alarm_id: str, window: int) -> Dict:
        ev: Dict[str, Dict] = {}
        ev["get_alarm_context"] = self._tool(trace, called, "get_alarm_context", alarm_id=alarm_id)
        ev["get_alarm_recordings"] = self._tool(trace, called, "get_alarm_recordings", alarm_id=alarm_id, limit=window)
        ids = [r["recording_id"] for r in ev["get_alarm_recordings"]["recordings"]]
        ev["get_envelope_evidence"] = self._tool(trace, called, "get_envelope_evidence", recording_ids=ids)
        ev["compare_models"] = self._tool(trace, called, "compare_models", recording_ids=ids)
        ev["get_score_trend"] = self._tool(trace, called, "get_score_trend", asset_id=self.asset_id, n=max(window, 10))
        ev["get_time_domain_trend"] = self._tool(trace, called, "get_time_domain_trend", recording_ids=ids)
        ev["get_data_quality"] = self._tool(trace, called, "get_data_quality", asset_id=self.asset_id)
        ev["get_alarm_history"] = self._tool(trace, called, "get_alarm_history", asset_id=self.asset_id, exclude_alarm_id=alarm_id)
        ev["get_maintenance_history"] = self._tool(trace, called, "get_maintenance_history", asset_id=self.asset_id)
        ev["get_baseline_status"] = self._tool(trace, called, "get_baseline_status", asset_id=self.asset_id)
        ev["get_recommendation_history"] = self._tool(trace, called, "get_recommendation_history", alarm_id=alarm_id)
        return ev

    def _investigate(self, trace, run_id, trigger, alarm_id, event_id, parent_id) -> Dict:
        called: set = set()
        ev = self._gather(trace, called, alarm_id, window=30)
        a = analyse(ev)
        trace.step("ANALYSIS", "analyse", self._analysis_summary(a), None, a)

        if a["insufficient"] or a["contradictions"]:
            trace.step("REVISE", "widen_evidence",
                       "Evidence insufficient or contradictory; widening the window to 120 recordings and re-analysing.",
                       {"contradictions": a["contradictions"], "insufficient": a["insufficient"]})
            ev = self._gather(trace, called, alarm_id, window=120)
            a2 = analyse(ev)
            trace.step("ANALYSIS", "re_analyse", self._analysis_summary(a2), None, a2)
            a = a2

        feedback = ""
        rh = ev["get_recommendation_history"]
        req = [d for d in rh["decisions"] if d["decision"] == "REQUEST_REVISION"]
        if trigger == "REVISION_REQUESTED" and req:
            feedback = req[-1]["comments"] or ""
        fault_query = {"BPFI": "inner race defect BPFI confirmation", "BPFO": "outer race defect BPFO confirmation",
                       "BSF": "rolling element ball defect BSF confirmation"}.get(a["attribution"], "bearing defect confirmation")
        kb_fault = self._tool(trace, called, "search_knowledge", query=fault_query, k=2, category="fault_mode")
        kb_extra = self._tool(trace, called, "search_knowledge", query="rising trend progression stages envelope RMS",
                              k=1, category="prognostics") if a["trend"] == "RISING" else {"results": []}
        dq_kb = self._tool(trace, called, "search_knowledge", query="sensor mounting flat-line validation data quality",
                           k=1, category="data_quality") if any("data quality" in c for c in a["contradictions"]) else {"results": []}
        fb_kb = {"results": []}
        if feedback:
            fb_hits = self._tool(trace, called, "search_knowledge", query=feedback, k=3)
            for doc_id in list(dict.fromkeys(h["doc_id"] for h in fb_hits["results"]))[:2]:
                doc = self._tool(trace, called, "get_knowledge_document", doc_id=doc_id)
                fb_kb["results"].extend(doc["sections"])
        kb = {"results": kb_fault["results"] + kb_extra["results"]}
        bundle = {"tools": ev, "analysis": a, "knowledge": kb["results"] + dq_kb["results"] + fb_kb["results"],
                  "engineer_feedback": feedback}
        draft, source = None, "OFFLINE_AGENT"
        if self.llm.route():
            try:
                t0 = time.perf_counter()
                draft = self.llm.draft(bundle)
                source = f"AI_AGENT_{self.llm.route().upper()}"
                trace.step("DRAFT", source, "External LLM drafted the recommendation from the gathered evidence.",
                           None, draft, ms=(time.perf_counter() - t0) * 1e3)
            except Exception as e:
                trace.step("DRAFT", "external_llm", f"External LLM failed ({e}); falling back to offline composer.", ok=False)
                draft = None
        if draft is not None:
            viol = verify(draft, a["severity"], called, bundle)
            trace.step("VERIFY", "verifier", "LLM draft accepted." if not viol else f"LLM draft rejected: {'; '.join(viol)}",
                       None, {"violations": viol}, ok=not viol)
            if viol:
                trace.step("REVISE", "offline_fallback", "Replacing the rejected LLM draft with the offline composer.")
                draft, source = None, "OFFLINE_AGENT"
        if draft is None:
            draft = compose(a, kb["results"], dq_kb["results"], feedback, fb_kb["results"])
            trace.step("DRAFT", "offline_composer",
                       f"Offline composer drafted a {draft['recommended_priority']} recommendation citing "
                       f"{len(draft.get('knowledge_cited', []))} knowledge section(s).", None, draft)
            viol = verify(draft, a["severity"], called, bundle)
            trace.step("VERIFY", "verifier", "Draft accepted." if not viol else f"Draft rejected: {'; '.join(viol)}",
                       None, {"violations": viol}, ok=not viol)
            if viol:
                raise RuntimeError(f"Offline draft failed verification: {viol}")

        # Priority can never be below the alarm severity (alarm manager is authoritative).
        priority = draft["recommended_priority"].upper()
        if PRIORITY_RANK[priority] < PRIORITY_RANK[a["severity"]]:
            priority = a["severity"]

        if a["escalate"]:
            trace.step("ESCALATE", "engineer_review", "Escalated for engineer review: " + "; ".join(a["escalation_reasons"]),
                       None, {"reasons": a["escalation_reasons"]})

        previous = [r for r in rh["recommendations"] if r["status"] in ("PENDING", "REVISION_REQUESTED")]
        version = max([r["version"] or 1 for r in rh["recommendations"]], default=0) + 1
        rec = MaintenanceRecommendation(
            recommendation_id=f"rec_{uuid.uuid4().hex[:10]}", event_id=event_id or self._latest_event(alarm_id),
            machine_id=self.asset_id, source=source, recommended_priority=priority, summary=draft["summary"],
            evidence_summary=" ".join(e["statement"] for e in draft["evidence"]),
            evidence=[EvidenceItem(**e) for e in draft["evidence"]], hypotheses=draft["hypotheses"],
            suggested_inspection_steps=draft["suggested_inspection_steps"],
            uncertainty_and_limitations=draft["uncertainty_and_limitations"], confidence=a["confidence"],
            requires_engineer_review=a["escalate"], escalation_reason="; ".join(a["escalation_reasons"]) or None,
            requires_immediate_shutdown=bool(draft.get("requires_immediate_shutdown")), alarm_id=alarm_id,
            version=version, parent_id=parent_id or (previous[-1]["id"] if previous else None), agent_run_id=run_id,
            reviewer_feedback=feedback or None)
        self.db.save_recommendation(rec, actor=ACTOR)
        for p in previous:
            self.db.set_recommendation_status(p["id"], "SUPERSEDED", ACTOR, "SUPERSEDED",
                                              {"superseded_by": rec.recommendation_id, "trigger": trigger}, expected_status=p["status"])
        trace.step("ACTION", "create_recommendation",
                   f"Created recommendation {rec.recommendation_id} v{version} ({priority}, confidence {a['confidence']})"
                   + (f"; superseded {len(previous)} earlier version(s)" if previous else "")
                   + ". Engineer decision required before any maintenance work.",
                   None, {"recommendation_id": rec.recommendation_id, "superseded": [p["id"] for p in previous]})
        return {"status": "ESCALATED" if a["escalate"] else "COMPLETED", "confidence": a["confidence"],
                "recommendation_id": rec.recommendation_id,
                "conclusion": (rec.hypotheses[0] if rec.hypotheses else rec.summary)}

    def _follow_up_resolved(self, trace, alarm_id) -> Dict:
        called: set = set()
        ctx = self._tool(trace, called, "get_alarm_context", alarm_id=alarm_id)
        trend = self._tool(trace, called, "get_score_trend", asset_id=self.asset_id, n=10)
        rh = self._tool(trace, called, "get_recommendation_history", alarm_id=alarm_id)
        open_recs = [r for r in rh["recommendations"] if r["status"] in ("PENDING", "REVISION_REQUESTED", "ACCEPTED")]
        note = (f"Condition cleared after {ctx['alarm']['consecutive_normals']} consecutive normal recordings "
                f"(trend {trend['direction']}). Alarm remains open for engineer closure; outstanding recommendation(s) "
                f"still require a decision.")
        if self.llm.route():
            try:
                t0 = time.perf_counter()
                llm_note = self.llm.summarize_resolution({"alarm": ctx["alarm"], "trend": trend, "open_recommendations": len(open_recs)})
                if llm_note:
                    note = llm_note
                    trace.step("DRAFT", f"AI_AGENT_{self.llm.route().upper()}", "External LLM summarized alarm resolution.",
                               None, {"note": note}, ms=(time.perf_counter() - t0) * 1e3)
            except Exception as e:
                trace.step("DRAFT", "external_llm", f"External LLM resolution summary failed ({e}); using offline note.", ok=False)
        for r in open_recs:
            self._note(r["id"], note)
        trace.step("ACTION", "add_note", f"Added follow-up note to {len(open_recs)} recommendation(s).", None,
                   {"recommendations": [r["id"] for r in open_recs], "note": note})
        return {"status": "COMPLETED", "conclusion": note}

    def _follow_up_maintenance(self, trace, maintenance_id) -> Dict:
        called: set = set()
        mh = self._tool(trace, called, "get_maintenance_history", asset_id=self.asset_id)
        rec = next((m for m in mh["records"] if m["id"] == maintenance_id), None)
        if rec is None or rec["status"] != "VERIFIED":
            raise ValueError(f"maintenance {maintenance_id} is not VERIFIED")
        done = []
        if rec["related_alarm_id"]:
            rh = self._tool(trace, called, "get_recommendation_history", alarm_id=rec["related_alarm_id"])
            for r in rh["recommendations"]:
                if r["status"] == "ACCEPTED":
                    self.db.set_recommendation_status(r["id"], "COMPLETED", ACTOR, "WORKFLOW_COMPLETED",
                                                      {"maintenance_id": maintenance_id, "verified_by": rec["verified_by"]},
                                                      expected_status="ACCEPTED")
                    done.append(r["id"])
        bs = self._tool(trace, called, "get_baseline_status", asset_id=self.asset_id)
        concl = (f"Maintenance {maintenance_id} ({rec['maintenance_type']}) verified by {rec['verified_by']}; "
                 f"{len(done)} accepted recommendation(s) marked COMPLETED. "
                 + ("A new baseline will be needed once enough healthy post-maintenance data exists (requires engineer approval)."
                    if rec["maintenance_type"] in ("BEARING_REPLACEMENT", "REINSTALLATION") else ""))
        trace.step("ACTION", "complete_workflow", concl, None, {"completed": done, "baseline": bs.get("active")})
        return {"status": "COMPLETED", "conclusion": concl}

    # ------------------------------------------------------------------ helpers
    def _note(self, rec_id: str, note: str):
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                self.db._rec_event(conn, rec_id, "NOTE", ACTOR, {"note": note})
        finally:
            conn.close()

    def _latest_event(self, alarm_id: str) -> str:
        r = self.db.query("SELECT id FROM anomaly_events WHERE alarm_id = ? ORDER BY created_at DESC LIMIT 1", (alarm_id,))
        if not r:
            raise LookupError(f"no condition event for alarm {alarm_id}")
        return r[0]["id"]

    def _run_insert(self, run_id, alarm_id, trigger, rec_id, engine):
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                conn.execute("INSERT INTO agent_runs (id, alarm_id, trigger, trigger_recording_id, engine, status, started_at) "
                             "VALUES (?, ?, ?, ?, ?, 'RUNNING', ?)", (run_id, alarm_id, trigger, rec_id, engine, utc_now_iso()))
        finally:
            conn.close()

    def _run_finish(self, run_id, status, confidence, conclusion, rec_id, error):
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                conn.execute("UPDATE agent_runs SET status = ?, confidence = ?, conclusion = ?, recommendation_id = ?, "
                             "error = ?, finished_at = ? WHERE id = ?",
                             (status, confidence, conclusion, rec_id, error, utc_now_iso(), run_id))
        finally:
            conn.close()

    @staticmethod
    def _analysis_summary(a: Dict) -> str:
        s = f"Confidence {a['confidence']} ({a['evidence_points']} supporting evidence points"
        s += f"; contradictions: {'; '.join(a['contradictions'])})" if a["contradictions"] else "; no contradictions)"
        return s + (f". Dominant order {a['attribution']}, trend {a['trend']}." if a["attribution"] else f". Trend {a['trend']}.")

    @staticmethod
    def _summarise_tool(name: str, out: Dict) -> str:
        try:
            if name == "get_alarm_context":
                al = out["alarm"]
                return f"Alarm {al['id']} {al['state']} severity {al['severity']}, {al['n_detections']}/{al['n_observations']} detections, {len(out['events'])} events."
            if name == "get_alarm_recordings":
                return f"{out['n']} observed recordings, {out['n_anomalous']} anomalous, max score {out['max_score']}."
            if name == "get_envelope_evidence":
                return (f"Attribution {out['attribution_counts']} (consistency {out['attribution_consistency']}), "
                        f"bands {out['dominant_band_counts']}." if out["available"] else "No envelope inferences for these recordings.")
            if name == "compare_models":
                return f"{out['n_compared']} recordings compared, agreement {out['agreement_rate']}, shadow anomalous {out['shadow_anomalous_count']}."
            if name == "get_score_trend":
                return f"Trend {out['direction']} over {out['n']} recordings (slope {out.get('slope_per_recording')})."
            if name == "get_time_domain_trend":
                return f"RMS {out.get('rms')}, kurtosis {out.get('kurtosis')}." if out["n"] else "No features."
            if name == "get_data_quality":
                return f"Validation outcomes {out['status_counts']}, open sensor alarms {len(out['open_sensor_alarms'])}."
            if name == "get_alarm_history":
                return f"{len(out['previous_bearing_alarms'])} previous bearing alarm(s), {len(out['previous_sensor_alarms'])} sensor alarm(s)."
            if name == "get_maintenance_history":
                return f"{out['n']} maintenance record(s)."
            if name == "get_baseline_status":
                return f"Active baseline {(out.get('active') or {}).get('id')}, possibly stale: {out.get('possibly_stale')}."
            if name == "get_recommendation_history":
                return f"{len(out['recommendations'])} earlier recommendation(s), {len(out['decisions'])} engineer decision(s)."
            if name == "search_knowledge":
                return "Retrieved: " + ("; ".join(f"{r['doc_id']} / {r['section']}" for r in out["results"]) or "nothing")
            if name == "get_knowledge_document":
                return f"Read document {out['doc_id']} ({len(out['sections'])} sections)."

        except Exception:
            pass
        return f"{name} completed."
