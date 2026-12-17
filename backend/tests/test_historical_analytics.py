"""Historical comparisons use isolated, persisted records only."""

import csv
from io import StringIO
from types import SimpleNamespace
from math import ceil

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings, settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.main import app
from app.models.database import (EventRow, FeatureRow, ImpactRow, InferenceRow, NotificationRow,
                                 OperatingStateRow, PhysicalSessionRow, ReadingRow, SessionRow, UserRow)
from app.services.auth import COOKIE, issue_session, now, stamp
from app.services.historical_analytics import _temperature_series, compare

START = "2026-12-01T00:00:00+00:00"


def test_temperature_chart_is_bounded_and_uses_only_saved_points():
    rows = [SimpleNamespace(source_timestamp_ms=index * 1000, temp_c=20 + index / 100)
            for index in range(600)]
    points = _temperature_series(rows, 0, max(1, ceil((len(rows) - 1) / 299)))
    assert len(points) <= 300
    assert points[0] == {"relative_s": 0, "temperature_c": 20}
    assert points[-1]["relative_s"] == 599
    assert points[-1]["temperature_c"] == pytest.approx(25.99)


def seed(factory):
    with factory.begin() as db:
        for sid, source, minute in (("s1", "LIVE_HARDWARE", "00"), ("s2", "LIVE_HARDWARE", "01"), ("=unsafe", "SIMULATED", "02")):
            db.add(SessionRow(session_id=sid, machine_id="M01", source=source, started_at=f"2026-12-01T00:{minute}:00+00:00",
                              ended_at=f"2026-12-01T00:{minute}:10+00:00", status="STOPPED", initial_scenario=None, termination_reason=None))
        db.flush()
        for sid, base, minute in (("s1", 0.0, "00"), ("s2", .2, "01")):
            db.add(PhysicalSessionRow(session_id=sid, firmware_version="0.2.0", temperature_sensor="NTC_THERMISTOR",
                    sensor_config={"vibration_target_hz": 50, "repeatable_mounting_verified": True}, mounting_description="Fixed test mount",
                    calibration_status="VERIFIED", candidate_normal=True))
            for index, (state, at) in enumerate((("MOTOR_OFF", 0), ("STEADY_RUNNING", 1000), ("SHUTDOWN", 3000))):
                db.add(OperatingStateRow(annotation_id=f"{sid}-a{index}", session_id=sid, state=state,
                    effective_ts_ms=at, annotated_at_utc=f"2026-12-01T00:{minute}:00+00:00", note=None))
            for index, (kind, ts, temperature) in enumerate((("vibration", 1200, None), ("vibration", 1220, None),
                                                               ("temperature", 1500, 20 + base * 10), ("temperature", 2500, 22 + base * 10))):
                db.add(ReadingRow(record_id=f"{sid}-r{index}", session_id=sid, machine_id="M01", record_type=kind,
                    source="LIVE_HARDWARE", source_timestamp_ms=ts, host_timestamp_utc=f"2026-12-01T00:{minute}:02+00:00",
                    ax_g=1 if kind == "vibration" else None, ay_g=2 if kind == "vibration" else None,
                    az_g=3 if kind == "vibration" else None, temp_c=temperature, protocol_version=1, scenario=None))
            axes = {axis: {"dynamic_rms_g": base, "peak_to_peak_g": .4 + base, "dominant_frequency_hz": 15 + base}
                    for axis in ("x", "y", "z")}
            for name, start, end, status in (("ready", 1100, 2100, "READY"), ("invalid", 2200, 2700, "INVALID"),
                                              ("crossing", 2600, 3200, "READY")):
                db.add(FeatureRow(window_id=f"{sid}-{name}", session_id=sid, machine_id="M01", source="LIVE_HARDWARE",
                    feature_schema_version=1, start_ts_ms=start, end_ts_ms=end, processed_at=f"2026-12-01T00:{minute}:03+00:00",
                    status=status, feature_ready=status == "READY", observed_rate_hz=50, fft_rate_hz=50,
                    sample_count=100, resampled=False, combined_dynamic_rms_g=base, temperature_c=None, payload=axes))
        db.flush()
        db.add_all([
            InferenceRow(inference_id="i1", window_id="s1-ready", session_id="s1", machine_id="M01", source="LIVE_HARDWARE",
                model_id="=HYPERLINK(1)", model_version="v1", inferred_at=START, classification="NORMAL", decision_function_score=.1,
                payload={"feature_schema_version": 1, "model_provenance": "EXPERIMENTAL_PHYSICAL_VIBRATION"}),
            InferenceRow(inference_id="i2", window_id="s2-ready", session_id="s2", machine_id="M01", source="LIVE_HARDWARE",
                model_id="=HYPERLINK(1)", model_version="v1", inferred_at=START, classification="ANOMALY", decision_function_score=-.2,
                payload={"feature_schema_version": 1, "model_provenance": "EXPERIMENTAL_PHYSICAL_VIBRATION"}),
            InferenceRow(inference_id="offline", window_id="s1-invalid", session_id="s1", machine_id="M01", source="LIVE_HARDWARE",
                model_id="physical", model_version="offline", inferred_at=START, classification="NORMAL", decision_function_score=.3,
                payload={"historical": True, "feature_schema_version": 1}),
            EventRow(event_id="e1", session_id="s1", machine_id="M01", source="LIVE_HARDWARE", status="RESOLVED",
                confirmed_at=START, last_updated_at=START, payload={"status": "RESOLVED"}),
            NotificationRow(event_id="n1", session_id="s1", event_type="TEMPERATURE_WARNING", severity="WARNING",
                source="LIVE_HARDWARE", status="ACTIVE", occurred_at=START, payload={"machine_id": "M01"}),
            NotificationRow(event_id="n2", session_id="s1", event_type="TEMPERATURE_RESOLVED", severity="RECOVERY",
                source="LIVE_HARDWARE", status="RESOLVED", occurred_at=START,
                payload={"machine_id": "M01", "measured_values": {"duration_seconds": 2.5}}),
            NotificationRow(event_id="n3", session_id="s2", event_type="TEMPERATURE_INTERRUPTED", severity="WARNING",
                source="LIVE_HARDWARE", status="INTERRUPTED", occurred_at=START, payload={"machine_id": "M01"}),
        ])
        db.flush()
        db.add(ImpactRow(snapshot_id="impact1", event_id="e1", session_id="s1", source_machine_id="M01",
            source="LIVE_HARDWARE", graph_version="1", evaluated_at=START, impact_state="ACTIVE",
            payload={"affected": [{"machine_id": "M02", "relationship": "DIRECT", "dependency_impact_index": .8}]}))
        db.add(ReadingRow(record_id="sim-temp", session_id="=unsafe", machine_id="M01", record_type="temperature",
            source="SIMULATED", source_timestamp_ms=0, host_timestamp_utc=START,
            ax_g=None, ay_g=None, az_g=None, temp_c=99, protocol_version=1, scenario="NORMAL"))


