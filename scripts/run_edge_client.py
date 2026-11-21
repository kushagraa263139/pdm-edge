"""
Split deployment: edge process only.
Connects to an OPC UA server (the simulator, or a real plant server exposing the same
Pump_01 information model), acquires each new snapshot (sequence counter), and runs the
full edge pipeline: validation -> primary + shadow models -> alarms -> offline agent.

    python scripts/run_edge_client.py [--endpoint opc.tcp://host:4840/freeopcua/server/] [--db path]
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
from database.repository import DatabaseRepository  # noqa: E402
from edge.edge_processor import EdgeProcessor  # noqa: E402
from industrial_protocol.opcua_client import IndustrialOPCUAClient  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("edge")


async def main(endpoint: str, db_path: Path, poll_s: float = 0.5):
    processor = EdgeProcessor(db_repository=DatabaseRepository(db_path=db_path))
    client = IndustrialOPCUAClient(endpoint=endpoint)
    await client.connect(retry_count=10, retry_delay=2.0)
    log.info("Edge connected to %s; primary=%s shadow=%s", endpoint, processor.primary.name, [s.name for s in processor.shadows])
    last_seq = None
    try:
        while True:
            try:
                tel = await client.read_telemetry()
            except Exception as e:
                log.warning("Read failed (%s); reconnecting", e)
                await client.connect(retry_count=30, retry_delay=2.0)
                continue
            if tel["sequence_number"] and tel["sequence_number"] != last_seq and tel["recording_id"]:
                last_seq = tel["sequence_number"]
                res = processor.process_telemetry(tel)
                if not res["success"]:
                    log.error("%s rejected: %s", res["recording_id"], res.get("error"))
                else:
                    inf = res["inference"]
                    log.info("%s %s score=%.3f thr=%.3f%s", res["recording_id"], inf["model_name"], inf["anomaly_score"],
                             inf["threshold"], "  ANOMALY" if inf["is_anomaly"] else "")
                for t in res.get("alarm_transitions", []):
                    log.warning("ALARM %s %s severity=%s", t["transition"], t["alarm_id"], t.get("severity"))
            await asyncio.sleep(poll_s)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await client.disconnect()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default=settings.OPCUA_ENDPOINT)
    ap.add_argument("--db", type=Path, default=settings.DATABASE_PATH)
    a = ap.parse_args()
    asyncio.run(main(a.endpoint, a.db))
