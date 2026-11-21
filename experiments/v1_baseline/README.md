# V1 baseline (Isolation Forest) — preserved for provenance

These scripts produced the original 4-feature Isolation Forest (`models/isolation_forest_case4.joblib`), which now runs as the **shadow** model, and its evaluation outputs in `outputs/v1/`. They are kept unchanged in method for reproducibility and rollback evidence; they are not part of the runtime.

- `train_isolation_forest.py`: trains the v1 model and writes `outputs/v1/*` (metrics, CSVs, plots, `evaluation_report.md`).
- `run_diagnostics.py`: feature-distribution diagnostics → `outputs/v1/diagnostics/`.

Requires `matplotlib` and `pandas` (`pip install -r requirements-dev.txt`). Retraining overwrites the shadow artifact, so do this only deliberately.
