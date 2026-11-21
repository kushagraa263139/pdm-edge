"""
Split deployment: sensor simulator + OPC UA server only (stands in for the plant side).
Publishes the SCA Case 4 historical recordings, in order, once each, then keeps serving
the last snapshot. Pair with scripts/run_edge_client.py on the edge side.

    python scripts/run_simulator.py [--mode chronological] [--interval 2.0] [--endpoint ...]
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from config.settings import settings  # noqa: E402
from dataset.loader import SCADatasetLoader  # noqa: E402
from industrial_protocol.opcua_server import IndustrialOPCUAServer  # noqa: E402
from sensor_simulator.simulator import SensorSimulator  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("simulator")


async def main(mode: str, interval: float, endpoint: str):
    sim = SensorSimulator(SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH), mode=mode)
    server = IndustrialOPCUAServer(endpoint=endpoint)
    await server.init()
    await server.start()
    log.info("HISTORICAL REPLAY (%s, %d recordings) on %s", mode, sim.total_recordings, endpoint)
    try:
        while sim.current_index < sim.total_recordings:
            rec = sim.get_next_recording()
            await server.publish_recording(rec)
            log.info("published %s (measured %s, rpm %.1f)", rec.recording_id, rec.timestamp, rec.rpm)
            await asyncio.sleep(interval)
        log.info("End of historical record; serving last snapshot. Ctrl+C to stop.")
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="chronological", choices=["chronological", "transition_demo", "healthy_only", "faulty_only"])
    ap.add_argument("--interval", type=float, default=settings.SIMULATION_INTERVAL_SEC)
    ap.add_argument("--endpoint", default=settings.OPCUA_ENDPOINT)
    a = ap.parse_args()
    asyncio.run(main(a.mode, a.interval, a.endpoint))
