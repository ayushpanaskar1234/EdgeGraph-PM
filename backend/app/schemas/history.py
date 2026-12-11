"""Bounded persisted history responses; every result is historical."""

from typing import Any, Literal

from pydantic import BaseModel

from app.schemas.machine_learning import AnomalyEvent, AnomalyResult
from app.schemas.processing import FeatureWindow
from app.schemas.sensor import DataSource, TemperatureRecord, VibrationRecord


class DatabaseStatus(BaseModel):
    state: Literal["AVAILABLE", "DEGRADED", "UNAVAILABLE"]
    available: bool
    initialized: bool
    schema_version: int | None
    writer_running: bool
    pending_operations: int
    persisted_sensor_records: int
    persisted_operations: int
    failed_operations: int
    dropped_records: int
    write_batches: int
    maximum_queue_depth: int
    last_successful_write: str | None
    last_error: str | None


class SessionSummary(BaseModel):
    session_id: str
    machine_id: str
    source: DataSource
    started_at: str
    ended_at: str | None
    status: str
    initial_scenario: str | None
    termination_reason: str | None


class SessionDetail(SessionSummary):
    vibration_count: int
    temperature_count: int
    feature_count: int
    inference_count: int
    event_count: int
    historical: bool = True


class SessionPage(BaseModel):
    limit: int
    offset: int
    total: int
    sessions: list[SessionSummary]


class ReadingPage(BaseModel):
    session_id: str
    source: DataSource
    historical: bool = True
    record_type: Literal["vibration", "temperature"]
    limit: int
    offset: int
    total: int
    records: list[VibrationRecord | TemperatureRecord]


class FeaturePage(BaseModel):
    session_id: str
    source: DataSource
    historical: bool = True
    limit: int
    offset: int
    total: int
    windows: list[FeatureWindow]


class InferencePage(BaseModel):
    session_id: str
    source: DataSource
    historical: bool = True
    limit: int
    offset: int
    total: int
    results: list[AnomalyResult]


class AlertPage(BaseModel):
    limit: int
    offset: int
    total: int
    historical: bool = True
    events: list[AnomalyEvent]


class AlertDetail(BaseModel):
    historical: bool = True
    event: AnomalyEvent


class StoredImpact(BaseModel):
    snapshot_id: str
    event_id: str
    session_id: str
    source_machine_id: str
    source: DataSource
    graph_version: str
    evaluated_at: str
    impact_state: str
    payload: dict[str, Any]
    historical: bool = True


class ImpactHistory(BaseModel):
    event_id: str
    historical: bool = True
    snapshots: list[StoredImpact]
