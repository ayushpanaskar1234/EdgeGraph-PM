"""Versioned, read-only demonstration dependency configuration."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MachineDefinition:
    machine_id: str
    name: str
    category: str
    machine_type: str
    monitoring_capability: str


@dataclass(frozen=True)
class DependencyDefinition:
    source: str
    target: str
    weight: float


GRAPH_ID = "edgegraph-demonstration"
GRAPH_VERSION = "1.0.0"
MACHINES = (
    MachineDefinition("M01", "DC Motor", "Motor", "PHYSICAL", "SENSOR_MONITORED"),
    MachineDefinition("M02", "Pump", "Pump", "VIRTUAL", "NOT_MONITORED"),
    MachineDefinition("M03", "Fan", "Fan", "VIRTUAL", "NOT_MONITORED"),
    MachineDefinition("M04", "Conveyor", "Conveyor", "VIRTUAL", "NOT_MONITORED"),
    MachineDefinition("M05", "Production Unit", "Production", "VIRTUAL", "NOT_MONITORED"),
)
DEPENDENCIES = (
    DependencyDefinition("M01", "M02", .8),
    DependencyDefinition("M01", "M03", .6),
    DependencyDefinition("M02", "M04", .7),
    DependencyDefinition("M03", "M04", .5),
    DependencyDefinition("M04", "M05", .9),
)
