"""Deterministic breadth-first and depth-first demonstrations."""

from collections import deque

from app.graph.engine import DependencyGraph


def traverse(graph: DependencyGraph, start: str, algorithm: str) -> dict:
    graph.require(start)
    if algorithm not in ("BFS", "DFS"):
        raise ValueError("algorithm must be BFS or DFS")
    visited = {start}
    ordered = [start]
    tree: list[tuple[str, str]] = []
    if algorithm == "BFS":
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for neighbor in graph.successors(node):
                if neighbor not in visited:
                    visited.add(neighbor)
                    ordered.append(neighbor)
                    tree.append((node, neighbor))
                    queue.append(neighbor)
    else:
        def visit(node: str) -> None:
            for neighbor in graph.successors(node):
                if neighbor not in visited:
                    visited.add(neighbor)
                    ordered.append(neighbor)
                    tree.append((node, neighbor))
                    visit(neighbor)
        visit(start)
    return {"start_machine_id": start, "algorithm": algorithm, "ordered": ordered,
            "tree_edges": [{"source": a, "target": b} for a, b in tree],
            "reachable_downstream": graph.downstream(start),
            "shortest_distances": {node: graph.distance(start, node) for node in ordered}}
