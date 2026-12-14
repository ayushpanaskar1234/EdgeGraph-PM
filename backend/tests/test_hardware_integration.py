"""Software-only serial integration with an injected transport and isolated DB."""

import json
import math
import queue
import time

from fastapi.testclient import TestClient

from app.main import app


class FakeTransport:
    def __init__(self, fail_open=False):
        self.chunks = queue.Queue()
        self.fail_open = fail_open
        self.opened = False
        self.closed = False

    def open(self, port, baud_rate):
        if self.fail_open:
            raise PermissionError("controlled fake port in use")
        self.opened = True

    def read(self, size):
        try:
            return self.chunks.get(timeout=.02)
        except queue.Empty:
            return b""

    def close(self):
        self.closed = True
        self.chunks.put(b"")

    def send(self, message):
        self.chunks.put((json.dumps(message) + "\n").encode())


def info(boot="boot-a"):
    return {"version": 1, "type": "device_info", "machine_id": "M01", "boot_id": boot,
            "firmware_version": "0.1.0", "vibration_target_hz": 100, "temperature_target_hz": 1,
            "adxl345_ok": True, "ds18b20_ok": True, "acceleration_unit": "g", "temperature_unit": "C"}


def detected():
    return [{"port": "COM7", "description": "Controlled fake port", "manufacturer": None, "vid": None, "pid": None}]


def wait_for(condition, timeout=3):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if condition():
            return
        time.sleep(.01)
    raise AssertionError("Timed out waiting for fake serial reader")


def test_mock_serial_reuses_ingestion_processing_persistence_and_source_guards():
    fake = FakeTransport()
    with TestClient(app) as client:
        manager = app.state.acquisition
        manager.hardware.transport_factory = lambda: fake
        manager.port_discovery = detected
        assert client.get("/api/hardware/ports").json()["ports"][0]["port"] == "COM7"
        start = client.post("/api/hardware/connect", json={"port": "COM7", "baud_rate": 230400})
        assert start.status_code == 200
        session = start.json()["session_id"]
        assert start.json()["device_identified"] is False
        assert client.post("/api/hardware/connect", json={"port": "COM7", "baud_rate": 230400}).json()["session_id"] == session
        assert client.post("/api/simulation/start", json={"scenario": "NORMAL"}).status_code == 409
        fake.send(info())
        fake.send({"version": 1, "type": "temperature", "machine_id": "M01", "ts_ms": 0, "temp_c": 27.5})
        for n in range(201):
            phase = 2 * math.pi * 15 * n / 100
            fake.send({"version": 1, "type": "vibration", "machine_id": "M01", "ts_ms": n * 10,
                       "ax_g": .12 * math.sin(phase), "ay_g": .08 * math.sin(phase + .6),
                       "az_g": 1 + .06 * math.sin(phase + 1.1)})
        wait_for(lambda: manager.hardware.accepted_readings == 202)
        client.portal.call(app.state.processing.process_once)
        status = client.get("/api/system/status").json()
        assert status["active_data_source"] == "LIVE_HARDWARE"
        assert status["machine_condition"] != "NORMAL"
        assert status["temperature_advisory"]["state"] == "NOT_CONFIGURED"
        assert status["temperature_advisory"]["warning_threshold_c"] is None
        assert client.get("/api/machines/M01/fft/latest").json()["state"] == "READY"
        anomaly = client.get("/api/machines/M01/anomaly/latest").json()
        assert anomaly["state"] == "NOT_EVALUATED"
        assert "not been confirmed" in anomaly["reason"] or "requires firmware" in anomaly["reason"]
        assert client.get("/api/graph/impact").json()["availability"] == "UNAVAILABLE"
        latest = client.get("/api/machines/M01/latest").json()
        assert latest["vibration"]["ts_ms"] == 2000
        assert latest["temperature"]["temp_c"] == 27.5
        assert latest["source"] == "LIVE_HARDWARE"
        assert client.post("/api/hardware/disconnect").json()["connection_state"] == "DISCONNECTED"
        assert fake.closed
        assert client.get("/api/system/status").json()["machine_condition"] == "NOT_EVALUATED"
        time.sleep(1.2)
        saved = client.get(f"/api/history/sessions/{session}").json()
        assert saved["source"] == "LIVE_HARDWARE" and saved["status"] == "STOPPED"
        assert saved["vibration_count"] == 201 and saved["temperature_count"] == 1
        reading = client.get(f"/api/history/sessions/{session}/readings?record_type=vibration&limit=1&offset=200").json()["records"][0]
        assert reading["source"] == "LIVE_HARDWARE" and reading["ts_ms"] == 2000


def test_missing_port_and_open_failure_do_not_claim_acquisition():
    with TestClient(app) as client:
        manager = app.state.acquisition
        manager.port_discovery = lambda: []
        assert client.get("/api/hardware/ports").json()["ports"] == []
        assert client.post("/api/hardware/connect", json={"port": "COM7"}).status_code == 404
        assert client.post("/api/hardware/connect", json={"port": "COM7", "baud_rate": 9600}).status_code == 422
        manager.port_discovery = detected
        manager.hardware.transport_factory = lambda: FakeTransport(fail_open=True)
        response = client.post("/api/hardware/connect", json={"port": "COM7"})
        assert response.status_code == 503
        assert client.get("/api/system/status").json()["active_data_source"] is None


