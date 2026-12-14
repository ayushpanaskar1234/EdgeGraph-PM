"""Physical export must select only complete, fresh, version-compatible windows."""

import csv
import json
from datetime import datetime, timezone

import pytest

from app.core.config import Settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.models.database import FeatureRow, SessionRow
from app.schemas.processing import AxisFeatures, FeatureWindow, ProcessingState, SamplingQuality
from app.schemas.sensor import DataSource, Freshness
from scripts.export_physical_features import export


def test_export_filters_windows_and_requires_explicit_session_metadata(tmp_path):
    db_path = tmp_path / "physical.db"
    engine, factory = create_database(Settings(database_path=db_path), DependencyGraph())
    now = datetime.now(timezone.utc)
    axis = AxisFeatures(mean_g=0, std_g=.1, raw_rms_g=.1, dynamic_rms_g=.1,
                        peak_to_peak_g=.5, max_abs_dynamic_g=.25, dominant_frequency_hz=10)
    ready = FeatureWindow(window_id="w1", machine_id="M01", session_id="physical-1",
        source=DataSource.LIVE_HARDWARE, scenario=None, start_ts_ms=0, end_ts_ms=2000,
        processed_at=now, status=ProcessingState.READY, x=axis, y=axis, z=axis,
        combined_dynamic_rms_g=.173, temperature_c=25,
        temperature_freshness=Freshness.FRESH, feature_ready=True,
        model_feature_values=[.1, .1, .1, .5, .5, .5, 10, 10, 10, 25],
        quality=SamplingQuality(status="UNIFORM", target_rate_hz=50, effective_rate_hz=49.5,
                                fft_rate_hz=49.5, sample_count=100))
    stale = ready.model_copy(deep=True)
    stale.window_id = "w2"
    stale.temperature_freshness = Freshness.STALE
    with factory.begin() as session:
        session.add(SessionRow(session_id="physical-1", machine_id="M01", source="LIVE_HARDWARE",
                               started_at=now.isoformat(), status="STOPPED"))
        session.flush()
        for window in (ready, stale):
            session.add(FeatureRow(window_id=window.window_id, session_id=window.session_id,
                machine_id="M01", source="LIVE_HARDWARE", feature_schema_version=1,
                start_ts_ms=window.start_ts_ms, end_ts_ms=window.end_ts_ms,
                processed_at=now.isoformat(), status=window.status.value, feature_ready=True,
                observed_rate_hz=49.5, fft_rate_hz=49.5, sample_count=100,
                resampled=False, payload=window.model_dump(mode="json")))
    engine.dispose()
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(json.dumps({"sessions": {"physical-1": {
        "firmware_version": "0.2.0", "temperature_sensor": "NTC_THERMISTOR",
        "calibration_status": "UNCALIBRATED", "operating_state": "STATIONARY",
        "sensor_config": {"vibration_target_hz": 50}}}}), encoding="utf-8")
    output_path = tmp_path / "features.csv"
    counts = export(db_path, metadata_path, output_path)
    assert counts["windows_seen"] == 2 and counts["windows_exported"] == 1
    assert counts["excluded_stale_temperature"] == 1
    with output_path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1 and rows[0]["session_id"] == "physical-1"
    assert rows[0]["source"] == "LIVE_HARDWARE" and rows[0]["operating_state"] == "STATIONARY"
    assert rows[0]["temperature_c"] == "25.0"
    assert json.loads((tmp_path / "features.csv.json").read_text())["sessions"]["physical-1"]["calibration_status"] == "UNCALIBRATED"
    with pytest.raises(FileExistsError):
        export(db_path, metadata_path, output_path)
