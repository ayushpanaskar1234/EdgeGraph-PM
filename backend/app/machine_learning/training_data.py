"""Independent offline synthetic windows processed by the production pipeline."""

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from app.core.config import Settings
from app.machine_learning.feature_vector import extract_vector
from app.schemas.processing import FeatureWindow
from app.schemas.sensor import DataSource, Scenario, TemperatureRecord, VibrationRecord
from app.signal_processing.pipeline import process_window
from app.simulation.generator import SyntheticGenerator

UTC_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


@dataclass
class Dataset:
    vectors: np.ndarray
    windows: list[FeatureWindow]
    attempted: int
    rejected: int
    seed: int
    scenario: Scenario


def generate_dataset(count: int, seed: int, scenario: Scenario, config: Settings, *, elevated_warmup_seconds: float = 0) -> Dataset:
    rng = np.random.default_rng(seed)
    accepted: list[np.ndarray] = []
    windows: list[FeatureWindow] = []
    rejected = 0
    for index in range(count):
        session = f"offline-{seed}-{scenario.value}-{index}"
        generator = SyntheticGenerator(
            int(rng.integers(0, 2**31)), baseline_c=float(rng.uniform(29, 31)),
            normal_frequency_hz=float(rng.uniform(14.5, 15.5)),
            amplitude_scale=float(rng.uniform(0.85, 1.15)), noise_scale=float(rng.uniform(0.8, 1.2)),
            phase_offset=float(rng.uniform(0, 2 * np.pi)),
        )
        # Perturb an 80 Hz grid by at most 2 ms; endpoints preserve a full 2 s window.
        times = np.rint(np.linspace(0, 2000, 161)).astype(int)
        times[1:-1] += rng.integers(-2, 3, size=159)
        vibration = []
        for j, t in enumerate(times):
            ax, ay, az = generator.vibration_at(float(t) / 1000, scenario)
            vibration.append(VibrationRecord(record_id=f"{session}-v{j}", version=1, type="vibration",
                machine_id="M01", session_id=session, source=DataSource.SIMULATED, scenario=scenario,
                ts_ms=int(t), host_received_at=UTC_NOW, ax_g=ax, ay_g=ay, az_g=az))
        temperature = [TemperatureRecord(record_id=f"{session}-t{j}", version=1, type="temperature",
            machine_id="M01", session_id=session, source=DataSource.SIMULATED, scenario=scenario,
            ts_ms=t, host_received_at=UTC_NOW,
            temp_c=generator.temperature_at(elevated_warmup_seconds + t / 1000, scenario))
            for j, t in enumerate((0, 1000, 2000))]
        window, _ = process_window(vibration, temperature, config, processed_at=UTC_NOW)
        try:
            if window is None:
                raise ValueError("No feature window")
            vector = extract_vector(window)
        except ValueError:
            rejected += 1
            continue
        accepted.append(vector)
        windows.append(window)
    return Dataset(np.asarray(accepted, dtype=np.float64).reshape((-1, 10)), windows, count, rejected, seed, scenario)
