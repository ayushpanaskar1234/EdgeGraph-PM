"""Raw and mean-removed acceleration statistics; population definitions."""

import numpy as np

from app.schemas.processing import AxisFeatures


def axis_features(values: np.ndarray, dominant_frequency_hz: float | None) -> AxisFeatures:
    raw = np.asarray(values, dtype=np.float64)
    if raw.ndim != 1 or raw.size == 0 or not np.all(np.isfinite(raw)):
        raise ValueError("Axis must contain finite samples")
    mean = float(np.mean(raw))
    dynamic = raw - mean
    return AxisFeatures(
        mean_g=mean,
        std_g=float(np.std(raw, ddof=0)),
        raw_rms_g=float(np.sqrt(np.mean(raw * raw))),
        dynamic_rms_g=float(np.sqrt(np.mean(dynamic * dynamic))),
        peak_to_peak_g=float(np.ptp(raw)),
        max_abs_dynamic_g=float(np.max(np.abs(dynamic))),
        dominant_frequency_hz=dominant_frequency_hz,
    )
