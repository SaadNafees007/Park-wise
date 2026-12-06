"""Reproducible Algorithm Benchmarking Harness & DAA Metadata Catalog.

All benchmarks execute the explicit ParkWise algorithm implementations on
identical generated datasets with deterministic seeds and verify output correctness.
"""

from __future__ import annotations

import random
import time
from typing import Any, Optional

from parkwise.algorithms.data_structures import AdjacencyListGraph, GraphNode
from parkwise.algorithms.pathfinding import astar_shortest_path, dijkstra_shortest_path
from parkwise.algorithms.recommendation import (
    SlotCandidate,
    recommend_slots_full_sort,
    recommend_slots_topk,
)
from parkwise.algorithms.searching import HashSlotIndex, binary_search, linear_search
from parkwise.algorithms.sorting import (
    heap_sort_inplace,
    is_sorted,
    merge_sort,
    quick_sort_inplace,
)

ALGORITHM_CATALOG: list[dict[str, Any]] = [
    {
        "name": "Bounded Min-Heap Top-K Selection",
        "problem": "Intelligent Parking Slot Recommendation",
        "technique": "Fixed-capacity Min-Heap / Priority Queue",
        "data_structure": "Array-backed Binary Min-Heap of size K",
        "best_time": "O(N)",
        "average_time": "O(N log K)",
        "worst_time": "O(N log K)",
        "auxiliary_space": "O(K)",
        "rationale": "Avoids O(N log N) full sorting when only top K (e.g., K=5) slots are needed; retains exact optimal K with deterministic tie-breaking.",
    },
    {
        "name": "A* Shortest-Path Search",
        "problem": "Multi-Floor Entrance-to-Slot Navigation",
        "technique": "Informed Heuristic Graph Search (f = g + h)",
        "data_structure": "Adjacency List Graph + Binary Min-Heap",
        "best_time": "O(E)",
        "average_time": "O((V + E) log V) (fewer expansions than Dijkstra)",
        "worst_time": "O((V + E) log V)",
        "auxiliary_space": "O(V)",
        "rationale": "3D Euclidean heuristic is admissible and consistent on facility geometry, guaranteeing optimal path cost while exploring fewer nodes than Dijkstra.",
    },
    {
        "name": "Dijkstra's Algorithm",
        "problem": "Shortest-Path Validation & Reference Navigation",
        "technique": "Greedy Single-Source Shortest Path",
        "data_structure": "Adjacency List Graph + Binary Min-Heap",
        "best_time": "O((V + E) log V)",
        "average_time": "O((V + E) log V)",
        "worst_time": "O((V + E) log V)",
        "auxiliary_space": "O(V)",
        "rationale": "Provides provably optimal reference paths independent of heuristic quality to validate A* path costs.",
    },
    {
        "name": "Heap Sort (In-Place)",
        "problem": "Memory-Efficient Slot Sorting",
        "technique": "Bottom-Up Floyd Heapify + In-Place Extraction",
        "data_structure": "Implicit Binary Max-Heap in Array",
        "best_time": "O(N log N)",
        "average_time": "O(N log N)",
        "worst_time": "O(N log N)",
        "auxiliary_space": "O(1)",
        "rationale": "Guarantees O(N log N) worst-case runtime with strictly O(1) auxiliary space when memory is constrained.",
    },
    {
        "name": "Merge Sort (Bottom-Up Iterative)",
        "problem": "Stable Multi-Key Slot & Report Sorting",
        "technique": "Iterative Divide-and-Conquer Merge",
        "data_structure": "Array + Single Auxiliary Buffer",
        "best_time": "O(N log N)",
        "average_time": "O(N log N)",
        "worst_time": "O(N log N)",
        "auxiliary_space": "O(N)",
        "rationale": "Preserves relative order of equal-key items (stability) with predictable O(N log N) performance across all distributions.",
    },
    {
        "name": "Quick Sort (Median-of-3 + 3-Way Iterative)",
        "problem": "General High-Throughput Sorting Comparison",
        "technique": "Divide-and-Conquer Partitioning (3-Way Dutch Flag)",
        "data_structure": "Array + O(log N) Explicit Stack",
        "best_time": "O(N log N)",
        "average_time": "O(N log N)",
        "worst_time": "O(N^2)",
        "auxiliary_space": "O(log N)",
        "rationale": "Fastest in practice due to cache locality; median-of-three and 3-way partitioning mitigate sorted and duplicate-heavy degeneration.",
    },
    {
        "name": "Hash-Based Lookup (Separate Chaining)",
        "problem": "Instant Parking Slot Retrieval by Unique ID",
        "technique": "FNV-1a Hashing with Dynamic Rehash",
        "data_structure": "ChainingHashTable (Bucket Array + Lists)",
        "best_time": "O(1)",
        "average_time": "O(1)",
        "worst_time": "O(N)",
        "auxiliary_space": "O(N)",
        "rationale": "Eliminates repeated sorting or linear scans for O(1) expected slot ID and navigation node lookups.",
    },
    {
        "name": "Binary Search",
        "problem": "Logarithmic Lookup on Sorted Slot Collections",
        "technique": "Iterative Interval Halving",
        "data_structure": "Sorted Array / List",
        "best_time": "O(1)",
        "average_time": "O(log N)",
        "worst_time": "O(log N)",
        "auxiliary_space": "O(1)",
        "rationale": "Demonstrates O(log N) search efficiency with O(1) extra space when data is already maintained in sorted order.",
    },
    {
        "name": "Linear Search",
        "problem": "Unsorted Collection Search Baseline",
        "technique": "Sequential Scan",
        "data_structure": "Array / List",
        "best_time": "O(1)",
        "average_time": "O(N)",
        "worst_time": "O(N)",
        "auxiliary_space": "O(1)",
        "rationale": "Comparison baseline illustrating why O(N) scans degrade rapidly at scale compared to O(log N) Binary Search and O(1) Hash Lookup.",
    },
    {
        "name": "Greedy Floor Load Balancing",
        "problem": "Multi-Floor Demand Distribution",
        "technique": "Greedy Multi-Factor Scoring",
        "data_structure": "Precomputed Floor Metrics Array",
        "best_time": "O(F)",
        "average_time": "O(F)",
        "worst_time": "O(F)",
        "auxiliary_space": "O(1)",
        "rationale": "Balances floor utilization and entrance proximity in O(F) time using cached floor occupancy counts.",
    },
    {
        "name": "Time-Bucket + EWMA Availability Predictor",
        "problem": "Short-Term Parking Availability Forecasting",
        "technique": "Precomputed Time-Bucket Mean + EWMA",
        "data_structure": "Hash Table of Precomputed Bucket Aggregates",
        "best_time": "O(1)",
        "average_time": "O(1)",
        "worst_time": "O(1)",
        "auxiliary_space": "O(B) (B = day x hour buckets)",
        "rationale": "Supports O(1) aggregate updates and O(1) predictions with explainable sample-size reliability without scanning full history.",
    },
]


