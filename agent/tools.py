"""
Agent tools — read-only, allow-listed
=====================================
Every tool is a narrow, parameterised read of project data (database via the
repository's SELECT-only helper, or the local knowledge base). No tool can write,
execute commands, reach the network or touch equipment. Write actions available to
the agent are separate and limited (see agent/orchestrator.py).
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from agent.knowledge import KnowledgeBase
from database.repository import DatabaseRepository
from ml.engines import EnvelopeHealthEngine, IsolationForestEngine

ENV, IF = EnvelopeHealthEngine.name, IsolationForestEngine.name


def _ids_sql(ids: List[str]) -> str:
    return ",".join("?" for _ in ids) or "''"


class AgentTools:
    """Registry of read-only investigation tools."""

    def __init__(self, db: DatabaseRepository, kb: Optional[KnowledgeBase] = None):
        self.db = db
        self.kb = kb or KnowledgeBase()
        self.registry: Dict[str, Dict[str, Any]] = {
            "get_alarm_context": {"fn": self.get_alarm_context, "permission": "READ",
                                  "description": "Alarm state, severity, counts and lifecycle events."},
            "get_alarm_recordings": {"fn": self.get_alarm_recordings, "permission": "READ",
                                     "description": "Recordings observed by the alarm with primary scores."},
            "get_envelope_evidence": {"fn": self.get_envelope_evidence, "permission": "READ",
                                      "description": "Envelope health indicators, fault-order attribution and dominant bands."},
            "compare_models": {"fn": self.compare_models, "permission": "READ",
                               "description": "Primary vs shadow model scores and decisions on the same recordings."},
            "get_score_trend": {"fn": self.get_score_trend, "permission": "READ",
                                "description": "Primary-model score trend over the most recent valid recordings."},
            "get_time_domain_trend": {"fn": self.get_time_domain_trend, "permission": "READ",
                                      "description": "RMS, kurtosis and crest-factor statistics for given recordings."},
            "get_data_quality": {"fn": self.get_data_quality, "permission": "READ",
                                 "description": "Validation outcomes of recent recordings and sensor data-quality alarms."},
            "get_alarm_history": {"fn": self.get_alarm_history, "permission": "READ",
                                  "description": "Previous alarm episodes on the asset."},
            "get_maintenance_history": {"fn": self.get_maintenance_history, "permission": "READ",
                                        "description": "Recorded and verified maintenance on the asset."},
            "get_baseline_status": {"fn": self.get_baseline_status, "permission": "READ",
                                    "description": "Active baseline and whether verified maintenance has made it stale."},
            "get_recommendation_history": {"fn": self.get_recommendation_history, "permission": "READ",
                                           "description": "Earlier recommendations for the alarm and engineer decisions."},
            "search_knowledge": {"fn": self.search_knowledge, "permission": "READ",
                                 "description": "Search the local maintenance knowledge base."},
            "get_knowledge_document": {"fn": self.get_knowledge_document, "permission": "READ",
                                       "description": "Read all sections of one knowledge-base document."},
        }

    def call(self, name: str, **kwargs) -> Dict[str, Any]:
        if name not in self.registry:
            raise PermissionError(f"Tool {name!r} is not allow-listed")
        return self.registry[name]["fn"](**kwargs)

    # ------------------------------------------------------------------ tools
    def get_alarm_context(self, alarm_id: str) -> Dict:
        a = self.db.query("SELECT * FROM alarms WHERE id = ?", (alarm_id,))
        if not a:
            raise LookupError(f"alarm {alarm_id} not found")
        ev = self.db.query("SELECT event_type, from_state, to_state, severity, actor, recording_id, comment, created_at "
                           "FROM alarm_events WHERE alarm_id = ? ORDER BY id", (alarm_id,))
        return {"alarm": a[0], "events": ev}

    def get_alarm_recordings(self, alarm_id: str, limit: int = 60) -> Dict:
        rows = self.db.query(
            "SELECT recording_id, measurement_ts, score, is_anomaly, severity FROM alarm_observations "
            "WHERE alarm_id = ? AND score IS NOT NULL ORDER BY id DESC LIMIT ?", (alarm_id, limit))
        rows = list(reversed(rows))
        return {"n": len(rows), "recordings": rows,
                "n_anomalous": sum(1 for r in rows if r["is_anomaly"]),
                "max_score": max((r["score"] for r in rows), default=None)}

    def get_envelope_evidence(self, recording_ids: List[str]) -> Dict:
        rows = self.db.query(
            f"SELECT recording_id, anomaly_score, is_anomaly, threshold, details_json FROM inferences "
            f"WHERE model_name = ? AND recording_id IN ({_ids_sql(recording_ids)})", (ENV, *recording_ids))
        per, attr_counts, band_counts, hi_acc = [], {}, {}, {}
        for r in rows:
            d = json.loads(r["details_json"] or "{}")
            attr = d.get("attribution")
            per.append({"recording_id": r["recording_id"], "score": r["anomaly_score"], "is_anomaly": bool(r["is_anomaly"]),
                        "attribution": attr, "health_indicators": d.get("health_indicators")})
            if r["is_anomaly"] and attr:
                attr_counts[attr] = attr_counts.get(attr, 0) + 1
                band = (d.get("dominant_band") or {}).get(attr)
                band_counts[band] = band_counts.get(band, 0) + 1
            for k, v in (d.get("health_indicators") or {}).items():
                if v is not None and v == v:
                    hi_acc.setdefault(k, []).append(v)
        n_anom = sum(attr_counts.values())
        dominant = max(attr_counts, key=attr_counts.get) if attr_counts else None
        return {"n_recordings": len(rows), "n_anomalous": n_anom, "attribution_counts": attr_counts,
                "dominant_attribution": dominant,
                "attribution_consistency": round(attr_counts[dominant] / n_anom, 3) if dominant else None,
                "dominant_band_counts": band_counts,
                "mean_health_indicators": {k: round(float(np.mean(v)), 2) for k, v in hi_acc.items()},
                "threshold": rows[0]["threshold"] if rows else None,
                "available": bool(rows), "per_recording": per[-10:]}

    def compare_models(self, recording_ids: List[str]) -> Dict:
        rows = self.db.query(
            f"SELECT recording_id, model_name, model_version, role, anomaly_score, threshold, is_anomaly FROM inferences "
            f"WHERE recording_id IN ({_ids_sql(recording_ids)})", tuple(recording_ids))
        by: Dict[str, Dict[str, Dict]] = {}
        for r in rows:
            by.setdefault(r["recording_id"], {})[r["role"]] = r
        both = [v for v in by.values() if "PRIMARY" in v and "SHADOW" in v]
        agree = sum(1 for v in both if v["PRIMARY"]["is_anomaly"] == v["SHADOW"]["is_anomaly"])
        prim_only = sum(1 for v in both if v["PRIMARY"]["is_anomaly"] and not v["SHADOW"]["is_anomaly"])
        shad_only = sum(1 for v in both if v["SHADOW"]["is_anomaly"] and not v["PRIMARY"]["is_anomaly"])
        p = both[0]["PRIMARY"] if both else None
        s = both[0]["SHADOW"] if both else None
        return {"n_compared": len(both), "agreement_rate": round(agree / len(both), 3) if both else None,
                "primary_only_anomalous": prim_only, "shadow_only_anomalous": shad_only,
                "primary": {"model": p["model_name"], "version": p["model_version"], "threshold": p["threshold"]} if p else None,
                "shadow": {"model": s["model_name"], "version": s["model_version"], "threshold": s["threshold"]} if s else None,
                "shadow_anomalous_count": sum(1 for v in both if v["SHADOW"]["is_anomaly"])}

    def get_score_trend(self, asset_id: str, n: int = 20) -> Dict:
        rows = self.db.query(
            """SELECT i.recording_id, r.original_timestamp, i.anomaly_score, i.threshold, i.is_anomaly
               FROM inferences i JOIN recordings r ON r.id = i.recording_id
               WHERE r.machine_id = ? AND i.role = 'PRIMARY' AND r.validation_status = 'VALID'
               ORDER BY r.processed_at DESC LIMIT ?""", (asset_id, n))
        rows = list(reversed(rows))
        if len(rows) < 3:
            return {"n": len(rows), "slope_per_recording": None, "direction": "INSUFFICIENT_DATA", "recent": rows}
        y = np.array([r["anomaly_score"] for r in rows], float)
        x = np.arange(len(y))
        slope = float(np.polyfit(x, y, 1)[0])
        rel = slope / max(abs(rows[-1]["threshold"] or 1.0), 1e-9)
        direction = "RISING" if rel > 0.02 else "FALLING" if rel < -0.02 else "STABLE"
        last5 = y[-5:]
        return {"n": len(rows), "slope_per_recording": round(slope, 4), "relative_slope": round(rel, 4),
                "direction": direction, "latest_score": round(float(y[-1]), 3),
                # ratio is only meaningful for positive thresholds (e.g. not for the IF's 0.0 threshold)
                "latest_over_threshold": round(float(y[-1] / rows[-1]["threshold"]), 2) if (rows[-1]["threshold"] or 0) > 0 else None,
                "recent_mean": round(float(last5.mean()), 3), "first_ts": rows[0]["original_timestamp"],
                "last_ts": rows[-1]["original_timestamp"]}

    def get_time_domain_trend(self, recording_ids: List[str]) -> Dict:
        rows = self.db.query(
            f"SELECT f.recording_id, f.rms, f.kurtosis, f.crest_factor FROM features f JOIN recordings r ON r.id = f.recording_id "
            f"WHERE f.recording_id IN ({_ids_sql(recording_ids)}) ORDER BY r.processed_at", tuple(recording_ids))
        if not rows:
            return {"n": 0}
        out = {"n": len(rows)}
        for k in ("rms", "kurtosis", "crest_factor"):
            v = np.array([r[k] for r in rows], float)
            out[k] = {"first": round(float(v[0]), 3), "last": round(float(v[-1]), 3), "max": round(float(v.max()), 3)}
        return out

    def get_data_quality(self, asset_id: str, n: int = 30) -> Dict:
        rows = self.db.query("SELECT validation_status FROM recordings WHERE machine_id = ? ORDER BY processed_at DESC LIMIT ?",
                             (asset_id, n))
        counts: Dict[str, int] = {}
        for r in rows:
            counts[r["validation_status"]] = counts.get(r["validation_status"], 0) + 1
        sensor = self.db.query("SELECT id, state, opened_at FROM alarms WHERE asset_id = ? AND alarm_type = 'SENSOR_DATA_QUALITY' "
                               "ORDER BY opened_at DESC LIMIT 5", (asset_id,))
        invalid = sum(v for k, v in counts.items() if k != "VALID")
        return {"n_recent": len(rows), "status_counts": counts, "invalid_fraction": round(invalid / len(rows), 3) if rows else None,
                "open_sensor_alarms": [s for s in sensor if s["state"] in ("OPEN", "ACKNOWLEDGED")], "recent_sensor_alarms": sensor}

    def get_alarm_history(self, asset_id: str, exclude_alarm_id: Optional[str] = None) -> Dict:
        rows = self.db.query(
            "SELECT id, alarm_type, state, max_severity, opened_at, first_measurement_ts, last_measurement_ts, "
            "n_detections, reopen_count, closed_by, closed_at FROM alarms WHERE asset_id = ? AND id != ? ORDER BY opened_at DESC LIMIT 20",
            (asset_id, exclude_alarm_id or ""))
        for r in rows:
            c = self.db.query("SELECT comment FROM alarm_events WHERE alarm_id = ? AND event_type = 'CLOSED'", (r["id"],))
            r["closure_justification"] = c[0]["comment"] if c else None
        return {"n_previous": len(rows), "previous_bearing_alarms": [r for r in rows if r["alarm_type"] == "BEARING_CONDITION"],
                "previous_sensor_alarms": [r for r in rows if r["alarm_type"] != "BEARING_CONDITION"]}

    def get_maintenance_history(self, asset_id: str) -> Dict:
        rows = self.db.query("SELECT id, maintenance_type, description, performed_at, status, reported_by, verified_by, related_alarm_id "
                             "FROM maintenance_records WHERE asset_id = ? ORDER BY performed_at DESC LIMIT 20", (asset_id,))
        return {"n": len(rows), "records": rows}

    def get_baseline_status(self, asset_id: str) -> Dict:
        b = self.db.query("SELECT id, source, n_recordings, created_at, approved_by FROM baseline_versions "
                          "WHERE asset_id = ? AND status = 'ACTIVE'", (asset_id,))
        if not b:
            return {"active": None}
        later = self.db.query("SELECT id, maintenance_type, performed_at FROM maintenance_records WHERE asset_id = ? "
                              "AND status = 'VERIFIED' AND verified_at > ?", (asset_id, b[0]["created_at"]))
        return {"active": b[0], "verified_maintenance_since_baseline": later, "possibly_stale": bool(later)}

    def get_recommendation_history(self, alarm_id: str) -> Dict:
        recs = self.db.query("SELECT id, version, status, priority, confidence, created_at, reviewer_feedback FROM recommendations "
                             "WHERE alarm_id = ? ORDER BY created_at", (alarm_id,))
        decisions = self.db.query(
            "SELECT a.recommendation_id, a.decision, a.reviewer, a.comments, a.decision_timestamp FROM approvals a "
            "JOIN recommendations r ON r.id = a.recommendation_id WHERE r.alarm_id = ? ORDER BY a.decision_timestamp", (alarm_id,))
        return {"recommendations": recs, "decisions": decisions}

    def get_knowledge_document(self, doc_id: str) -> Dict:
        secs = self.kb.document(doc_id)
        if not secs:
            raise LookupError(f"knowledge document {doc_id} not found")
        return {"doc_id": doc_id, "title": secs[0]["title"], "sections": secs}

    def search_knowledge(self, query: str, k: int = 3, category: Optional[str] = None) -> Dict:
        hits = self.kb.search(query, k=k, category=category)
        return {"query": query, "category": category, "results": [{**h, "text": h["text"][:900]} for h in hits]}
