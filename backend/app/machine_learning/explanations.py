"""Descriptive comparisons, not Isolation Forest feature attributions."""

import numpy as np

from app.schemas.machine_learning import FeatureDeviation, ModelMetadata

VIBRATION_ACTION = "Inspect the motor mounting, mechanical connections and operating conditions with the equipment safely stopped where appropriate."
TEMPERATURE_ACTION = "Verify operating temperature, ventilation, load conditions and sensor placement."
FREQUENCY_ACTION = "Review rotational operating conditions and verify the vibration sensor mounting."
GENERAL_ACTION = "Review the sensor readings and inspect the machine before making maintenance decisions."


def describe(vector: np.ndarray, metadata: ModelMetadata) -> tuple[list[FeatureDeviation], str]:
    deviations: list[FeatureDeviation] = []
    for name, value in zip(metadata.feature_names, vector):
        ref = metadata.reference[name]
        if value > ref.q95:
            direction = "ABOVE"
        elif value < ref.q05:
            direction = "BELOW"
        else:
            continue
        deviations.append(FeatureDeviation(feature=name, observed=float(value), reference_median=ref.median,
            reference_q05=ref.q05, reference_q95=ref.q95, direction=direction))
    if any(d.feature.startswith(("dynamic_rms", "peak_to_peak")) and d.direction == "ABOVE" for d in deviations):
        action = VIBRATION_ACTION
    elif any(d.feature == "temperature_c" and d.direction == "ABOVE" for d in deviations):
        action = TEMPERATURE_ACTION
    elif any(d.feature.startswith("dominant_frequency") for d in deviations):
        action = FREQUENCY_ACTION
    else:
        action = GENERAL_ACTION
    return deviations, action
