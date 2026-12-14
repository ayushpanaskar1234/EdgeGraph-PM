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


def test_startup_midline_discard_is_distinct_and_later_errors_remain_visible():
    parser = SerialProtocol(synchronize_start=True, max_line_bytes=128)
    # A partial line at connection time is discarded once; subsequent bad lines count.
    frames = parser.feed(b'garbled-tail\n' + encoded())
    assert len(frames) == 1 and isinstance(frames[0], VibrationWire)
    assert parser.startup_sync_discards == 1 and parser.rejected == 0
    assert parser.feed(b'garbled-tail\n') == []
    assert parser.rejected == 1 and parser.rejection_counts["malformed_json"] == 1
    assert len(parser.feed(encoded())) == 1


def test_startup_complete_frame_is_not_discarded():
    parser = SerialProtocol(synchronize_start=True)
    assert len(parser.feed(encoded())) == 1
    assert parser.startup_sync_discards == 0


def test_known_esp32_boot_logs_are_counted_separately_only_before_identification():
    info = {"version": 1, "type": "device_info", "machine_id": "M01", "boot_id": "a1b2c3d4",
            "firmware_version": "0.2.0", "vibration_target_hz": 50, "temperature_target_hz": 1,
            "adxl345_ok": True, "thermistor_ok": True, "temperature_sensor": "NTC_THERMISTOR",
            "acceleration_unit": "g", "temperature_unit": "C"}
    boot_lines = (b"ets Jul 29 2019 12:21:46\r\n"
        b"rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)\r\n"
        b"configsip: 0, SPIWP:0xee\r\n"
        b"clk_drv:0x00,q_drv:0x00,d_drv:0x00,cs0_drv:0x00,hd_drv:0x00,wp_drv:0x00\r\n"
        b"mode:DIO, clock div:1\r\n"
        b"load:0x3fff0040,len:4868\r\n"
        b"entry 0x400805b4\r\n")
    parser = SerialProtocol(synchronize_start=True)
    frames = parser.feed(boot_lines + b"\x80\n" + (json.dumps(info) + "\n").encode())
    assert len(frames) == 1 and frames[0].type == "device_info"
    assert parser.startup_sync_discards == 1 and parser.startup_boot_messages == 6 and parser.rejected == 1
    assert parser.rejection_counts == {"invalid_utf8": 1}
    assert parser.feed(b"entry 0x400805b4\n") == []
    assert parser.rejection_counts["malformed_json"] == 1


def test_invalid_frames_recover_without_unbounded_buffer():
    parser = SerialProtocol(max_line_bytes=128)
    bad = [b"{bad}\n", encoded(version=2), encoded(ax_g="0.01"), encoded(machine_id="M99"),
           b'{"version":1,"type":"temperature","machine_id":"M01","ts_ms":1,"temp_c":NaN}\n',
           b"x" * 500 + b"\n"]
    for item in bad:
        assert parser.feed(item) == []
    assert parser.rejected == len(bad)
    assert parser.rejection_counts["oversized_frame"] == 1
    assert parser.rejection_counts["malformed_json"] == 1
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


def test_thermistor_device_info_is_identified_and_legacy_ds18b20_still_works():
    import json
    from app.ingestion.serial_protocol import DeviceInfoWire

    shared = {"version": 1, "type": "device_info", "machine_id": "M01", "boot_id": "a1b2c3d4",
              "firmware_version": "0.2.0", "vibration_target_hz": 50,
              "temperature_target_hz": 1, "adxl345_ok": True,
              "acceleration_unit": "g", "temperature_unit": "C"}
    parser = SerialProtocol()
    ntc = {**shared, "thermistor_ok": True, "temperature_sensor": "NTC_THERMISTOR"}
    legacy = {**shared, "firmware_version": "0.1.0", "ds18b20_ok": True}
    frames = parser.feed((json.dumps(ntc) + "\n" + json.dumps(legacy) + "\n").encode())
    assert len(frames) == 2 and all(isinstance(frame, DeviceInfoWire) for frame in frames)
    assert frames[0].temperature_sensor == "NTC_THERMISTOR" and frames[0].temperature_sensor_ok
    assert frames[1].temperature_sensor == "DS18B20" and frames[1].temperature_sensor_ok
    assert parser.rejected == 0

    for invalid in ({**shared, "temperature_sensor": "NTC_THERMISTOR", "ds18b20_ok": True},
                    {**shared, "temperature_sensor": "UNKNOWN", "thermistor_ok": True},
                    {**ntc, "ds18b20_ok": True}):
        assert parser.feed((json.dumps(invalid) + "\n").encode()) == []
    assert parser.rejected == 3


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