def test_state_filter_statistics_baseline_and_recorded_lifecycle(tmp_path):
    engine, factory = create_database(Settings(database_path=tmp_path / "analytics.db"), DependencyGraph())
    seed(factory)
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(ReadingRow))
        result = compare(db, ["s1", "s2"], "s1", "STEADY_RUNNING")
        first, second = result["sessions"]
        assert (first["vibration_count"], first["temperature_count"], first["valid_windows"],
                first["invalid_windows"], first["transition_crossing_windows"]) == (2, 2, 1, 1, 1)
        assert first["temperature"]["statistics"]["mean"] == 21
        assert first["temperature"]["statistics"]["median"] == 21
        assert first["temperature"]["statistics"]["std_dev"] == 1
        assert first["temperature"]["series"][0]["relative_s"] == .3
        assert first["features"]["dynamic_rms_g_x"]["count"] == 1
        assert first["inference"]["normal_count"] == 1 and first["inference"]["offline_count"] == 0
        assert first["alerts"]["confirmed_anomalies"] is None  # No invented state boundary for host-time events.
        assert result["deltas"]["s2"]["dynamic_rms_g_x"]["absolute"] == .2
        assert result["deltas"]["s2"]["dynamic_rms_g_x"]["percent"] is None  # Zero baseline.
        assert second["temperature"]["statistics"]["mean"] == 23
        assert db.scalar(select(func.count()).select_from(ReadingRow)) == before
        all_states = compare(db, ["s1", "s2"], "s1", "ALL")
        assert all_states["sessions"][0]["inference"]["offline_count"] == 1
        assert all_states["sessions"][0]["temperature"]["measured_warning_duration_s"] == 2.5
        assert all_states["sessions"][0]["alerts"]["measured_recoveries"] == 1
        assert all_states["sessions"][1]["temperature"]["interrupted_count"] == 1
        assert all_states["sessions"][0]["alerts"]["affected"] == [{"machine_id": "M02", "max_impact_index": .8}]
    engine.dispose()


