"""Multi-Floor Shortest-Path Navigation using A* and Dijkstra (CSC301 DAA).

Implements:
1. A* Search (Primary Algorithm):
   - Uses explicit BinaryMinHeap and AdjacencyListGraph.
   - Heuristic: 3D Euclidean distance `sqrt(dx^2 + dy^2 + (dfloor * floor_height)^2)`.
     Provided edge weights >= 3D Euclidean separation between endpoints, this
     heuristic is both admissible (never overestimates) and consistent (triangle inequality).
   - Worst-case Time: O((V + E) log V); practical exploration is smaller with informative h(n).
2. Dijkstra's Algorithm (Reference / Validation Algorithm):
   - Uses explicit BinaryMinHeap and AdjacencyListGraph.
   - Time: O((V + E) log V), Auxiliary Space: O(V).
3. Turn-by-Turn Instruction Generator:
   - Converts reconstructed predecessor path into human-readable driving directions
     including floor transitions via ramps.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Optional

from parkwise.algorithms.data_structures import (
    AdjacencyListGraph,
    BinaryMinHeap,
    GraphEdge,
    GraphNode,
)


@dataclass(slots=True)
class NavigationStep:
    step_number: int
    from_node_id: str
    to_node_id: str
    floor_id: str
    floor_level: int
    instruction: str
    distance_meters: float
    is_ramp: bool


@dataclass(slots=True)
class PathResult:
    algorithm: str
    reachable: bool
    source_node_id: str
    target_node_id: str
    total_distance: Optional[float]
    path_node_ids: list[str]
    path_nodes: list[GraphNode]
    directions: list[NavigationStep]
    nodes_explored: int
    edges_relaxed: int
    execution_time_ms: float


def euclidean_3d_heuristic(
    node: GraphNode, target: GraphNode, floor_height_meters: float
) -> float:
    """Admissible and consistent 3D Euclidean lower-bound distance heuristic."""
    dx = node.x - target.x
    dy = node.y - target.y
    dz = (node.floor_level - target.floor_level) * floor_height_meters
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _turn_direction(prev_node: GraphNode, curr_node: GraphNode, next_node: GraphNode) -> str:
    """Compute relative turn direction in 2D floor plane using cross & dot products."""
    v1x = curr_node.x - prev_node.x
    v1y = curr_node.y - prev_node.y
    v2x = next_node.x - curr_node.x
    v2y = next_node.y - curr_node.y
    mag1 = math.hypot(v1x, v1y)
    mag2 = math.hypot(v2x, v2y)
    if mag1 < 1e-6 or mag2 < 1e-6:
        return "Proceed"
    cross = (v1x * v2y - v1y * v2x) / (mag1 * mag2)
    dot = (v1x * v2x + v1y * v2y) / (mag1 * mag2)
    if dot > 0.85:
        return "Proceed straight"
    if cross > 0.35:
        return "Turn right"
    if cross < -0.35:
        return "Turn left"
    if dot < -0.5:
        return "Make a U-turn"
    return "Continue forward"


def _build_directions(
    path_nodes: list[GraphNode], edge_map: dict[tuple[str, str], GraphEdge]
) -> list[NavigationStep]:
    """Generate human-readable turn-by-turn navigation steps from path nodes."""
    if len(path_nodes) < 2:
        return []
    steps: list[NavigationStep] = []
    for idx in range(1, len(path_nodes)):
        u = path_nodes[idx - 1]
        v = path_nodes[idx]
        edge = edge_map[(u.node_id, v.node_id)]
        if edge.is_ramp and u.floor_level != v.floor_level:
            direction_word = "up" if v.floor_level > u.floor_level else "down"
            text = (
                f"Take ramp {direction_word} from Floor {u.floor_level} "
                f"to Floor {v.floor_level} ({edge.weight:.1f}m)"
            )
        elif idx == 1:
            text = f"Start at {u.label}, head toward {v.label} ({edge.weight:.1f}m)"
        elif idx == len(path_nodes) - 1:
            turn = _turn_direction(path_nodes[idx - 2], u, v)
            text = f"{turn} and park at {v.label} ({edge.weight:.1f}m)"
        else:
            turn = _turn_direction(path_nodes[idx - 2], u, v)
            text = f"{turn} toward {v.label} ({edge.weight:.1f}m)"
        steps.append(
            NavigationStep(
                step_number=idx,
                from_node_id=u.node_id,
                to_node_id=v.node_id,
                floor_id=v.floor_id,
                floor_level=v.floor_level,
                instruction=text,
                distance_meters=round(edge.weight, 2),
                is_ramp=edge.is_ramp,
            )
        )
    return steps


def _reconstruct_path(
    graph: AdjacencyListGraph,
    source_id: str,
    target_id: str,
    predecessor: dict[str, str],
    pred_edge: dict[str, GraphEdge],
) -> tuple[list[str], list[GraphNode], list[NavigationStep]]:
    path_ids: list[str] = []
    curr: Optional[str] = target_id
    while curr is not None:
        path_ids.append(curr)
        if curr == source_id:
            break
        curr = predecessor.get(curr)
    path_ids.reverse()

    nodes: list[GraphNode] = []
    for nid in path_ids:
        node = graph.get_node(nid)
        if node is not None:
            nodes.append(node)

    edge_map: dict[tuple[str, str], GraphEdge] = {}
    for child_id, edge in pred_edge.items():
        edge_map[(edge.from_node_id, child_id)] = edge

    directions = _build_directions(nodes, edge_map)
    return path_ids, nodes, directions


def astar_shortest_path(
    graph: AdjacencyListGraph,
    source_node_id: str,
    target_node_id: str,
) -> PathResult:
    """Find shortest path using A* with an explicit Binary Min-Heap.

    Correctness:
        With an admissible and consistent heuristic h(n), the first time the
        goal node is popped from the priority queue (ordered by f(n) = g(n) + h(n)),
        g(goal) is guaranteed to equal the true shortest-path cost.

    Complexity:
        - Worst-case Time: O((V + E) log V)
        - Auxiliary Space: O(V) for g_score, closed set, predecessors, and heap.
    """
    t0 = time.perf_counter()
    source = graph.get_node(source_node_id)
    target = graph.get_node(target_node_id)
    if source is None or target is None:
        return PathResult(
            algorithm="A*",
            reachable=False,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
            total_distance=None,
            path_node_ids=[],
            path_nodes=[],
            directions=[],
            nodes_explored=0,
            edges_relaxed=0,
            execution_time_ms=(time.perf_counter() - t0) * 1000.0,
        )

    if source_node_id == target_node_id:
        return PathResult(
            algorithm="A*",
            reachable=True,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
            total_distance=0.0,
            path_node_ids=[source_node_id],
            path_nodes=[source],
            directions=[],
            nodes_explored=1,
            edges_relaxed=0,
            execution_time_ms=(time.perf_counter() - t0) * 1000.0,
        )

    g_score: dict[str, float] = {source_node_id: 0.0}
    predecessor: dict[str, str] = {}
    pred_edge: dict[str, GraphEdge] = {}
    closed: set[str] = set()

    # Heap entries: (f_score, seq, g_score, node_id)
    seq = 0
    h0 = euclidean_3d_heuristic(source, target, graph.floor_height_meters)
    open_heap: BinaryMinHeap[tuple[float, int, float, str]] = BinaryMinHeap(
        less_than=lambda a, b: (a[0] < b[0]) or (a[0] == b[0] and a[1] < b[1])
    )
    open_heap.push((h0, seq, 0.0, source_node_id))

    nodes_explored = 0
    edges_relaxed = 0

    while not open_heap.is_empty():
        _, _, curr_g, u_id = open_heap.pop()
        if u_id in closed:
            continue
        closed.add(u_id)
        nodes_explored += 1

        if u_id == target_node_id:
            path_ids, nodes, directions = _reconstruct_path(
                graph, source_node_id, target_node_id, predecessor, pred_edge
            )
            return PathResult(
                algorithm="A*",
                reachable=True,
                source_node_id=source_node_id,
                target_node_id=target_node_id,
                total_distance=round(curr_g, 2),
                path_node_ids=path_ids,
                path_nodes=nodes,
                directions=directions,
                nodes_explored=nodes_explored,
                edges_relaxed=edges_relaxed,
                execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )

        for edge in graph.neighbors(u_id):
            v_id = edge.to_node_id
            if v_id in closed:
                continue
            tentative_g = curr_g + edge.weight
            if tentative_g < g_score.get(v_id, math.inf):
                edges_relaxed += 1
                g_score[v_id] = tentative_g
                predecessor[v_id] = u_id
                pred_edge[v_id] = edge
                v_node = graph.get_node(v_id)
                assert v_node is not None
                f_val = tentative_g + euclidean_3d_heuristic(
                    v_node, target, graph.floor_height_meters
                )
                seq += 1
                open_heap.push((f_val, seq, tentative_g, v_id))

    return PathResult(
        algorithm="A*",
        reachable=False,
        source_node_id=source_node_id,
        target_node_id=target_node_id,
        total_distance=None,
        path_node_ids=[],
        path_nodes=[],
        directions=[],
        nodes_explored=nodes_explored,
        edges_relaxed=edges_relaxed,
        execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
    )


def dijkstra_shortest_path(
    graph: AdjacencyListGraph,
    source_node_id: str,
    target_node_id: str,
) -> PathResult:
    """Reference shortest-path algorithm using Dijkstra + explicit Binary Min-Heap.

    Complexity:
        - Time: O((V + E) log V)
        - Auxiliary Space: O(V)
    """
    t0 = time.perf_counter()
    source = graph.get_node(source_node_id)
    target = graph.get_node(target_node_id)
    if source is None or target is None:
        return PathResult(
            algorithm="Dijkstra",
            reachable=False,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
            total_distance=None,
            path_node_ids=[],
            path_nodes=[],
            directions=[],
            nodes_explored=0,
            edges_relaxed=0,
            execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    if source_node_id == target_node_id:
        return PathResult(
            algorithm="Dijkstra",
            reachable=True,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
            total_distance=0.0,
            path_node_ids=[source_node_id],
            path_nodes=[source],
            directions=[],
            nodes_explored=1,
            edges_relaxed=0,
            execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
        )

    dist: dict[str, float] = {source_node_id: 0.0}
    predecessor: dict[str, str] = {}
    pred_edge: dict[str, GraphEdge] = {}
    settled: set[str] = set()

    seq = 0
    pq: BinaryMinHeap[tuple[float, int, str]] = BinaryMinHeap(
        less_than=lambda a, b: (a[0] < b[0]) or (a[0] == b[0] and a[1] < b[1])
    )
    pq.push((0.0, seq, source_node_id))

    nodes_explored = 0
    edges_relaxed = 0

    while not pq.is_empty():
        curr_d, _, u_id = pq.pop()
        if u_id in settled:
            continue
        settled.add(u_id)
        nodes_explored += 1

        if u_id == target_node_id:
            path_ids, nodes, directions = _reconstruct_path(
                graph, source_node_id, target_node_id, predecessor, pred_edge
            )
            return PathResult(
                algorithm="Dijkstra",
                reachable=True,
                source_node_id=source_node_id,
                target_node_id=target_node_id,
                total_distance=round(curr_d, 2),
                path_node_ids=path_ids,
                path_nodes=nodes,
                directions=directions,
                nodes_explored=nodes_explored,
                edges_relaxed=edges_relaxed,
                execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
            )

        for edge in graph.neighbors(u_id):
            v_id = edge.to_node_id
            if v_id in settled:
                continue
            nd = curr_d + edge.weight
            if nd < dist.get(v_id, math.inf):
                edges_relaxed += 1
                dist[v_id] = nd
                predecessor[v_id] = u_id
                pred_edge[v_id] = edge
                seq += 1
                pq.push((nd, seq, v_id))

    return PathResult(
        algorithm="Dijkstra",
        reachable=False,
        source_node_id=source_node_id,
        target_node_id=target_node_id,
        total_distance=None,
        path_node_ids=[],
        path_nodes=[],
        directions=[],
        nodes_explored=nodes_explored,
        edges_relaxed=edges_relaxed,
        execution_time_ms=round((time.perf_counter() - t0) * 1000.0, 4),
    )
