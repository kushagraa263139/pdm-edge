"""
Standalone Script: Run OPC UA Server
====================================
"""

import sys
import asyncio
import logging
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from config.settings import settings
from industrial_protocol.opcua_server import IndustrialOPCUAServer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("OPCUAServerRunner")


async def main():
    server = IndustrialOPCUAServer()
    await server.init()
    await server.start()
    logger.info(f"OPC UA Server running on {settings.OPCUA_ENDPOINT}. Press Ctrl+C to terminate.")
    try:
        while True:
            await asyncio.sleep(1)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Stopping OPC UA Server...")
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
