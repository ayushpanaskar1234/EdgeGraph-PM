"""Bounded version-1 JSON-lines framing and wire validation."""

import json
import math
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter, ValidationError, field_validator

MAX_LINE_BYTES = 512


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
    ds18b20_ok: bool
    acceleration_unit: Literal["g"]
    temperature_unit: Literal["C"]


class StatusWire(WireBase):
    type: Literal["status", "error"]
    code: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=1, max_length=160)


WireMessage = Annotated[Union[VibrationWire, TemperatureWire, DeviceInfoWire, StatusWire], Field(discriminator="type")]
wire_adapter = TypeAdapter(WireMessage)


class SerialProtocol:
    def __init__(self, max_line_bytes: int = MAX_LINE_BYTES):
        self.max_line_bytes = max_line_bytes
        self._buffer = bytearray()
        self._discarding = False
        self.accepted = 0
        self.rejected = 0
        self.last_error: str | None = None

    def feed(self, chunk: bytes) -> list[WireMessage]:
        messages = []
        for byte in chunk:
            if byte == 10:  # LF; strip optional CR below.
                if self._discarding:
                    self._discarding = False
                else:
                    line = bytes(self._buffer).removesuffix(b"\r")
                    if line:
                        try:
                            raw = json.loads(line.decode("utf-8"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite JSON constant")))
                            if not isinstance(raw, dict):
                                raise ValueError("JSON message must be an object")
                            messages.append(wire_adapter.validate_python(raw))
                            self.accepted += 1
                        except (UnicodeError, ValueError, ValidationError, TypeError) as exc:
                            self.rejected += 1
                            self.last_error = str(exc).splitlines()[0]
                self._buffer.clear()
            elif self._discarding:
                continue
            elif len(self._buffer) >= self.max_line_bytes:
                self._buffer.clear()
                self._discarding = True
                self.rejected += 1
                self.last_error = "Serial frame exceeds maximum length"
            else:
                self._buffer.append(byte)
        return messages
