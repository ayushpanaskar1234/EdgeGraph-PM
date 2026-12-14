"""Read-only historical assessment of saved physical vibration windows."""

from pathlib import Path
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

import numpy as np

from app.graph.engine import DependencyGraph
from app.graph.impact import propagate
from app.machine_learning.model_store import PhysicalModelStore
from app.machine_learning.physical_vibration import load_physical_vibration_dataset
from app.schemas.machine_learning import ModelState
from app.schemas.machine_learning import AnomalyEvent, AnomalyResult
from app.schemas.sensor import DataSource
from app.database.writer import PersistenceWriter


def event_sequence(predictions: list[int], confirm: int = 2, resolve: int = 3) -> list[str]:
    """Apply the same 2/3 confirmation rule to a separate historical sequence."""
    anomaly_run = normal_run = 0
    active = False
    states = []
    for prediction in predictions:
        if prediction == -1:
            anomaly_run += 1
            normal_run = 0
            if active:
                states.append("CONTINUING")
            elif anomaly_run >= confirm:
                active = True
                states.append("CONFIRMED")
            else:
                states.append("PENDING")
        elif prediction == 1:
            anomaly_run = 0
            if active:
                normal_run += 1
                if normal_run >= resolve:
                    active = False
                    normal_run = 0
                    states.append("RESOLVED")
                else:
                    states.append("CONTINUING")
            else:
                normal_run = 0
                states.append("NONE")
        else:
            anomaly_run = normal_run = 0
            states.append("UNAVAILABLE")
    return states


def historical_event_snapshots(states: list[str], graph: DependencyGraph) -> list[dict]:
    """Use the unchanged graph calculation only for confirmed historical events."""
    snapshots = []
    for index, status in enumerate(states):
        if status in ("CONFIRMED", "RESOLVED"):
            snapshots.append({"window_index": index, "status": status, "historical": True,
                              "affected": propagate(graph, "M01") if status == "CONFIRMED" else []})
    return snapshots


def assess_saved_session(database: Path, store: PhysicalModelStore, graph: DependencyGraph) -> dict:
    if store.state != ModelState.READY or store.model is None or store.metadata is None:
        raise ValueError(store.reason or "Physical model unavailable")
    report = store.metadata["training"]
    dataset = load_physical_vibration_dataset(database, report["training_sessions"],
                                              report["evaluation_sessions"][0])
    if (dataset.report["training_windows"] != report["training_windows"] or
            dataset.report["evaluation_windows"] != report["evaluation_windows"] or
            len(dataset.evaluation_window_ids) != len(dataset.evaluation_vectors)):
        raise ValueError("Saved physical dataset no longer matches model metadata")
    predictions = [int(x) for x in store.model.predict(dataset.evaluation_vectors)]
    scores = [float(x) for x in store.model.decision_function(dataset.evaluation_vectors)]
    if any(x not in (-1, 1) for x in predictions) or not np.isfinite(scores).all():
        raise ValueError("Invalid physical model output")
    events = event_sequence(predictions)
    event_snapshots = historical_event_snapshots(events, graph)
    # A later resolution clears impact even when another event was confirmed earlier.
    active = False
    for status in events:
        if status == "CONFIRMED":
            active = True
        elif status == "RESOLVED":
            active = False
    session_id = report["evaluation_sessions"][0]
    return {
        "provenance": "EXPERIMENTAL_PHYSICAL_VIBRATION", "assessment_kind": "HISTORICAL_OFFLINE",
        "source": "LIVE_HARDWARE", "session_id": session_id, "model_version": "physical-vibration-1",
        "current_inference": False, "feature_count": 9, "operating_state": "STEADY_RUNNING",
        "evaluated_windows": len(predictions), "normal_predictions": predictions.count(1),
        "anomaly_predictions": predictions.count(-1),
        "decision_score": {"min": min(scores), "max": max(scores),
                           "mean": float(np.mean(scores)), "median": float(np.median(scores))},
        "results": [{"window_id": wid, "classification": "NORMAL" if pred == 1 else "ANOMALY",
                     "decision_score": score, "event_status": event, "historical": True}
                    for wid, pred, score, event in zip(dataset.evaluation_window_ids, predictions, scores, events)],
        "confirmed_events": events.count("CONFIRMED"), "resolved_events": events.count("RESOLVED"),
        "historical_event_snapshots": event_snapshots,
        "historical_impact": {"availability": "ACTIVE" if active else "NO_ACTIVE_IMPACT",
                              "affected": propagate(graph, "M01") if active else [],
                              "limitation": "Example dependency indices are not failure probabilities or confirmed failures"},
        "limitations": store.metadata["limitations"],
    }


def queue_historical_assessment(assessment: dict, writer: PersistenceWriter) -> dict:
    """Idempotently queue labelled offline derivatives in the existing SQLite tables."""
    if (assessment.get("assessment_kind") != "HISTORICAL_OFFLINE" or
            assessment.get("provenance") != "EXPERIMENTAL_PHYSICAL_VIBRATION" or
            assessment.get("current_inference") is not False or
            assessment.get("source") != "LIVE_HARDWARE"):
        raise ValueError("Only an explicitly historical physical assessment can be saved")
    session_id = assessment["session_id"]
    event: AnomalyEvent | None = None
    queued = 0
    for row in assessment["results"]:
        now = datetime.now(timezone.utc)
        status = row["event_status"]
        event_id = event.event_id if event else None
        if status == "CONFIRMED":
            event_id = str(uuid5(NAMESPACE_URL, f"{session_id}:{row['window_id']}:{assessment['model_version']}"))
            event = AnomalyEvent(event_id=event_id, machine_id="M01", session_id=session_id,
                source=DataSource.LIVE_HARDWARE, first_detected_at=now, confirmed_at=now,
                last_updated_at=now, model_id=assessment["provenance"],
                model_version=assessment["model_version"], status="ACTIVE",
                latest_score=row["decision_score"], observed_issues=[],
                suggested_inspection="Review vibration and mounting; experimental model only",
                historical=True)
        result = AnomalyResult(window_id=row["window_id"], machine_id="M01", session_id=session_id,
            source=DataSource.LIVE_HARDWARE, feature_schema_version=1, inferred_at=now,
            model_id=assessment["provenance"], model_version=assessment["model_version"],
            raw_prediction=1 if row["classification"] == "NORMAL" else -1,
            classification=row["classification"], decision_function_score=row["decision_score"],
            historical=True, event_status=status, event_id=event_id)
        if not writer.inference(result):
            raise RuntimeError("Could not queue historical inference for persistence")
        queued += 1
        if status == "CONFIRMED" and event:
            if not writer.anomaly_event(event, snapshot=True):
                raise RuntimeError("Could not queue historical event")
        elif status == "RESOLVED" and event:
            event.status = "RESOLVED"
            event.resolved_at = now
            event.last_updated_at = now
            event.resolution_reason = "Three consecutive eligible historical normal predictions"
            if not writer.anomaly_event(event, snapshot=True):
                raise RuntimeError("Could not queue historical resolution")
            event = None
    return {"assessment_kind": "HISTORICAL_OFFLINE", "session_id": session_id,
            "queued_inferences": queued, "confirmed_events": assessment["confirmed_events"],
            "note": "Queued idempotently; check database status for completed writes"}
