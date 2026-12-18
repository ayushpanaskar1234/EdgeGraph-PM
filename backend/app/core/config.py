from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
import os


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EDGEGRAPH_", env_file=".env")

    app_name: str = "EdgeGraph-PM API"
    app_version: str = "0.1.0"
    environment: str = "development"
    auth_enabled: bool = Field(default=True, validation_alias="AUTH_ENABLED")
    auth_secret: str = Field(default="", validation_alias="AUTH_SECRET")
    smtp_host: str = Field(default="", validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_username: str = Field(default="", validation_alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", validation_alias="SMTP_PASSWORD")
    smtp_from_email: str = Field(default="", validation_alias="SMTP_FROM_EMAIL")
    smtp_from_name: str = Field(default="EdgeGraph-PM", validation_alias="SMTP_FROM_NAME")
    smtp_security_mode: str = Field(default="STARTTLS", validation_alias="SMTP_SECURITY_MODE")
    auth_cookie_secure: bool = Field(default=False, validation_alias="AUTH_COOKIE_SECURE")
    public_viewer_registration: bool = Field(default=False, validation_alias="PUBLIC_VIEWER_REGISTRATION")
    auth_otp_ip_limit: int = Field(default=20, ge=1, le=1000)
    auth_otp_email_limit: int = Field(default=5, ge=1, le=1000)
    auth_otp_cooldown_seconds: int = Field(default=60, ge=1, le=3600)
    auth_verify_ip_limit: int = Field(default=40, ge=1, le=1000)
    auth_verify_challenge_limit: int = Field(default=8, ge=1, le=1000)
    auth_admin_ip_limit: int = Field(default=10, ge=1, le=1000)
    auth_admin_name_limit: int = Field(default=10, ge=1, le=1000)
    auth_audit_retention_days: int = Field(default=180, ge=1, le=3650)
    # Comma-separated so a plain environment variable works without JSON syntax.
    allowed_frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    vibration_hz: float = Field(default=100.0, ge=40.0, le=500.0)
    temperature_hz: float = Field(default=1.0, ge=0.1, le=10.0)
    vibration_buffer_size: int = Field(default=6000, ge=1, le=100000)
    temperature_buffer_size: int = Field(default=300, ge=1, le=10000)
    retained_sessions: int = Field(default=8, ge=1, le=100)
    acceleration_limit_g: float = Field(default=32.0, gt=0, le=100.0)
    temperature_min_c: float = Field(default=-55.0, ge=-100.0, lt=0)
    temperature_max_c: float = Field(default=125.0, gt=0, le=200.0)
    vibration_stale_seconds: float = Field(default=2.0, gt=0)
    temperature_stale_seconds: float = Field(default=5.0, gt=0)
    simulation_seed: int | None = None
    simulation_temperature_target_c: float = Field(default=55.0, ge=0, le=125)
    simulation_temperature_ramp_c_per_second: float = Field(default=0.2, gt=0, le=5)
    simulated_temperature_warning_c: float = Field(default=40.0, ge=0, le=125)
    simulated_temperature_clear_c: float = Field(default=38.0, ge=0, le=125)
    processing_window_seconds: float = Field(default=2.0, ge=1.0, le=10.0)
    processing_interval_seconds: float = Field(default=1.0, ge=0.1, le=10.0)
    processing_min_samples: int = Field(default=64, ge=8, le=10000)
    processing_uniform_jitter_limit: float = Field(default=0.10, ge=0, le=1)
    processing_max_jitter: float = Field(default=0.50, gt=0, le=2)
    processing_max_gap_factor: float = Field(default=3.0, gt=1, le=20)
    processing_history_size: int = Field(default=300, ge=1, le=1000)
    temperature_trend_seconds: float = Field(default=15.0, ge=4, le=300)
    model_directory: Path = Path(__file__).resolve().parents[2] / "data" / "models"
    ml_estimators: int = Field(default=150, ge=10, le=1000)
    ml_contamination: float = Field(default=0.03, gt=0, le=0.25)
    ml_training_seed: int = 42
    ml_training_windows: int = Field(default=500, ge=300, le=5000)
    ml_evaluation_windows_per_scenario: int = Field(default=60, ge=50, le=1000)
    ml_result_history_size: int = Field(default=300, ge=1, le=1000)
    ml_event_history_size: int = Field(default=100, ge=1, le=1000)
    ml_confirm_anomalies: int = Field(default=2, ge=1, le=10)
    ml_resolve_normals: int = Field(default=3, ge=1, le=10)
    database_path: Path = Path(__file__).resolve().parents[2] / "data" / "edgegraph.db"
    backup_directory: Path = Path(__file__).resolve().parents[2] / "data" / "backups"
    persistence_queue_capacity: int = Field(default=6000, ge=100, le=100000)
    persistence_sensor_limit: int = Field(default=5000, ge=50, le=90000)
    persistence_batch_size: int = Field(default=200, ge=1, le=1000)
    persistence_flush_seconds: float = Field(default=1.0, ge=.05, le=10)

    @model_validator(mode="after")
    def check_simulation_frequency(self) -> "Settings":
        if self.vibration_hz <= 2 * 30:
            raise ValueError("vibration_hz must exceed twice the 30 Hz demonstration component")
        if not self.temperature_min_c < self.temperature_max_c:
            raise ValueError("temperature_min_c must be below temperature_max_c")
        if self.simulated_temperature_clear_c >= self.simulated_temperature_warning_c:
            raise ValueError("simulated temperature clear threshold must be below warning threshold")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_frontend_origins.split(",") if origin.strip()]


settings = Settings()
