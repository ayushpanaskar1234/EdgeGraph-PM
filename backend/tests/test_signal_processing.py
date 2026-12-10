from datetime import datetime, timezone
from math import sqrt

import numpy as np
import pytest

from app.core.config import Settings
from app.schemas.processing import ML_FEATURE_COLUMNS, ProcessingState
from app.schemas.sensor import DataSource, Scenario, TemperatureRecord, VibrationRecord
from app.signal_processing.features import axis_features
from app.signal_processing.fft import spectrum
from app.signal_processing.pipeline import process_window, temperature_context
from app.signal_processing.windows import sampling_quality, select_window

NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)


def vibration(times_ms: list[int], *, scenario: Scenario = Scenario.NORMAL, session: str = "s1", source: DataSource = DataSource.SIMULATED, amplitude: float = 0.2, offset: float = 0.0) -> list[VibrationRecord]:
    return [VibrationRecord(record_id=str(i), version=1, type="vibration", machine_id="M01", session_id=session,
                            source=source, ts_ms=t, host_received_at=NOW, scenario=scenario if source == DataSource.SIMULATED else None,
                            ax_g=offset + amplitude * np.sin(2 * np.pi * 15 * t / 1000),
                            ay_g=0.5 * amplitude * np.sin(2 * np.pi * 15 * t / 1000 + 0.5), az_g=1.0)
            for i, t in enumerate(times_ms)]


def test_window_completeness_provenance_transition_and_timestamps() -> None:
    full = vibration(list(range(0, 2001, 10)))
    assert select_window(full, 2000, 64).state == ProcessingState.READY
    assert select_window(full[:50], 2000, 64).state == ProcessingState.WAITING_FOR_DATA
    assert select_window(full[:100], 2000, 64).state == ProcessingState.WAITING_FOR_DATA
    assert select_window(full + vibration([2010], session="s2"), 2000, 64).state == ProcessingState.INVALID_DATA
    assert select_window(full + vibration([2010], source=DataSource.REPLAYED), 2000, 64).state == ProcessingState.INVALID_DATA
    mixed = vibration(list(range(0, 1000, 10))) + vibration(list(range(1000, 2001, 10)), scenario=Scenario.ABNORMAL_VIBRATION)
    assert select_window(mixed, 2000, 64).state == ProcessingState.SCENARIO_TRANSITION
    duplicate = full.copy(); duplicate[20] = duplicate[19]
    assert select_window(duplicate, 2000, 64).state == ProcessingState.INVALID_SAMPLING
    backwards = full.copy(); backwards[20] = full[18]
    assert select_window(backwards, 2000, 64).state == ProcessingState.INVALID_SAMPLING


def test_timestamp_rate_resampling_and_gap_checks() -> None:
    config = Settings()
    regular = vibration(list(range(0, 2001, 10)))
    quality = sampling_quality(regular, 100, 0.1, 0.5, 3)
    assert quality.status == "UNIFORM"
    assert quality.effective_rate_hz == pytest.approx(100)
    assert quality.median_interval_ms == 10
    moderate_times = [0]
    for i in range(160):
        moderate_times.append(moderate_times[-1] + (8 if i % 2 == 0 else 17))
    moderate = vibration(moderate_times)
    quality = sampling_quality(moderate, 100, 0.1, 0.5, 3)
    assert quality.status == "RESAMPLED"
    window, fft = process_window(moderate, [], config, processed_at=NOW)
    assert window.status == ProcessingState.READY and window.quality.resampled
    assert fft.fft_rate_hz == pytest.approx(80)
    gap = [r.model_copy(update={"ts_ms": r.ts_ms + 100}) if i >= 100 else r for i, r in enumerate(regular)]
    assert sampling_quality(gap, 100, 0.1, 0.5, 3).status == "INVALID"
    _, invalid_fft = process_window(gap, [], config, processed_at=NOW)
    assert invalid_fft is None


def test_time_features_raw_dynamic_and_original_unchanged() -> None:
    raw = np.array([0., 1., 2., 3.])
    original = raw.copy()
    result = axis_features(raw, None)
    assert result.mean_g == pytest.approx(1.5)
    assert result.std_g == pytest.approx(sqrt(1.25))
    assert result.raw_rms_g == pytest.approx(sqrt(3.5))
    assert result.dynamic_rms_g == pytest.approx(sqrt(1.25))
    assert result.peak_to_peak_g == 3
    assert result.max_abs_dynamic_g == 1.5
    assert np.array_equal(raw, original)
    assert axis_features(np.ones(100), None).dynamic_rms_g == 0
    with pytest.raises(ValueError):
        axis_features(np.array([1., np.nan]), None)


def test_fft_uses_observed_rate_removes_dc_and_normalizes_amplitude() -> None:
    for rate in (100, 79):
        times = np.arange(2 * rate + 1) / rate
        signal = 0.2 * np.sin(2 * np.pi * 15 * times)
        bins, amps, peak = spectrum(signal + 1.0, times, rate, False)
        assert peak == pytest.approx(15, abs=bins[1] - bins[0])
        assert amps[int(np.argmax(amps[1:])) + 1] == pytest.approx(0.2, rel=0.08)
        assert bins[-1] <= rate / 2
        assert spectrum(signal, times, rate, False)[2] == peak
    times = np.arange(201) / 100
    signal = np.sin(2 * np.pi * 15 * times) + 0.4 * np.sin(2 * np.pi * 25 * times)
    bins, amps, _ = spectrum(signal, times, 100, False)
    assert amps[np.argmin(abs(bins - 15))] > 0.8
    assert amps[np.argmin(abs(bins - 25))] > 0.3
    assert spectrum(np.ones(201), times, 100, False)[2] is None


def test_temperature_trend_alignment_and_missing_feature_readiness() -> None:
    temperatures = [TemperatureRecord(record_id=str(i), version=1, type="temperature", machine_id="M01", session_id="s1",
                                      source=DataSource.SIMULATED, scenario=Scenario.NORMAL, ts_ms=i * 1000,
                                      host_received_at=NOW, temp_c=30 + i / 60) for i in range(7)]
    assert temperature_context(temperatures, "s1", DataSource.SIMULATED, 6000, Settings())[2] == pytest.approx(1)
    assert temperature_context(temperatures, "s2", DataSource.SIMULATED, 6000, Settings())[0] is None
    assert temperature_context(temperatures[:4], "s1", DataSource.SIMULATED, 3000, Settings())[2] is None
    assert temperature_context(temperatures, "s1", DataSource.SIMULATED, 2000, Settings())[2] is None
    window, fft = process_window(vibration(list(range(0, 2001, 10))), [], Settings(), processed_at=NOW)
    assert fft is not None
    assert window.temperature_c is None
    assert not window.feature_ready
    assert window.model_feature_columns == list(ML_FEATURE_COLUMNS)
    assert window.model_feature_values[-1] is None
    assert window.combined_dynamic_rms_g == pytest.approx(sqrt(sum(axis.dynamic_rms_g**2 for axis in (window.x, window.y, window.z))))
