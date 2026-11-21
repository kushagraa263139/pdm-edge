"""Live event stream against a real uvicorn server (scratch DB): the dashboard's data channel."""

import json
import socket
import threading
import time

import httpx
import uvicorn

from server.api import create_app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_sse_stream_delivers_status_and_processing_events(tmp_path):
    port = _free_port()
    app = create_app(db_path=tmp_path / "sse.db", opcua_endpoint="opc.tcp://127.0.0.1:4891/freeopcua/sse/", autostart=False)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/api/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        seen = []
        with httpx.stream("GET", f"{base}/api/stream", timeout=30) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            stepped = False
            t0 = time.time()
            for line in r.iter_lines():
                if line.startswith("event: "):
                    seen.append(line[7:])
                if line.startswith("data: ") and seen[-1] == "recording":
                    payload = json.loads(line[6:])["data"]
                    assert payload["recording_id"] == "test_000" and payload["primary"]["model_name"] == "OrderEnvelopeHealthModel"
                    break
                if seen and not stepped:
                    httpx.post(f"{base}/api/runtime/step", timeout=10)
                    stepped = True
                assert time.time() - t0 < 30
        assert seen[0] == "status" and "recording" in seen
    finally:
        server.should_exit = True
        th.join(timeout=30)
