"""Transition alert fixtures use no physical recordings or hardware."""

from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.notifications import router
from app.graph.engine import DependencyGraph
from app.schemas.sensor import DataSource
from app.services.live_alerts import LiveAlertService
from app.core.config import Settings
from app.database.engine import SCHEMA_VERSION, create_database
from app.database.writer import PersistenceWriter
from app.models.database import NotificationRow, SchemaVersion
from sqlalchemy import inspect, update


def test_temperature_transitions_are_deduplicated_and_session_scoped():
    state = SimpleNamespace(session_id="test-a", running=True, active_source=DataSource.SIMULATED,
                            hardware=SimpleNamespace(running=False, info=None))
    reading = SimpleNamespace(session_id="test-a", state="BELOW_THRESHOLD", latest_temperature_c=31.0,
                              warning_threshold_c=32.0, clear_threshold_c=30.0,
                              configuration_provenance="SYNTHETIC_DEMONSTRATION")
    advisory = SimpleNamespace(latest=lambda: reading)
    anomaly = SimpleNamespace(alerts=lambda limit, session: SimpleNamespace(events=[]))
    service = LiveAlertService(state, advisory, anomaly, DependencyGraph())
    service.reconcile()
    assert service.since() == []
    reading.state, reading.latest_temperature_c = "WARNING", 32.2
    service.reconcile(); service.reconcile()
    assert [e["event_type"] for e in service.since()] == ["TEMPERATURE_WARNING"]
    assert service.since()[0]["threshold_c"] == 32
    reading.state = "STALE"
    reading.reason = "Temperature reading is stale"
    service.reconcile()
    assert [e["event_type"] for e in service.since()] == ["TEMPERATURE_WARNING", "TEMPERATURE_INTERRUPTED"]
    reading.state, reading.latest_temperature_c = "BELOW_THRESHOLD", 29.9
    service.reconcile()
    assert len(service.since()) == 2  # Fresh data after interruption is not a measured clearance event.
    reading.state, reading.latest_temperature_c = "WARNING", 32.3
    service.reconcile()
    reading.state, reading.latest_temperature_c = "BELOW_THRESHOLD", 29.9
    service.reconcile()
    assert [e["event_type"] for e in service.since()][-2:] == ["TEMPERATURE_WARNING", "TEMPERATURE_RESOLVED"]
    state.session_id, reading.session_id = "test-b", "test-b"
    service.reconcile()
    assert len(service.since()) == 4


def test_temperature_session_stop_interrupts_without_recovery():
    state = SimpleNamespace(session_id="test-a", running=True, active_source=DataSource.SIMULATED,
                            hardware=SimpleNamespace(running=False, info=None))
    reading = SimpleNamespace(session_id="test-a", state="WARNING", latest_temperature_c=33.0,
                              warning_threshold_c=32.0, clear_threshold_c=30.0,
                              configuration_provenance="SYNTHETIC_DEMONSTRATION")
    service = LiveAlertService(state, SimpleNamespace(latest=lambda: reading),
        SimpleNamespace(alerts=lambda limit, session: SimpleNamespace(events=[])), DependencyGraph())
    service.reconcile()
    state.running = False
    service.reconcile()
    assert [event["event_type"] for event in service.since()] == ["TEMPERATURE_WARNING", "TEMPERATURE_INTERRUPTED"]
    assert service.since()[-1]["status"] == "INTERRUPTED"


def test_confirmed_anomaly_graph_and_resolution_are_once_per_transition():
    state = SimpleNamespace(session_id="test-a", running=True, active_source=DataSource.SIMULATED,
                            hardware=SimpleNamespace(running=False, info=None))
    reading = SimpleNamespace(session_id="test-a", state="NOT_CONFIGURED")
    event = SimpleNamespace(event_id="model-event", session_id="test-a", machine_id="M01",
                            source=DataSource.SIMULATED, status="ACTIVE", historical=False,
                            latest_score=-.1, model_id="synthetic", model_provenance="SYNTHETIC_DEMONSTRATION")
    anomaly = SimpleNamespace(alerts=lambda limit, session: SimpleNamespace(events=[event]))
    service = LiveAlertService(state, SimpleNamespace(latest=lambda: reading), anomaly, DependencyGraph())
    service.reconcile(); service.reconcile()
    events = service.since()
    assert [item["event_type"] for item in events] == ["VIBRATION_ANOMALY_CONFIRMED", "GRAPH_IMPACT_UPDATED"]
    assert events[0]["measured_values"]["affected"]
    event.status = "RESOLVED"
    service.reconcile(); service.reconcile()
    assert [item["event_type"] for item in service.since()][-2:] == ["VIBRATION_ANOMALY_RESOLVED", "GRAPH_IMPACT_UPDATED"]


