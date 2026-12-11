"""The one versioned ten-column contract used by training and inference."""

import numpy as np

from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS, FeatureWindow, ProcessingState


def extract_vector(window: FeatureWindow) -> np.ndarray:
    if window.feature_schema_version != FEATURE_SCHEMA_VERSION or window.status != ProcessingState.READY or not window.feature_ready:
        raise ValueError("Feature window is not ready or has an incompatible schema")
    if tuple(window.model_feature_columns) != ML_FEATURE_COLUMNS:
        raise ValueError("Feature column order is incompatible")
    if any(axis is None for axis in (window.x, window.y, window.z)):
        raise ValueError("Missing axis features")
    axes = (window.x, window.y, window.z)
    actual = [*(a.dynamic_rms_g for a in axes), *(a.peak_to_peak_g for a in axes),
              *(a.dominant_frequency_hz for a in axes), window.temperature_c]
    if len(actual) != len(ML_FEATURE_COLUMNS) or any(value is None for value in actual):
        raise ValueError("Missing required model feature")
    vector = np.asarray(actual, dtype=np.float64)
    if vector.shape != (10,) or not np.all(np.isfinite(vector)):
        raise ValueError("Model features must be ten finite numbers")
    if window.model_feature_values is None or len(window.model_feature_values) != 10:
        raise ValueError("Model feature values are missing or have the wrong dimension")
    supplied = np.asarray(window.model_feature_values, dtype=np.float64)
    if not np.all(np.isfinite(supplied)) or not np.allclose(vector, supplied, rtol=1e-9, atol=1e-12):
        raise ValueError("Model feature values disagree with axis features")
    return vector
