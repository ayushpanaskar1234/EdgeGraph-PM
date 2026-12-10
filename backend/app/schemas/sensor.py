"""Versioned source records and host-normalized readings."""

from datetime import datetime
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter, model_validator


class DataSource(str, Enum):
    SIMULATED = "SIMULATED"
    REPLAYED = "REPLAYED"
    LIVE_HARDWARE = "LIVE_HARDWARE"


class Scenario(str, Enum):
    NORMAL = "NORMAL"
    ABNORMAL_VIBRATION = "ABNORMAL_VIBRATION"
    ELEVATED_TEMPERATURE = "ELEVATED_TEMPERATURE"


class SourceBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    machine_id: str = Field(min_length=1, pattern=r"^M[0-9]{2,}$")
    session_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    source: DataSource
    ts_ms: int = Field(ge=0, strict=True)
    scenario: Scenario | None = None

    @model_validator(mode="after")
    def require_simulation_scenario(self) -> "SourceBase":
        if self.source == DataSource.SIMULATED and self.scenario is None:
            raise ValueError("SIMULATED records require scenario metadata")
        if self.source != DataSource.SIMULATED and self.scenario is not None:
            raise ValueError("scenario metadata is only valid for SIMULATED records")
        return self


class VibrationInput(SourceBase):
    type: Literal["vibration"]
    ax_g: FiniteFloat
    ay_g: FiniteFloat
    az_g: FiniteFloat


class TemperatureInput(SourceBase):
    type: Literal["temperature"]
    temp_c: FiniteFloat


SensorInput = Annotated[Union[VibrationInput, TemperatureInput], Field(discriminator="type")]
sensor_input_adapter = TypeAdapter(SensorInput)


class VibrationRecord(VibrationInput):
    record_id: str
    host_received_at: datetime


class TemperatureRecord(TemperatureInput):
    record_id: str
    host_received_at: datetime


SensorRecord = Annotated[Union[VibrationRecord, TemperatureRecord], Field(discriminator="type")]


class Freshness(str, Enum):
    NO_DATA = "NO_DATA"
    FRESH = "FRESH"
    STALE = "STALE"