def test_incompatible_sources_models_and_invalid_selection(tmp_path):
    engine, factory = create_database(Settings(database_path=tmp_path / "analytics.db"), DependencyGraph())
    seed(factory)
    with factory() as db:
        mixed = compare(db, ["s1", "=unsafe"], "s1", "ALL")
        assert not any(mixed["compatibility"].values())
        assert mixed["deltas"]["=unsafe"]["mean_c"]["absolute"] is None
        three = compare(db, ["s1", "s2", "=unsafe"], "s1", "ALL")
        assert three["deltas"]["s2"]["mean_c"]["absolute"] == 2
        assert three["deltas"]["=unsafe"]["mean_c"]["absolute"] is None
        assert mixed["sessions"][1]["features"]["dynamic_rms_g_x"]["count"] == 0
        assert mixed["sessions"][1]["inference"]["availability"] == "NO_RECORDED_INFERENCE"
        with pytest.raises(HTTPException) as error:
            compare(db, ["s1", "=unsafe"], "s1", "STEADY_RUNNING")
        assert error.value.status_code == 422
        for ids, baseline in ((["s1", "s1"], "s1"), (["s1", "s2"], "unknown")):
            with pytest.raises(HTTPException) as error:
                compare(db, ids, baseline, "ALL")
            assert error.value.status_code == 422
        with pytest.raises(HTTPException) as error:
            compare(db, ["s1", "missing"], "s1", "ALL")
        assert error.value.status_code == 404
        physical = db.get(PhysicalSessionRow, "s2")
        physical.sensor_config = {"vibration_target_hz": 80, "repeatable_mounting_verified": True}
        db.flush()
        assert compare(db, ["s1", "s2"], "s1", "ALL")["compatibility"]["vibration"] is False
        physical.sensor_config = {"vibration_target_hz": 50, "repeatable_mounting_verified": True}
        physical.calibration_status = "UNCALIBRATED"
        db.flush()
        assert compare(db, ["s1", "s2"], "s1", "ALL")["compatibility"]["temperature"] is False
        db.get(InferenceRow, "i2").model_version = "v2"
        db.flush()
        assert compare(db, ["s1", "s2"], "s1", "ALL")["compatibility"]["scores"] is False
    engine.dispose()


def test_authenticated_comparison_and_safe_csv(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret", "a" * 48)
    with TestClient(app) as client:
        factory = client.app.state.database.factory
        seed(factory)
        params = [("session_id", "s1"), ("session_id", "=unsafe"), ("baseline_id", "s1")]
        assert client.get("/api/analytics/compare", params=params).status_code == 401
        with factory.begin() as db:
            db.add(UserRow(user_id="viewer-1", full_name="Viewer", email="viewer@example.test", username=None,
                password_hash=None, role="VIEWER", auth_method="EMAIL_OTP", email_verified=True, active=True,
                created_at=stamp(now()), updated_at=stamp(now())))
        with factory() as db:
            token = issue_session(db, db.get(UserRow, "viewer-1"))
        client.cookies.set(COOKIE, token)
        response = client.get("/api/analytics/compare", params=params)
        assert response.status_code == 200 and response.json()["sessions"][0]["session_id"] == "s1"
        csv_response = client.get("/api/analytics/compare.csv", params=params)
        assert csv_response.status_code == 200
        rows = list(csv.DictReader(StringIO(csv_response.text)))
        assert rows and any(row["session_id"] == "'=unsafe" for row in rows)
        assert {"temperature_c", "vibration_readings", "confirmed_anomalies", "acknowledged_alerts"}.issubset({row["metric"] for row in rows})
        assert next(row for row in rows if row["session_id"] == "s1" and row["metric"] == "temperature_c")["calibration_status"] == "VERIFIED"
        assert all(row["model_identity"].startswith("'=HYPERLINK") for row in rows if row["session_id"] == "s1")
        assert all(row["percent_change"] == "" for row in rows if row["metric"] == "decision_score")
        assert client.post("/api/analytics/compare", json={}).status_code == 403
