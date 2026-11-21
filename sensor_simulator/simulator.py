"""
Sensor Simulator for Industrial Vibration Telemetry Replay
"""

import logging
from typing import List, Optional
from dataset.loader import SCADatasetLoader, VibrationRecording

logger = logging.getLogger(__name__)


class SensorSimulator:
    """
    Simulates an industrial vibration sensor by streaming real recordings
    from the SCA Case 4 dataset.
    
    Supports selectable playback modes:
    - 'chronological': complete chronological sequence of test data (Sep 2021 -> Jan 2022)
    - 'healthy_only': normal baseline recordings (Label 0)
    - 'faulty_only': verified fault recordings (Label 1)
    - 'transition_demo': normal operations transitioning into the fault episode (test indices 85-97: 4 normal days, then the first 9 fault-labelled days)
    """

    def __init__(self, dataset_loader: SCADatasetLoader, mode: str = "transition_demo"):
        self.loader = dataset_loader
        self.mode = mode
        self._current_index = 0
        self._recordings: List[VibrationRecording] = []
        self._load_mode_recordings()

    def set_mode(self, mode: str):
        if mode not in ["chronological", "healthy_only", "faulty_only", "transition_demo", "all"]:
            raise ValueError(f"Unsupported simulator mode: {mode}")
        self.mode = mode
        self._current_index = 0
        self._load_mode_recordings()
        logger.info(f"SensorSimulator mode set to '{self.mode}' with {len(self._recordings)} recordings.")

    def _load_mode_recordings(self):
        test_recs = self.loader.get_test_recordings()
        train_recs = self.loader.get_train_recordings()
        
        if self.mode == "healthy_only":
            self._recordings = [r for r in test_recs if r.ground_truth_label == 0]
        elif self.mode == "faulty_only":
            self._recordings = [r for r in test_recs if r.ground_truth_label == 1]
        elif self.mode == "transition_demo":
            # test[85:98] = indices 85..97: 4 normal (85-88) then 9 fault-labelled (89-97)
            self._recordings = test_recs[85:98]
        elif self.mode == "chronological":
            self._recordings = test_recs
        elif self.mode == "all":
            self._recordings = test_recs + train_recs
        else:
            self._recordings = test_recs

    @property
    def total_recordings(self) -> int:
        return len(self._recordings)

    @property
    def current_index(self) -> int:
        return self._current_index

    def reset(self):
        self._current_index = 0

    def get_next_recording(self) -> Optional[VibrationRecording]:
        """Fetch the next recording in the current sequence."""
        if not self._recordings:
            return None
        if self._current_index >= len(self._recordings):
            self._current_index = 0  # loop around for continuous demo
        rec = self._recordings[self._current_index]
        self._current_index += 1
        return rec

    def get_recording_by_id(self, recording_id: str) -> Optional[VibrationRecording]:
        for r in self.loader.get_all_recordings():
            if r.recording_id == recording_id:
                return r
        return None
