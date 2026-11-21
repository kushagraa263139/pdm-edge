"""
Train the contract-v2 health model on SCA Case 4 TRAINING data only.

This script never opens test.mat. Usage:  python -m ml.train_health_model
"""

import json
import time
from pathlib import Path

import numpy as np

from config.assets import load_assets
from config.settings import settings
from dataset.loader import SCADatasetLoader
from ml.health_model import OrderHealthModel, build_manifest
from ml.sca_features import indicators_for

OUT_MODEL = settings.MODELS_DIR / "health_model_v2.json"
OUT_TRAIN_CACHE = settings.OUTPUTS_DIR / "v2" / "train_indicators.json"


def main():
    loader = SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)
    train = sorted(loader.get_train_recordings(), key=lambda r: r.timestamp)  # chronological
    t0 = time.perf_counter()
    rows = indicators_for(train)
    per_rec_ms = (time.perf_counter() - t0) / len(rows) * 1e3

    model = OrderHealthModel.fit_with_oof_calibration(rows, source="SCA Case 4 train.mat (post-replacement, 122 healthy)")
    model.manifest = build_manifest(settings.TRAIN_MAT_PATH, load_assets()["PUMP_01"]["kinematics_orders"])
    model.manifest["baseline_source"] = model.baseline.source
    model.save(OUT_MODEL)

    OUT_TRAIN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    OUT_TRAIN_CACHE.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    oof = np.array(model.calibration["oof_scores"])
    print(f"Indicators: {len(rows)} recordings, {per_rec_ms:.1f} ms/recording")
    print(f"OOF score median {np.median(oof):.2f}, p95 {np.quantile(oof, .95):.2f}, max {oof.max():.2f}")
    print(f"Calibrated threshold (z): {model.threshold:.3f}  ->  saved {OUT_MODEL}")
    print(f"In-sample flagged on train: {(model.score_many(rows) > model.threshold).sum()}/{len(rows)}")


if __name__ == "__main__":
    main()
