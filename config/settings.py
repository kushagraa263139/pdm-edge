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
    LLM_PROVIDER: str = "auto"  # auto, gemini, openai, fallback
    LLM_MODEL_NAME: str = "gemini-2.5-flash"
    OPENAI_MODEL_NAME: str = "gpt-4o-mini"
    
    # Simulation Settings
    SIMULATION_INTERVAL_SEC: float = 2.0
    ACCELERATED_REPLAY: bool = True


settings = Settings()
