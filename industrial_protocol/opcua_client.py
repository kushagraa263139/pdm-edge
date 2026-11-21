"""
OPC UA Client for Edge Telemetry Ingestion
=========================================
Connects to Industrial Plant OPC UA Server, extracts metadata and deserializes
binary vibration payloads into numerical arrays.
"""

import asyncio
import logging
from typing import Optional, Dict, Any, Callable
import numpy as np
from asyncua import Client, ua
from config.settings import settings

logger = logging.getLogger(__name__)


class IndustrialOPCUAClient:
    """
    Edge-side OPC UA Client that ingests pump telemetry and unpacks
    high-frequency vibration waveforms from ByteString payloads.
    """

    def __init__(self, endpoint: str = settings.OPCUA_ENDPOINT):
        self.endpoint = endpoint
        self.client: Optional[Client] = None
        self.idx: int = 0
        self._is_connected = False
        
        # Node handles
        self.node_status = None
        self.node_rpm = None
        self.node_timestamp = None
        self.node_recording_id = None
        self.node_sampling_rate = None
        self.node_sample_count = None
        self.node_sensor_health = None
        self.node_data_quality = None
        self.node_vibration_payload = None

    async def connect(self, retry_count: int = 5, retry_delay: float = 1.0):
        """Connect to server with retries."""
        for attempt in range(1, retry_count + 1):
            try:
                self.client = Client(url=self.endpoint)
                await self.client.connect()
                self._is_connected = True
                
                # Retrieve namespace index
                self.idx = await self.client.get_namespace_index(settings.OPCUA_NAMESPACE_URI)
                
                # Locate nodes
                root = self.client.nodes.root
                pump_path = ["0:Objects", f"{self.idx}:IndustrialPlant", f"{self.idx}:{settings.MACHINE_ID}"]
                pump_node = await root.get_child(pump_path)
                
                self.node_status = await pump_node.get_child([f"{self.idx}:Status"])
                self.node_rpm = await pump_node.get_child([f"{self.idx}:RPM"])
                self.node_timestamp = await pump_node.get_child([f"{self.idx}:Timestamp"])
                self.node_recording_id = await pump_node.get_child([f"{self.idx}:RecordingID"])
                self.node_sampling_rate = await pump_node.get_child([f"{self.idx}:SamplingRate"])
                self.node_sample_count = await pump_node.get_child([f"{self.idx}:VibrationSampleCount"])
                self.node_sensor_health = await pump_node.get_child([f"{self.idx}:SensorHealth"])
                self.node_data_quality = await pump_node.get_child([f"{self.idx}:DataQuality"])
                self.node_vibration_payload = await pump_node.get_child([f"{self.idx}:VibrationPayload"])
                
                logger.info(f"Connected to OPC UA server at {self.endpoint}")
                return
            except Exception as e:
                logger.warning(f"Connection attempt {attempt}/{retry_count} failed: {e}")
                if attempt < retry_count:
                    await asyncio.sleep(retry_delay)
                else:
                    raise ConnectionError(f"Failed to connect to OPC UA server at {self.endpoint}: {e}")

    async def disconnect(self):
        """Disconnect from OPC UA server."""
        if self.client and self._is_connected:
            await self.client.disconnect()
            self._is_connected = False
            logger.info("Disconnected from OPC UA server.")

    async def read_telemetry(self) -> Dict[str, Any]:
        """
        Read the latest telemetry packet and deserialize waveform payload.
        """
        if not self._is_connected:
            raise ConnectionError("Client is not connected to OPC UA server.")
            
        rec_id = await self.node_recording_id.read_value()
        timestamp = await self.node_timestamp.read_value()
        rpm = await self.node_rpm.read_value()
        status = await self.node_status.read_value()
        sampling_rate = await self.node_sampling_rate.read_value()
        sample_count = await self.node_sample_count.read_value()
        sensor_health = await self.node_sensor_health.read_value()
        data_quality = await self.node_data_quality.read_value()
        payload_bytes = await self.node_vibration_payload.read_value()
        
        # Deserialization from ByteString
        raw_signal = np.empty(0, dtype=np.float64)
        if payload_bytes and len(payload_bytes) > 0:
            raw_signal = np.frombuffer(payload_bytes, dtype=np.float64)
            
        return {
            "recording_id": str(rec_id),
            "timestamp": str(timestamp),
            "rpm": float(rpm),
            "status": str(status),
            "sampling_rate": float(sampling_rate),
            "sample_count": int(sample_count),
            "sensor_health": str(sensor_health),
            "data_quality": str(data_quality),
            "raw_data": raw_signal
        }
