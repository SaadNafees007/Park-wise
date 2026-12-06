"""Comprehensive unit and edge-case tests for ParkWise Core Algorithms."""

from __future__ import annotations

import random

import pytest

from parkwise.algorithms.data_structures import (
    AdjacencyListGraph,
    BinaryMinHeap,
    BoundedMinHeap,
    ChainingHashTable,
    GraphNode,
)
from parkwise.algorithms.pathfinding import astar_shortest_path, dijkstra_shortest_path
from parkwise.algorithms.prediction import AvailabilityPredictor
from parkwise.algorithms.recommendation import (
    FloorMetrics,
    SlotCandidate,
    balance_floors_greedy,
    recommend_slots_full_sort,
    recommend_slots_topk,
)
from parkwise.algorithms.searching import HashSlotIndex, binary_search, linear_search
from parkwise.algorithms.sorting import (
    heap_sort,
    heap_sort_inplace,
    is_sorted,
    merge_sort,
    quick_sort,
    quick_sort_inplace,
)


def _make_slot(
    slot_id: str,
    slot_code: str,
    floor_id: str = "f1",
    floor_level: int = 1,
    slot_type: str = "STANDARD",
    status: str = "AVAILABLE",
    distance: float = 20.0,
    is_covered: bool = False,
    has_ev: bool = False,
    near_elev: bool = False,
    floor_util: float = 0.4,
) -> SlotCandidate:
    return SlotCandidate(
        slot_id=slot_id,
        slot_code=slot_code,
        facility_id="fac-1",
        floor_id=floor_id,
        floor_level=floor_level,
        floor_name=f"Floor {floor_level}",
        slot_type=slot_type,
        status=status,
        is_covered=is_covered,
        has_ev_charger=has_ev,
        near_elevator=near_elev,
        distance_from_entrance=distance,
        node_id=f"N-{slot_id}",
        x=distance,
        y=0.0,
        floor_utilization=floor_util,
    )


def test_binary_min_heap_construction_and_order():
    items = [42, 7, 19, 3, 99, 7, 1, 25]
    heap = BinaryMinHeap(items=items)
    extracted = [heap.pop() for _ in range(len(items))]
    assert extracted == sorted(items)
    with pytest.raises(IndexError):
        heap.pop()


def test_bounded_min_heap_topk_and_tie_breaking():
    # Retain largest 3 numbers
    bh: BoundedMinHeap[int] = BoundedMinHeap(capacity=3, is_worse=lambda a, b: a < b)
    for x in [10, 50, 20, 90, 30, 70, 50]:
        bh.offer(x)
    assert bh.extract_best_first() == [90, 70, 50]

    # Edge case: K = 0
    bh_zero: BoundedMinHeap[int] = BoundedMinHeap(capacity=0, is_worse=lambda a, b: a < b)
    bh_zero.offer(10)
    assert bh_zero.extract_best_first() == []


@pytest.mark.parametrize(
    "data",
    [
        [],
        [5],
        [3, 1, 2],
        list(range(200)),
        list(range(200, 0, -1)),
        [7, 2, 7, 1, 7, 3, 2, 1, 9, 7],
        [random.Random(301).randint(0, 500) for _ in range(1000)],
    ],
)
def test_sorting_algorithms_correctness(data: list[int]):
    expected_asc = sorted(data)
    expected_desc = sorted(data, reverse=True)

    arr_h = list(data)
    heap_sort_inplace(arr_h)
    assert arr_h == expected_asc
    assert is_sorted(arr_h)
    assert heap_sort(data, reverse=True) == expected_desc

    assert merge_sort(data) == expected_asc
    assert merge_sort(data, reverse=True) == expected_desc

    arr_q = list(data)
    quick_sort_inplace(arr_q)
    assert arr_q == expected_asc
    assert quick_sort(data, reverse=True) == expected_desc


def test_merge_sort_stability():
    items = [("a", 2), ("b", 1), ("c", 2), ("d", 1), ("e", 2)]
    res = merge_sort(items, key=lambda x: x[1])
    assert res == [("b", 1), ("d", 1), ("a", 2), ("c", 2), ("e", 2)]


