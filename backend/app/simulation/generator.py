"""Illustrative signals, not measurements or fault diagnoses."""

import math

import numpy as np

from app.schemas.sensor import Scenario


class SyntheticGenerator:
    def __init__(self, seed: int | None = None, *, baseline_c: float = 30.0, target_c: float = 55.0, ramp_c_per_second: float = 0.2, normal_frequency_hz: float = 15.0, amplitude_scale: float = 1.0, noise_scale: float = 1.0, phase_offset: float = 0.0):
        self.rng = np.random.default_rng(seed)
        self.baseline_c = baseline_c
        self.target_c = target_c
        self.ramp_c_per_second = ramp_c_per_second
        self.normal_frequency_hz = normal_frequency_hz
        self.amplitude_scale = amplitude_scale
        self.noise_scale = noise_scale
        self.phase_offset = phase_offset

    def vibration_at(self, seconds: float, scenario: Scenario) -> tuple[float, float, float]:
        phase = 2 * math.pi * self.normal_frequency_hz * seconds + self.phase_offset
        abnormal = scenario == Scenario.ABNORMAL_VIBRATION
        multiplier = 3.2 if abnormal else 1.0
        noise = (0.055 if abnormal else 0.012) * self.noise_scale
        extra = 0.12 * math.sin(2 * math.pi * 30 * seconds) if abnormal else 0.0
        impulse = 0.35 if abnormal and self.rng.random() < 0.02 else 0.0
        ax = self.amplitude_scale * multiplier * 0.12 * math.sin(phase) + extra + impulse + self.rng.normal(0, noise)
        ay = self.amplitude_scale * multiplier * 0.08 * math.sin(phase + 0.6) + 0.7 * extra + self.rng.normal(0, noise)
        az = 1.0 + self.amplitude_scale * multiplier * 0.06 * math.sin(phase + 1.1) + 0.5 * extra + self.rng.normal(0, noise)
        return float(ax), float(ay), float(az)

    def temperature_at(self, scenario_seconds: float, scenario: Scenario) -> float:
        baseline = self.baseline_c
        if scenario == Scenario.ELEVATED_TEMPERATURE:
            baseline = min(self.target_c, baseline + self.ramp_c_per_second * scenario_seconds)
        return float(baseline + self.rng.normal(0, 0.05))
