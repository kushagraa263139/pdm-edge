"""
Standalone Script: Run OPC UA Edge Client & Processor Loop
==========================================================
"""

import sys
import asyncio
import logging
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from config.settings import settings
from industrial_protocol.opcua_client import IndustrialOPCUAClient
from edge.edge_processor import EdgeProcessor
from database.repository import DatabaseRepository

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("EdgeClientRunner")


async def main():
    client = IndustrialOPCUAClient()
    db = DatabaseRepository()
    processor = EdgeProcessor(db_repository=db)
    
    await client.connect(retry_count=10, retry_delay=2.0)
    logger.info("Edge Client connected. Polling for incoming vibration telemetry...")
    
    last_recording_id = None
    
    try:
        while True:
            telemetry = await client.read_telemetry()
            rec_id = telemetry["recording_id"]
            
            if rec_id and rec_id != last_recording_id and len(telemetry["raw_data"]) > 0:
                last_recording_id = rec_id
                logger.info(f"Received new telemetry: {rec_id} (RPM={telemetry['rpm']:.1f}, Samples={len(telemetry['raw_data'])})")
                res = processor.process_telemetry(telemetry)
                if res["is_anomaly"]:
                    logger.warning(f"*** ANOMALY DETECTED on {rec_id} (Score: {res['inference']['anomaly_score']}) ***")
                else:
                    logger.info(f"Condition NORMAL on {rec_id} (Score: {res['inference']['anomaly_score']})")
                    
            await asyncio.sleep(0.5)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Edge Client stopped.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
