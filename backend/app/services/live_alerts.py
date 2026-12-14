"""Transition-only notifications derived from authoritative advisory and anomaly state."""

from collections import deque
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from app.graph.impact import propagate
from app.schemas.sensor import DataSource


class LiveAlertService:
    def __init__(self, acquisition, temperature_advisory, anomaly, graph, writer=None):
        self.acquisition, self.temperature, self.anomaly = acquisition, temperature_advisory, anomaly
        self.graph, self.writer = graph, writer
        self._lock = RLock()
        self._events = deque(maxlen=300)
        self._session = None
        self._temperature_warning = False
        self._temperature_started_at = None
        self._temperature_event_id = None
        self._temperature_source = None
        self._temperature_provenance = None
        self._seen_anomaly = deque(maxlen=600)
        self._connected = False
        self._connection_observed = False

    def _emit(self, event_type, severity, session, source, message, values=None, threshold=None,
              provenance=None, status="ACTIVE", related_event_id=None):
        event = {"event_id": str(uuid4()), "event_type": event_type, "severity": severity,
                 "machine_id": "M01", "occurred_at": datetime.now(timezone.utc).isoformat(),
                 "session_id": session, "source": source.value if isinstance(source, DataSource) else source,
                 "message": message, "measured_values": values or {}, "threshold_c": threshold,
                 "provenance": provenance, "status": status, "related_event_id": related_event_id,
                 "historical": False}
        self._events.append(event)
        if self.writer:
            self.writer.submit("notification", event)
        return event

    def reconcile(self):
        manager = self.acquisition
        session = manager.session_id if manager.running else None
        source = manager.active_source if manager.running else None
        with self._lock:
            if session != self._session:
                if self._temperature_warning:
                    self._interrupt_temperature(self._session, "Temperature monitoring session ended")
                if self._session:
                    for old_event in self.anomaly.alerts(100, self._session).events:
                        if old_event.status == "ENDED" and (old_event.event_id, "ENDED") not in self._seen_anomaly:
                            self._seen_anomaly.append((old_event.event_id, "ENDED"))
                            self._interrupt_anomaly(old_event)
                self._session, self._temperature_warning = session, False
                self._temperature_started_at, self._temperature_event_id = None, None
            connected = bool(manager.hardware.running and manager.hardware.info)
            if connected != self._connected:
                if self._connection_observed:
                    self._emit("SENSOR_RECONNECTED" if connected else "SENSOR_DISCONNECTED",
                               "INFO" if connected else "WARNING", session or manager.session_id,
                               DataSource.LIVE_HARDWARE, "Physical sensor connected" if connected else "Physical sensor disconnected",
                               status="RESOLVED" if connected else "ACTIVE")
                self._connection_observed = True
                self._connected = connected
            if not session:
                return
            advisory = self.temperature.latest()
            if advisory.session_id == session and advisory.state == "WARNING" and not self._temperature_warning:
                self._temperature_warning = True
                event = self._emit("TEMPERATURE_WARNING", "WARNING", session, source,
                           f"Temperature warning at {advisory.latest_temperature_c:.2f} °C",
                           {"temperature_c": advisory.latest_temperature_c}, advisory.warning_threshold_c,
                           advisory.configuration_provenance)
                self._temperature_started_at = datetime.fromisoformat(event["occurred_at"])
                self._temperature_event_id = event["event_id"]
                self._temperature_source = source
                self._temperature_provenance = advisory.configuration_provenance
            elif advisory.session_id == session and advisory.state == "BELOW_THRESHOLD" and self._temperature_warning:
                self._temperature_warning = False
                duration = (datetime.now(timezone.utc) - self._temperature_started_at).total_seconds() if self._temperature_started_at else None
                self._emit("TEMPERATURE_RESOLVED", "RECOVERY", session, source,
                           "Temperature warning cleared", {"temperature_c": advisory.latest_temperature_c,
                           "duration_seconds": duration}, advisory.clear_threshold_c,
                           advisory.configuration_provenance, status="RESOLVED", related_event_id=self._temperature_event_id)
                self._temperature_started_at, self._temperature_event_id = None, None
            elif self._temperature_warning and advisory.session_id == session and advisory.state in (
                    "STALE", "NOT_EVALUATED", "NOT_CONFIGURED", "ERROR"):
                self._interrupt_temperature(session, advisory.reason or f"Temperature advisory {advisory.state}")
            for event in self.anomaly.alerts(100, session).events:
                if event.historical or event.session_id != session:
                    continue
                key = (event.event_id, event.status)
                if key in self._seen_anomaly:
                    continue
                self._seen_anomaly.append(key)
                if event.status == "ACTIVE":
                    affected = [dict(machine_id=item["machine_id"], impact_index=item["dependency_impact_index"])
                                for item in propagate(self.graph, event.machine_id) if item["machine_id"] != event.machine_id]
                    self._emit("VIBRATION_ANOMALY_CONFIRMED", "CRITICAL", session, event.source,
                               "Confirmed vibration anomaly", {"decision_score": event.latest_score,
                               "model_id": event.model_id, "affected": affected}, provenance=event.model_provenance,
                               related_event_id=event.event_id)
                    self._emit("GRAPH_IMPACT_UPDATED", "WARNING", session, event.source,
                               "Potential dependency impact updated", {"affected": affected},
                               provenance=event.model_provenance, related_event_id=event.event_id)
                elif event.status == "RESOLVED":
                    self._emit("VIBRATION_ANOMALY_RESOLVED", "RECOVERY", session, event.source,
                               "Vibration anomaly recovered after eligible normal predictions", {"decision_score": event.latest_score},
                               provenance=event.model_provenance, status="RESOLVED", related_event_id=event.event_id)
                    self._emit("GRAPH_IMPACT_UPDATED", "INFO", session, event.source,
                               "Potential dependency impact cleared", {"affected": []},
                               provenance=event.model_provenance, status="RESOLVED", related_event_id=event.event_id)
                elif event.status == "ENDED":
                    self._interrupt_anomaly(event)

    def _interrupt_anomaly(self, event):
        reason = event.resolution_reason or "Inference became unavailable"
        self._emit("VIBRATION_ANOMALY_INTERRUPTED", "WARNING", event.session_id, event.source,
                   f"Vibration anomaly monitoring interrupted: {reason}",
                   {"decision_score": event.latest_score, "termination_reason": reason},
                   provenance=event.model_provenance, status="INTERRUPTED", related_event_id=event.event_id)
        self._emit("GRAPH_IMPACT_UPDATED", "INFO", event.session_id, event.source,
                   "Current dependency impact unavailable after inference interruption",
                   {"affected": [], "termination_reason": reason},
                   provenance=event.model_provenance, status="INTERRUPTED", related_event_id=event.event_id)

    def _interrupt_temperature(self, session, reason):
        self._emit("TEMPERATURE_INTERRUPTED", "WARNING", session, self._temperature_source,
                   f"Temperature warning monitoring interrupted: {reason}",
                   {"termination_reason": reason}, provenance=self._temperature_provenance,
                   status="INTERRUPTED", related_event_id=self._temperature_event_id)
        self._temperature_warning = False
        self._temperature_started_at, self._temperature_event_id = None, None

    def since(self, after=None, limit=100):
        with self._lock:
            values = list(self._events)
        if after:
            position = next((index for index, item in enumerate(values) if item["event_id"] == after), None)
            if position is None:
                return []  # Unknown cursor must not replay old alerts as new.
            values = values[position + 1:]
        return values[-limit:]

    def head_id(self):
        with self._lock:
            return self._events[-1]["event_id"] if self._events else None

    def cursor_known(self, cursor):
        with self._lock:
            return any(item["event_id"] == cursor for item in self._events)
