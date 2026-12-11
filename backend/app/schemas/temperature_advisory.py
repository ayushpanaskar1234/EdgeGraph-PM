"""A rule-based synthetic demonstration advisory, independent of ML."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.sensor import DataSource


class TemperatureAdvisory(BaseModel):
    state: Literal["NOT_EVALUATED", "BELOW_THRESHOLD", "WARNING", "STALE", "NOT_CONFIGURED", "ERROR"]
    machine_id: Literal["M01"] = "M01"
    session_id: str | None = None
    source: DataSource | None = None
    latest_temperature_c: float | None = None
    warning_threshold_c: float | None = None
    clear_threshold_c: float | None = None
    configuration_provenance: str | None = None
    evaluated_at: datetime | None = None
    suggested_inspection: str | None = None
    reason: str | None = None
