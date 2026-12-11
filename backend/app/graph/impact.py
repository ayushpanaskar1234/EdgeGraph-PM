"""Maximum-product impact over a validated DAG."""

import networkx as nx

from app.graph.engine import DependencyGraph


def propagate(graph: DependencyGraph, source: str) -> list[dict]:
    graph.require(source)
    network = graph.graph_copy()
    impact = {source: 1.0}
    paths = {source: [source]}
    for node in nx.lexicographical_topological_sort(network):
        if node not in impact:
            continue
        for child in sorted(network.successors(node)):
            candidate = impact[node] * network[node][child]["weight"]
            path = paths[node] + [child]
            if child not in impact or candidate > impact[child] or (candidate == impact[child] and path < paths[child]):
                impact[child], paths[child] = candidate, path
    return [{"machine_id": node, "dependency_impact_index": impact[node],
             "strongest_path": paths[node], "dependency_depth": graph.distance(source, node),
             "relationship": "SOURCE" if node == source else "DIRECT" if graph.distance(source, node) == 1 else "INDIRECT"}
            for node in sorted(impact)]
