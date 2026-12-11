"""Signal processing API shapes; model inputs and metadata stay separate."""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel

from app.schemas.sensor import DataSource, Freshness, Scenario

FEATURE_SCHEMA_VERSION = 1
ML_FEATURE_COLUMNS = (
    "dynamic_rms_x", "dynamic_rms_y", "dynamic_rms_z",
    "peak_to_peak_x", "peak_to_peak_y", "peak_to_peak_z",
    "dominant_frequency_x", "dominant_frequency_y", "dominant_frequency_z",
    "temperature_c",
)


class ProcessingState(str, Enum):
    NOT_RUNNING = "NOT_RUNNING"
    WAITING_FOR_DATA = "WAITING_FOR_DATA"
    READY = "READY"
    INVALID_SAMPLING = "INVALID_SAMPLING"
    INVALID_DATA = "INVALID_DATA"
    SCENARIO_TRANSITION = "SCENARIO_TRANSITION"
    STALE = "STALE"
    ERROR = "ERROR"


class SamplingQuality(BaseModel):
    status: Literal["UNAVAILABLE", "UNIFORM", "RESAMPLED", "INVALID"]
    target_rate_hz: float
    effective_rate_hz: float | None = None
    fft_rate_hz: float | None = None
    sample_count: int
    observed_duration_s: float | None = None
    median_interval_ms: float | None = None
    min_interval_ms: float | None = None
    max_interval_ms: float | None = None
    interval_std_ms: float | None = None
    relative_jitter: float | None = None
    largest_gap_ms: float | None = None
    resampled: bool = False
    warnings: list[str] = []


class AxisFeatures(BaseModel):
    mean_g: float
    std_g: float
    raw_rms_g: float
    dynamic_rms_g: float
    peak_to_peak_g: float
    max_abs_dynamic_g: float
    dominant_frequency_hz: float | None


class FeatureWindow(BaseModel):
    feature_schema_version: Literal[1] = FEATURE_SCHEMA_VERSION
    window_id: str
    machine_id: str
    session_id: str
    source: DataSource
    scenario: Scenario | None
    start_ts_ms: int
    end_ts_ms: int
    processed_at: datetime
    status: ProcessingState
    historical: bool = False
    quality: SamplingQuality
    x: AxisFeatures | None = None
    y: AxisFeatures | None = None
    z: AxisFeatures | None = None
    combined_dynamic_rms_g: float | None = None
    temperature_c: float | None = None
    temperature_freshness: Freshness
    temperature_trend_c_per_min: float | None = None
    model_feature_columns: list[str] = list(ML_FEATURE_COLUMNS)
    model_feature_values: list[float | None] | None = None
    feature_ready: bool = False
    reason: str | None = None


class FFTResult(BaseModel):
    window_id: str
    machine_id: str
    session_id: str
    source: DataSource
    scenario: Scenario | None
    processed_at: datetime
    status: ProcessingState
    historical: bool = False
    effective_rate_hz: float
    fft_rate_hz: float
    frequency_resolution_hz: float
    nyquist_hz: float
    resampled: bool
    frequency_hz: list[float]
    amplitude_x_g: list[float]
    amplitude_y_g: list[float]
    amplitude_z_g: list[float]
    dominant_frequency_x_hz: float | None
    dominant_frequency_y_hz: float | None
    dominant_frequency_z_hz: float | None


class ProcessingStatus(BaseModel):
    implemented: Literal[True] = True
    state: ProcessingState
    machine_id: str | None
    session_id: str | None
    source: DataSource | None
    window_seconds: float
    update_interval_seconds: float
    min_samples: int
    last_processed_at: datetime | None
    last_ready_window_id: str | None
    quality: SamplingQuality | None
    reason: str | None
    attempted_windows: int = 0
    ready_windows: int = 0
    invalid_sampling_windows: int = 0
    insufficient_data_windows: int = 0
    feature_ready_windows: int = 0


class FeatureLatest(BaseModel):
    state: ProcessingState
    historical: bool
    window: FeatureWindow | None
    reason: str | None


class FFTLatest(BaseModel):
    state: ProcessingState
    historical: bool
    spectrum: FFTResult | None
    reason: str | None


class FeatureHistory(BaseModel):
    machine_id: Literal["M01"] = "M01"
    session_id: str | None
    limit: int
    windows: list[FeatureWindow]
