from datetime import datetime, timezone

from app.core.config import Settings
from app.ingestion.service import IngestionService
from app.schemas.sensor import DataSource, Freshness


def record(session: str, ts_ms: int) -> dict:
    return dict(version=1, type="vibration", machine_id="M01", session_id=session, source="SIMULATED", scenario="NORMAL", ts_ms=ts_ms, ax_g=0.1, ay_g=0.2, az_g=1.0)


def test_bounded_history_session_separation_and_copy() -> None:
    ingestion = IngestionService(Settings(vibration_buffer_size=2, retained_sessions=2))
    ingestion.begin_session("first", DataSource.SIMULATED)
    for i in range(4):
        assert ingestion.ingest(record("first", i))
    assert [r.ts_ms for r in ingestion.history("first", "vibration", 10)] == [2, 3]
    latest = ingestion.latest("first", "vibration")
    latest.ax_g = 99
    assert ingestion.latest("first", "vibration").ax_g == 0.1
    ingestion.begin_session("second", DataSource.SIMULATED)
    assert ingestion.latest("second", "vibration") is None
    assert ingestion.ingest(record("second", 0))
    assert [r.ts_ms for r in ingestion.history("first", "vibration", 10)] == [2, 3]
    ingestion.begin_session("third", DataSource.SIMULATED)
    assert ingestion.history("first", "vibration", 10) == []
    assert not ingestion.ingest(record("first", 5))


def test_freshness_uses_elapsed_monotonic_time_and_host_utc() -> None:
    now = [10.0]
    ingestion = IngestionService(Settings(vibration_stale_seconds=2), monotonic=lambda: now[0], utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
    ingestion.begin_session("s", DataSource.SIMULATED)
    assert ingestion.freshness("s", "vibration") == Freshness.NO_DATA
    assert ingestion.ingest(record("s", 123))
    assert ingestion.latest("s", "vibration").host_received_at.tzinfo == timezone.utc
    assert ingestion.freshness("s", "vibration") == Freshness.FRESH
    now[0] = 12.1
    assert ingestion.freshness("s", "vibration") == Freshness.STALE
    assert ingestion.freshness("s", "temperature") == Freshness.NO_DATA
