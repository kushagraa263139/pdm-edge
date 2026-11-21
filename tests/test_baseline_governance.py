"""Maintenance-aware baseline management: no automatic rebuild, four-eyes, min data, QC, versions, rollback."""

import json
import pytest
from config.settings import settings
from database.repository import DatabaseRepository
from edge.envelope import ENVELOPE_CONTRACT_VERSION
from ml.baseline_manager import INITIAL_ID, BaselineManager, GovernanceError

TRAIN_ROWS = json.loads((settings.OUTPUTS_DIR / "v2" / "train_indicators.json").read_text(encoding="utf-8"))


@pytest.fixture
def bm(tmp_path):
    db = DatabaseRepository(db_path=tmp_path / "b.db")
    return BaselineManager(db, min_recordings=30)


def _ingest(bm, rows):
    for r in rows:
        bm.db.save_recording({"recording_id": r["recording_id"], "timestamp": r["timestamp"], "rpm": r["rpm"]})
        bm.db.save_envelope_indicators(r["recording_id"], ENVELOPE_CONTRACT_VERSION,
                                       {k: v for k, v in r.items() if "@" in k or k == "shaft_hz"})


def _verified(bm):
    mid = bm.record_maintenance("BEARING_REPLACEMENT", "2022-01-25T00:00:00", "Tech. A")
    bm.verify_maintenance(mid, "Eng. B")
    return mid


def test_bootstrap_active_and_artifacts_isolated(bm, tmp_path):
    v = bm.active_version()
    assert v["id"] == INITIAL_ID and v["status"] == "ACTIVE"
    assert str(tmp_path) in v["artifact_path"]                 # test never writes into models/


def test_no_proposal_without_verified_maintenance(bm):
    _ingest(bm, TRAIN_ROWS[:40])
    mid = bm.record_maintenance("BEARING_REPLACEMENT", "2022-01-25T00:00:00", "Tech. A")
    with pytest.raises(GovernanceError, match="VERIFIED"):
        bm.propose_baseline(mid, "Eng. B")
    with pytest.raises(GovernanceError, match="Four-eyes"):
        bm.verify_maintenance(mid, "Tech. A")


def test_insufficient_post_maintenance_data(bm):
    _ingest(bm, TRAIN_ROWS[:20])
    mid = _verified(bm)
    with pytest.raises(GovernanceError, match="Insufficient"):
        bm.propose_baseline(mid, "Eng. B")


def test_pre_maintenance_recordings_are_not_used(bm):
    _ingest(bm, TRAIN_ROWS[:40])
    mid = bm.record_maintenance("BEARING_REPLACEMENT", "2022-03-01T00:00:00", "Tech. A")
    bm.verify_maintenance(mid, "Eng. B")
    elig = bm.eligible_recordings(mid)
    assert all(r["original_timestamp"] > "2022-03-01" for r in elig)


def test_full_governed_cycle_with_rollback(bm):
    _ingest(bm, TRAIN_ROWS[:60])
    mid = _verified(bm)
    prop = bm.propose_baseline(mid, "Eng. B")
    assert prop["status"] == "CANDIDATE", prop
    assert bm.active_version()["id"] == INITIAL_ID              # proposal alone changes nothing
    with pytest.raises(GovernanceError, match="Four-eyes"):
        bm.approve_baseline(prop["version_id"], "Eng. B")
    bm.approve_baseline(prop["version_id"], "Eng. C", "post-replacement baseline")
    assert bm.active_version()["id"] == prop["version_id"]
    statuses = {v["id"]: v["status"] for v in bm.versions()}
    assert statuses[INITIAL_ID] == "RETIRED"                   # previous version preserved
    bm.rollback_baseline(INITIAL_ID, "Eng. C", "candidate produced unexpected alarms in shadow")
    assert bm.active_version()["id"] == INITIAL_ID
    assert len(bm.versions()) == 2


def test_tampered_artifact_is_rejected(bm):
    from pathlib import Path
    p = Path(bm.active_version()["artifact_path"])
    p.write_text(p.read_text(encoding="utf-8").replace('"threshold": 3.', '"threshold": 9.'), encoding="utf-8")
    with pytest.raises(GovernanceError, match="SHA-256"):
        bm.load_active()


def test_qc_rejects_unhealthy_window(bm):
    # Duplicate a few rows with inflated BPFI so the window contains persistent impacts.
    rows = []
    for i, r in enumerate(TRAIN_ROWS[:40]):
        r = dict(r)
        if i % 3 == 0:
            r = {k: (v * 4 if k.startswith("BPFI@") else v) for k, v in r.items()}
        rows.append(r)
    _ingest(bm, rows)
    prop = bm.propose_baseline(_verified(bm), "Eng. B")
    assert prop["status"] == "REJECTED_QC"
    with pytest.raises(GovernanceError):
        bm.approve_baseline(prop["version_id"], "Eng. C")
