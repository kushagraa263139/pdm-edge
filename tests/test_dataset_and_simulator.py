"""
Unit Tests for Dataset Loading and Sensor Simulator
===================================================
"""

import pytest
import numpy as np
from config.settings import settings
from dataset.loader import SCADatasetLoader, VibrationRecording
from sensor_simulator.simulator import SensorSimulator


@pytest.fixture(scope="module")
def dataset_loader():
    return SCADatasetLoader(settings.TRAIN_MAT_PATH, settings.TEST_MAT_PATH)


def test_train_dataset_loading(dataset_loader):
    recs = dataset_loader.get_train_recordings()
    assert len(recs) == 122
    first = recs[0]
    assert len(first.raw_data) == 16384
    assert first.sampling_rate == 8192.0
    assert first.ground_truth_label == 0
    assert first.split == "train"
    assert 1050.0 < first.rpm < 1200.0


def test_test_dataset_loading(dataset_loader):
    recs = dataset_loader.get_test_recordings()
    assert len(recs) == 107
    labels = [r.ground_truth_label for r in recs]
    assert labels.count(0) == 86
    assert labels.count(1) == 18
    assert labels.count(-1) == 3


def test_sensor_simulator_modes(dataset_loader):
    # Transition demo mode
    sim_demo = SensorSimulator(dataset_loader, mode="transition_demo")
    assert sim_demo.total_recordings == 13
    
    # Healthy only mode
    sim_healthy = SensorSimulator(dataset_loader, mode="healthy_only")
    assert sim_healthy.total_recordings == 86
    assert all(r.ground_truth_label == 0 for r in sim_healthy._recordings)
    
    # Faulty only mode
    sim_faulty = SensorSimulator(dataset_loader, mode="faulty_only")
    assert sim_faulty.total_recordings == 18
    assert all(r.ground_truth_label == 1 for r in sim_faulty._recordings)


def test_simulator_sequential_fetching(dataset_loader):
    sim = SensorSimulator(dataset_loader, mode="transition_demo")
    rec1 = sim.get_next_recording()
    rec2 = sim.get_next_recording()
    assert rec1 is not None and rec2 is not None
    assert rec1.recording_id != rec2.recording_id
    sim.reset()
    assert sim.current_index == 0
