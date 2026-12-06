"""CLI Benchmark Runner for ParkWise (CSC301 DAA)."""

from __future__ import annotations

from parkwise.algorithms.benchmarks import (
    benchmark_pathfinding,
    benchmark_recommendation,
    benchmark_searching,
    benchmark_sorting,
)
from parkwise.db.database import Database
from parkwise.db.seed import seed_database
from parkwise.services.parking_service import ParkingService


def main() -> None:
    db = Database()
    seed_database(db)
    svc = ParkingService(db)

    print("=== 1. SORTING BENCHMARK (Random, 100..50,000) ===")
    for row in benchmark_sorting(sizes=[100, 1000, 10000, 50000], distribution="random", repeats=2):
        print(
            f"{row['algorithm']:32s} | N={row['size']:5d} | {row['time_ms']:8.3f} ms | "
            f"{row['theoretical_time']:28s} | space={row['auxiliary_space']:7s} | sorted={row['verified_sorted']}"
        )

    print("\n=== 2. SEARCHING BENCHMARK (170 queries per size) ===")
    for row in benchmark_searching(sizes=[100, 1000, 10000, 50000], queries_per_size=150):
        print(
            f"{row['algorithm']:20s} | N={row['size']:5d} | total={row['total_time_ms']:8.4f} ms | "
            f"avg={row['avg_query_us']:8.3f} us | {row['theoretical_time']:15s} | ok={row['hits_verified']}"
        )

    print("\n=== 3. RECOMMENDATION: BOUNDED MIN-HEAP TOP-5 vs FULL HEAP SORT ===")
    for row in benchmark_recommendation(sizes=[100, 1000, 10000, 50000], k=5):
        print(
            f"{row['algorithm']:26s} | N={row['size']:5d} | {row['time_ms']:8.3f} ms | "
            f"{row['theoretical_time']:12s} | space={row['auxiliary_space']:18s} | match={row['matches_full_sort']}"
        )

    print("\n=== 4. PATHFINDING: A* vs DIJKSTRA ===")
    graph = svc.facility_graphs.get("fac-cui-central")
    for row in benchmark_pathfinding(
        graph=graph,
        source_node_id="cui-f1-gate-main",
        target_node_ids=["cui-f1-s-a04", "cui-f2-s-b08", "cui-f3-s-a10"],
    ):
        print(
            f"{row['scenario']:35s} | V={row['vertices']:3d} E={row['edges']:3d} | "
            f"A*={row['astar_nodes_explored']:3d} nodes ({row['astar_time_ms']:.4f} ms) | "
            f"Dijkstra={row['dijkstra_nodes_explored']:3d} nodes ({row['dijkstra_time_ms']:.4f} ms) | "
            f"dist={row['astar_distance']}m | match={row['cost_match']}"
        )


if __name__ == "__main__":
    main()