def generate_dataset(size: int, distribution: str = "random", seed: int = 42) -> list[float]:
    """Generate deterministic datasets for fair algorithm comparison."""
    rng = random.Random(seed)
    if distribution == "sorted":
        return [float(i) for i in range(size)]
    if distribution == "reverse_sorted":
        return [float(size - i) for i in range(size)]
    if distribution == "duplicate_heavy":
        choices = [10.0, 25.0, 42.0, 55.0, 70.0, 88.0, 95.0]
        return [rng.choice(choices) for _ in range(size)]
    # default: random
    return [round(rng.uniform(1.0, 10000.0), 3) for _ in range(size)]


def benchmark_sorting(
    sizes: Optional[list[int]] = None,
    distribution: str = "random",
    repeats: int = 3,
) -> list[dict[str, Any]]:
    """Run Heap Sort, Merge Sort, and Quick Sort on identical datasets."""
    if sizes is None:
        sizes = [100, 1000, 10000, 50000]
    results: list[dict[str, Any]] = []

    for n in sizes:
        base_data = generate_dataset(n, distribution=distribution, seed=301 + n)
        # Fewer repeats for 50k to keep UI responsive while remaining accurate
        runs = 1 if n >= 50000 else repeats

        # 1. Heap Sort
        heap_times: list[float] = []
        heap_ok = True
        for _ in range(runs):
            arr = list(base_data)
            t0 = time.perf_counter()
            heap_sort_inplace(arr)
            heap_times.append((time.perf_counter() - t0) * 1000.0)
            if not is_sorted(arr):
                heap_ok = False
        results.append(
            {
                "algorithm": "Heap Sort",
                "size": n,
                "distribution": distribution,
                "time_ms": round(sum(heap_times) / len(heap_times), 3),
                "theoretical_time": "O(N log N)",
                "auxiliary_space": "O(1)",
                "stable": False,
                "verified_sorted": heap_ok,
            }
        )

        # 2. Merge Sort
        merge_times: list[float] = []
        merge_ok = True
        for _ in range(runs):
            arr = list(base_data)
            t0 = time.perf_counter()
            sorted_out = merge_sort(arr)
            merge_times.append((time.perf_counter() - t0) * 1000.0)
            if not is_sorted(sorted_out):
                merge_ok = False
        results.append(
            {
                "algorithm": "Merge Sort",
                "size": n,
                "distribution": distribution,
                "time_ms": round(sum(merge_times) / len(merge_times), 3),
                "theoretical_time": "O(N log N)",
                "auxiliary_space": "O(N)",
                "stable": True,
                "verified_sorted": merge_ok,
            }
        )

        # 3. Quick Sort
        quick_times: list[float] = []
        quick_ok = True
        for _ in range(runs):
            arr = list(base_data)
            t0 = time.perf_counter()
            quick_sort_inplace(arr)
            quick_times.append((time.perf_counter() - t0) * 1000.0)
            if not is_sorted(arr):
                quick_ok = False
        results.append(
            {
                "algorithm": "Quick Sort (3-Way Median-of-3)",
                "size": n,
                "distribution": distribution,
                "time_ms": round(sum(quick_times) / len(quick_times), 3),
                "theoretical_time": "O(N log N) avg / O(N^2) worst",
                "auxiliary_space": "O(log N)",
                "stable": False,
                "verified_sorted": quick_ok,
            }
        )

    return results


