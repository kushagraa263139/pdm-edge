---
title: Alarm handling and approval policy for this system
category: policy
---
## Lifecycle
OPEN (2 of the last 3 valid recordings anomalous) → ACKNOWLEDGED (by an engineer) → RESOLVED (5 consecutive valid normal recordings) → CLOSED (by an engineer, after acknowledgement, with a written justification). Sustained higher severity escalates the alarm and requires re-acknowledgement. New detections after resolution reopen the same alarm.

## Authority
- The maintenance agent does the following without asking permission: read-only investigations, writing recommendations, superseding its own pending recommendations, and escalating uncertain cases.
- Only engineers acknowledge and close alarms, accept or reject recommendations (which authorises maintenance work), verify maintenance, and approve baselines.
- No software component controls the pump, motor, PLC or any actuator.
- Recommendation priority may never be lower than the alarm severity assigned by the alarm manager.
