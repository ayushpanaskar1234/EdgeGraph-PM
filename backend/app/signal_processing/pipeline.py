"""Pure window processing, suitable for a worker thread and deterministic tests."""

import math
from datetime import datetime, timezone
from uuid import uuid4

import numpy as np

from app.core.config import Settings
from app.schemas.processing import (
    FFTResult, ML_FEATURE_COLUMNS, FeatureWindow, ProcessingState, SamplingQuality,
)
from app.schemas.sensor import Freshness, TemperatureRecord, VibrationRecord
from app.signal_processing.features import axis_features
from app.signal_processing.fft import spectrum
from app.signal_processing.windows import sampling_quality, select_window


def temperature_context(records: list[TemperatureRecord], session_id: str, source: str, end_ms: int, config: Settings) -> tuple[float | None, Freshness, float | None]:
    valid = [r for r in records if r.session_id == session_id and r.source == source and r.ts_ms <= end_ms]
    if not valid:
        return None, Freshness.NO_DATA, None
    latest = valid[-1]
    freshness = Freshness.FRESH if (end_ms - latest.ts_ms) / 1000 <= config.temperature_stale_seconds else Freshness.STALE
    recent = [r for r in valid if r.ts_ms >= end_ms - config.temperature_trend_seconds * 1000]
    trend = None
    if len(recent) >= 5 and recent[-1].ts_ms - recent[0].ts_ms >= 4000:
        times = np.asarray([(r.ts_ms - recent[0].ts_ms) / 1000 for r in recent], dtype=float)
        temps = np.asarray([r.temp_c for r in recent], dtype=float)
        if np.all(np.isfinite(temps)) and np.all(np.diff(times) > 0):
            trend = float(np.polyfit(times, temps, 1)[0] * 60)
    return (latest.temp_c if freshness == Freshness.FRESH else None), freshness, trend


def process_window(vibration: list[VibrationRecord], temperature: list[TemperatureRecord], config: Settings, *, processed_at: datetime | None = None, target_rate_hz: float | None = None) -> tuple[FeatureWindow | None, FFTResult | None]:
    if not vibration:
        return None, None
    now = processed_at or datetime.now(timezone.utc)
    selection = select_window(vibration, round(config.processing_window_seconds * 1000), config.processing_min_samples)
    records = selection.records
    if not records:
        return None, None
    quality = sampling_quality(records, target_rate_hz if target_rate_hz is not None else config.vibration_hz, config.processing_uniform_jitter_limit, config.processing_max_jitter, config.processing_max_gap_factor)
    first = records[0]
    end = records[-1]
    state = selection.state
    reason = selection.reason
    if state == ProcessingState.READY and quality.status == "INVALID":
        state = ProcessingState.INVALID_SAMPLING
        reason = "; ".join(quality.warnings)
    values = np.asarray([[r.ax_g, r.ay_g, r.az_g] for r in records], dtype=np.float64)
    if not np.all(np.isfinite(values)):
        state = ProcessingState.INVALID_DATA
        reason = "Non-finite acceleration samples"
    temp_c, temp_freshness, temp_trend = temperature_context(temperature, first.session_id, first.source, end.ts_ms, config)
    window = FeatureWindow(
        window_id=str(uuid4()), machine_id=first.machine_id, session_id=first.session_id,
        source=first.source, scenario=first.scenario if state != ProcessingState.SCENARIO_TRANSITION else None,
        start_ts_ms=first.ts_ms, end_ts_ms=end.ts_ms, processed_at=now,
        status=state, quality=quality, temperature_c=temp_c,
        temperature_freshness=temp_freshness, temperature_trend_c_per_min=temp_trend, reason=reason,
    )
    if state != ProcessingState.READY:
        return window, None
    assert quality.effective_rate_hz is not None and quality.fft_rate_hz is not None
    times = np.asarray([r.ts_ms / 1000 for r in records], dtype=np.float64)
    outputs = [spectrum(values[:, axis], times, quality.fft_rate_hz, quality.resampled) for axis in range(3)]
    frequencies = outputs[0][0]
    axes = [axis_features(values[:, axis], outputs[axis][2]) for axis in range(3)]
    window.x, window.y, window.z = axes
    window.combined_dynamic_rms_g = math.sqrt(sum(axis.dynamic_rms_g ** 2 for axis in axes))
    model_values = [
        *(axis.dynamic_rms_g for axis in axes),
        *(axis.peak_to_peak_g for axis in axes),
        *(axis.dominant_frequency_hz for axis in axes),
        temp_c,
    ]
    assert len(model_values) == len(ML_FEATURE_COLUMNS)
    window.model_feature_values = model_values
    window.feature_ready = all(value is not None for value in model_values)
    fft = FFTResult(
        window_id=window.window_id, machine_id=first.machine_id, session_id=first.session_id,
        source=first.source, scenario=first.scenario, processed_at=now, status=ProcessingState.READY,
        effective_rate_hz=quality.effective_rate_hz, fft_rate_hz=quality.fft_rate_hz,
        frequency_resolution_hz=float(frequencies[1] - frequencies[0]),
        nyquist_hz=quality.fft_rate_hz / 2, resampled=quality.resampled,
        frequency_hz=frequencies.tolist(), amplitude_x_g=outputs[0][1].tolist(),
        amplitude_y_g=outputs[1][1].tolist(), amplitude_z_g=outputs[2][1].tolist(),
        dominant_frequency_x_hz=outputs[0][2], dominant_frequency_y_hz=outputs[1][2],
        dominant_frequency_z_hz=outputs[2][2],
    )
    return window, fft
