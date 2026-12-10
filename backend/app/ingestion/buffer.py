from collections import OrderedDict, deque

from app.schemas.sensor import DataSource, SensorRecord, TemperatureRecord, VibrationRecord


class SessionBuffer:
    """Bounded readings for a bounded number of distinct sessions."""

    def __init__(self, vibration_size: int, temperature_size: int, max_sessions: int):
        self.vibration_size = vibration_size
        self.temperature_size = temperature_size
        self.max_sessions = max_sessions
        self._sessions: OrderedDict[str, tuple[DataSource, deque[VibrationRecord], deque[TemperatureRecord]]] = OrderedDict()

    def begin(self, session_id: str, source: DataSource) -> None:
        if session_id in self._sessions:
            raise ValueError("session already exists")
        self._sessions[session_id] = (source, deque(maxlen=self.vibration_size), deque(maxlen=self.temperature_size))
        while len(self._sessions) > self.max_sessions:
            self._sessions.popitem(last=False)

    def source_for(self, session_id: str) -> DataSource | None:
        item = self._sessions.get(session_id)
        return item[0] if item else None

    def append(self, record: SensorRecord) -> None:
        item = self._sessions[record.session_id]
        if record.type == "vibration":
            item[1].append(record)
        else:
            item[2].append(record)

    def latest(self, session_id: str | None, record_type: str) -> SensorRecord | None:
        item = self._sessions.get(session_id or "")
        if not item:
            return None
        values = item[1] if record_type == "vibration" else item[2]
        return values[-1].model_copy(deep=True) if values else None

    def history(self, session_id: str | None, record_type: str, limit: int) -> list[SensorRecord]:
        item = self._sessions.get(session_id or "")
        if not item:
            return []
        values = item[1] if record_type == "vibration" else item[2]
        return [record.model_copy(deep=True) for record in list(values)[-limit:]]
