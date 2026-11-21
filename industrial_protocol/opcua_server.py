"""
OPC UA Server with Industrial Pump Information Model
===================================================
Transfers complete 16,384-sample vibration recordings efficiently as ByteString payloads.
"""

import asyncio
import logging
from typing import Optional
import numpy as np
from asyncua import Server, ua
from config.settings import settings
from dataset.loader import VibrationRecording

logger = logging.getLogger(__name__)


class IndustrialOPCUAServer:
    """
    OPC UA Server modeling an industrial pump and rolling-element bearing.
    
    Waveform Transfer Design Decision:
    Transfers 16,384 vibration samples as a single IEEE 754 binary ByteString.
    This avoids 16,384 individual node queries or memory allocations, eliminating
    network protocol overhead and allowing sub-millisecond CPU deserialization.
    """

    def __init__(
        self,
        endpoint: str = settings.OPCUA_ENDPOINT,
        name: str = settings.OPCUA_SERVER_NAME,
        namespace_uri: str = settings.OPCUA_NAMESPACE_URI
    ):
        self.endpoint = endpoint
        self.name = name
        self.namespace_uri = namespace_uri
        self.server: Optional[Server] = None
        self.idx: int = 0
        
        # Node references
        self.node_status = None
        self.node_rpm = None
        self.node_timestamp = None
        self.node_recording_id = None
        self.node_sampling_rate = None
        self.node_sample_count = None
        self.node_sensor_health = None
        self.node_data_quality = None
        self.node_vibration_payload = None

    async def init(self):
        """Initialize server and build information model."""
        self.server = Server()
        await self.server.init()
        self.server.set_endpoint(self.endpoint)
        self.server.set_server_name(self.name)
        
        # Register namespace
        self.idx = await self.server.register_namespace(self.namespace_uri)
        
        # Build Information Model: Objects -> IndustrialPlant -> Pump_01
        objects = self.server.nodes.objects
        plant_obj = await objects.add_object(self.idx, "IndustrialPlant")
        pump_obj = await plant_obj.add_object(self.idx, settings.MACHINE_ID)
        
        # Add telemetry variables
        self.node_status = await pump_obj.add_variable(self.idx, "Status", "STANDBY")
        self.node_rpm = await pump_obj.add_variable(self.idx, "RPM", 0.0)
        self.node_timestamp = await pump_obj.add_variable(self.idx, "Timestamp", "")
        self.node_recording_id = await pump_obj.add_variable(self.idx, "RecordingID", "")
        self.node_sampling_rate = await pump_obj.add_variable(self.idx, "SamplingRate", 8192.0)
        self.node_sample_count = await pump_obj.add_variable(self.idx, "VibrationSampleCount", 0)
        self.node_sensor_health = await pump_obj.add_variable(self.idx, "SensorHealth", "OK")
        self.node_data_quality = await pump_obj.add_variable(self.idx, "DataQuality", "GOOD")
        
        # ByteString payload node for high-speed waveform transfer
        empty_payload = b""
        self.node_vibration_payload = await pump_obj.add_variable(
            self.idx, "VibrationPayload", empty_payload, ua.VariantType.ByteString
        )
        
        # Snapshot sequence counter (see publish_recording). Read-only for clients.
        self._sequence = 0
        self.node_sequence = await pump_obj.add_variable(
            self.idx, "SequenceNumber", ua.Variant(0, ua.VariantType.UInt32)
        )
            
        logger.info(f"OPC UA Server initialized on {self.endpoint} (Namespace: {self.namespace_uri})")

    async def start(self):
        """Start the OPC UA server."""
        if not self.server:
            await self.init()
        await self.server.start()
        logger.info("OPC UA Server listening for client connections.")

    async def stop(self):
        """Stop the OPC UA server."""
        if self.server:
            await self.server.stop()
            logger.info("OPC UA Server stopped.")

    async def publish_recording(self, recording: VibrationRecording):
        """
        Publish a complete vibration recording into the OPC UA address space.
        """
        if not self.server or not self.node_vibration_payload:
            raise RuntimeError("OPC UA server is not initialized.")
            
        raw_signal = recording.raw_data.astype(np.float64)
        payload_bytes = raw_signal.tobytes()

        # Status describes the machine's operating state as a real sensor/PLC would
        # know it (running vs stopped). Dataset ground-truth labels are NEVER put on
        # the wire: a sensor cannot know whether its bearing is faulty.
        status_str = "RUNNING" if float(recording.rpm) > 0.0 else "STOPPED"

        # Sequence lock: odd value = update in progress, even = consistent snapshot.
        # Clients read the counter before and after the data and retry on mismatch.
        self._sequence += 1
        await self.node_sequence.write_value(ua.Variant(self._sequence, ua.VariantType.UInt32))

        await self.node_status.write_value(status_str)
        await self.node_rpm.write_value(float(recording.rpm))
        await self.node_timestamp.write_value(str(recording.timestamp))
        await self.node_recording_id.write_value(str(recording.recording_id))
        await self.node_sampling_rate.write_value(float(recording.sampling_rate))
        await self.node_sample_count.write_value(int(len(raw_signal)))
        await self.node_sensor_health.write_value("OK")
        await self.node_data_quality.write_value("GOOD")
        
        # Write binary payload
        await self.node_vibration_payload.write_value(
            ua.Variant(payload_bytes, ua.VariantType.ByteString)
        )

        self._sequence += 1
        await self.node_sequence.write_value(ua.Variant(self._sequence, ua.VariantType.UInt32))

        logger.debug(
            f"Published {recording.recording_id} to OPC UA (RPM: {recording.rpm:.1f}, "
            f"Samples: {len(raw_signal)}, Bytes: {len(payload_bytes)})"
        )