def benchmark_searching(
    sizes: Optional[list[int]] = None,
    queries_per_size: int = 200,
) -> list[dict[str, Any]]:
    """Compare Hash Lookup vs Binary Search vs Linear Search on identical keys."""
    if sizes is None:
        sizes = [100, 1000, 10000, 50000]
    rng = random.Random(301)
    results: list[dict[str, Any]] = []

    for n in sizes:
        keys = [f"SLOT-{i:06d}" for i in range(n)]
        targets = [keys[rng.randrange(n)] for _ in range(queries_per_size)]
        # Add some misses too
        targets.extend([f"MISSING-{i:06d}" for i in range(20)])

        hash_idx: HashSlotIndex[str] = HashSlotIndex(id_getter=lambda x: x)
        hash_idx.rebuild(keys)

        # 1. Hash-Based Lookup
        t0 = time.perf_counter()
        hash_hits = 0
        for q in targets:
            res = hash_idx.lookup(q)
            if res.found:
                hash_hits += 1
        hash_ms = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "algorithm": "Hash Table Lookup",
                "size": n,
                "queries": len(targets),
                "total_time_ms": round(hash_ms, 4),
                "avg_query_us": round((hash_ms * 1000.0) / len(targets), 3),
                "theoretical_time": "O(1) expected",
                "auxiliary_space": "O(N)",
                "hits_verified": hash_hits == queries_per_size,
            }
        )

        # 2. Binary Search (keys are already sorted lexicographically)
        t0 = time.perf_counter()
        bin_hits = 0
        bin_comps = 0
        for q in targets:
            res = binary_search(keys, q)
            bin_comps += res.comparisons
            if res.found:
                bin_hits += 1
        bin_ms = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "algorithm": "Binary Search",
                "size": n,
                "queries": len(targets),
                "total_time_ms": round(bin_ms, 4),
                "avg_query_us": round((bin_ms * 1000.0) / len(targets), 3),
                "avg_comparisons": round(bin_comps / len(targets), 1),
                "theoretical_time": "O(log N)",
                "auxiliary_space": "O(1)",
                "hits_verified": bin_hits == queries_per_size,
            }
        )

        # 3. Linear Search
        t0 = time.perf_counter()
        lin_hits = 0
        lin_comps = 0
        for q in targets:
            res = linear_search(keys, q)
            lin_comps += res.comparisons
            if res.found:
                lin_hits += 1
        lin_ms = (time.perf_counter() - t0) * 1000.0
        results.append(
            {
                "algorithm": "Linear Search",
                "size": n,
                "queries": len(targets),
                "total_time_ms": round(lin_ms, 4),
                "avg_query_us": round((lin_ms * 1000.0) / len(targets), 3),
                "avg_comparisons": round(lin_comps / len(targets), 1),
                "theoretical_time": "O(N)",
                "auxiliary_space": "O(1)",
                "hits_verified": lin_hits == queries_per_size,
            }
        )

    return results


