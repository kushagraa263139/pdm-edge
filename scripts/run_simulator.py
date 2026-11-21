"""
Standalone Script: Run Sensor Simulator & Publish to OPC UA
===========================================================
"""

import sys
import asyncio
import logging
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from config.settings import settings
from dataset.loader import SCADatasetLoader
from sensor_simulator.simulator import SensorSimulator
from industrial_protocol.opcua_server import IndustrialOPCUAServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("SimulatorRunner")


async def main():
    loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)
    sim = SensorSimulator(loader, mode="transition_demo")
    
    server = IndustrialOPCUAServer()
    await server.init()
    await server.start()
    
    logger.info(f"Simulator streaming mode: {sim.mode} ({sim.total_recordings} recordings in queue)...")
    
    try:
        while True:
            rec = sim.get_next_recording()
            if rec is None:
                break
            logger.info(f"Publishing {rec.recording_id} (Label={rec.ground_truth_label}, RPM={rec.rpm:.1f}) to OPC UA...")
            await server.publish_recording(rec)
            await asyncio.sleep(settings.SIMULATION_INTERVAL_SEC)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Simulator interrupted.")
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
