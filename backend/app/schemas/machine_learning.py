"""Public model, inference and event contracts."""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.sensor import DataSource


class ModelState(str, Enum):
    NOT_TRAINED = "NOT_TRAINED"
    READY = "READY"
    INCOMPATIBLE = "INCOMPATIBLE"
    LOAD_ERROR = "LOAD_ERROR"


class EvaluationState(str, Enum):
    NOT_EVALUATED = "NOT_EVALUATED"
    WAITING_FOR_DATA = "WAITING_FOR_DATA"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    INVALID_FEATURES = "INVALID_FEATURES"
    STALE = "STALE"
    INCOMPATIBLE_SOURCE = "INCOMPATIBLE_SOURCE"
    ERROR = "ERROR"
    READY = "READY"


class FeatureReference(BaseModel):
    median: float
    q05: float
    q25: float
    q75: float
    q95: float


class ScenarioEvaluation(BaseModel):
    scenario: str
    evaluated: int
    normal_predictions: int
    anomaly_predictions: int
    median_score: float | None
    min_score: float | None
    max_score: float | None


class ModelMetadata(BaseModel):
    model_id: str
    model_version: str
    algorithm: Literal["IsolationForest"] = "IsolationForest"
    trained_at: datetime
    training_provenance: Literal["SYNTHETIC_DEMONSTRATION"] = "SYNTHETIC_DEMONSTRATION"
    applicability: Literal["SIMULATED"] = "SIMULATED"
    feature_schema_version: int
    feature_names: list[str]
    feature_count: int
    training_window_count: int
    attempted_window_count: int
    rejected_window_count: int
    training_session_count: int
    training_seed: int
    hyperparameters: dict[str, int | float | str]
    library_versions: dict[str, str]
    sampling_assumptions: str
    reference: dict[str, FeatureReference]
    evaluation: list[ScenarioEvaluation]
    artifact_sha256: str


class ModelStatus(BaseModel):
    state: ModelState
    available: bool
    reason: str | None = None
    model_id: str | None = None
    model_version: str | None = None
    algorithm: str | None = None
    trained_at: datetime | None = None
    training_provenance: str | None = None
    applicability: str | None = None
    feature_count: int | None = None
    feature_schema_version: int | None = None
    training_window_count: int | None = None


class ModelMetadataResponse(BaseModel):
    state: ModelState
    reason: str | None
    metadata: ModelMetadata | None


class FeatureDeviation(BaseModel):
    feature: str
    observed: float
    reference_median: float
    reference_q05: float
    reference_q95: float
    direction: Literal["ABOVE", "BELOW"]


class AnomalyResult(BaseModel):
    window_id: str
    machine_id: str
    session_id: str
    source: DataSource
    feature_schema_version: int
    inferred_at: datetime
    model_id: str
    model_version: str
    model_provenance: str | None = None
    raw_prediction: Literal[1, -1]
    classification: Literal["NORMAL", "ANOMALY"]
    decision_function_score: float
    decision_boundary: float = 0.0
    feature_ready: bool = True
    historical: bool = False
    deviations: list[FeatureDeviation] = Field(default_factory=list)
    suggested_inspection: str | None = None
    event_status: Literal["NONE", "PENDING", "CONFIRMED", "CONTINUING", "RESOLVED"] = "NONE"
    event_id: str | None = None


class AnomalyLatest(BaseModel):
    state: EvaluationState
    machine_condition: Literal["NORMAL", "ANOMALY", "NOT_EVALUATED", "STALE", "MODEL_UNAVAILABLE"]
    historical: bool
    result: AnomalyResult | None
    reason: str | None


class AnomalyHistory(BaseModel):
    machine_id: Literal["M01"] = "M01"
    session_id: str | None
    limit: int
    results: list[AnomalyResult]


class AnomalyEvent(BaseModel):
    event_id: str
    machine_id: str
    session_id: str
    source: DataSource
    first_detected_at: datetime
    confirmed_at: datetime
    last_updated_at: datetime
    resolved_at: datetime | None = None
    model_id: str
    model_version: str
    model_provenance: str | None = None
    status: Literal["ACTIVE", "RESOLVED", "ENDED"]
    resolution_reason: str | None = None
    latest_score: float
    observed_issues: list[str] = Field(default_factory=list)
    suggested_inspection: str
    historical: bool = False


class AlertsResponse(BaseModel):
    limit: int
    events: list[AnomalyEvent]
