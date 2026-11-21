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
                self.node_sequence = await pump_node.get_child([f"{self.idx}:SequenceNumber"])
                self._data_nodes = [
                    self.node_recording_id, self.node_timestamp, self.node_rpm,
                    self.node_status, self.node_sampling_rate, self.node_sample_count,
                    self.node_sensor_health, self.node_data_quality, self.node_vibration_payload,
                ]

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

    async def read_telemetry(self, max_attempts: int = 10, retry_delay: float = 0.02) -> Dict[str, Any]:
        """
        Read one consistent telemetry snapshot and deserialize the waveform payload.

        Uses the server's sequence lock: the counter is read before and after a single
        batched Read of all data nodes; an odd counter (update in progress) or a change
        between the two reads means the snapshot may be torn, so the read is retried.
        """
        if not self._is_connected:
            raise ConnectionError("Client is not connected to OPC UA server.")

        for _ in range(max_attempts):
            seq_before = await self.node_sequence.read_value()
            if seq_before % 2 == 1:
                await asyncio.sleep(retry_delay)
                continue
            values = await self.client.read_values(self._data_nodes)
            seq_after = await self.node_sequence.read_value()
            if seq_after == seq_before:
                break
            await asyncio.sleep(retry_delay)
        else:
            raise RuntimeError(f"Could not obtain a consistent OPC UA snapshot after {max_attempts} attempts.")

        (rec_id, timestamp, rpm, status, sampling_rate, sample_count,
         sensor_health, data_quality, payload_bytes) = values

        # Deserialization from ByteString
        raw_signal = np.empty(0, dtype=np.float64)
        if payload_bytes and len(payload_bytes) > 0:
            raw_signal = np.frombuffer(payload_bytes, dtype=np.float64)
            
        return {
            "sequence_number": int(seq_before),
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
