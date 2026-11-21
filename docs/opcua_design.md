# OPC UA Information Model & High-Frequency Waveform Transfer Design

## 1. The Industrial Communication Challenge

In industrial condition monitoring, vibration sensors acquire high-frequency waveforms (e.g., 8,192 samples/second for 2.0 seconds = 16,384 samples per measurement).

A naive implementation of an OPC UA server might attempt to expose each vibration sample as an individual `Double` variable in the address space:
```
Pump_01
 ├── Vibration_Sample_00001
 ├── Vibration_Sample_00002
 ...
 └── Vibration_Sample_16384
```

### Why Individual Scalar Nodes Fail in Industrial Practice:
1. **Address Space Explosion:** Creating 16,384 individual OPC UA nodes requires allocating 16,384 node IDs, browse names, reference pointers, and memory blocks inside the server runtime.
2. **Serialization & Network Overhead:** Reading 16,384 independent scalar nodes generates massive OPC UA request/response headers, resulting in hundreds of network roundtrips or multi-megabyte XML/binary transport overheads.
3. **CPU Lockup on Edge Hardware:** On resource-constrained, CPU-based industrial gateways (e.g., Siemens IOT2050, Advantech UNO, Raspberry Pi CM4), polling or updating 16,384 nodes per second leads to CPU thrashing and missed real-time deadlines.

---

## 2. Selected Architecture: Binary ByteString Transfer

In accordance with the **VDMA OPC UA Companion Specification for Condition Monitoring** and **IEC 62541**, we separate lightweight scalar telemetry metadata from heavy waveform payloads.

### The Information Model
```
Root
 └── Objects
      └── IndustrialPlant (Namespace Index: 2)
           └── Pump_01
                ├── Status                  (String: 'RUNNING' | 'STOPPED')  — operating state only; never a fault label
                ├── RPM                     (Double: e.g. 1100.5)
                ├── Timestamp               (String: ISO 8601 UTC)
                ├── RecordingID             (String: e.g. 'test_089')
                ├── SamplingRate            (Double: 8192.0 Hz)
                ├── VibrationSampleCount    (Int32: 16384)
                ├── SensorHealth            (String: 'OK' | 'DEGRADED')
                ├── DataQuality             (String: 'GOOD' | 'UNCERTAIN')
                ├── VibrationPayload        (ByteString: IEEE 754 Binary Buffer)
                └── SequenceNumber          (UInt32: snapshot sequence lock; odd = update in progress)
```

---

## 3. Implementation Details & Performance Metrics

### Binary Serialization (Server-Side)
```python
# Convert numpy float64 array (16,384 elements) to contiguous binary buffer
payload_bytes = raw_signal.astype(np.float64).tobytes()
# Total size = 16,384 * 8 bytes = 131,072 bytes (exactly 128 KB)

# Publish atomically as an OPC UA ByteString variant
await node_vibration_payload.write_value(
    ua.Variant(payload_bytes, ua.VariantType.ByteString)
)
```

### Consistent snapshots (sequence lock)
The server increments `SequenceNumber` to an odd value before writing a recording and to the next even value after the
payload is written. The edge client reads the counter, reads all data nodes in **one** batched `Read`, then reads the
counter again; an odd value or a change means a torn read and the client retries. New data is detected by a changed even
counter, so the edge needs no knowledge of the simulator. Telemetry nodes are not writable by clients.

Ground-truth labels are never part of the information model: a sensor cannot know whether its bearing is faulty.

### Binary Deserialization (Client-Side)
```python
payload_bytes = await node_vibration_payload.read_value()

# Zero-copy memory view unpack in Python/C
raw_signal = np.frombuffer(payload_bytes, dtype=np.float64)
```


The scalar-node alternative was not implemented or benchmarked in this project; the advantage of one ByteString over
16,384 scalar nodes is qualitative (one read, one contiguous buffer, `np.frombuffer` deserialisation). The end-to-end
validation (`scripts/validate_pipeline.py`) verified that every waveform arrives bit-identical (SHA-256) over OPC UA.

**Security:** the prototype runs with security mode None (no certificates, no user authentication). A deployment must
configure `Basic256Sha256` Sign&Encrypt with X.509 certificates and user tokens.
