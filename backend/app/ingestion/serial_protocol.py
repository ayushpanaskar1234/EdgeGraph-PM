"""Bounded version-1 JSON-lines framing and wire validation."""

import json
import math
import re
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter, ValidationError, field_validator, model_validator

MAX_LINE_BYTES = 512
ESP32_BOOT_LINES = tuple(re.compile(pattern) for pattern in (
    rb"ets [A-Za-z]{3} [0-9]{1,2} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}",
    rb"rst:0x[0-9A-Fa-f]+ \([A-Z_]+\),boot:0x[0-9A-Fa-f]+ \([A-Z_]+\)",
    rb"configsip: [0-9]+(?:, SPIWP:0x[0-9A-Fa-f]+)?",
    rb"clk_drv:0x[0-9A-Fa-f]+,q_drv:0x[0-9A-Fa-f]+,d_drv:0x[0-9A-Fa-f]+,cs0_drv:0x[0-9A-Fa-f]+,hd_drv:0x[0-9A-Fa-f]+,wp_drv:0x[0-9A-Fa-f]+",
    rb"mode:[A-Z0-9]+, clock div:[0-9]+",
    rb"load:0x[0-9A-Fa-f]+,len:[0-9]+",
    rb"entry 0x[0-9A-Fa-f]+",
))


class WireBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]


class SensorWire(WireBase):
    machine_id: Literal["M01"]
    ts_ms: int = Field(ge=0, le=0xFFFFFFFF, strict=True)

    @field_validator("ts_ms", mode="before")
    @classmethod
    def integer_not_boolean(cls, value):
        if type(value) is not int:
            raise ValueError("ts_ms must be an integer")
        return value


class VibrationWire(SensorWire):
    type: Literal["vibration"]
    ax_g: FiniteFloat
    ay_g: FiniteFloat
    az_g: FiniteFloat

    @field_validator("ax_g", "ay_g", "az_g", mode="before")
    @classmethod
    def numeric_measurement(cls, value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("acceleration must be a finite number")
        return value


class TemperatureWire(SensorWire):
    type: Literal["temperature"]
    temp_c: FiniteFloat

    @field_validator("temp_c", mode="before")
    @classmethod
    def numeric_measurement(cls, value):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("temperature must be a finite number")
        return value


class DeviceInfoWire(WireBase):
    type: Literal["device_info"]
    machine_id: Literal["M01"]
    boot_id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    firmware_version: str = Field(min_length=1, max_length=32)
    vibration_target_hz: float = Field(gt=0, le=500)
    temperature_target_hz: float = Field(gt=0, le=10)
    adxl345_ok: bool
    temperature_sensor: Literal["DS18B20", "NTC_THERMISTOR"] = "DS18B20"
    ds18b20_ok: bool | None = None
    thermistor_ok: bool | None = None
    acceleration_unit: Literal["g"]
    temperature_unit: Literal["C"]

    @model_validator(mode="after")
    def validate_sensor_availability(self) -> "DeviceInfoWire":
        if self.temperature_sensor == "NTC_THERMISTOR":
            if self.thermistor_ok is None or self.ds18b20_ok is not None:
                raise ValueError("NTC_THERMISTOR requires thermistor_ok only")
        elif self.ds18b20_ok is None or self.thermistor_ok is not None:
            raise ValueError("DS18B20 requires ds18b20_ok only")
        return self

    @property
    def temperature_sensor_ok(self) -> bool:
        return bool(self.thermistor_ok if self.temperature_sensor == "NTC_THERMISTOR" else self.ds18b20_ok)


class StatusWire(WireBase):
    type: Literal["status", "error"]
    code: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=1, max_length=160)


WireMessage = Annotated[Union[VibrationWire, TemperatureWire, DeviceInfoWire, StatusWire], Field(discriminator="type")]
wire_adapter = TypeAdapter(WireMessage)


class SerialProtocol:
    def __init__(self, max_line_bytes: int = MAX_LINE_BYTES, *, synchronize_start: bool = False):
        self.max_line_bytes = max_line_bytes
        self._buffer = bytearray()
        self._discarding = False
        self._synchronizing = synchronize_start
        self.startup_sync_discards = 0
        self.startup_boot_messages = 0
        self._identified = False
        self.accepted = 0
        self.rejected = 0
        self.rejection_counts: dict[str, int] = {}
        self.last_error: str | None = None

    def _reject(self, category: str, reason: str) -> None:
        self.rejected += 1
        self.rejection_counts[category] = self.rejection_counts.get(category, 0) + 1
        self.last_error = reason

    def feed(self, chunk: bytes) -> list[WireMessage]:
        messages = []
        for byte in chunk:
            if self._synchronizing:
                self._synchronizing = False
                if byte != 123:  # A connection may begin inside an existing JSON line.
                    self._discarding = True
                    self.startup_sync_discards += 1
            if byte == 10:  # LF; strip optional CR below.
                if self._discarding:
                    self._discarding = False
                else:
                    line = bytes(self._buffer).removesuffix(b"\r")
                    if line:
                        if not self._identified and any(pattern.fullmatch(line) for pattern in ESP32_BOOT_LINES):
                            self.startup_boot_messages += 1
                            self._buffer.clear()
                            continue
                        try:
                            raw = json.loads(line.decode("utf-8"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite JSON constant")))
                            if not isinstance(raw, dict):
                                raise ValueError("JSON message must be an object")
                            message = wire_adapter.validate_python(raw)
                            messages.append(message)
                            if isinstance(message, DeviceInfoWire):
                                self._identified = True
                            self.accepted += 1
                        except (UnicodeError, ValueError, ValidationError, TypeError) as exc:
                            category = ("invalid_utf8" if isinstance(exc, UnicodeError) else
                                        "malformed_json" if isinstance(exc, json.JSONDecodeError) else
                                        "invalid_schema" if isinstance(exc, ValidationError) else "invalid_value")
                            self._reject(category, str(exc).splitlines()[0])
                self._buffer.clear()
            elif self._discarding:
                continue
            elif len(self._buffer) >= self.max_line_bytes:
                self._buffer.clear()
                self._discarding = True
                self._reject("oversized_frame", "Serial frame exceeds maximum length")
            else:
                self._buffer.append(byte)
        return messages