def test_searching_algorithms_and_hash_table():
    ht: ChainingHashTable[str] = ChainingHashTable(initial_capacity=16)
    for i in range(100):
        ht.put(f"KEY-{i:03d}", f"VAL-{i:03d}")
    assert len(ht) == 100
    assert ht.get("KEY-042") == "VAL-042"
    assert ht.get("MISSING") is None
    assert ht.remove("KEY-042") is True
    assert ht.remove("KEY-042") is False
    assert ht.get("KEY-042") is None

    slots = [_make_slot(f"S{i}", f"F1-{i:03d}", distance=float(i * 5)) for i in range(50)]
    idx: HashSlotIndex[SlotCandidate] = HashSlotIndex(id_getter=lambda s: s.slot_id)
    idx.rebuild(slots)
    assert idx.lookup("S25").found is True
    assert idx.lookup("S25").item.slot_code == "F1-025"  # type: ignore[union-attr]
    assert idx.lookup("NOPE").found is False

    bs_hit = binary_search(slots, "F1-031", key=lambda s: s.slot_code)
    assert bs_hit.found is True and bs_hit.index == 31
    assert binary_search(slots, "F1-999", key=lambda s: s.slot_code).found is False

    ls_hit = linear_search(slots, "F1-031", key=lambda s: s.slot_code)
    assert ls_hit.found is True and ls_hit.index == 31
    assert linear_search(slots, "F1-999", key=lambda s: s.slot_code).found is False


def test_recommendation_edge_cases():
    # 1. Empty parking facility
    res, floor_dec, eligible = recommend_slots_topk([], k=5)
    assert res == [] and floor_dec is None and eligible == 0

    # 2. No available parking slots
    occupied = [_make_slot("1", "F1-01", status="OCCUPIED"), _make_slot("2", "F1-02", status="RESERVED")]
    res, _, eligible = recommend_slots_topk(occupied, k=5)
    assert res == [] and eligible == 0

    # 3. One available slot
    one = occupied + [_make_slot("3", "F1-03", status="AVAILABLE", distance=15.0)]
    res, _, eligible = recommend_slots_topk(one, k=5)
    assert len(res) == 1 and res[0].slot.slot_id == "3" and eligible == 1

    # 4. Duplicate distances & 8. Equal recommendation scores (deterministic tie-break)
    ties = [
        _make_slot("sC", "F1-C", distance=20.0),
        _make_slot("sA", "F1-A", distance=20.0),
        _make_slot("sB", "F1-B", distance=20.0),
    ]
    res, _, _ = recommend_slots_topk(ties, k=2)
    assert [r.slot.slot_code for r in res] == ["F1-A", "F1-B"]

    # 12. Invalid vehicle type raises ValueError; invalid preference safely falls back to BALANCED
    with pytest.raises(ValueError):
        recommend_slots_topk(ties, k=2, vehicle_type="SPACESHIP")
    res_pref, _, _ = recommend_slots_topk(ties, k=2, vehicle_type="SEDAN", preference="UNKNOWN_PREF")
    assert len(res_pref) == 2

    # Hard constraint check: EV requires EV slot even if standard is closer
    mixed = [
        _make_slot("1", "F1-01", slot_type="STANDARD", distance=5.0),
        _make_slot("2", "F1-02", slot_type="EV", has_ev=True, distance=50.0),
    ]
    res_ev, _, _ = recommend_slots_topk(mixed, k=5, vehicle_type="EV")
    assert len(res_ev) == 1 and res_ev[0].slot.slot_id == "2"

    # Top-K matches Full Sort scores
    pool = [_make_slot(f"s{i}", f"F1-{i:03d}", distance=float((i * 17) % 120)) for i in range(60)]
    topk, _, _ = recommend_slots_topk(pool, k=5)
    full = recommend_slots_full_sort(pool, k=5)
    assert [x.total_score for x in topk] == [x.total_score for x in full]


