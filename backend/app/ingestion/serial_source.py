"""One bounded blocking reader thread per explicit hardware connection."""

import asyncio
import logging
import threading
from collections.abc import Callable

from app.ingestion.device_clock import DeviceClock, DeviceRestart
from app.ingestion.serial_protocol import DeviceInfoWire, SerialProtocol, StatusWire, TemperatureWire, VibrationWire
from app.ingestion.serial_transport import PySerialTransport, SerialTransport

logger = logging.getLogger(__name__)


class SerialSource:
    def __init__(self, transport_factory: Callable[[], SerialTransport] = PySerialTransport):
        self.transport_factory = transport_factory
        self.transport: SerialTransport | None = None
        self.protocol = SerialProtocol()
        self.clock = DeviceClock()
        self.thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.port: str | None = None
        self.baud_rate: int | None = None
        self.session_id: str | None = None
        self.connection_state = "DISCONNECTED"
        self.error: str | None = None
        self.info: DeviceInfoWire | None = None
        self.accepted_readings = 0
        self.rejected_readings = 0
        self.pre_identification_rejections = 0

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive() and not self._stop.is_set() and self.connection_state != "ERROR")

    async def start(self, port: str, baud_rate: int, session_id: str,
                    sink: Callable[[dict], bool], on_failure: Callable[[str], None]) -> None:
        if self.running:
            return
        self.connection_state, self.error = "CONNECTING", None
        self.protocol, self.clock = SerialProtocol(synchronize_start=True), DeviceClock()
        self.accepted_readings = self.rejected_readings = self.pre_identification_rejections = 0
        self._stop.clear()
        transport = self.transport_factory()
        try:
            await asyncio.to_thread(transport.open, port, baud_rate)
        except Exception as exc:
            try:
                await asyncio.to_thread(transport.close)
            except Exception:
                logger.exception("Serial cleanup after open failure failed")
            self.connection_state = "ERROR"
            self.error = f"Serial open failed: {type(exc).__name__}"
            logger.exception("Serial open failed for selected port")
            raise RuntimeError(self.error) from exc
        self.transport = transport
        self.port, self.baud_rate, self.session_id = port, baud_rate, session_id
        self.info = None
        self.connection_state = "WAITING_FOR_DEVICE"
        self.thread = threading.Thread(target=self._read_loop, args=(sink, on_failure),
                                       name="serial-reader", daemon=True)
        self.thread.start()

    def _read_loop(self, sink: Callable[[dict], bool], on_failure: Callable[[str], None]) -> None:
        assert self.transport is not None and self.session_id is not None
        try:
            while not self._stop.is_set():
                chunk = self.transport.read(256)
                if not chunk:
                    continue  # Transport read timeout is bounded.
                for message in self.protocol.feed(chunk):
                    if self._stop.is_set():
                        break
                    if isinstance(message, DeviceInfoWire):
                        self.clock.identify(message.boot_id)
                        self.info = message
                        self.connection_state = "WAITING_FOR_DATA"
                        if self.error == "Sensor message received before device identification":
                            self.error = None
                    elif isinstance(message, StatusWire):
                        if message.type == "error":
                            self.error = f"Device {message.code}: {message.message}"
                            self.connection_state = "DEGRADED"
                    elif isinstance(message, (VibrationWire, TemperatureWire)):
                        if self.info is None:
                            self.rejected_readings += 1
                            self.pre_identification_rejections += 1
                            self.error = "Sensor message received before device identification"
                            continue
                        if message.type == "vibration" and not self.info.adxl345_ok:
                            self.rejected_readings += 1
                            continue
                        if message.type == "temperature" and not self.info.temperature_sensor_ok:
                            self.rejected_readings += 1
                            continue
                        try:
                            ts_ms = self.clock.normalize(message.ts_ms, message.type)
                        except DeviceRestart:
                            raise
                        except ValueError as exc:
                            self.rejected_readings += 1
                            self.error = str(exc)
                            continue
                        payload = message.model_dump()
                        payload.update(session_id=self.session_id, source="LIVE_HARDWARE", ts_ms=ts_ms)
                        if sink(payload):
                            self.accepted_readings += 1
                            self.connection_state = "RECEIVING_DATA"
                        else:
                            self.rejected_readings += 1
        except Exception as exc:
            if not self._stop.is_set():
                self.error = str(exc) if isinstance(exc, DeviceRestart) else f"Serial read failed: {type(exc).__name__}"
                self.connection_state = "ERROR"
                logger.exception("Serial reader stopped")
                on_failure(self.error)
        finally:
            try:
                self.transport.close()
            except Exception:
                logger.exception("Serial close failed")

    async def stop(self) -> None:
        self._stop.set()
        transport, thread = self.transport, self.thread
        if thread:
            await asyncio.to_thread(thread.join, 2.0)
            if thread.is_alive():
                if transport:
                    try:
                        await asyncio.to_thread(transport.close)
                    except Exception:
                        logger.exception("Serial close failed during stop")
                await asyncio.to_thread(thread.join, 2.0)
                if thread.is_alive():
                    self.error = "Serial reader did not stop within four seconds"
                    self.connection_state = "ERROR"
                    return
        elif transport:
            try:
                await asyncio.to_thread(transport.close)
            except Exception:
                logger.exception("Serial close failed during stop")
        self.thread, self.transport = None, None
        if self.connection_state != "ERROR":
            self.connection_state = "DISCONNECTED"
