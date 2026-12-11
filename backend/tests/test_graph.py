"""Deterministic graph math and graph HTTP contract."""

import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.graph.config import DEPENDENCIES, MACHINES, DependencyDefinition
from app.graph.engine import DependencyGraph
from app.graph.impact import propagate
from app.graph.traversal import traverse
from app.main import app
from app.services.graph_analysis import GraphAnalysisService
from app.schemas.machine_learning import AnomalyLatest, AnomalyResult, AlertsResponse, AnomalyEvent, EvaluationState
from app.schemas.processing import ProcessingState
from app.schemas.sensor import DataSource
from datetime import datetime, timezone


def test_configuration_and_queries():
    graph = DependencyGraph()
    assert graph.nodes() == ["M01", "M02", "M03", "M04", "M05"]
    assert len(graph.edges()) == 5
    assert graph.machines["M01"].machine_type == "PHYSICAL"
    assert all(graph.machines[node].machine_type == "VIRTUAL" for node in graph.nodes()[1:])
    assert graph.predecessors("M04") == ["M02", "M03"]
    assert graph.upstream("M04") == ["M01", "M02", "M03"]
    assert graph.downstream("M04") == ["M05"]
    assert graph.distance("M01", "M05") == 3
    assert graph.distance("M05", "M01") is None


@pytest.mark.parametrize("machines,edges", [
    (MACHINES + (MACHINES[0],), DEPENDENCIES),
    (MACHINES, DEPENDENCIES + (DependencyDefinition("M99", "M01", .2),)),
    (MACHINES, DEPENDENCIES + (DEPENDENCIES[0],)),
    (MACHINES, DEPENDENCIES + (DependencyDefinition("M05", "M01", .2),)),
    (MACHINES, DEPENDENCIES + (DependencyDefinition("M02", "M02", .2),)),
    (MACHINES, DEPENDENCIES + (DependencyDefinition("M02", "M05", math.nan),)),
    (MACHINES, DEPENDENCIES + (DependencyDefinition("M02", "M05", 1.2),)),
])
def test_invalid_configuration(machines, edges):
    with pytest.raises(ValueError):
        DependencyGraph(machines, edges)


def test_traversal_and_impact():
    graph = DependencyGraph()
    bfs = traverse(graph, "M01", "BFS")
    dfs = traverse(graph, "M01", "DFS")
    assert bfs["ordered"] == ["M01", "M02", "M03", "M04", "M05"]
    assert bfs["shortest_distances"] == {"M01": 0, "M02": 1, "M03": 1, "M04": 2, "M05": 3}
    assert dfs["ordered"] == ["M01", "M02", "M04", "M05", "M03"]
    assert dfs["tree_edges"] == [{"source": "M01", "target": "M02"}, {"source": "M02", "target": "M04"},
                                 {"source": "M04", "target": "M05"}, {"source": "M01", "target": "M03"}]
    assert traverse(graph, "M05", "BFS")["ordered"] == ["M05"]
    with pytest.raises(KeyError):
        traverse(graph, "M99", "BFS")
    values = {item["machine_id"]: item for item in propagate(graph, "M01")}
    assert {key: values[key]["dependency_impact_index"] for key in values} == pytest.approx(
        {"M01": 1, "M02": .8, "M03": .6, "M04": .56, "M05": .504})
    assert values["M04"]["strongest_path"] == ["M01", "M02", "M04"]
    assert values["M05"]["strongest_path"] == ["M01", "M02", "M04", "M05"]
    zero = DependencyGraph(MACHINES, (DependencyDefinition("M01", "M02", 0),))
    assert propagate(zero, "M01")[1]["dependency_impact_index"] == 0
    assert all(item["machine_id"] != "M03" for item in propagate(zero, "M01"))


def test_graph_routes_stopped_state():
    with TestClient(app) as client:
        nodes = client.get("/api/machines").json()["machines"]
        assert len(nodes) == 5
        assert all(item["actual_condition"] == "NOT_MONITORED" for item in nodes[1:])
        assert client.get("/api/machines/M04").json()["direct_upstream"] == ["M02", "M03"]
        assert client.get("/api/machines/M99").status_code == 404
        graph = client.get("/api/graph").json()
        assert len(graph["edges"]) == 5
        assert graph["impact"]["availability"] == "UNAVAILABLE"
        assert graph["nodes"][1]["dependency_impact_index"] is None
        assert client.get("/api/graph/traversal", params={"start_machine_id": "M01", "algorithm": "BFS"}).json()["ordered"] == ["M01", "M02", "M03", "M04", "M05"]
        assert client.get("/api/graph/traversal", params={"start_machine_id": "M01", "algorithm": "DFS"}).json()["ordered"] == ["M01", "M02", "M04", "M05", "M03"]
        assert client.get("/api/graph/traversal", params={"start_machine_id": "M01", "algorithm": "X"}).status_code == 422
        assert client.get("/api/graph/traversal", params={"start_machine_id": "M99", "algorithm": "BFS"}).status_code == 404
        assert client.get("/api/graph/impact").json()["affected"] == []
        assert client.get("/api/system/status").json()["graph_status"] == "UNAVAILABLE"
        assert client.get("/api/health").status_code == 200


def test_impact_requires_current_confirmed_event():
    now = datetime.now(timezone.utc)
    result = AnomalyResult(window_id="w1", machine_id="M01", session_id="s1", source=DataSource.SIMULATED,
        feature_schema_version=1, inferred_at=now, model_id="demo", model_version="1", raw_prediction=-1,
        classification="ANOMALY", decision_function_score=-.1, event_status="PENDING")
    current = AnomalyLatest(state=EvaluationState.READY, machine_condition="ANOMALY", historical=False, result=result, reason=None)
    processing = Mock()
    processing.latest_features.return_value = SimpleNamespace(window=SimpleNamespace(window_id="w1"))
    processing.status.return_value = SimpleNamespace(state=ProcessingState.READY)
    anomaly = Mock()
    anomaly.latest.return_value = current
    anomaly.acquisition.session_id = "s1"
    anomaly.acquisition.ingestion.source_for.return_value = DataSource.SIMULATED
    anomaly.alerts.return_value = AlertsResponse(limit=100, events=[])
    service = GraphAnalysisService(DependencyGraph(), anomaly, processing)
    assert service.impact().availability == "PENDING_CONFIRMATION"
    assert service.impact().affected == []
    event = AnomalyEvent(event_id="e1", machine_id="M01", session_id="s1", source=DataSource.SIMULATED,
        first_detected_at=now, confirmed_at=now, last_updated_at=now, model_id="demo", model_version="1",
        status="ACTIVE", latest_score=-.1, suggested_inspection="Inspect")
    anomaly.alerts.return_value = AlertsResponse(limit=100, events=[event])
    assert service.impact().availability == "ACTIVE"
    assert service.snapshot().nodes[1].actual_condition == "NOT_MONITORED"
    assert service.snapshot().nodes[1].dependency_impact_state == "POTENTIALLY_AFFECTED"
    current.result.classification = "NORMAL"
    current.result.raw_prediction = 1
    current.machine_condition = "NORMAL"
    assert service.impact().availability == "ACTIVE"
    event.status = "RESOLVED"
    assert service.impact().availability == "PENDING_CONFIRMATION"
    current.result.event_status = "NONE"
    assert service.impact().availability == "NO_ACTIVE_IMPACT"
    current.state = EvaluationState.STALE
    current.historical = True
    assert service.impact().availability == "UNAVAILABLE"
    current.state = EvaluationState.READY
    current.historical = False
    anomaly.acquisition.session_id = "s2"
    assert service.impact().availability == "UNAVAILABLE"
