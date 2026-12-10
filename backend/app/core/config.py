from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EDGEGRAPH_", env_file=".env")

    app_name: str = "EdgeGraph-PM API"
    app_version: str = "0.1.0"
    environment: str = "development"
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
    processing_window_seconds: float = Field(default=2.0, ge=1.0, le=10.0)
    processing_interval_seconds: float = Field(default=1.0, ge=0.1, le=10.0)
    processing_min_samples: int = Field(default=64, ge=8, le=10000)
    processing_uniform_jitter_limit: float = Field(default=0.10, ge=0, le=1)
    processing_max_jitter: float = Field(default=0.50, gt=0, le=2)
    processing_max_gap_factor: float = Field(default=3.0, gt=1, le=20)
    processing_history_size: int = Field(default=300, ge=1, le=1000)
    temperature_trend_seconds: float = Field(default=15.0, ge=4, le=300)

    @model_validator(mode="after")
    def check_simulation_frequency(self) -> "Settings":
        if self.vibration_hz <= 2 * 30:
            raise ValueError("vibration_hz must exceed twice the 30 Hz demonstration component")
        if not self.temperature_min_c < self.temperature_max_c:
            raise ValueError("temperature_min_c must be below temperature_max_c")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_frontend_origins.split(",") if origin.strip()]


settings = Settings()
