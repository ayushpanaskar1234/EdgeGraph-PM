"""Isolated TEST FIXTURES for live-path checks; never stored as physical recordings."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from app.core.config import Settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.models.database import OperatingStateRow, SessionRow
from app.schemas.machine_learning import EvaluationState, ModelState
from app.schemas.processing import AxisFeatures, FeatureWindow, ProcessingState, SamplingQuality
from app.schemas.sensor import DataSource, Freshness
from app.services.anomaly_detection import AnomalyDetectionService
from app.services.graph_analysis import GraphAnalysisService
from app.services.physical_live_gate import HardwareVerification, PhysicalLiveGate


class SequenceModel:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.current = 1
        self.widths = []

    def predict(self, matrix):
        self.widths.append(matrix.shape[1])
        self.current = next(self.outcomes)
        return np.array([self.current])

    def decision_function(self, matrix):
        return np.array([0.1 if self.current == 1 else -0.1])


def window(sid, start, end):
    axis = AxisFeatures(mean_g=0, std_g=.1, raw_rms_g=.1, dynamic_rms_g=.1,
                        peak_to_peak_g=.5, max_abs_dynamic_g=.25, dominant_frequency_hz=10)
    return FeatureWindow(window_id=f"{sid}-{start}", machine_id="M01", session_id=sid,
                         source=DataSource.LIVE_HARDWARE, scenario=None, start_ts_ms=start,
                         end_ts_ms=end, processed_at=datetime.now(timezone.utc), status=ProcessingState.READY,
                         quality=SamplingQuality(status="UNIFORM", target_rate_hz=50,
                                                 effective_rate_hz=49.5, fft_rate_hz=49.5, sample_count=100),
                         x=axis, y=axis, z=axis, temperature_c=None,
                         temperature_freshness=Freshness.NO_DATA, feature_ready=False)


def fixture(tmp_path):
    engine, factory = create_database(Settings(database_path=tmp_path / "fixture.db"), DependencyGraph())
    sid = "TEST_ONLY_PHYSICAL_SESSION"
    with factory.begin() as db:
        db.add(SessionRow(session_id=sid, machine_id="M01", source="LIVE_HARDWARE",
                          started_at=datetime.now(timezone.utc).isoformat(), status="RUNNING"))
    info = SimpleNamespace(boot_id="test-boot", adxl345_ok=True, temperature_sensor_ok=True,
                           firmware_version="0.2.0", temperature_sensor="NTC_THERMISTOR",
                           vibration_target_hz=50)
    ingestion = SimpleNamespace(freshness=lambda session, kind: Freshness.FRESH,
                                source_for=lambda session: DataSource.LIVE_HARDWARE)
    acquisition = SimpleNamespace(active_source=DataSource.LIVE_HARDWARE, running=True, session_id=sid,
                                  hardware=SimpleNamespace(running=True, info=info), ingestion=ingestion)
    physical = SimpleNamespace(state=ModelState.READY, model=SequenceModel([-1, -1, 1, 1, 1]), reason=None)
    gate = PhysicalLiveGate(acquisition, physical, factory)
    evidence = HardwareVerification(motor_rated_min_v=3, motor_rated_max_v=6, measured_supply_v=4.5,
        power_connection_type="RATED_SWITCH",
        motor_max_current_a=1, switch_or_driver_rating_a=2,
        current_evidence="TEST FIXTURE ONLY", measured_supply_instrument="TEST METER",
        motor_securely_fixed=True, sensor_mounting_checked=True, wiring_insulated=True,
        supply_independent_of_esp32_usb=True, user_confirms_checks=True)
    return engine, factory, acquisition, physical, gate, evidence, sid


def test_connection_types_require_their_own_verified_checks(tmp_path):
    engine, factory, acquisition, physical, gate, evidence, sid = fixture(tmp_path)
    base = evidence.model_dump()
    base["power_connection_type"] = "DIRECT_BATTERY"
    base["switch_or_driver_rating_a"] = None
    with pytest.raises(ValueError, match="holder, wiring, current compatibility"):
        HardwareVerification(**base)
    base.update(battery_holder_checked=True, battery_wiring_checked=True,
                battery_current_compatible=True, electrical_protection_checked=True,
                electrical_protection_description="Verified inline fuse")
    direct = HardwareVerification(**base)
    assert direct.switch_or_driver_rating_a is None
    assert gate.status()["enabled"] is False
    with pytest.raises(ValueError, match="rating is required"):
        HardwareVerification(**{**base, "power_connection_type": "MOTOR_DRIVER"})
    engine.dispose()


def annotate(factory, sid, state, ts):
    with factory.begin() as db:
        db.add(OperatingStateRow(annotation_id=f"{state}-{ts}", session_id=sid, state=state,
                                 effective_ts_ms=ts, annotated_at_utc=datetime.now(timezone.utc).isoformat()))


def test_gate_rejects_unverified_mode_off_states_transitions_and_invalid_windows(tmp_path):
    engine, factory, acquisition, physical, gate, evidence, sid = fixture(tmp_path)
    annotate(factory, sid, "MOTOR_OFF", 0)
    with pytest.raises(ValueError, match="not been confirmed"):
        gate.set_enabled(True)
    gate.record_verification(evidence)
    assert gate.check_window(window(sid, 100, 2100))[1].startswith("Experimental live")
    with pytest.raises(ValueError, match="MOTOR_OFF"):
        gate.set_enabled(True)
    annotate(factory, sid, "STARTUP", 2200)
    with pytest.raises(ValueError, match="STARTUP"):
        gate.set_enabled(True)
    annotate(factory, sid, "STEADY_RUNNING", 3000)
    gate.set_enabled(True)
    assert gate.check_window(window(sid, 3200, 5200))[1] is None
    assert gate.check_window(window(sid, 2000, 4000))[1] == "Feature window crosses an operating-state transition"
    bad = window(sid, 3200, 5200)
    bad.quality.effective_rate_hz = 30
    assert gate.check_window(bad)[1] == "invalid_sampling"
    bad = window(sid, 3200, 5200)
    bad.status = ProcessingState.INVALID_SAMPLING
    assert gate.check_window(bad)[1]
    acquisition.ingestion.freshness = lambda session, kind: Freshness.STALE
    assert "not fresh" in gate.check_window(window(sid, 3200, 5200))[1]
    gate.set_enabled(False)
    acquisition.hardware.running = False
    assert gate.status()["verification_status"] == "UNVERIFIED"
    assert gate.status()["enabled"] is False
    engine.dispose()


def test_live_prediction_events_graph_and_session_isolation(tmp_path):
    engine, factory, acquisition, physical, gate, evidence, sid = fixture(tmp_path)
    annotate(factory, sid, "STEADY_RUNNING", 0)
    gate.record_verification(evidence)
    gate.set_enabled(True)
    synthetic = SimpleNamespace(state=ModelState.READY, reason=None, model=None, metadata=None)
    service = AnomalyDetectionService(acquisition, synthetic, Settings(), physical_store=physical, physical_gate=gate)
    graph = DependencyGraph()
    last = None
    for index in range(5):
        last = window(sid, 100 + index * 2200, 2100 + index * 2200)
        asyncio.run(service.consume(last))
        expected = ["PENDING", "CONFIRMED", "NONE", "NONE", "RESOLVED"][index]
        assert service.latest(ProcessingState.READY, last.window_id).result.event_status == expected
        if index == 1:
            processing = SimpleNamespace(latest_features=lambda: SimpleNamespace(window=last),
                                         status=lambda: SimpleNamespace(state=ProcessingState.READY))
            impact = GraphAnalysisService(graph, service, processing).impact()
            assert impact.availability == "ACTIVE" and impact.affected
            assert "Experimental physical" in impact.reason
    assert physical.model.widths == [9] * 5
    assert service.latest(ProcessingState.READY, last.window_id).result.model_provenance == "EXPERIMENTAL_PHYSICAL_VIBRATION"
    assert service.alerts(10).events[0].status == "RESOLVED"
    acquisition.session_id = "ANOTHER_TEST_SESSION"
    assert service.latest(ProcessingState.READY).state != EvaluationState.READY
    engine.dispose()
