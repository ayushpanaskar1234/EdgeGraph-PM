"""Authenticated read-only historical comparison and CSV export."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.history import database_session
from app.api.reports import _line
from app.services.historical_analytics import compare

router = APIRouter(prefix="/api/analytics", tags=["historical analytics"])
OperatingFilter = Literal["ALL", "MOTOR_OFF", "STARTUP", "STEADY_RUNNING", "SHUTDOWN", "MANUAL_TEST", "UNKNOWN"]


def _result(db: Session, session_id: list[str], baseline_id: str, operating_state: OperatingFilter) -> dict:
    if any(not value or len(value) > 100 for value in session_id) or len(baseline_id) > 100:
        raise HTTPException(422, "Invalid session ID")
    return compare(db, session_id, baseline_id, operating_state)


@router.get("/compare")
def compare_sessions(session_id: Annotated[list[str], Query()], baseline_id: str,
                     operating_state: OperatingFilter = "ALL", db: Session = Depends(database_session)) -> dict:
    return _result(db, session_id, baseline_id, operating_state)


@router.get("/compare.csv")
def compare_csv(session_id: Annotated[list[str], Query()], baseline_id: str,
                operating_state: OperatingFilter = "ALL", db: Session = Depends(database_session)) -> StreamingResponse:
    result = _result(db, session_id, baseline_id, operating_state)
    def scalar(value: int | float | None, unit: str) -> dict:
        return {"count": 1 if value is not None else 0, "min": value, "max": value,
                "mean": value, "median": value, "std_dev": None, "unit": unit}
    def rows():
        yield ("session_id", "baseline_id", "operating_state", "source", "machine_id", "metric", "unit",
               "count", "min", "max", "mean", "median", "std_dev", "absolute_change", "percent_change",
               "model_identity", "feature_contract", "calibration_status", "effective_sampling_hz", "affected_machines")
        for item in result["sessions"]:
            sid = item["session_id"]
            metrics = {"temperature_c": {**item["temperature"]["statistics"], "unit": "C"},
                       **item["features"]}
            if item["inference"]["decision_scores"] is not None:
                metrics["decision_score"] = {**item["inference"]["decision_scores"], "unit": "signed score"}
            metrics.update({
                "vibration_readings": scalar(item["vibration_count"], "readings"),
                "temperature_readings": scalar(item["temperature_count"], "readings"),
                "valid_feature_windows": scalar(item["valid_windows"], "windows"),
                "invalid_feature_windows": scalar(item["invalid_windows"], "windows"),
                "normal_predictions": scalar(item["inference"]["normal_count"], "predictions"),
                "anomaly_predictions": scalar(item["inference"]["anomaly_count"], "predictions"),
                "offline_assessments": scalar(item["inference"]["offline_count"], "assessments"),
                "temperature_warnings": scalar(item["temperature"]["warning_count"], "events"),
                "measured_temperature_recoveries": scalar(item["temperature"]["recovery_count"], "events"),
                "interrupted_temperature_warnings": scalar(item["temperature"]["interrupted_count"], "events"),
                "measured_warning_duration_s": scalar(item["temperature"]["measured_warning_duration_s"], "s"),
                "confirmed_anomalies": scalar(item["alerts"]["confirmed_anomalies"], "events"),
                "measured_anomaly_recoveries": scalar(item["alerts"]["measured_recoveries"], "events"),
                "interrupted_anomalies": scalar(item["alerts"]["interrupted_anomalies"], "events"),
                "sensor_disconnections": scalar(item["alerts"]["sensor_disconnections"], "events"),
                "acknowledged_alerts": scalar(item["alerts"]["acknowledged"], "events"),
                "active_impact_snapshots": scalar(item["alerts"]["impact_snapshot_count"], "snapshots"),
            })
            models = item["inference"]["models"]
            identity = "; ".join(f'{model["model_id"]} {model["model_version"]} ({model["provenance"]})' for model in models)
            contracts = "; ".join(sorted({model["feature_contract"] for model in models}))
            affected = "; ".join(f'{entry["machine_id"]} {entry["max_impact_index"]:.3f}' for entry in item["alerts"]["affected"])
            for name, values in metrics.items():
                delta_key = "mean_c" if name == "temperature_c" else "mean_score" if name == "decision_score" else name
                delta = result["deltas"][sid].get(delta_key, {})
                yield (sid, baseline_id, operating_state, item["source"], item["machine_id"], name, values["unit"],
                       values["count"], values["min"], values["max"], values["mean"], values["median"],
                       values["std_dev"], delta.get("absolute"), delta.get("percent"), identity, contracts,
                       item["calibration_status"], item["effective_sampling_hz"], affected)
    return StreamingResponse((_line(row) for row in rows()), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="edgegraph-session-comparison.csv"'})
