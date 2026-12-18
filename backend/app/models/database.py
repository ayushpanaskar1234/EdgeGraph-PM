"""Version-one SQLite rows. Nested validated payloads remain JSON."""

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SchemaVersion(Base):
    __tablename__ = "schema_version"
    version: Mapped[int] = mapped_column(Integer, primary_key=True)


class UserRow(Base):
    __tablename__ = "auth_users"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), unique=True, index=True, nullable=True)
    username: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auth_method: Mapped[str] = mapped_column(String(32), default="EMAIL_OTP")
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    last_login_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class OtpRow(Base):
    __tablename__ = "auth_otp_challenges"
    challenge_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("auth_users.user_id"), index=True, nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), index=True, nullable=True)
    digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40))
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class AuthSessionRow(Base):
    __tablename__ = "auth_sessions"
    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("auth_users.user_id"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40))
    last_activity_at: Mapped[str] = mapped_column(String(40))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class SecurityAuditRow(Base):
    __tablename__ = "security_audit_logs"
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("auth_users.user_id"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    timestamp: Mapped[str] = mapped_column(String(40), index=True)
    result: Mapped[str] = mapped_column(String(32))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class AuthRateLimitRow(Base):
    __tablename__ = "auth_rate_limits"
    key_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)
    window_started_at: Mapped[float] = mapped_column(Float)
    expires_at: Mapped[float] = mapped_column(Float, index=True)


class MachineRow(Base):
    __tablename__ = "machines"
    machine_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(100))
    machine_type: Mapped[str] = mapped_column(String(16))
    monitoring_capability: Mapped[str] = mapped_column(String(24))


class EdgeRow(Base):
    __tablename__ = "dependency_edges"
    edge_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    target_machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    graph_version: Mapped[str] = mapped_column(String(32))
    dependency_weight: Mapped[float] = mapped_column(Float)
    __table_args__ = (UniqueConstraint("source_machine_id", "target_machine_id", "graph_version"),
                      CheckConstraint("dependency_weight >= 0 AND dependency_weight <= 1"),)


class SessionRow(Base):
    __tablename__ = "monitoring_sessions"
    session_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    source: Mapped[str] = mapped_column(String(24))
    started_at: Mapped[str] = mapped_column(String(40))
    ended_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    initial_scenario: Mapped[str | None] = mapped_column(String(32), nullable=True)
    termination_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    __table_args__ = (Index("ix_sessions_machine_start", "machine_id", "started_at"),)


class PhysicalSessionRow(Base):
    __tablename__ = "physical_session_metadata"
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"), primary_key=True)
    firmware_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    boot_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    temperature_sensor: Mapped[str | None] = mapped_column(String(40), nullable=True)
    sensor_config: Mapped[dict] = mapped_column(JSON, default=dict)
    mounting_description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    calibration_status: Mapped[str] = mapped_column(String(24), default="UNCALIBRATED")
    candidate_normal: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    normal_confirmation: Mapped[str | None] = mapped_column(String(300), nullable=True)


class OperatingStateRow(Base):
    __tablename__ = "physical_state_annotations"
    annotation_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    state: Mapped[str] = mapped_column(String(24))
    effective_ts_ms: Mapped[int] = mapped_column(Integer)
    annotated_at_utc: Mapped[str] = mapped_column(String(40))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    __table_args__ = (Index("ix_physical_state_session_time", "session_id", "effective_ts_ms", "annotated_at_utc"),)


class TemperatureReferenceRow(Base):
    __tablename__ = "physical_temperature_references"
    reference_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    recorded_at_utc: Mapped[str] = mapped_column(String(40))
    source_ts_ms: Mapped[int] = mapped_column(Integer)
    sensor_temp_c: Mapped[float] = mapped_column(Float)
    reference_temp_c: Mapped[float] = mapped_column(Float)
    instrument: Mapped[str] = mapped_column(String(160))
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class ReadingRow(Base):
    __tablename__ = "sensor_readings"
    record_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    record_type: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(24))
    source_timestamp_ms: Mapped[int] = mapped_column(Integer)
    host_timestamp_utc: Mapped[str] = mapped_column(String(40))
    ax_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    ay_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    az_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    protocol_version: Mapped[int] = mapped_column(Integer)
    scenario: Mapped[str | None] = mapped_column(String(32), nullable=True)
    __table_args__ = (Index("ix_readings_session_type_time", "session_id", "record_type", "source_timestamp_ms", "record_id"),
                      Index("ix_readings_machine_host", "machine_id", "host_timestamp_utc"),
                      CheckConstraint("(record_type = 'vibration' AND ax_g IS NOT NULL AND ay_g IS NOT NULL AND az_g IS NOT NULL AND temp_c IS NULL) OR (record_type = 'temperature' AND temp_c IS NOT NULL AND ax_g IS NULL AND ay_g IS NULL AND az_g IS NULL)"),)


class FeatureRow(Base):
    __tablename__ = "feature_windows"
    window_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    source: Mapped[str] = mapped_column(String(24))
    feature_schema_version: Mapped[int] = mapped_column(Integer)
    start_ts_ms: Mapped[int] = mapped_column(Integer)
    end_ts_ms: Mapped[int] = mapped_column(Integer)
    processed_at: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(32))
    feature_ready: Mapped[bool] = mapped_column(Boolean)
    observed_rate_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    fft_rate_hz: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer)
    resampled: Mapped[bool] = mapped_column(Boolean)
    combined_dynamic_rms_g: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (Index("ix_features_session_time", "session_id", "processed_at", "window_id"),)


class InferenceRow(Base):
    __tablename__ = "inference_results"
    inference_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    window_id: Mapped[str] = mapped_column(ForeignKey("feature_windows.window_id"))
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    source: Mapped[str] = mapped_column(String(24))
    model_id: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(32))
    inferred_at: Mapped[str] = mapped_column(String(40))
    classification: Mapped[str] = mapped_column(String(16))
    decision_function_score: Mapped[float] = mapped_column(Float)
    payload: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("window_id", "model_version"),
                      Index("ix_inference_session_time", "session_id", "inferred_at", "inference_id"),)


class EventRow(Base):
    __tablename__ = "anomaly_events"
    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    source: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16))
    confirmed_at: Mapped[str] = mapped_column(String(40))
    last_updated_at: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (Index("ix_events_machine_session_status", "machine_id", "session_id", "status"),
                      Index("ix_events_confirmed", "confirmed_at", "event_id"),)


class NotificationRow(Base):
    __tablename__ = "notification_events"
    event_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(16))
    source: Mapped[str | None] = mapped_column(String(24), nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    occurred_at: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (Index("ix_notifications_time", "occurred_at", "event_id"),
                      Index("ix_notifications_session", "session_id", "status"),)


class ImpactRow(Base):
    __tablename__ = "impact_snapshots"
    snapshot_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("anomaly_events.event_id"))
    session_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sessions.session_id"))
    source_machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    source: Mapped[str] = mapped_column(String(24))
    graph_version: Mapped[str] = mapped_column(String(32))
    evaluated_at: Mapped[str] = mapped_column(String(40))
    impact_state: Mapped[str] = mapped_column(String(16))
    payload: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (Index("ix_impact_event_time", "event_id", "evaluated_at", "snapshot_id"),)
