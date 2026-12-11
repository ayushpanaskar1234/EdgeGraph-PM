"""32-bit millis remains a source clock, independent of UTC host receipt."""

import pytest

from app.ingestion.device_clock import DeviceClock, DeviceRestart, ROLLOVER


def test_independent_streams_and_rollover_preserve_raw_modulo():
    clock = DeviceClock()
    clock.identify("boot-a")
    high = clock.normalize(0xFFFFFFF0, "vibration")
    assert clock.normalize(0xFFFFFFE0, "temperature") < high
    wrapped = clock.normalize(10, "vibration")
    assert wrapped == ROLLOVER + 10
    assert wrapped % ROLLOVER == 10
    assert clock.normalize(12, "temperature") == ROLLOVER + 12


def test_duplicates_out_of_order_and_restart():
    clock = DeviceClock()
    assert clock.normalize(10000, "vibration") == 10000
    with pytest.raises(ValueError, match="Duplicate"):
        clock.normalize(10000, "vibration")
    with pytest.raises(ValueError, match="out-of-order"):
        clock.normalize(9999, "vibration")
    with pytest.raises(DeviceRestart, match="reset"):
        clock.normalize(200, "vibration")
    clock.identify("boot-a")
    with pytest.raises(DeviceRestart, match="boot identifier"):
        clock.identify("boot-b")
