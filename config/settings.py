"""
Global System Configuration for Industrial Predictive Maintenance System
"""

import os
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Base paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    DATASET_DIR: Path = BASE_DIR / "dataset"
    TRAIN_MAT_PATH: Path = DATASET_DIR / "train.mat"
    TEST_MAT_PATH: Path = DATASET_DIR / "test.mat"
    MODELS_DIR: Path = BASE_DIR / "models"
    MODEL_PATH: Path = MODELS_DIR / "isolation_forest_case4.joblib"
    DATABASE_PATH: Path = BASE_DIR / "database" / "pdm_system.db"
    OUTPUTS_DIR: Path = BASE_DIR / "outputs"
    
    # Asset Metadata
    MACHINE_ID: str = "PUMP_01"
    ASSET_NAME: str = "Industrial Feedwater Pump"
    COMPONENT_NAME: str = "Rolling-Element Bearing"
    BEARING_DESIGNATION_PAPER: str = "SKF NU328 E"
    BEARING_DESIGNATION_METADATA: str = "SKF7328 BCBM"
    NOMINAL_SAMPLING_RATE: int = 8192
    SAMPLES_PER_RECORDING: int = 16384
    RECORDING_DURATION_SEC: float = 2.0
    
    # Industrial Communication (OPC UA)
    OPCUA_HOST: str = "127.0.0.1"
    OPCUA_PORT: int = 4840
    OPCUA_ENDPOINT: str = "opc.tcp://127.0.0.1:4840/freeopcua/server/"
    OPCUA_SERVER_NAME: str = "Industrial PDM OPC UA Server"
    OPCUA_NAMESPACE_URI: str = "http://incedo.com/industrial_plant/pump_01"
    
    # ML & Feature Extraction
    FEATURE_NAMES: list[str] = ["RMS", "Kurtosis", "Crest_Factor", "Peak_to_Peak"]
    MODEL_VERSION: str = "1.0.0"
    FEATURE_CONTRACT_VERSION: str = "1.0.0"
    ANOMALY_THRESHOLD: float = 0.0
    
    # LLM & Agent
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    # Offline-first: external LLMs are used only if EXTERNAL_LLM_ENABLED is true AND
    # LLM_PROVIDER is explicitly "gemini" or "openai". Any other value = offline engine.
    EXTERNAL_LLM_ENABLED: bool = False
    LLM_PROVIDER: str = "offline"  # offline | gemini | openai
    LLM_MODEL_NAME: str = "gemini-2.5-flash"
    OPENAI_MODEL_NAME: str = "gpt-4o-mini"
    
    # Alarm lifecycle (condition-assessment layer)
    ALARM_OPEN_K: int = 2                 # open when >= K of the last N valid recordings are anomalous
    ALARM_OPEN_N: int = 3
    ALARM_CLEAR_CONSECUTIVE_NORMALS: int = 5   # resolve only after this many consecutive valid normals
    SENSOR_ALARM_CONSECUTIVE_INVALID: int = 3  # data-quality alarm after this many invalid recordings
    SENSOR_ALARM_CLEAR_CONSECUTIVE_VALID: int = 3

    # Baseline management (envelope model)
    BASELINE_MIN_RECORDINGS: int = 30     # SCA evaluation showed 20 is too few (V2-B)
    BASELINE_MAX_OOF_FALSE_ALARM_RATE: float = 0.05
    BASELINES_DIR: Path = BASE_DIR / "models" / "baselines"

    # Simulation Settings
    SIMULATION_INTERVAL_SEC: float = 2.0
    ACCELERATED_REPLAY: bool = True


settings = Settings()
