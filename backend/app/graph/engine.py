"""Validated directed graph and reusable dependency queries."""

import math

import networkx as nx

from app.graph.config import DEPENDENCIES, MACHINES, DependencyDefinition, MachineDefinition


class DependencyGraph:
    def __init__(self, machines: tuple[MachineDefinition, ...] = MACHINES,
                 edges: tuple[DependencyDefinition, ...] = DEPENDENCIES):
        self.machines = {machine.machine_id: machine for machine in machines}
        if len(self.machines) != len(machines) or not machines:
            raise ValueError("Machine IDs must be unique and graph nonempty")
        if any(not m.machine_id or m.machine_type not in ("PHYSICAL", "VIRTUAL") or
               m.monitoring_capability not in ("SENSOR_MONITORED", "NOT_MONITORED") for m in machines):
            raise ValueError("Invalid machine metadata")
        graph = nx.DiGraph()
        graph.add_nodes_from(self.machines)
        for edge in edges:
            if edge.source not in graph or edge.target not in graph:
                raise ValueError("Dependency references an unknown machine")
            if edge.source == edge.target or graph.has_edge(edge.source, edge.target):
                raise ValueError("Self or duplicate dependency")
            if not math.isfinite(edge.weight) or not 0 <= edge.weight <= 1:
                raise ValueError("Dependency weight must be finite and in [0, 1]")
            graph.add_edge(edge.source, edge.target, weight=edge.weight)
        if not nx.is_directed_acyclic_graph(graph):
            raise ValueError("Dependency graph must be a DAG")
        self._graph = graph

    def require(self, machine_id: str) -> None:
        if machine_id not in self._graph:
            raise KeyError(machine_id)

    def nodes(self) -> list[str]:
        return sorted(self._graph.nodes)

    def edges(self) -> list[DependencyDefinition]:
        return [DependencyDefinition(source, target, data["weight"])
                for source, target, data in sorted(self._graph.edges(data=True))]

    def successors(self, machine_id: str) -> list[str]:
        self.require(machine_id)
        return sorted(self._graph.successors(machine_id))

    def predecessors(self, machine_id: str) -> list[str]:
        self.require(machine_id)
        return sorted(self._graph.predecessors(machine_id))

    def downstream(self, machine_id: str) -> list[str]:
        self.require(machine_id)
        return sorted(nx.descendants(self._graph, machine_id))

    def upstream(self, machine_id: str) -> list[str]:
        self.require(machine_id)
        return sorted(nx.ancestors(self._graph, machine_id))

    def distance(self, source: str, target: str) -> int | None:
        self.require(source)
        self.require(target)
        try:
            return nx.shortest_path_length(self._graph, source, target)
        except nx.NetworkXNoPath:
            return None

    def graph_copy(self) -> nx.DiGraph:
        return self._graph.copy()