def test_ended_anomaly_is_interrupted_even_after_session_stops():
    state = SimpleNamespace(session_id="test-a", running=True, active_source=DataSource.SIMULATED,
                            hardware=SimpleNamespace(running=False, info=None))
    event = SimpleNamespace(event_id="model-event", session_id="test-a", machine_id="M01",
        source=DataSource.SIMULATED, status="ACTIVE", historical=False, latest_score=-.1,
        model_id="synthetic", model_provenance="SYNTHETIC_DEMONSTRATION", resolution_reason=None)
    service = LiveAlertService(state, SimpleNamespace(latest=lambda: SimpleNamespace(session_id="test-a", state="NOT_CONFIGURED")),
        SimpleNamespace(alerts=lambda limit, session: SimpleNamespace(events=[event])), DependencyGraph())
    service.reconcile()
    event.status, event.resolution_reason = "ENDED", "Acquisition stopped"
    state.running = False
    service.reconcile(); service.reconcile()
    types = [item["event_type"] for item in service.since()]
    assert types == ["VIBRATION_ANOMALY_CONFIRMED", "GRAPH_IMPACT_UPDATED",
                     "VIBRATION_ANOMALY_INTERRUPTED", "GRAPH_IMPACT_UPDATED"]
    assert service.since()[-2]["status"] == "INTERRUPTED"
    assert "VIBRATION_ANOMALY_RESOLVED" not in types


def test_websocket_delivers_new_events_without_replaying_initial_history():
    app = FastAPI()
    app.include_router(router)
    events = [{"event_id": "old", "occurred_at": datetime.now(timezone.utc).isoformat()}]
    class Service:
        def reconcile(self): pass
        def head_id(self): return events[-1]["event_id"]
        def cursor_known(self, cursor): return any(event["event_id"] == cursor for event in events)
        def since(self, after=None, limit=100):
            if after is None: return events[-limit:]
            return events[next((i for i, event in enumerate(events) if event["event_id"] == after), len(events)) + 1:]
    app.state.live_alerts = Service()
    with TestClient(app) as client:
        with client.websocket_connect("/api/notifications/ws") as websocket:
            events.append({"event_id": "new", "occurred_at": datetime.now(timezone.utc).isoformat()})
            assert websocket.receive_json()["event_id"] == "new"


def test_notification_table_migrates_existing_v2_without_removing_other_tables(tmp_path):
    config = Settings(database_path=tmp_path / "migration.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    with engine.begin() as connection:
        NotificationRow.__table__.drop(connection)
        connection.execute(update(SchemaVersion).values(version=2))
    engine.dispose()
    upgraded, factory = create_database(config, graph)
    assert "notification_events" in inspect(upgraded).get_table_names()
    with factory() as db:
        assert db.get(SchemaVersion, SCHEMA_VERSION) is not None
    upgraded.dispose()


def test_notification_record_persists_in_isolated_sqlite(tmp_path):
    config = Settings(database_path=tmp_path / "alerts.db")
    graph = DependencyGraph()
    engine, factory = create_database(config, graph)
    writer = PersistenceWriter(config, factory, graph)
    writer.start()
    payload = {"event_id": "test-event", "session_id": "test-session", "event_type": "TEMPERATURE_WARNING",
               "severity": "WARNING", "source": "SIMULATED", "status": "ACTIVE",
               "occurred_at": datetime.now(timezone.utc).isoformat(), "measured_values": {"temperature_c": 33.0},
               "threshold_c": 32.0, "provenance": "SYNTHETIC_DEMONSTRATION"}
    assert writer.submit("notification", payload)
    writer.shutdown()
    with factory() as db:
        row = db.get(NotificationRow, "test-event")
        assert row is not None and row.payload["threshold_c"] == 32.0
    engine.dispose()