def benchmark_recommendation(
    sizes: Optional[list[int]] = None, k: int = 5
) -> list[dict[str, Any]]:
    """Compare Bounded Min-Heap Top-K vs Full Heap Sort recommendation."""
    if sizes is None:
        sizes = [100, 1000, 10000, 50000]
    rng = random.Random(99)
    results: list[dict[str, Any]] = []

    for n in sizes:
        candidates = [
            SlotCandidate(
                slot_id=f"S-{i}",
                slot_code=f"F{(i % 3) + 1}-{i:05d}",
                facility_id="fac-1",
                floor_id=f"floor-{(i % 3) + 1}",
                floor_level=(i % 3) + 1,
                floor_name=f"Floor {(i % 3) + 1}",
                slot_type="STANDARD" if i % 5 != 0 else "EV",
                status="AVAILABLE" if i % 4 != 0 else "OCCUPIED",
                is_covered=(i % 2 == 0),
                has_ev_charger=(i % 5 == 0),
                near_elevator=(i % 7 == 0),
                distance_from_entrance=round(rng.uniform(8.0, 250.0), 2),
                node_id=f"N-{i}",
                x=float(i % 20),
                y=float(i // 20),
                floor_utilization=0.35 + 0.15 * (i % 3),
            )
            for i in range(n)
        ]

        t0 = time.perf_counter()
        topk_res, _, eligible = recommend_slots_topk(
            candidates, k=k, vehicle_type="SEDAN", preference="BALANCED"
        )
        topk_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        full_res = recommend_slots_full_sort(
            candidates, k=k, vehicle_type="SEDAN", preference="BALANCED"
        )
        full_ms = (time.perf_counter() - t0) * 1000.0

        same_top_scores = [r.total_score for r in topk_res] == [
            r.total_score for r in full_res
        ]

        results.append(
            {
                "algorithm": f"Bounded Min-Heap Top-{k}",
                "size": n,
                "eligible_count": eligible,
                "time_ms": round(topk_ms, 3),
                "theoretical_time": "O(N log K)",
                "auxiliary_space": "O(K)",
                "matches_full_sort": same_top_scores,
            }
        )
        results.append(
            {
                "algorithm": f"Full Heap Sort Top-{k}",
                "size": n,
                "eligible_count": eligible,
                "time_ms": round(full_ms, 3),
                "theoretical_time": "O(N log N)",
                "auxiliary_space": "O(N) (scored list)",
                "matches_full_sort": same_top_scores,
            }
        )

    return results


def benchmark_pathfinding(
    graph: Optional[AdjacencyListGraph] = None,
    source_node_id: Optional[str] = None,
    target_node_ids: Optional[list[str]] = None,
) -> list[dict[str, Any]]:
    """Compare A* vs Dijkstra on the facility graph (and a larger synthetic 3D grid)."""
    results: list[dict[str, Any]] = []

    if graph is not None and source_node_id and target_node_ids:
        for tid in target_node_ids:
            a_res = astar_shortest_path(graph, source_node_id, tid)
            d_res = dijkstra_shortest_path(graph, source_node_id, tid)
            results.append(
                {
                    "scenario": f"Facility Graph -> {tid}",
                    "vertices": graph.vertex_count,
                    "edges": graph.edge_count,
                    "astar_time_ms": a_res.execution_time_ms,
                    "dijkstra_time_ms": d_res.execution_time_ms,
                    "astar_nodes_explored": a_res.nodes_explored,
                    "dijkstra_nodes_explored": d_res.nodes_explored,
                    "astar_distance": a_res.total_distance,
                    "dijkstra_distance": d_res.total_distance,
                    "cost_match": a_res.total_distance == d_res.total_distance,
                }
            )

    # Also build a larger synthetic 3-floor 12x12 grid (V=432) to highlight A* pruning
    grid = AdjacencyListGraph(floor_height_meters=4.0)
    rows, cols, floors = 12, 12, 3
    for fl in range(1, floors + 1):
        for r in range(rows):
            for c in range(cols):
                nid = f"G-F{fl}-{r}-{c}"
                grid.add_node(
                    GraphNode(
                        node_id=nid,
                        floor_id=f"gf-{fl}",
                        floor_level=fl,
                        node_type="intersection",
                        label=nid,
                        x=c * 10.0,
                        y=r * 10.0,
                    )
                )
    for fl in range(1, floors + 1):
        for r in range(rows):
            for c in range(cols):
                u = f"G-F{fl}-{r}-{c}"
                if c + 1 < cols:
                    grid.add_edge(u, f"G-F{fl}-{r}-{c + 1}", 10.0, bidirectional=True)
                if r + 1 < rows:
                    grid.add_edge(u, f"G-F{fl}-{r + 1}-{c}", 10.0, bidirectional=True)
        if fl < floors:
            # Ramp at corner (0, cols-1) with weight >= 4.0m
            grid.add_edge(
                f"G-F{fl}-0-{cols - 1}",
                f"G-F{fl + 1}-0-{cols - 1}",
                12.0,
                is_ramp=True,
                bidirectional=True,
            )

    src = "G-F1-0-0"
    dst = f"G-F3-{rows - 1}-{cols - 1}"
    a_grid = astar_shortest_path(grid, src, dst)
    d_grid = dijkstra_shortest_path(grid, src, dst)
    results.append(
        {
            "scenario": "Synthetic 3-Floor Grid (12x12x3)",
            "vertices": grid.vertex_count,
            "edges": grid.edge_count,
            "astar_time_ms": a_grid.execution_time_ms,
            "dijkstra_time_ms": d_grid.execution_time_ms,
            "astar_nodes_explored": a_grid.nodes_explored,
            "dijkstra_nodes_explored": d_grid.nodes_explored,
            "astar_distance": a_grid.total_distance,
            "dijkstra_distance": d_grid.total_distance,
            "cost_match": a_grid.total_distance == d_grid.total_distance,
        }
    )

    return results
