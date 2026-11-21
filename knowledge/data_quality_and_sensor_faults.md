---
title: Sensor and data-quality failure modes
category: data_quality
---
## Typical sensor problems
- Flat-line or frozen signal: disconnected cable, failed sensor power (IEPE bias), or a stuck acquisition buffer.
- NaN/Inf values or a wrong sample count: an acquisition or transfer fault.
- Clipping: amplitude beyond the sensor or ADC range, which distorts spectra.
- Loose or poorly mounted sensor (for example a magnet on a painted or curved surface): reduced high-frequency response, which weakens envelope indicators and can hide defects.
- Wrong RPM metadata: defect-order frequencies are computed from shaft speed, so a wrong speed misplaces the search windows.

## Handling in this system
Edge validation and model contracts reject invalid recordings. They are never counted as normal, and repeated failures open a SENSOR_DATA_QUALITY alarm. Invalid data cannot clear a bearing alarm. Before rejecting a bearing alarm as false, check the sensor data-quality history around it.
