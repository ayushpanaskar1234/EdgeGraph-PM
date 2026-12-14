"""Serial discovery, explicit connection requests, and observable hardware state."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.sensor import Freshness


class SerialPortInfo(BaseModel):
    port: str
    description: str | None = None
    manufacturer: str | None = None
    vid: int | None = None
    pid: int | None = None


class SerialPortList(BaseModel):
    ports: list[SerialPortInfo]


class HardwareConnectRequest(BaseModel):
    port: str = Field(min_length=1, max_length=40, pattern=r"^COM[0-9]+$")
    baud_rate: Literal[115200, 230400, 460800] = 115200


class HardwareStatus(BaseModel):
    implemented: Literal[True] = True
    connection_state: Literal["DISCONNECTED", "CONNECTING", "WAITING_FOR_DEVICE", "WAITING_FOR_DATA", "RECEIVING_DATA", "DEGRADED", "STALE", "ERROR"]
    port: str | None = None
    baud_rate: int | None = None
    device_identified: bool = False
    firmware_version: str | None = None
    boot_id: str | None = None
    adxl345_initialized: bool | None = None
    temperature_sensor_type: Literal["DS18B20", "NTC_THERMISTOR"] | None = None
    temperature_sensor_initialized: bool | None = None
    ds18b20_initialized: bool | None = None
    vibration_target_hz: float | None = None
    temperature_target_hz: float | None = None
    session_id: str | None = None
    vibration_freshness: Freshness = Freshness.NO_DATA
    temperature_freshness: Freshness = Freshness.NO_DATA
    latest_vibration_at: str | None = None
    latest_temperature_at: str | None = None
    accepted_messages: int = 0
    rejected_messages: int = 0
    protocol_rejection_counts: dict[str, int] = Field(default_factory=dict)
    accepted_readings: int = 0
    rejected_readings: int = 0
    pre_identification_rejections: int = 0
    startup_sync_discards: int = 0
    startup_boot_messages: int = 0
    protocol_error: str | None = None
    error: str | None = None