def test_greedy_floor_load_balancing_and_full_floors():
    # 9. Fully occupied floors are skipped; close floor with moderate load beats distant empty floor
    floors = [
        FloorMetrics("f1", 1, "Floor 1", 40, 40, 0, 0, 10.0),  # Full
        FloorMetrics("f2", 2, "Floor 2", 40, 20, 0, 20, 35.0),  # 50% used, closer
        FloorMetrics("f3", 3, "Floor 3", 40, 18, 0, 22, 120.0),  # 45% used, much farther
    ]
    decisions = balance_floors_greedy(floors)
    assert [d.floor_id for d in decisions] == ["f2", "f3"]

    # All floors full
    all_full = [FloorMetrics("f1", 1, "Floor 1", 20, 18, 2, 0, 10.0)]
    assert balance_floors_greedy(all_full) == []


def test_astar_and_dijkstra_multifloor_and_disconnected():
    g = AdjacencyListGraph(floor_height_meters=4.0)
    # Floor 1: Gate(0,0) -> J1(20,0) -> Ramp1(40,0)
    # Floor 2: Ramp2(40,0) -> J2(40,20) -> Slot(10,20)
    # Disconnected node: Island(100, 100)
    g.add_node(GraphNode("gate", "f1", 1, "entrance", "Main Gate", 0.0, 0.0))
    g.add_node(GraphNode("j1", "f1", 1, "intersection", "Aisle A", 20.0, 0.0))
    g.add_node(GraphNode("r1", "f1", 1, "ramp", "Ramp F1", 40.0, 0.0))
    g.add_node(GraphNode("r2", "f2", 2, "ramp", "Ramp F2", 40.0, 0.0))
    g.add_node(GraphNode("j2", "f2", 2, "turn", "Aisle B", 40.0, 20.0))
    g.add_node(GraphNode("s1", "f2", 2, "slot", "F2-B01", 10.0, 20.0, slot_id="slot-b01"))
    g.add_node(GraphNode("island", "f2", 2, "slot", "Disconnected", 100.0, 100.0))

    g.add_edge("gate", "j1", 20.0, bidirectional=True)
    g.add_edge("j1", "r1", 20.0, bidirectional=True)
    g.add_edge("r1", "r2", 14.0, is_ramp=True, bidirectional=True)  # >= 4.0m floor height
    g.add_edge("r2", "j2", 20.0, bidirectional=True)
    g.add_edge("j2", "s1", 30.0, bidirectional=True)

    a_res = astar_shortest_path(g, "gate", "s1")
    d_res = dijkstra_shortest_path(g, "gate", "s1")

    assert a_res.reachable is True and d_res.reachable is True
    assert a_res.total_distance == 104.0
    assert d_res.total_distance == 104.0
    assert a_res.path_node_ids == ["gate", "j1", "r1", "r2", "j2", "s1"]
    assert len(a_res.directions) == 5
    assert any(step.is_ramp for step in a_res.directions)

    # 6. Disconnected graph & 7. Unreachable destination
    a_unreach = astar_shortest_path(g, "gate", "island")
    d_unreach = dijkstra_shortest_path(g, "gate", "island")
    assert a_unreach.reachable is False and d_unreach.reachable is False
    assert a_unreach.total_distance is None and a_unreach.path_node_ids == []


def test_availability_prediction_o1_and_missing_history():
    pred = AvailabilityPredictor(ewma_alpha=0.4)

    # 11. Missing historical data
    empty_p = pred.predict("fac-1", "f1", day_of_week=2, hour_bucket=14, total_capacity=50, current_occupied=10)
    assert empty_p.reliability_label == "No History"
    assert empty_p.is_prediction is True
    assert empty_p.predicted_available_slots == 40

    # Record 25 observations for Monday 10:00 -> High reliability
    for occ in [30, 32, 35, 34, 36] * 5:
        pred.record_observation("fac-1", "f1", day_of_week=0, hour_bucket=10, occupied_count=occ, total_capacity=50)

    p = pred.predict("fac-1", "f1", day_of_week=0, hour_bucket=10, total_capacity=50)
    assert p.sample_count == 25
    assert p.reliability_label == "High"
    assert 0 <= p.predicted_available_slots <= 50
    assert p.is_prediction is True
