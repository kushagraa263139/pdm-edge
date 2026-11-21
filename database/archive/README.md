# Archived databases

`pdm_system_prerelease_2026-11-21.db`: the production database as it stood before the final release. Archived unchanged
(audit tables are append-only, so its records were not deleted). It contains only prototype and replay data:
- 3 approvals by "Eng. Kushagra" written by the original demo script, and 1 approval by
  "DEMO_SCRIPT (simulated reviewer)" written by a demo run during development. These are simulated decisions, not real
  engineering approvals.
- the envelope-model promotion event (governance log) of 2026-11-21.

A fresh production database is created automatically on first start. Its model registry bootstraps the envelope model as
primary only after re-checking the same validation report (`outputs/v2/pipeline_validation.json`).
