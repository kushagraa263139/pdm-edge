"""Asset registry: per-asset bearing kinematics and acquisition contract."""

import json
from pathlib import Path
from typing import Dict

from edge.envelope import BearingKinematics

_ASSETS_FILE = Path(__file__).resolve().parent / "assets.json"


def load_assets() -> Dict[str, dict]:
    return json.loads(_ASSETS_FILE.read_text(encoding="utf-8"))


def get_kinematics(asset_id: str) -> BearingKinematics:
    return BearingKinematics(**load_assets()[asset_id]["kinematics_orders"])
