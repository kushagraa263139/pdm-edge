"""Compute contract-v2 envelope indicators for SCA Case 4 recordings (one split at a time)."""

from typing import Dict, List

from config.assets import get_kinematics
from config.settings import settings
from dataset.loader import VibrationRecording
from edge.envelope import extract_order_indicators
from edge.feature_extractor import EdgeFeatureExtractor


def indicators_for(recs: List[VibrationRecording], asset_id: str = "PUMP_01") -> List[Dict[str, float]]:
    kin = get_kinematics(asset_id)
    rows = []
    for r in recs:
        row = extract_order_indicators(r.raw_data, r.sampling_rate, r.rpm, kin)
        row.update(EdgeFeatureExtractor.extract(r.raw_data))  # v1 time-domain features, for comparators
        row["recording_id"], row["timestamp"], row["rpm"] = r.recording_id, r.timestamp, r.rpm
        rows.append(row)
    return rows
