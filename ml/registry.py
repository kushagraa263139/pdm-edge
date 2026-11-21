"""
Model registry: which engine is PRIMARY (drives alarms) and which run in SHADOW.
================================================================================
Roles are stored as append-only governance events (entity_type MODEL_ROLE). The
current assignment is the latest ROLES_SET event.

Bootstrap of an empty registry: if settings.BOOTSTRAP_PRIMARY_MODEL is the envelope model AND the
pipeline-validation report passes the same gate checks as `promote()`, the registry starts with
envelope PRIMARY / IsolationForest SHADOW (recorded with the report as evidence); otherwise it
starts with IsolationForest PRIMARY / envelope SHADOW.
Promotion of a model to PRIMARY requires a passing pipeline-validation report
(scripts/validate_pipeline.py) that matches the exact model version, envelope
contract and active baseline artifact; the previous primary is kept in SHADOW.

    python -m ml.registry status
    python -m ml.registry promote OrderEnvelopeHealthModel --actor "<name>" --report outputs/v2/pipeline_validation.json
    python -m ml.registry rollback IsolationForest --actor "<name>" --reason "..."
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple

from config.clock import utc_now_iso
from database.connection import get_db_connection
from database.repository import DatabaseRepository
from ml.baseline_manager import BaselineManager
from ml.engines import EnvelopeHealthEngine, InferenceEngine, IsolationForestEngine

IF_NAME = IsolationForestEngine.name
ENV_NAME = EnvelopeHealthEngine.name
KNOWN = (IF_NAME, ENV_NAME)


class PromotionError(ValueError):
    pass


class ModelRegistry:
    def __init__(self, db: DatabaseRepository):
        self.db = db
        self.baselines = BaselineManager(db)
        if not self._events():
            self._bootstrap()

    def _bootstrap(self) -> None:
        from config.settings import settings
        report = Path(settings.OUTPUTS_DIR) / "v2" / "pipeline_validation.json"
        if settings.BOOTSTRAP_PRIMARY_MODEL == ENV_NAME and report.exists():
            try:
                self._check_report(ENV_NAME, report)
                self._set_roles(ENV_NAME, [IF_NAME], "SYSTEM_BOOTSTRAP",
                                {"reason": "deployment configuration (BOOTSTRAP_PRIMARY_MODEL) with passing validation report",
                                 "report": str(report)})
                return
            except PromotionError as e:
                reason = f"validation report not usable ({e}); falling back to v1 primary"
        else:
            reason = "initial deployment: v1 primary, v2 candidate in shadow"
        self._set_roles(IF_NAME, [ENV_NAME], "SYSTEM_BOOTSTRAP", {"reason": reason})

    def _events(self) -> List[Dict]:
        return self.db.query("SELECT * FROM governance_events WHERE entity_type = 'MODEL_ROLE' ORDER BY id")

    def roles(self) -> Dict:
        return json.loads(self._events()[-1]["details_json"])

    def history(self) -> List[Dict]:
        return self._events()

    def _set_roles(self, primary: str, shadows: List[str], actor: str, extra: Dict) -> None:
        conn = get_db_connection(self.db.db_path)
        with conn:
            conn.execute(
                "INSERT INTO governance_events (entity_type, entity_id, event_type, actor, details_json, created_at) "
                "VALUES ('MODEL_ROLE', 'PUMP_01', 'ROLES_SET', ?, ?, ?)",
                (actor, json.dumps({"primary": primary, "shadows": shadows, **extra}, default=str), utc_now_iso()))
        conn.close()

    # ------------------------------------------------------------ engines
    def build(self, name: str) -> InferenceEngine:
        if name == IF_NAME:
            return IsolationForestEngine()
        if name == ENV_NAME:
            model, vid = self.baselines.load_active()
            return EnvelopeHealthEngine(model, vid)
        raise KeyError(name)

    def engines(self) -> Tuple[InferenceEngine, List[InferenceEngine]]:
        r = self.roles()
        return self.build(r["primary"]), [self.build(s) for s in r["shadows"]]

    # ------------------------------------------------------------ promotion
    def promote(self, name: str, actor: str, report_path: Path) -> None:
        if not actor or not actor.strip():
            raise PromotionError("Promotion requires a named actor")
        if name not in KNOWN:
            raise PromotionError(f"Unknown model {name}")
        r = self.roles()
        if r["primary"] == name:
            raise PromotionError(f"{name} is already PRIMARY")
        report = self._check_report(name, report_path)
        shadows = [s for s in KNOWN if s != name]
        self._set_roles(name, shadows, actor.strip(),
                        {"reason": "promotion after validation", "report": str(report_path),
                         "report_summary": report.get("summary")})

    def _check_report(self, name: str, report_path: Path) -> Dict:
        if not Path(report_path).exists():
            raise PromotionError(f"Validation report {report_path} not found")
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        if not report.get("passed"):
            raise PromotionError("Validation report did not pass")
        eng = self.build(name)
        expect = {"model_name": name, "model_version": eng.version, "contract_version": eng.contract_version}
        if name == ENV_NAME:
            expect["baseline_sha256"] = self.baselines.active_version()["artifact_sha256"]
        for k, v in expect.items():
            if report.get("candidate", {}).get(k) != v:
                raise PromotionError(f"Validation report is stale or for another model: {k}={report.get('candidate', {}).get(k)!r}, expected {v!r}")
        return report

    def rollback(self, name: str, actor: str, reason: str) -> None:
        if not reason or len(reason.strip()) < 10:
            raise PromotionError("Rollback requires a reason (>= 10 characters)")
        if name not in KNOWN:
            raise PromotionError(f"Unknown model {name}")
        self._set_roles(name, [s for s in KNOWN if s != name], actor, {"reason": f"ROLLBACK: {reason}"})


def _cli():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("promote"); p.add_argument("name"); p.add_argument("--actor", required=True); p.add_argument("--report", required=True)
    rb = sub.add_parser("rollback"); rb.add_argument("name"); rb.add_argument("--actor", required=True); rb.add_argument("--reason", required=True)
    a = ap.parse_args()
    reg = ModelRegistry(DatabaseRepository())
    if a.cmd == "promote":
        reg.promote(a.name, a.actor, Path(a.report))
    elif a.cmd == "rollback":
        reg.rollback(a.name, a.actor, a.reason)
    print(json.dumps(reg.roles(), indent=1))


if __name__ == "__main__":
    _cli()
