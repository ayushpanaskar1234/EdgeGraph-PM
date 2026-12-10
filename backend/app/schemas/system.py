from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.sensor import DataSource, Freshness, Scenario, TemperatureRecord, VibrationRecord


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
    hardware_status: Literal["NOT_IMPLEMENTED"] = "NOT_IMPLEMENTED"
    machine_condition: Literal["NOT_EVALUATED"] = "NOT_EVALUATED"
    processing_status: str = "NOT_RUNNING"
    accepted_count: int
    rejected_count: int
    latest_vibration_at: str | None
    latest_temperature_at: str | None
    vibration_freshness: Freshness
    temperature_freshness: Freshness
    error: str | None = None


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
