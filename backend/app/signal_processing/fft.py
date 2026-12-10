"""Hann-windowed, one-sided acceleration amplitude spectrum."""

import numpy as np
from scipy.fft import rfft, rfftfreq


def spectrum(values: np.ndarray, timestamps_s: np.ndarray, sample_rate_hz: float, resample: bool) -> tuple[np.ndarray, np.ndarray, float | None]:
    raw = np.asarray(values, dtype=np.float64)
    times = np.asarray(timestamps_s, dtype=np.float64)
    if raw.ndim != 1 or times.ndim != 1 or len(raw) != len(times) or len(raw) < 3:
        raise ValueError("FFT requires matching nonempty signal and timestamps")
    if not np.all(np.isfinite(raw)) or not np.all(np.isfinite(times)) or sample_rate_hz <= 0:
        raise ValueError("FFT input must be finite with positive sample rate")
    if resample:
        grid = np.linspace(times[0], times[-1], len(times))
        signal = np.interp(grid, times, raw)
    else:
        signal = raw.copy()
    dynamic = signal - np.mean(signal)
    n = len(signal)
    window = np.hanning(n)
    coherent_sum = float(np.sum(window))
    if coherent_sum <= 0:
        raise ValueError("Invalid Hann window")
    amplitudes = 2.0 * np.abs(rfft(dynamic * window)) / coherent_sum
    amplitudes[0] /= 2
    if n % 2 == 0:
        amplitudes[-1] /= 2  # Nyquist has no negative-frequency partner.
    frequencies = rfftfreq(n, d=1.0 / sample_rate_hz)
    dominant = None
    if np.max(np.abs(dynamic)) > 1e-8 and len(amplitudes) > 1:
        non_dc = amplitudes[1:]
        peak = int(np.argmax(non_dc)) + 1
        if amplitudes[peak] > 1e-8:
            dominant = float(frequencies[peak])
    return frequencies, amplitudes, dominant
