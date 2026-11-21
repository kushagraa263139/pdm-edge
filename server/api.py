"""
HTTP API + live event stream + dashboard hosting (single process).

    uvicorn server.api:app --port 8000          (or: python main.py serve)

REST under /api, Server-Sent Events at /api/stream, built dashboard (frontend/dist) at /.
Governance-rule violations return 409 with the rule's message; unknown ids return 404.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config.settings import settings
from database.repository import DatabaseRepository
from server.runtime import FAULT_TYPES, MODES, Runtime
from server.services import Services

logger = logging.getLogger(__name__)
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class Actor(BaseModel):
    actor: str = Field(min_length=2, max_length=120)


class AckIn(Actor):
    comment: Optional[str] = None


class CloseIn(Actor):
    comment: str = Field(min_length=10)


class DecisionIn(Actor):
    decision: Literal["ACCEPT", "REJECT", "REQUEST_REVISION"]
    comments: Optional[str] = None


class MaintenanceIn(Actor):
    maintenance_type: Literal["BEARING_REPLACEMENT", "REINSTALLATION", "LUBRICATION", "ALIGNMENT", "INSPECTION", "OTHER"]
    performed_at: str = Field(description="Time on the measurement timeline (ISO 8601)")
    description: str = ""
    related_alarm_id: Optional[str] = None


class CommentIn(Actor):
    comment: str = ""


class ReasonIn(Actor):
    reason: str = Field(min_length=10)


class ProposeIn(Actor):
    maintenance_id: str


class ModelIn(Actor):
    name: str


class ModelRollbackIn(ReasonIn):
    name: str


class RuntimeConfigIn(BaseModel):
    mode: Optional[Literal[MODES]] = None  # type: ignore[valid-type]
    interval_s: Optional[float] = None


class InjectIn(BaseModel):
    fault_type: Literal[FAULT_TYPES]  # type: ignore[valid-type]
    count: int = 1


def create_app(db_path: Optional[Path] = None, opcua_endpoint: Optional[str] = None, autostart: Optional[bool] = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = DatabaseRepository(db_path=Path(db_path or settings.DATABASE_PATH))
        rt = Runtime(db, endpoint=opcua_endpoint or settings.OPCUA_ENDPOINT)
        await rt.start()
        app.state.rt, app.state.svc = rt, Services(db, rt)
        if autostart if autostart is not None else os.getenv("PDM_AUTOSTART", "false").lower() == "true":
            rt.set_running(True)
        yield
        await rt.stop()

    app = FastAPI(title="PdM Edge - Predictive Maintenance & Agentic Decision Support", version="2.0.0", lifespan=lifespan)

    @app.exception_handler(KeyError)
    async def _nf(_: Request, e: KeyError):
        return JSONResponse(status_code=404, content={"detail": f"not found: {e}"})

    @app.exception_handler(ValueError)
    async def _rule(_: Request, e: ValueError):  # AlarmError, GovernanceError, PromotionError subclass ValueError
        return JSONResponse(status_code=409, content={"detail": str(e)})

    def svc(request: Request) -> Services:
        return request.app.state.svc

    def rt(request: Request) -> Runtime:
        return request.app.state.rt

    # ---------------------------------------------------------------- reads
    @app.get("/api/health")
    def health(request: Request):
        s = rt(request).status()
        return {"ok": True, "opcua_connected": s["opcua"]["client_connected"], "replay_running": s["replay"]["running"]}

    @app.get("/api/overview")
    def overview(request: Request):
        return svc(request).overview()

    @app.get("/api/telemetry/latest")
    def telemetry_latest(request: Request):
        return {"latest": rt(request).latest, "data_source": rt(request).status()["data_source"]}

    @app.get("/api/telemetry/history")
    def telemetry_history(request: Request, limit: int = 300):
        return svc(request).telemetry_history(min(max(limit, 1), 2000))

    @app.get("/api/models")
    def models(request: Request):
        return svc(request).models()

    @app.get("/api/alarms")
    def alarms(request: Request, include_closed: bool = True):
        return svc(request).alarms.list_alarms(include_closed=include_closed, limit=200)

    @app.get("/api/alarms/{alarm_id}")
    def alarm(alarm_id: str, request: Request):
        return svc(request).alarm_detail(alarm_id)

    @app.get("/api/recommendations")
    def recommendations(request: Request, status: Optional[str] = None):
        return svc(request).recommendations(status)

    @app.get("/api/recommendations/{rec_id}")
    def recommendation(rec_id: str, request: Request):
        return svc(request).recommendation_detail(rec_id)

    @app.get("/api/agent/runs")
    def agent_runs(request: Request):
        return svc(request).agent_runs()

    @app.get("/api/agent/runs/{run_id}")
    def agent_run(run_id: str, request: Request):
        return svc(request).agent_run_detail(run_id)

    @app.get("/api/agent/status")
    def agent_status(request: Request):
        return svc(request).agent_status()

    @app.get("/api/knowledge/search")
    def kb_search(q: str, request: Request, k: int = 5):
        return svc(request).kb.search(q, k=min(k, 10))

    @app.get("/api/governance")
    def governance(request: Request):
        return svc(request).governance()

    @app.get("/api/system")
    def system(request: Request):
        return svc(request).system()

    # ---------------------------------------------------------------- human actions
    @app.post("/api/alarms/{alarm_id}/acknowledge")
    def ack(alarm_id: str, body: AckIn, request: Request):
        return svc(request).acknowledge(alarm_id, body.actor, body.comment)

    @app.post("/api/alarms/{alarm_id}/close")
    def close(alarm_id: str, body: CloseIn, request: Request):
        return svc(request).close(alarm_id, body.actor, body.comment)

    @app.post("/api/recommendations/{rec_id}/decision")
    def decide(rec_id: str, body: DecisionIn, request: Request):
        return svc(request).decide(rec_id, body.actor, body.decision, body.comments)

    @app.post("/api/maintenance")
    def maintenance(body: MaintenanceIn, request: Request):
        return svc(request).record_maintenance(body.maintenance_type, body.performed_at, body.actor,
                                               body.description, body.related_alarm_id)

    @app.post("/api/maintenance/{mid}/verify")
    def verify(mid: str, body: CommentIn, request: Request):
        return svc(request).verify_maintenance(mid, body.actor, body.comment)

    @app.post("/api/baselines/propose")
    def propose(body: ProposeIn, request: Request):
        return svc(request).propose_baseline(body.maintenance_id, body.actor)

    @app.post("/api/baselines/{vid}/approve")
    def approve(vid: str, body: CommentIn, request: Request):
        return svc(request).approve_baseline(vid, body.actor, body.comment)

    @app.post("/api/baselines/{vid}/decline")
    def decline(vid: str, body: ReasonIn, request: Request):
        return svc(request).decline_baseline(vid, body.actor, body.reason)

    @app.post("/api/baselines/{vid}/rollback")
    def rollback_baseline(vid: str, body: ReasonIn, request: Request):
        return svc(request).rollback_baseline(vid, body.actor, body.reason)

    @app.post("/api/models/promote")
    def promote(body: ModelIn, request: Request):
        return svc(request).promote(body.name, body.actor)

    @app.post("/api/models/rollback")
    def rollback_model(body: ModelRollbackIn, request: Request):
        return svc(request).rollback_model(body.name, body.actor, body.reason)

    # ---------------------------------------------------------------- runtime controls
    @app.get("/api/runtime")
    def runtime_status(request: Request):
        return rt(request).status()

    @app.post("/api/runtime/start")
    def start(request: Request):
        rt(request).set_running(True)
        return rt(request).status()

    @app.post("/api/runtime/stop")
    def stop(request: Request):
        rt(request).set_running(False)
        return rt(request).status()

    @app.post("/api/runtime/step")
    async def step(request: Request):
        return await rt(request).step()

    @app.post("/api/runtime/reset")
    def reset(request: Request):
        rt(request).reset_position()
        return rt(request).status()

    @app.post("/api/runtime/config")
    def configure(body: RuntimeConfigIn, request: Request):
        rt(request).configure(body.mode, body.interval_s)
        return rt(request).status()

    @app.post("/api/runtime/inject")
    def inject(body: InjectIn, request: Request):
        rt(request).inject_fault(body.fault_type, body.count)
        return rt(request).status()

    # ---------------------------------------------------------------- live stream
    @app.get("/api/stream")
    async def stream(request: Request):
        runtime = rt(request)
        q = runtime.bus.subscribe()

        async def gen():
            try:
                yield f"event: status\ndata: {json.dumps(runtime.status(), default=str)}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"event: {ev['type']}\ndata: {json.dumps(ev, default=str)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": heartbeat\n\n"
            finally:
                runtime.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------------------------------------------------------------- dashboard
    if (DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        index = DIST / "index.html"
        if not index.exists():
            return JSONResponse(status_code=503, content={"detail": "Dashboard not built. Run: cd frontend && npm install && npm run build"})
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(index)

    return app


app = create_app()
