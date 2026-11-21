---
title: PUMP_01 asset notes and model evidence
category: asset
asset: PUMP_01
---
## Asset
Industrial pump whose rolling-element bearing is monitored by an accelerometer. Data are 2-second snapshots at 8192 Hz, roughly once per day (SCA Bearing Dataset v2, Case 4, replayed).

## Bearing
The metadata designation is SKF 7328 BCBM (angular-contact ball bearing). Defect orders from the metadata: BPFI 7.06×, BPFO 4.94×, BSF 2.10×, FTF 0.41× shaft speed. These are internally consistent with 12 balls and a 40° contact angle. The source paper names NU328 E instead; the discrepancy is unresolved, and the ball count has not been verified against a catalogue.

## History in the replayed data
One inner-race fault episode is labelled from 2022-01-07 to 2022-01-23, and the bearing was replaced between 2022-01-23 and 2022-01-26. The active baseline was built from 122 healthy post-replacement recordings.

## Model evidence and limits
The envelope model detected all 18 fault-labelled recordings with 3 false alarms out of 86 normal recordings in the pre-replacement period, and attributed every detection to BPFI. This is ONE fault episode on ONE bearing, with a thin margin. Two of the false alarms occurred 1 and 4 days before the labelled onset; whether the defect started earlier has not been tested.
