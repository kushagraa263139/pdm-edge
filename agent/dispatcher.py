"""
Agent dispatcher: synchronous (tests, CLI) or a single background worker thread (server),
so a slow investigation (e.g. an opted-in external LLM) never blocks sensor processing.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Callable, Dict, List, Optional

from agent.orchestrator import MaintenanceAgent

logger = logging.getLogger(__name__)


class AgentDispatcher:
    def __init__(self, agent: MaintenanceAgent, background: bool = False,
                 on_complete: Optional[Callable[[Dict], None]] = None):
        self.agent, self.background, self.on_complete = agent, background, on_complete
        self._q: "queue.Queue[Optional[Dict]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self.completed = 0
        self.failed = 0
        self.busy = False
        if background:
            self._thread = threading.Thread(target=self._worker, name="agent-worker", daemon=True)
            self._thread.start()

    def submit(self, **job) -> Optional[Dict]:
        if not self.background:
            return self._run(job)
        self._q.put(job)
        return None

    def pending(self) -> int:
        return self._q.qsize()

    def drain(self, timeout: float = 60.0) -> None:
        """Block until queued jobs are finished (used by tests and shutdown)."""
        if self.background:
            done = threading.Event()
            self._q.put({"_barrier": done})
            done.wait(timeout)

    def stop(self) -> None:
        if self.background and self._thread:
            self._q.put(None)
            self._thread.join(timeout=10)

    def _run(self, job: Dict) -> Dict:
        self.busy = True
        try:
            res = self.agent.handle(**job)
        finally:
            self.busy = False
        if res.get("status") == "FAILED":
            self.failed += 1
        else:
            self.completed += 1
        if self.on_complete:
            try:
                self.on_complete(res)
            except Exception:
                logger.exception("agent on_complete callback failed")
        return res

    def _worker(self):
        while True:
            job = self._q.get()
            if job is None:
                return
            if "_barrier" in job:
                job["_barrier"].set()
                continue
            try:
                self._run(job)
            except Exception:
                logger.exception("agent worker job failed")
