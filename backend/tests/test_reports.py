"""Read-only report fixtures use an isolated SQLite database."""

import csv
from io import BytesIO, StringIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import func, select

from app.api.history import database_session
from app.api.reports import router
from app.core.config import Settings
from app.database.engine import create_database
from app.graph.engine import DependencyGraph
from app.models.database import EventRow, FeatureRow, InferenceRow, NotificationRow, ReadingRow, SessionRow
from app.services.report_data import report_data


def test_pdf_and_csv_exports_are_scoped_and_read_only(tmp_path):
    engine, factory = create_database(Settings(database_path=tmp_path / "reports.db"), DependencyGraph())
    with factory.begin() as db:
        db.add_all([
            SessionRow(session_id="s1", machine_id="M01", source="LIVE_HARDWARE", started_at="2026-12-01T00:00:00+00:00",
                ended_at="2026-12-01T00:00:10+00:00", status="STOPPED", initial_scenario=None, termination_reason=None),
            SessionRow(session_id="s2", machine_id="M01", source="SIMULATED", started_at="2026-12-01T01:00:00+00:00",
                ended_at="2026-12-01T01:00:10+00:00", status="STOPPED", initial_scenario="NORMAL", termination_reason=None),
        ])
        db.flush()
        db.add_all([
            ReadingRow(record_id="v1", session_id="s1", machine_id="M01", record_type="vibration", source="LIVE_HARDWARE",
                source_timestamp_ms=0, host_timestamp_utc="2026-12-01T00:00:01+00:00", ax_g=1, ay_g=2, az_g=3,
                temp_c=None, protocol_version=1, scenario=None),
            ReadingRow(record_id="v2", session_id="s1", machine_id="M01", record_type="vibration", source="LIVE_HARDWARE",
                source_timestamp_ms=20, host_timestamp_utc="2026-12-01T00:00:02+00:00", ax_g=2, ay_g=3, az_g=4,
                temp_c=None, protocol_version=1, scenario=None),
            ReadingRow(record_id="t1", session_id="s1", machine_id="M01", record_type="temperature", source="LIVE_HARDWARE",
                source_timestamp_ms=1000, host_timestamp_utc="2026-12-01T00:00:01+00:00", ax_g=None, ay_g=None, az_g=None,
                temp_c=30, protocol_version=1, scenario=None),
            ReadingRow(record_id="t2", session_id="s1", machine_id="M01", record_type="temperature", source="LIVE_HARDWARE",
                source_timestamp_ms=2000, host_timestamp_utc="2026-12-01T00:00:02+00:00", ax_g=None, ay_g=None, az_g=None,
                temp_c=32, protocol_version=1, scenario=None),
            ReadingRow(record_id="other", session_id="s2", machine_id="M01", record_type="temperature", source="SIMULATED",
                source_timestamp_ms=1000, host_timestamp_utc="2026-12-01T01:00:01+00:00", ax_g=None, ay_g=None, az_g=None,
                temp_c=99, protocol_version=1, scenario="NORMAL"),
            FeatureRow(window_id="w1", session_id="s1", machine_id="M01", source="LIVE_HARDWARE", feature_schema_version=1,
                start_ts_ms=0, end_ts_ms=2000, processed_at="2026-12-01T00:00:03+00:00", status="READY", feature_ready=True,
                observed_rate_hz=50, fft_rate_hz=50, sample_count=100, resampled=False, combined_dynamic_rms_g=.2,
                temperature_c=None, payload={"x": {"dynamic_rms_g": .2, "peak_to_peak_g": .4, "dominant_frequency_hz": 15},
                    "y": {}, "z": {}}),
        ])
        db.flush()
        db.add_all([
            InferenceRow(inference_id="i1", window_id="w1", session_id="s1", machine_id="M01", source="LIVE_HARDWARE",
                model_id="experimental", model_version="physical-vibration-1", inferred_at="2026-12-01T00:00:04+00:00",
                classification="NORMAL", decision_function_score=.12,
                payload={"model_provenance": "EXPERIMENTAL_PHYSICAL_VIBRATION", "feature_schema_version": 1}),
            EventRow(event_id="e1", session_id="s1", machine_id="M01", source="LIVE_HARDWARE", status="ENDED",
                confirmed_at="2026-12-01T00:00:05+00:00", last_updated_at="2026-12-01T00:00:06+00:00",
                payload={"resolution_reason": "Acquisition stopped", "latest_score": -.1}),
            NotificationRow(event_id="n1", session_id="s1", event_type="TEMPERATURE_INTERRUPTED", severity="WARNING",
                source="LIVE_HARDWARE", status="INTERRUPTED", occurred_at="2026-12-01T00:00:07+00:00",
                payload={"machine_id": "M01", "measured_values": {"termination_reason": "=unsafe"}}),
        ])
    app = FastAPI()
    app.include_router(router)
    def test_session():
        with factory() as db:
            yield db
    app.dependency_overrides[database_session] = test_session
    with factory() as db:
        before = db.scalar(select(func.count()).select_from(ReadingRow))
        summary = report_data(db, "s1")
        assert summary["duration_s"] == 10
        assert summary["vibration_count"] == 2 and summary["temperature_count"] == 2
        assert summary["temperature_stats"]["mean"] == 31
        assert summary["vibration_axis_stats"]["x"]["mean"] == 1.5
        assert summary["effective_rate_hz"] == 50
        assert summary["feature_stats"]["1"]["y"]["dynamic_rms_g"]["mean"] is None
        assert summary["interrupted_count"] == 2
    with TestClient(app) as client:
        pdf = client.get("/api/reports/s1/condition.pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        body = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
        for section in ("Executive summary", "Temperature analysis", "Vibration analysis", "Frequency analysis",
                        "AI diagnostics", "Alert history", "Graph dependency analysis", "Limitations and conclusion"):
            assert section in body
        assert "31.00" in body and "99.00" not in body
        csv_response = client.get("/api/reports/s1/readings.csv")
        rows = list(csv.DictReader(StringIO(csv_response.text)))
        assert csv_response.status_code == 200 and len(rows) == 4
        assert {row["source"] for row in rows} == {"LIVE_HARDWARE"}
        assert len(list(csv.DictReader(StringIO(client.get("/api/reports/s1/readings.csv?start=2026-12-01T00:00:02%2B00:00").text)))) == 2
        assert "dynamic_rms_x_g" in client.get("/api/reports/s1/features.csv").text
        assert "EXPERIMENTAL_PHYSICAL_VIBRATION" in client.get("/api/reports/s1/inferences.csv").text
        assert "'=unsafe" in client.get("/api/reports/s1/alerts.csv").text
        assert "Acquisition stopped" in client.get("/api/reports/s1/alerts.csv").text
        assert list(csv.DictReader(StringIO(client.get("/api/reports/s1/dependencies.csv").text))) == []
        assert client.get("/api/reports/s1/condition.pdf?source=INVALID").status_code == 422
        assert client.get("/api/reports/s2/condition.pdf?source=LIVE_HARDWARE").status_code == 404
        assert client.get("/api/reports/unknown/condition.pdf").status_code == 404
        assert client.get("/api/reports/s1/condition.pdf?start=2026-12-03T00:00:00Z&end=2026-12-01T00:00:00Z").status_code == 422
        assert client.get("/api/reports/s1/condition.pdf?start=2026-12-03T00:00:00Z").status_code == 404
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(ReadingRow)) == before
    engine.dispose()
