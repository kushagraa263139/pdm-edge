"""
Unit Tests for OPC UA Communication Protocol
============================================
"""

import pytest
import asyncio
import numpy as np
from industrial_protocol.opcua_server import IndustrialOPCUAServer
from industrial_protocol.opcua_client import IndustrialOPCUAClient
from dataset.loader import VibrationRecording


@pytest.mark.asyncio
async def test_opcua_server_client_roundtrip():
    # Use dynamic port to avoid collision during testing
    test_endpoint = "opc.tcp://127.0.0.1:4841/freeopcua/test_server/"
    
    server = IndustrialOPCUAServer(endpoint=test_endpoint)
    await server.init()
    await server.start()
    
    client = IndustrialOPCUAClient(endpoint=test_endpoint)
    try:
        await client.connect(retry_count=5, retry_delay=0.5)
        
        # Create a mock 16,384-sample recording
        raw_test = np.sin(np.linspace(0, 100, 16384))
        rec = VibrationRecording(
            recording_id="test_mock_001",
            split="test",
            index=0,
            raw_data=raw_test,
            sampling_rate=8192.0,
            rpm=1140.5,
            timestamp="2022-01-01T00:00:00",
            ground_truth_label=0
        )
        
        # Publish
        await server.publish_recording(rec)
        
        # Read back via client
        telemetry = await client.read_telemetry()
        
        assert telemetry["recording_id"] == "test_mock_001"
        assert telemetry["rpm"] == 1140.5
        assert telemetry["sample_count"] == 16384
        assert len(telemetry["raw_data"]) == 16384
        # Verify waveform payload deserialization matches sent data exactly
        np.testing.assert_allclose(telemetry["raw_data"], raw_test, atol=1e-12)
        
    finally:
        await client.disconnect()
        await server.stop()
