"""Physical annotation and export rules. State is entered by a person, never inferred."""

from bisect import bisect_right
from collections import Counter
from datetime import datetime, timezone
from enum import Enum

from app.machine_learning.feature_vector import extract_vector
from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS, FeatureWindow, ProcessingState
from app.schemas.sensor import DataSource, Freshness


class OperatingState(str, Enum):
    UNKNOWN = "UNKNOWN"
    MOTOR_OFF = "MOTOR_OFF"
    STARTUP = "STARTUP"
    STEADY_RUNNING = "STEADY_RUNNING"
    SHUTDOWN = "SHUTDOWN"
    MANUAL_TEST = "MANUAL_TEST"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def state_for_window(start_ms: int, end_ms: int, annotations: list[dict]) -> tuple[str, bool]:
    """An annotation takes effect at its device timestamp; no backward labelling."""
    ordered = sorted(annotations, key=lambda a: (a["effective_ts_ms"], a["annotated_at_utc"]))
    times = [a["effective_ts_ms"] for a in ordered]
    index = bisect_right(times, start_ms) - 1
    state = ordered[index]["state"] if index >= 0 else OperatingState.UNKNOWN.value
    transition = any(start_ms < boundary <= end_ms for boundary in times)
    return state, transition


def window_rejection(window: FeatureWindow, session_id: str, machine_id: str,
                     annotations: list[dict], metadata: dict | None, training: bool) -> str | None:
    if (window.source != DataSource.LIVE_HARDWARE or window.session_id != session_id or
            window.machine_id != machine_id or window.scenario is not None):
        return "wrong_source_or_session"
    if window.feature_schema_version != FEATURE_SCHEMA_VERSION or tuple(window.model_feature_columns) != ML_FEATURE_COLUMNS:
        return "incompatible_schema"
    if window.status != ProcessingState.READY or not window.feature_ready:
        return "nonready_or_incomplete"
    if window.temperature_freshness != Freshness.FRESH:
        return "stale_temperature"
    if window.quality.status not in ("UNIFORM", "RESAMPLED") or window.quality.effective_rate_hz is None:
        return "invalid_quality"
    try:
        extract_vector(window)
    except ValueError:
        return "missing_or_nonfinite_feature"
    if training:
        state, transition = state_for_window(window.start_ts_ms, window.end_ts_ms, annotations)
        if transition:
            return "state_transition"
        if state != OperatingState.STEADY_RUNNING.value:
            return "not_steady_running"
        if not metadata or not metadata.get("candidate_normal") or not metadata.get("normal_confirmation"):
            return "normal_not_confirmed"
        if metadata.get("calibration_status") != "VERIFIED":
            return "calibration_unverified"
        if metadata.get("firmware_version") != "0.2.0" or metadata.get("temperature_sensor") != "NTC_THERMISTOR":
            return "firmware_incompatible"
        if not metadata.get("mounting_description"):
            return "mounting_undocumented"
    return None


def summarize_rejections(reasons: list[str | None]) -> dict[str, int]:
    return dict(sorted(Counter(reason for reason in reasons if reason).items()))


def split_manifest(eligible_by_session: dict[str, int], training_sessions: list[str], evaluation_sessions: list[str]) -> dict:
    train, evaluation = set(training_sessions), set(evaluation_sessions)
    if not train or not evaluation or len(train) != len(training_sessions) or len(evaluation) != len(evaluation_sessions):
        raise ValueError("Specify distinct training and evaluation sessions")
    if train & evaluation:
        raise ValueError("A session cannot be in both training and evaluation")
    if not (train | evaluation).issubset({key for key, count in eligible_by_session.items() if count > 0}):
        raise ValueError("Every selected session must contain eligible physical windows")
    return {"feature_schema_version": FEATURE_SCHEMA_VERSION, "source": DataSource.LIVE_HARDWARE.value,
            "training_sessions": sorted(train), "evaluation_sessions": sorted(evaluation),
            "training_windows": sum(eligible_by_session[key] for key in train),
            "evaluation_windows": sum(eligible_by_session[key] for key in evaluation)}


def readiness(eligible_by_session: dict[str, int], training_sessions: list[str],
              evaluation_sessions: list[str], consistent_mounting: bool, calibration_documented: bool) -> dict:
    train, evaluation = set(training_sessions), set(evaluation_sessions)
    blockers = []
    if train & evaluation:
        blockers.append("Training and evaluation sessions overlap")
    if len(train) < 3:
        blockers.append("Need at least 3 independent confirmed normal training sessions")
    if len(evaluation) < 1:
        blockers.append("Need at least 1 independent normal evaluation session")
    if sum(eligible_by_session.get(key, 0) for key in train) < 300:
        blockers.append("Need at least 300 eligible training windows")
    if sum(eligible_by_session.get(key, 0) for key in evaluation) < 100:
        blockers.append("Need at least 100 eligible evaluation windows")
    if not consistent_mounting:
        blockers.append("Consistent sensor mounting and configuration not verified")
    if not calibration_documented:
        blockers.append("Temperature calibration not documented and verified")
    return {"ready": not blockers, "provisional_targets": True, "blockers": blockers}
