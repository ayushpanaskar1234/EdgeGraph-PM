"""Typed machine network API responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.sensor import DataSource


class Edge(BaseModel):
    source: str
    target: str
    weight: float


class TreeEdge(BaseModel):
    source: str
    target: str


class Machine(BaseModel):
    machine_id: str
    name: str
    category: str
    machine_type: Literal["PHYSICAL", "VIRTUAL"]
    monitoring_capability: Literal["SENSOR_MONITORED", "NOT_MONITORED"]
    actual_condition: str
    dependency_impact_state: Literal["UNAVAILABLE", "NO_ACTIVE_IMPACT", "PENDING_CONFIRMATION", "ANOMALY_SOURCE", "POTENTIALLY_AFFECTED"]
    dependency_impact_index: float | None
    strongest_path: list[str] | None
    source: DataSource | None
    session_id: str | None


class MachineDetail(Machine):
    direct_upstream: list[str]
    direct_downstream: list[str]
    upstream: list[str]
    reachable_downstream: list[str]


class MachineList(BaseModel):
    machines: list[Machine]


class ImpactEntry(BaseModel):
    machine_id: str
    dependency_impact_index: float
    strongest_path: list[str]
    dependency_depth: int
    relationship: Literal["SOURCE", "DIRECT", "INDIRECT"]


class ImpactResponse(BaseModel):
    availability: Literal["UNAVAILABLE", "NO_ACTIVE_IMPACT", "PENDING_CONFIRMATION", "ACTIVE"]
    reason: str | None
    source_machine_id: str | None
    machine_condition: str
    event_id: str | None
    event_status: str | None
    source: DataSource | None
    session_id: str | None
    evaluated_at: datetime
    historical: bool = False
    affected: list[ImpactEntry]
    limitation: str = "Configured example dependencies; index is not a failure probability or confirmed equipment fault."


class GraphSnapshot(BaseModel):
    graph_id: str
    graph_version: str
    nodes: list[Machine]
    edges: list[Edge]
    impact: ImpactResponse
    evaluated_at: datetime
    historical: bool = False
    assumption: str = "Directed edges mean the target depends on the source; weights are manually selected demonstration parameters."


class TraversalResponse(BaseModel):
    start_machine_id: str
    algorithm: Literal["BFS", "DFS"]
    ordered: list[str]
    tree_edges: list[TreeEdge]
    reachable_downstream: list[str]
    shortest_distances: dict[str, int]
