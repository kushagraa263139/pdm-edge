---
title: Rolling-element bearing defect frequencies and envelope signatures
category: diagnostics
---
## Characteristic defect frequencies
For a bearing with Z rolling elements, element diameter d, pitch diameter D, contact angle α and shaft frequency fr:
- FTF (cage) = fr/2 · (1 − (d/D)·cos α)
- BPFO (outer race) = Z·fr/2 · (1 − (d/D)·cos α)
- BPFI (inner race) = Z·fr/2 · (1 + (d/D)·cos α)
- BSF (ball spin) = D·fr/(2d) · (1 − ((d/D)·cos α)²)

Useful checks: BPFO + BPFI = Z·fr, and FTF = BPFO / Z. Real frequencies deviate by roughly 1–2 % from these values because of slip, so peak searches need a tolerance.

## Envelope spectrum signatures
- Inner-race defect: peaks at BPFI and harmonics, typically with sidebands at 1× shaft speed, because the defect rotates in and out of the load zone.
- Outer-race defect: peaks at BPFO and harmonics, usually without 1× sidebands, because the defect is stationary in the load zone.
- Rolling-element defect: components at 2×BSF (the ball strikes both races), often with FTF sidebands; may appear and disappear as the damaged ball rotates.
- Cage defect: FTF and its harmonics, often modulating other components.

## Why envelope analysis
Localised defects produce short impacts that excite high-frequency structural resonances. Band-pass filtering around a resonance and then demodulating (Hilbert envelope) recovers the impact repetition rate, i.e. the defect frequency, even when the defect energy is far too small to change overall RMS.
