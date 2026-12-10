"""Select a source-time window without hiding order or provenance errors."""

from dataclasses import dataclass

import numpy as np

from app.schemas.processing import ProcessingState, SamplingQuality
from app.schemas.sensor import VibrationRecord


@dataclass(frozen=True)
class WindowSelection:
    records: list[VibrationRecord]
    state: ProcessingState
    reason: str | None


def select_window(records: list[VibrationRecord], duration_ms: int, min_samples: int) -> WindowSelection:
    if not records:
        return WindowSelection([], ProcessingState.WAITING_FOR_DATA, "No vibration records")
    first = records[0]
    if any((r.machine_id, r.session_id, r.source) != (first.machine_id, first.session_id, first.source) for r in records):
        return WindowSelection([], ProcessingState.INVALID_DATA, "Mixed machine, session or source")
    end_ms = records[-1].ts_ms
    start_ms = max(0, end_ms - duration_ms)
    window = [r for r in records if r.ts_ms >= start_ms]
    all_times = np.asarray([r.ts_ms for r in window], dtype=np.float64)
    if np.any(np.diff(all_times) <= 0):
        return WindowSelection(window, ProcessingState.INVALID_SAMPLING, "Duplicate or non-increasing source timestamps")
    if len(window) < min_samples:
        return WindowSelection(window, ProcessingState.WAITING_FOR_DATA, "Insufficient vibration samples")
    if window[-1].ts_ms - window[0].ts_ms < duration_ms - max(50, int(duration_ms * 0.025)):
        return WindowSelection(window, ProcessingState.WAITING_FOR_DATA, "Vibration window incomplete")
    if len({r.scenario for r in window}) > 1:
        return WindowSelection(window, ProcessingState.SCENARIO_TRANSITION, "Scenario changes inside window")
    return WindowSelection(window, ProcessingState.READY, None)


def sampling_quality(records: list[VibrationRecord], target_hz: float, uniform_jitter: float, max_jitter: float, max_gap_factor: float) -> SamplingQuality:
    count = len(records)
    quality = SamplingQuality(status="UNAVAILABLE", target_rate_hz=target_hz, sample_count=count)
    if count < 2:
        quality.warnings.append("At least two timestamps are required")
        return quality
    times = np.asarray([r.ts_ms for r in records], dtype=np.float64)
    intervals = np.diff(times)
    duration_ms = float(times[-1] - times[0])
    quality.observed_duration_s = duration_ms / 1000
    quality.min_interval_ms = float(np.min(intervals))
    quality.max_interval_ms = float(np.max(intervals))
    quality.largest_gap_ms = quality.max_interval_ms
    quality.median_interval_ms = float(np.median(intervals))
    quality.interval_std_ms = float(np.std(intervals, ddof=0))
    if np.any(intervals <= 0) or duration_ms <= 0 or quality.median_interval_ms <= 0:
        quality.status = "INVALID"
        quality.warnings.append("Duplicate or non-increasing source timestamps")
        return quality
    quality.effective_rate_hz = (count - 1) * 1000 / duration_ms
    quality.relative_jitter = quality.interval_std_ms / quality.median_interval_ms
    if quality.max_interval_ms > max_gap_factor * quality.median_interval_ms:
        quality.status = "INVALID"
        quality.warnings.append("Gap exceeds configured multiple of median interval")
    elif quality.relative_jitter > max_jitter:
        quality.status = "INVALID"
        quality.warnings.append("Timing jitter exceeds configured limit")
    elif quality.relative_jitter > uniform_jitter:
        quality.status = "RESAMPLED"
        quality.resampled = True
        quality.warnings.append("Moderate timing irregularity; linear interpolation used for FFT")
    else:
        quality.status = "UNIFORM"
    if quality.status != "INVALID":
        quality.fft_rate_hz = quality.effective_rate_hz
    return quality
