"""Wire framing tests use encoded fixtures, never physical measurements."""

import json

from app.ingestion.serial_protocol import SerialProtocol, TemperatureWire, VibrationWire


def encoded(kind="vibration", **changes):
    message = {"version": 1, "type": kind, "machine_id": "M01", "ts_ms": 123,
               **({"ax_g": 0.01, "ay_g": -0.02, "az_g": 1.0} if kind == "vibration" else {"temp_c": 27.5})}
    message.update(changes)
    return (json.dumps(message) + "\n").encode()


def test_split_multi_crlf_and_status_frames():
    parser = SerialProtocol()
    first = encoded()
    assert parser.feed(first[:9]) == []
    frames = parser.feed(first[9:] + encoded("temperature").replace(b"\n", b"\r\n") +
        b'{"version":1,"type":"status","code":"READY","message":"Sensors initialized"}\n')
    assert isinstance(frames[0], VibrationWire)
    assert isinstance(frames[1], TemperatureWire)
    assert frames[2].type == "status"
    assert parser.accepted == 3 and parser.rejected == 0


def test_invalid_frames_recover_without_unbounded_buffer():
    parser = SerialProtocol(max_line_bytes=128)
    bad = [b"{bad}\n", encoded(version=2), encoded(ax_g="0.01"), encoded(machine_id="M99"),
           b'{"version":1,"type":"temperature","machine_id":"M01","ts_ms":1,"temp_c":NaN}\n',
           b"x" * 500 + b"\n"]
    for item in bad:
        assert parser.feed(item) == []
    assert parser.rejected == len(bad)
    assert parser.feed(encoded("temperature"))[0].temp_c == 27.5
    assert parser.accepted == 1


def test_device_info_and_error_are_not_sensor_readings():
    parser = SerialProtocol()
    info = {"version": 1, "type": "device_info", "machine_id": "M01", "boot_id": "boot-1",
            "firmware_version": "0.1.0", "vibration_target_hz": 100, "temperature_target_hz": 1,
            "adxl345_ok": True, "ds18b20_ok": False, "acceleration_unit": "g", "temperature_unit": "C"}
    frames = parser.feed((json.dumps(info) + "\n" + json.dumps({"version": 1, "type": "error",
        "code": "TEMP_MISSING", "message": "Probe unavailable"}) + "\n").encode())
    assert [frame.type for frame in frames] == ["device_info", "error"]
    assert parser.accepted == 2


def test_source_claim_and_incomplete_frame_are_rejected():
    parser = SerialProtocol()
    assert parser.feed(encoded(source="SIMULATED")) == []
    assert parser.feed(b'{"version":1') == []
    assert parser.accepted == 0
    assert parser.rejected == 1


def test_missing_fields_nonfinite_unknown_type_and_boolean_clock_recover():
    parser = SerialProtocol()
    invalid = [encoded(ax_g=None), encoded(ax_g=float("inf")), encoded(ts_ms=True),
               encoded(kind="unknown"),
               b'{"version":1,"type":"vibration","machine_id":"M01","ts_ms":2,"ax_g":0.1}\n']
    for frame in invalid:
        assert parser.feed(frame) == []
    assert parser.rejected == len(invalid)
    frames = parser.feed(encoded())
    assert len(frames) == 1 and isinstance(frames[0], VibrationWire)
