"""
Dataset Loader for SCA Bearing Dataset, Case 4
"""

import os
from pathlib import Path
from typing import Dict, List, Any, Optional
import numpy as np
import scipy.io as sio


class VibrationRecording:
    """Represents a single 2-second vibration recording."""
    def __init__(
        self,
        recording_id: str,
        split: str,  # 'train' or 'test'
        index: int,
        raw_data: np.ndarray,  # 16,384 samples
        sampling_rate: float,  # 8192.0
        rpm: float,
        timestamp: str,
        ground_truth_label: int,  # 0: normal, 1: fault, -1: unknown
        asset_name: str = "Pump_01",
        unit: str = "m/s2"
    ):
        self.recording_id = recording_id
        self.split = split
        self.index = index
        self.raw_data = raw_data
        self.sampling_rate = sampling_rate
        self.rpm = rpm
        self.timestamp = timestamp
        self.ground_truth_label = ground_truth_label
        self.asset_name = asset_name
        self.unit = unit

    def to_dict(self) -> Dict[str, Any]:
        return {
            "recording_id": self.recording_id,
            "split": self.split,
            "index": self.index,
            "sampling_rate": self.sampling_rate,
            "rpm": self.rpm,
            "timestamp": self.timestamp,
            "ground_truth_label": self.ground_truth_label,
            "sample_count": len(self.raw_data),
            "asset_name": self.asset_name,
            "unit": self.unit
        }


class SCADatasetLoader:
    """Loads and indexes train.mat and test.mat from SCA Case 4 dataset."""
    
    def __init__(self, train_path: Path, test_path: Path):
        self.train_path = Path(train_path)
        self.test_path = Path(test_path)
        self._train_recordings: Optional[List[VibrationRecording]] = None
        self._test_recordings: Optional[List[VibrationRecording]] = None

    def _load_mat_file(self, mat_path: Path, split: str) -> List[VibrationRecording]:
        if not mat_path.exists():
            raise FileNotFoundError(f"Dataset file missing at: {mat_path}")
            
        mat = sio.loadmat(str(mat_path))
        if 'FS' not in mat:
            raise KeyError(f"'FS' structure missing in {mat_path}")
            
        fs = mat['FS']
        raw_data_mat = fs['rawData'][0, 0]
        sampling_rate_arr = fs['samplingRate'][0, 0].squeeze()
        rpm_arr = fs['RPM'][0, 0].squeeze()
        time_arr = fs['time'][0, 0]
        label_arr = fs['label'][0, 0].squeeze()
        asset_name = str(fs['assetName'][0, 0][0]) if 'assetName' in fs.dtype.names else "Pump_01"
        unit = str(fs['unit'][0, 0][0]) if 'unit' in fs.dtype.names else "m/s2"
        
        n_recordings = raw_data_mat.shape[0]
        recordings = []
        
        for i in range(n_recordings):
            rec_id = f"{split}_{i:03d}"
            rec = VibrationRecording(
                recording_id=rec_id,
                split=split,
                index=i,
                raw_data=raw_data_mat[i, :],
                sampling_rate=float(sampling_rate_arr[i] if hasattr(sampling_rate_arr, '__len__') else sampling_rate_arr),
                rpm=float(rpm_arr[i] if hasattr(rpm_arr, '__len__') else rpm_arr),
                timestamp=str(time_arr[i]).strip(),
                ground_truth_label=int(label_arr[i] if hasattr(label_arr, '__len__') else label_arr),
                asset_name=asset_name,
                unit=unit
            )
            recordings.append(rec)
            
        return recordings

    def get_train_recordings(self) -> List[VibrationRecording]:
        if self._train_recordings is None:
            self._train_recordings = self._load_mat_file(self.train_path, "train")
        return self._train_recordings

    def get_test_recordings(self) -> List[VibrationRecording]:
        if self._test_recordings is None:
            self._test_recordings = self._load_mat_file(self.test_path, "test")
        return self._test_recordings

    def get_all_recordings(self) -> List[VibrationRecording]:
        return self.get_test_recordings() + self.get_train_recordings()
