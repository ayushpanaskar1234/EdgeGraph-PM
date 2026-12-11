from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.sensor import DataSource, Freshness, Scenario, TemperatureRecord, VibrationRecord
from app.schemas.temperature_advisory import TemperatureAdvisory


class SourceSelection(BaseModel):
    source: DataSource


class SystemStatus(BaseModel):
    api_status: Literal["ok"] = "ok"
    selected_source: DataSource | None
    active_data_source: DataSource | None
    acquisition_status: Literal["RUNNING", "STOPPED", "ERROR"]
    simulation_status: Literal["RUNNING", "STOPPED", "ERROR"]
    scenario: Scenario
    session_id: str | None
    hardware_status: str = "DISCONNECTED"
    machine_condition: Literal["NOT_EVALUATED", "NORMAL", "ANOMALY", "STALE", "MODEL_UNAVAILABLE"] = "NOT_EVALUATED"
    processing_status: str = "NOT_RUNNING"
    model_status: str = "NOT_TRAINED"
    anomaly_status: str = "NOT_EVALUATED"
    graph_status: Literal["UNAVAILABLE", "NO_ACTIVE_IMPACT", "PENDING_CONFIRMATION", "ACTIVE"] = "UNAVAILABLE"
    database_status: Literal["AVAILABLE", "DEGRADED", "UNAVAILABLE"] = "UNAVAILABLE"
    persistence_pending: int = 0
    persisted_sensor_records: int = 0
    persistence_dropped_records: int = 0
    accepted_count: int
    rejected_count: int
    latest_vibration_at: str | None
    latest_temperature_at: str | None
    vibration_freshness: Freshness
    temperature_freshness: Freshness
    error: str | None = None
    temperature_advisory: TemperatureAdvisory | None = None


class LatestResponse(BaseModel):
    machine_id: Literal["M01"] = "M01"
    session_id: str | None
    source: DataSource | None
    vibration: VibrationRecord | None
    temperature: TemperatureRecord | None
    acquisition_status: Literal["RUNNING", "STOPPED", "ERROR"]
    vibration_freshness: Freshness
    temperature_freshness: Freshness
    scenario: Scenario | None
    machine_condition: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"


class HistoryResponse(BaseModel):
    machine_id: Literal["M01"] = "M01"
    session_id: str | None
    source: DataSource | None
    record_type: Literal["vibration", "temperature"]
    limit: int = Field(ge=1, le=500)
    records: list[VibrationRecord | TemperatureRecord]