def test_boot_change_ends_current_hardware_session_without_fake_normal():
    fake = FakeTransport()
    with TestClient(app) as client:
        manager = app.state.acquisition
        manager.hardware.transport_factory = lambda: fake
        manager.port_discovery = detected
        session = client.post("/api/hardware/connect", json={"port": "COM7"}).json()["session_id"]
        fake.send(info("boot-a"))
        wait_for(lambda: manager.hardware.info is not None)
        fake.send(info("boot-b"))
        wait_for(lambda: client.get("/api/hardware/status").json()["connection_state"] == "ERROR")
        wait_for(lambda: client.get("/api/system/status").json()["active_data_source"] is None)
        assert client.get("/api/system/status").json()["machine_condition"] != "NORMAL"
        time.sleep(1.2)
        assert client.get(f"/api/history/sessions/{session}").json()["status"] == "ERROR"


def test_fake_transport_read_failure_closes_reader_and_ends_session():
    class BrokenTransport(FakeTransport):
        def read(self, size):
            raise OSError("controlled fake read failure")

    fake = BrokenTransport()
    with TestClient(app) as client:
        manager = app.state.acquisition
        manager.hardware.transport_factory = lambda: fake
        manager.port_discovery = detected
        response = client.post("/api/hardware/connect", json={"port": "COM7"})
        assert response.status_code == 200
        session = response.json()["session_id"]
        wait_for(lambda: client.get("/api/hardware/status").json()["connection_state"] == "ERROR")
        assert fake.closed
        wait_for(lambda: client.get("/api/system/status").json()["active_data_source"] is None)
        assert client.get("/api/machines/M01/latest").json()["vibration"] is None
        time.sleep(1.2)
        assert client.get(f"/api/history/sessions/{session}").json()["status"] == "ERROR"


def test_thermistor_metadata_recovers_identification_and_processes_50_hz():
    fake = FakeTransport()
    with TestClient(app) as client:
        manager = app.state.acquisition
        manager.hardware.transport_factory = lambda: fake
        manager.port_discovery = detected
        response = client.post("/api/hardware/connect", json={"port": "COM7"})
        assert response.status_code == 200 and response.json()["baud_rate"] == 115200
        session = response.json()["session_id"]
        # Periodic device_info can identify a connection after earlier readings were gated.
        fake.send({"version": 1, "type": "vibration", "machine_id": "M01", "ts_ms": 1,
                   "ax_g": 0.1, "ay_g": 0.2, "az_g": 1.0})
        ntc = {key: value for key, value in info().items() if key != "ds18b20_ok"}
        ntc.update(thermistor_ok=True, temperature_sensor="NTC_THERMISTOR",
                   firmware_version="0.2.0", vibration_target_hz=50)
        fake.send(ntc)
        fake.send({"version": 1, "type": "temperature", "machine_id": "M01", "ts_ms": 0, "temp_c": 29.5})
        for n in range(101):
            phase = 2 * math.pi * 10 * n / 50
            fake.send({"version": 1, "type": "vibration", "machine_id": "M01", "ts_ms": n * 20 + 20,
                       "ax_g": .12 * math.sin(phase), "ay_g": .08 * math.sin(phase + .6),
                       "az_g": 1 + .06 * math.sin(phase + 1.1)})
        wait_for(lambda: manager.hardware.accepted_readings == 102)
        hardware = client.get("/api/hardware/status").json()
        assert hardware["device_identified"] and hardware["firmware_version"] == "0.2.0"
        assert hardware["temperature_sensor_type"] == "NTC_THERMISTOR"
        assert hardware["temperature_sensor_initialized"] is True
        assert hardware["ds18b20_initialized"] is None
        assert hardware["vibration_target_hz"] == 50 and hardware["temperature_target_hz"] == 1
        assert hardware["rejected_readings"] == 1 and hardware["rejected_messages"] == 0
        assert hardware["pre_identification_rejections"] == 1
        assert hardware["error"] is None
        client.portal.call(app.state.processing.process_once)
        features = client.get("/api/machines/M01/features/latest").json()
        fft = client.get("/api/machines/M01/fft/latest").json()
        assert features["state"] == "READY" and features["window"]["quality"]["target_rate_hz"] == 50
        assert features["window"]["quality"]["effective_rate_hz"] == 50
        assert fft["state"] == "READY" and fft["spectrum"]["source"] == "LIVE_HARDWARE"
        assert client.get("/api/machines/M01/anomaly/latest").json()["state"] == "NOT_EVALUATED"
        assert client.get("/api/system/status").json()["temperature_advisory"]["state"] == "NOT_CONFIGURED"
        assert client.post("/api/hardware/disconnect").status_code == 200
        time.sleep(1.2)
        saved = client.get(f"/api/history/sessions/{session}").json()
        assert saved["source"] == "LIVE_HARDWARE" and saved["vibration_count"] == 101
        assert saved["temperature_count"] == 1
