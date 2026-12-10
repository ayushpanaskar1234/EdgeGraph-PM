import math

import numpy as np

from app.schemas.sensor import Scenario
from app.simulation.generator import SyntheticGenerator


def test_seeded_generation_is_reproducible_and_finite() -> None:
    a, b = SyntheticGenerator(42), SyntheticGenerator(42)
    for i in range(100):
        t = i / 100
        assert a.vibration_at(t, Scenario.NORMAL) == b.vibration_at(t, Scenario.NORMAL)
        assert a.temperature_at(t, Scenario.NORMAL) == b.temperature_at(t, Scenario.NORMAL)
        assert math.isfinite(a.temperature_at(t, Scenario.NORMAL))
        assert math.isfinite(b.temperature_at(t, Scenario.NORMAL))


def test_abnormal_vibration_has_higher_deterministic_spread() -> None:
    normal, abnormal = SyntheticGenerator(7), SyntheticGenerator(7)
    normal_x = [normal.vibration_at(i / 100, Scenario.NORMAL)[0] for i in range(200)]
    abnormal_x = [abnormal.vibration_at(i / 100, Scenario.ABNORMAL_VIBRATION)[0] for i in range(200)]
    assert np.std(abnormal_x) > 2 * np.std(normal_x)


def test_elevated_temperature_trends_toward_configured_target() -> None:
    generator = SyntheticGenerator(9, target_c=55, ramp_c_per_second=0.2)
    early = generator.temperature_at(0, Scenario.ELEVATED_TEMPERATURE)
    later = generator.temperature_at(100, Scenario.ELEVATED_TEMPERATURE)
    capped = generator.temperature_at(1000, Scenario.ELEVATED_TEMPERATURE)
    assert 29.5 < early < 30.5
    assert 49.5 < later < 50.5
    assert 54.5 < capped < 55.5
