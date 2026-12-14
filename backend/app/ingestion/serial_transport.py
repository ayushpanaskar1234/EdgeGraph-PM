"""Small PySerial transport boundary; fake transports implement the same methods."""

from typing import Protocol

import serial
from threading import Lock
from serial.tools import list_ports


class SerialTransport(Protocol):
    def open(self, port: str, baud_rate: int) -> None: ...
    def read(self, size: int) -> bytes: ...
    def close(self) -> None: ...


class PySerialTransport:
    def __init__(self, timeout: float = 0.2):
        self.timeout = timeout
        self._serial: serial.Serial | None = None
        self._close_lock = Lock()

    def open(self, port: str, baud_rate: int) -> None:
        self._serial = serial.Serial(port=port, baudrate=baud_rate, timeout=self.timeout, write_timeout=self.timeout)

    def read(self, size: int) -> bytes:
        if self._serial is None:
            raise RuntimeError("Serial port is not open")
        return self._serial.read(size)

    def close(self) -> None:
        with self._close_lock:
            transport, self._serial = self._serial, None
        if transport is not None:
            transport.close()


def discover_ports() -> list[dict]:
    return [{"port": item.device, "description": item.description or None,
             "manufacturer": item.manufacturer or None, "vid": item.vid, "pid": item.pid}
            for item in list_ports.comports()]
