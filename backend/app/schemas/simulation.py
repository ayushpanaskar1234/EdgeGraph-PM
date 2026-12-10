from pydantic import BaseModel, Field

from app.schemas.sensor import Scenario


class ScenarioRequest(BaseModel):
    scenario: Scenario


class SimulationStatus(BaseModel):
    running: bool
    scenario: Scenario
    session_id: str | None
    selected_source: str | None
    vibration_target_hz: float = Field(description="Configured target; not measured sampling rate")
    temperature_target_hz: float = Field(description="Configured target; not measured sampling rate")
    error: str | None = None
