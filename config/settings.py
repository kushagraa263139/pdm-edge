"""
Global configuration. Every value can be overridden by an environment variable or .env
(see .env.example). Per-asset bearing kinematics live in config/assets.json.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(_PROJECT_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    # Paths
    BASE_DIR: Path = _PROJECT_ROOT
    DATASET_DIR: Path = _PROJECT_ROOT / "dataset"
    TRAIN_MAT_PATH: Path = DATASET_DIR / "train.mat"
    TEST_MAT_PATH: Path = DATASET_DIR / "test.mat"
    MODELS_DIR: Path = _PROJECT_ROOT / "models"
    MODEL_PATH: Path = MODELS_DIR / "isolation_forest_case4.joblib"      # v1 shadow model
    BASELINES_DIR: Path = MODELS_DIR / "baselines"                        # versioned envelope baselines
    DATABASE_PATH: Path = _PROJECT_ROOT / "database" / "pdm_system.db"    # production audit database
    OUTPUTS_DIR: Path = _PROJECT_ROOT / "outputs"

    # Asset and acquisition contract
    MACHINE_ID: str = "PUMP_01"
    ASSET_NAME: str = "Industrial Feedwater Pump"
    COMPONENT_NAME: str = "Rolling-Element Bearing"
    BEARING_DESIGNATION: str = "SKF7328 BCBM"    # from MAT metadata; see docs/ml_protocol_v2.md §4
    NOMINAL_SAMPLING_RATE: int = 8192
    SAMPLES_PER_RECORDING: int = 16384

    # OPC UA
    OPCUA_ENDPOINT: str = "opc.tcp://127.0.0.1:4840/freeopcua/server/"
    OPCUA_SERVER_NAME: str = "Industrial PDM OPC UA Server"
    OPCUA_NAMESPACE_URI: str = "http://incedo.com/industrial_plant/pump_01"

    # v1 time-domain feature contract (shadow model and display features)
    FEATURE_NAMES: list[str] = ["RMS", "Kurtosis", "Crest_Factor", "Peak_to_Peak"]
    FEATURE_CONTRACT_VERSION: str = "1.0.0"

    # Agent / external LLM. Offline-first: an external LLM is used only if EXTERNAL_LLM_ENABLED
    # is true AND LLM_PROVIDER is explicitly "gemini" or "openai" AND its key is set.
    EXTERNAL_LLM_ENABLED: bool = False
    LLM_PROVIDER: str = "offline"
    LLM_MODEL_NAME: str = "gemini-3.5-flash-lite"
    OPENAI_MODEL_NAME: str = "gpt-4o-mini"
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""

    # Model registry: primary model for a NEW (empty) registry; honoured only with a passing validation report
    BOOTSTRAP_PRIMARY_MODEL: str = "OrderEnvelopeHealthModel"

    # Alarm lifecycle (heuristic parameters, not validated; see docs)
    ALARM_OPEN_K: int = 2                          # open when >= K of the last N valid recordings are anomalous
    ALARM_OPEN_N: int = 3
    ALARM_CLEAR_CONSECUTIVE_NORMALS: int = 5       # resolve only after this many consecutive valid normals
    SENSOR_ALARM_CONSECUTIVE_INVALID: int = 3      # data-quality alarm after this many invalid recordings
    SENSOR_ALARM_CLEAR_CONSECUTIVE_VALID: int = 3

    # Baseline governance (envelope model)
    BASELINE_MIN_RECORDINGS: int = 30              # SCA evaluation showed 20 is too few (V2-B)
    BASELINE_MAX_OOF_FALSE_ALARM_RATE: float = 0.05

    # Historical replay
    SIMULATION_INTERVAL_SEC: float = 2.0


settings = Settings()
