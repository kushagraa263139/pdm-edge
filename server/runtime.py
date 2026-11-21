"""
Live runtime: replay simulator -> OPC UA -> edge acquisition -> processing -> event bus
========================================================================================
Runs inside the API server process (one asyncio loop + one processing thread):

  replay task      publishes the next SCA recording to the OPC UA server every `interval_s`
                   (HISTORICAL REPLAY, clearly labelled; optional TEST fault injection)
  acquisition task the edge OPC UA client detects a new snapshot via the sequence counter,
                   reads it atomically and hands it to the EdgeProcessor on a worker thread;
                   reconnects with back-off if the connection drops
  event bus        pushes processed recordings, alarm transitions, agent runs and status to
                   dashboard clients (Server-Sent Events)

The replay position and mode are persisted, so a restart continues where it stopped.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Deque, Dict, List, Optional

import numpy as np

from agent.dispatcher import AgentDispatcher
from agent.orchestrator import MaintenanceAgent
from config.assets import get_kinematics
from config.clock import utc_now_iso
from config.settings import settings
from database.connection import get_db_connection
from database.repository import DatabaseRepository
from dataset.loader import SCADatasetLoader, VibrationRecording
from edge.edge_processor import EdgeProcessor
from edge.envelope import envelope_spectrum
from industrial_protocol.opcua_client import IndustrialOPCUAClient
from industrial_protocol.opcua_server import IndustrialOPCUAServer
from sensor_simulator.simulator import SensorSimulator

logger = logging.getLogger(__name__)

DATA_SOURCE = {
    "kind": "HISTORICAL_REPLAY",
    "label": "Historical replay - SCA Bearing Dataset v2, Case 4 (test.mat), streamed through the OPC UA simulator",
    "measurement_period": "2021-09-25 to 2022-01-23 (original timestamps, ~1 snapshot/day)",
    "note": "Not a live physical sensor. Processing time and original measurement time are shown separately.",
}
FAULT_TYPES = ("NAN_VALUES", "FLATLINE", "SHORT_PAYLOAD", "RPM_ZERO")
MODES = ("chronological", "transition_demo", "healthy_only", "faulty_only")


class EventBus:
    def __init__(self):
        self._subs: List[asyncio.Queue] = []
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._subs:
            self._subs.remove(q)

    def _put(self, event: Dict) -> None:
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(event)

    def publish(self, kind: str, data: Any) -> None:
        event = {"type": kind, "data": data, "ts": utc_now_iso()}
        if self.loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self._put(event)
        else:
            self.loop.call_soon_threadsafe(self._put, event)


def decimate_minmax(x: np.ndarray, buckets: int = 1024):
    n = len(x) // buckets * buckets
    v = x[:n].reshape(buckets, -1)
    mn, mx = v.min(axis=1), v.max(axis=1)
    out = np.empty(buckets * 2)
    out[0::2], out[1::2] = mn, mx
    return out


class Runtime:
    def __init__(self, db: DatabaseRepository, endpoint: str = settings.OPCUA_ENDPOINT,
                 interval_s: float = settings.SIMULATION_INTERVAL_SEC, agent_background: bool = True):
        self.db, self.endpoint = db, endpoint
        self.bus = EventBus()
        self.dispatcher = AgentDispatcher(MaintenanceAgent(db, settings.MACHINE_ID), background=agent_background,
                                          on_complete=lambda r: self.bus.publish("agent_run", r))
        self.processor = EdgeProcessor(db_repository=db, dispatcher=self.dispatcher)
        self.loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)
        state = self._load_state()
        self.mode = state.get("mode", "chronological")
        self.sim = SensorSimulator(self.loader, mode=self.mode)
        self.sim._current_index = int(state.get("position", 0)) % max(self.sim.total_recordings, 1)
        self.interval_s = float(state.get("interval_s", interval_s))
        self.running = False
        self.server: Optional[IndustrialOPCUAServer] = None
        self.client: Optional[IndustrialOPCUAClient] = None
        self.server_up = False
        self.client_connected = False
        self.reconnects = 0
        self.last_sequence: Optional[int] = None
        self.last_published: Optional[Dict] = None
        self.pending_faults: Deque[str] = deque()
        self.injected = 0
        self.processed = 0
        self.invalid = 0
        self.errors: Deque[Dict] = deque(maxlen=200)
        self.proc_ms: Deque[float] = deque(maxlen=50)
        self.latest: Optional[Dict] = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="edge")
        self._tasks: List[asyncio.Task] = []
        self._new_data = asyncio.Event()
        self._publish_lock = asyncio.Lock()
        self.started_at = utc_now_iso()

    # ------------------------------------------------------------ persistence
    def _load_state(self) -> Dict:
        rows = self.db.query("SELECT key, value FROM runtime_state")
        return {r["key"]: json.loads(r["value"]) for r in rows}

    def _save_state(self) -> None:
        conn = get_db_connection(self.db.db_path)
        try:
            with conn:
                for k, v in (("mode", self.mode), ("position", self.sim.current_index), ("interval_s", self.interval_s)):
                    conn.execute("INSERT INTO runtime_state (key, value, updated_at) VALUES (?, ?, ?) "
                                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                                 (k, json.dumps(v), utc_now_iso()))
        finally:
            conn.close()

    def _error(self, component: str, message: str) -> None:
        e = {"ts": utc_now_iso(), "component": component, "message": message}
        self.errors.appendleft(e)
        logger.error("%s: %s", component, message)
        try:
            self.db.log_system_message(component, "ERROR", message)
        except Exception:
            pass  # DB may be the failing component; the in-memory log still has it
        self.bus.publish("error", e)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.bus.loop = asyncio.get_running_loop()
        await self._start_server()
        await self._connect_client()
        self._tasks = [asyncio.create_task(self._replay_loop(), name="replay"),
                       asyncio.create_task(self._acquisition_loop(), name="acquisition")]

    async def stop(self) -> None:
        self.running = False
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        if self.client and self.client_connected:
            try:
                await self.client.disconnect()
            except Exception:
                pass
        if self.server and self.server_up:
            await self.server.stop()
        self.server_up = self.client_connected = False
        self.dispatcher.drain(timeout=30)
        self.dispatcher.stop()
        self._executor.shutdown(wait=True)
        self._save_state()

    async def _start_server(self) -> None:
        self.server = IndustrialOPCUAServer(endpoint=self.endpoint)
        await self.server.init()
        await self.server.start()
        self.server_up = True

    async def _connect_client(self, retries: int = 5) -> bool:
        self.client = IndustrialOPCUAClient(endpoint=self.endpoint)
        try:
            await self.client.connect(retry_count=retries, retry_delay=0.5)
            self.client_connected = True
            return True
        except Exception as e:
            self.client_connected = False
            self._error("OPCUA_CLIENT", f"connect failed: {e}")
            return False

    async def simulate_opcua_outage(self, seconds: float) -> None:
        """Test hook: stop the OPC UA server for `seconds`, then restart it (edge must reconnect)."""
        async with self._publish_lock:
            await self.server.stop()
            self.server_up = False
            self.bus.publish("status", self.status())
            await asyncio.sleep(seconds)
            await self._start_server()
        self.bus.publish("status", self.status())

    # ------------------------------------------------------------ controls
    def set_running(self, running: bool) -> None:
        self.running = running
        self._save_state()
        self.bus.publish("status", self.status())

    def configure(self, mode: Optional[str] = None, interval_s: Optional[float] = None) -> None:
        if mode is not None:
            if mode not in MODES:
                raise ValueError(f"mode must be one of {MODES}")
            if mode != self.mode:
                self.mode = mode
                self.sim.set_mode(mode)
        if interval_s is not None:
            if not 0.2 <= interval_s <= 3600:
                raise ValueError("interval_s must be between 0.2 and 3600")
            self.interval_s = float(interval_s)
        self._save_state()
        self.bus.publish("status", self.status())

    def reset_position(self) -> None:
        self.sim.reset()
        self._save_state()
        self.bus.publish("status", self.status())

    def inject_fault(self, fault_type: str, count: int = 1) -> None:
        if fault_type not in FAULT_TYPES:
            raise ValueError(f"fault_type must be one of {FAULT_TYPES}")
        if not 1 <= count <= 20:
            raise ValueError("count must be 1..20")
        self.pending_faults.extend([fault_type] * count)
        self.bus.publish("status", self.status())

    async def step(self) -> Dict:
        """Publish exactly one recording now (does not wait for processing)."""
        return await self._publish_next()

    # ------------------------------------------------------------ replay (simulator side)
    async def _publish_next(self) -> Dict:
        async with self._publish_lock:
            if not self.server_up:
                raise RuntimeError("OPC UA server is down")
            if self.sim.current_index >= self.sim.total_recordings:
                # Historical replay ends with the record; it does not silently loop back in time.
                self.running = False
                self._save_state()
                self.bus.publish("status", self.status())
                raise ValueError("Replay reached the end of the historical record; use 'Restart sequence' to replay again")
            rec = self.sim.get_next_recording()
            fault = self.pending_faults.popleft() if self.pending_faults else None
            if fault:
                rec = self._apply_fault(rec, fault)
            await self.server.publish_recording(rec)
            self.last_published = {"recording_id": rec.recording_id, "measurement_ts": rec.timestamp,
                                   "published_at": utc_now_iso(), "t": time.perf_counter(), "test_injection": fault}
            if self.sim.current_index >= self.sim.total_recordings:
                self.running = False          # end of the historical record: finished and running never coexist
                self.bus.publish("status", self.status())
            self._save_state()
            self._new_data.set()
            return {k: v for k, v in self.last_published.items() if k != "t"}

    def _apply_fault(self, rec: VibrationRecording, fault: str) -> VibrationRecording:
        r = copy.copy(rec)
        self.injected += 1
        r.recording_id = f"{rec.recording_id}_inj{self.injected}"
        x = np.array(rec.raw_data, dtype=np.float64, copy=True)
        if fault == "NAN_VALUES":
            x[::97] = np.nan
        elif fault == "FLATLINE":
            x[:] = 0.0
        elif fault == "SHORT_PAYLOAD":
            x = x[:8192]
        elif fault == "RPM_ZERO":
            r.rpm = 0.0
        r.raw_data = x
        return r

    async def _replay_loop(self) -> None:
        while True:
            try:
                if self.running and self.server_up:
                    if self.sim.current_index >= self.sim.total_recordings:
                        self.running = False
                        self._save_state()
                        self.bus.publish("status", self.status())
                        continue
                    await self._publish_next()
                    await asyncio.sleep(self.interval_s)
                else:
                    await asyncio.sleep(0.2)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._error("SIMULATOR", f"publish failed: {e}")
                await asyncio.sleep(1.0)

    # ------------------------------------------------------------ acquisition (edge side)
    async def _acquisition_loop(self) -> None:
        backoff = 0.5
        while True:
            try:
                try:
                    await asyncio.wait_for(self._new_data.wait(), timeout=1.0)
                except asyncio.TimeoutError:
                    pass
                self._new_data.clear()
                if not self.client_connected:
                    if not self.server_up:
                        continue
                    self.reconnects += 1
                    if not await self._connect_client(retries=1):
                        await asyncio.sleep(backoff)
                        backoff = min(backoff * 2, 10.0)
                        continue
                    backoff = 0.5
                    self.bus.publish("status", self.status())
                tel = await self.client.read_telemetry()
                seq = tel["sequence_number"]
                if seq == 0 or seq == self.last_sequence or not tel["recording_id"]:
                    continue
                self.last_sequence = seq
                loop = asyncio.get_running_loop()
                t0 = time.perf_counter()
                res = await loop.run_in_executor(self._executor, self._process, tel)
                self.proc_ms.append((time.perf_counter() - t0) * 1e3)
                self.bus.publish("recording", res)
                for t in res.get("alarm_transitions", []):
                    self.bus.publish("alarm", t)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if self.client_connected:
                    self._error("OPCUA_CLIENT", f"acquisition failed, will reconnect: {type(e).__name__}: {e}")
                self.client_connected = False
                try:
                    await self.client.disconnect()
                except Exception:
                    pass
                self.bus.publish("status", self.status())

    def _process(self, tel: Dict) -> Dict:
        """Runs on the edge worker thread."""
        try:
            res = self.processor.process_telemetry(tel)
        except Exception as e:
            self._error("EDGE_PROCESSOR", f"{tel.get('recording_id')}: {type(e).__name__}: {e}")
            return {"success": False, "status": "PROCESSING_ERROR", "recording_id": tel.get("recording_id"), "error": str(e)}
        self.processed += 1
        if not res["success"]:
            self.invalid += 1
        latency = None
        if self.last_published and self.last_published["recording_id"] == tel["recording_id"]:
            latency = (time.perf_counter() - self.last_published["t"]) * 1e3
        self.latest = self._live_view(tel, res, latency)
        return {k: res.get(k) for k in ("success", "status", "recording_id", "timestamp", "rpm", "is_anomaly",
                                        "alarm_transitions", "error")} | {
            "primary": res.get("inference"), "shadow": res.get("shadow"), "latency_ms": latency}

    def _live_view(self, tel: Dict, res: Dict, latency: Optional[float]) -> Dict:
        x = np.asarray(tel["raw_data"], dtype=np.float64)
        view: Dict[str, Any] = {
            "recording_id": tel["recording_id"], "measurement_ts": tel["timestamp"], "processed_at": utc_now_iso(),
            "rpm": tel["rpm"], "sampling_rate": tel["sampling_rate"], "sample_count": tel["sample_count"],
            "sequence_number": tel["sequence_number"], "opcua_status": tel["status"], "data_quality": tel["data_quality"],
            "sensor_health": tel["sensor_health"], "valid": res["success"], "validation_status": res["status"],
            "error": res.get("error"), "latency_ms": latency,
            "test_injection": (self.last_published or {}).get("test_injection")
            if (self.last_published or {}).get("recording_id") == tel["recording_id"] else None,
        }
        if res["success"]:
            view.update({"features": res["features"], "primary": res["inference"], "shadow": res["shadow"]})
            if len(x) and np.all(np.isfinite(x)):
                x = x - x.mean()
                view["waveform"] = {"duration_s": len(x) / tel["sampling_rate"], "points": decimate_minmax(x).round(4).tolist()}
                env = next((s for s in [res["inference"]] + res["shadow"]
                            if (s.get("details") or {}).get("attribution")), None)
                band_key = ((env or {}).get("details", {}).get("dominant_band") or {}).get(
                    (env or {}).get("details", {}).get("attribution")) or "2000-3900"
                lo, hi = (float(b) for b in band_key.split("-"))
                f, S = envelope_spectrum(x, tel["sampling_rate"], (lo, hi))
                m = f <= 600
                fr = tel["rpm"] / 60.0
                kin = get_kinematics(settings.MACHINE_ID).orders()
                view["envelope_spectrum"] = {
                    "band_hz": [lo, hi], "freq_hz": f[m].round(3).tolist(), "amplitude": S[m].round(5).tolist(),
                    "markers": [{"order": k, "harmonic": h, "freq_hz": round(mult * fr * h, 2)}
                                for k, mult in kin.items() for h in (1, 2, 3) if mult * fr * h <= 600],
                    "shaft_hz": round(fr, 3)}
        return view

    # ------------------------------------------------------------ status
    def status(self) -> Dict:
        return {
            "data_source": DATA_SOURCE,
            "replay": {"running": self.running, "mode": self.mode, "interval_s": self.interval_s,
                       "position": self.sim.current_index, "total": self.sim.total_recordings,
                       "finished": self.sim.current_index >= self.sim.total_recordings,
                       "pending_test_faults": list(self.pending_faults), "last_published": {
                           k: v for k, v in (self.last_published or {}).items() if k != "t"} or None},
            "opcua": {"endpoint": self.endpoint, "server_running": self.server_up, "client_connected": self.client_connected,
                      "last_sequence": self.last_sequence, "reconnect_attempts": self.reconnects,
                      "security": "None (no certificates / user authentication configured)"},
            "edge": {"processed": self.processed, "invalid": self.invalid,
                     "avg_processing_ms": round(float(np.mean(self.proc_ms)), 1) if self.proc_ms else None,
                     "primary_model": self.processor.primary.name, "shadow_models": [s.name for s in self.processor.shadows]},
            "agent": {"background": self.dispatcher.background, "queued": self.dispatcher.pending(),
                      "busy": self.dispatcher.busy, "completed": self.dispatcher.completed, "failed": self.dispatcher.failed},
            "errors_recent": list(self.errors)[:20],
            "started_at": self.started_at,
        }
