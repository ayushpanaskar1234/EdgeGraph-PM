from app.core.config import Settings
from app.ingestion.service import IngestionService
from app.schemas.sensor import DataSource


def payload(kind: str = "vibration") -> dict:
    common = dict(version=1, type=kind, machine_id="M01", session_id="s1", source="SIMULATED", ts_ms=0, scenario="NORMAL")
    return {**common, **({"ax_g": 0.1, "ay_g": 0.2, "az_g": 1.0} if kind == "vibration" else {"temp_c": 30.0})}


def service() -> IngestionService:
    ingestion = IngestionService(Settings())
    ingestion.begin_session("s1", DataSource.SIMULATED)
    return ingestion


def test_valid_independent_records_are_accepted() -> None:
    ingestion = service()
    assert ingestion.ingest(payload())
    assert ingestion.ingest(payload("temperature"))
    assert ingestion.latest("s1", "vibration").ax_g == 0.1
    assert ingestion.latest("s1", "temperature").temp_c == 30.0


def test_missing_nonfinite_version_source_and_type_are_rejected() -> None:
    invalid = []
    missing = payload(); del missing["ax_g"]; invalid.append(missing)
    for value in (float("nan"), float("inf"), float("-inf")):
        bad = payload(); bad["ax_g"] = value; invalid.append(bad)
    for field, value in (("version", 2), ("source", "UNKNOWN"), ("type", "pressure"), ("ts_ms", -1), ("machine_id", "M99"), ("session_id", "")):
        bad = payload(); bad[field] = value; invalid.append(bad)
    ingestion = service()
    for bad in invalid:
        assert not ingestion.ingest(bad)
    assert ingestion.rejected_count == len(invalid)
    assert ingestion.accepted_count == 0
    assert ingestion.latest("s1", "vibration") is None


def test_configured_ranges_reject_extremes_but_allow_unusual_values() -> None:
    ingestion = service()
    unusual = payload(); unusual["ax_g"] = 12.0
    assert ingestion.ingest(unusual)
    bad = payload(); bad["ax_g"] = 33.0
    assert not ingestion.ingest(bad)
    assert ingestion.latest("s1", "vibration").ax_g == 12.0
