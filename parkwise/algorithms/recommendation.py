"""Intelligent Parking Slot Recommendation & Greedy Floor Load Balancing.

Implements:
1. Greedy Floor Load Balancer:
   - Evaluates F floors in O(F) time using precomputed occupancy stats.
   - Balances travel distance from entrance against current utilization so drivers
     are distributed across floors without absurd detours.
2. Bounded Min-Heap Top-K Slot Recommender:
   - Filters hard constraints (availability, vehicle compatibility, floor rules) in O(N).
   - Scores eligible slots with normalized documented weights in O(N).
   - Maintains best K candidates in a BoundedMinHeap in O(N log K) time, O(K) space.
3. Full-Sort Recommendation Baseline:
   - Uses Heap Sort (O(N log N)) to demonstrate Top-K vs Full-Sort trade-offs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from parkwise.algorithms.data_structures import BoundedMinHeap
from parkwise.algorithms.sorting import heap_sort_inplace

# Vehicle size hierarchy: larger slots can accommodate smaller vehicles if needed,
# while motorcycle slots are dedicated and accessible slots require matching flag
# or general availability rules.
VEHICLE_COMPATIBILITY: dict[str, set[str]] = {
    "SEDAN": {"STANDARD", "LARGE", "COVERED", "EV"},
    "SUV": {"LARGE", "SUV", "COVERED", "EV"},
    "EV": {"EV"},
    "MOTORCYCLE": {"MOTORCYCLE", "STANDARD", "COVERED"},
    "ACCESSIBLE": {"ACCESSIBLE"},
}

VALID_VEHICLE_TYPES = set(VEHICLE_COMPATIBILITY.keys())
VALID_PREFERENCES = {
    "BALANCED",
    "NEAR_ENTRANCE",
    "COVERED",
    "EV_CHARGING",
    "NEAR_ELEVATOR",
    "LOW_CONGESTION",
}


@dataclass(slots=True)
class FloorMetrics:
    floor_id: str
    floor_level: int
    name: str
    total_capacity: int
    occupied_slots: int
    reserved_slots: int
    available_capacity: int
    distance_from_entrance: float
    is_restricted: bool = False

    @property
    def utilization_ratio(self) -> float:
        if self.total_capacity <= 0:
            return 1.0
        return min(
            1.0, (self.occupied_slots + self.reserved_slots) / self.total_capacity
        )


@dataclass(slots=True)
class FloorBalanceDecision:
    floor_id: str
    floor_level: int
    name: str
    available_capacity: int
    utilization_pct: float
    distance_from_entrance: float
    greedy_score: float
    reason: str


@dataclass(slots=True)
class SlotCandidate:
    slot_id: str
    slot_code: str
    facility_id: str
    floor_id: str
    floor_level: int
    floor_name: str
    slot_type: str  # STANDARD, LARGE, EV, ACCESSIBLE, MOTORCYCLE, COVERED
    status: str  # AVAILABLE, OCCUPIED, RESERVED, MAINTENANCE
    is_covered: bool
    has_ev_charger: bool
    near_elevator: bool
    distance_from_entrance: float
    node_id: str
    x: float
    y: float
    floor_utilization: float = 0.0


@dataclass(slots=True)
class ScoredSlot:
    slot: SlotCandidate
    total_score: float  # 0..100 (higher is better)
    distance_score: float
    utilization_score: float
    preference_score: float
    floor_balance_bonus: float


def _is_worse_scored_slot(a: ScoredSlot, b: ScoredSlot) -> bool:
    """Strict weak ordering: returns True iff `a` is strictly worse than `b`.

    Deterministic tie-breaking:
        1. Higher total_score is better.
        2. On equal total_score, smaller distance_from_entrance is better.
        3. On equal distance, lexicographically smaller slot_code is better.
    """
    if a.total_score != b.total_score:
        return a.total_score < b.total_score
    if a.slot.distance_from_entrance != b.slot.distance_from_entrance:
        return a.slot.distance_from_entrance > b.slot.distance_from_entrance
    return a.slot.slot_code > b.slot.slot_code


def balance_floors_greedy(
    floors: list[FloorMetrics],
    distance_weight: float = 0.45,
    utilization_weight: float = 0.55,
) -> list[FloorBalanceDecision]:
    """Rank floors greedily in O(F) time (+ O(F log F) for small F floor display).

    Greedy Decision Rule:
        Each floor with available_capacity > 0 and not restricted receives a
        normalized score:
            score = utilization_weight * (1 - utilization_ratio)
                  + distance_weight * (1 - distance / max_distance)
        Note: To prevent routing to a far empty floor when a close floor has
        adequate capacity (<85% full), distance receives substantial weight (0.45),
        while congested floors (>=85% full) receive an explicit congestion penalty.

    Limitation:
        Greedy per-request selection optimizes immediate balance without global
        future-arrival lookahead.
    """
    eligible = [
        f for f in floors if not f.is_restricted and f.available_capacity > 0
    ]
    if not eligible:
        return []

    max_dist = max((f.distance_from_entrance for f in eligible), default=1.0)
    if max_dist <= 0:
        max_dist = 1.0

    decisions: list[FloorBalanceDecision] = []
    for f in eligible:
        util = f.utilization_ratio
        norm_dist = min(f.distance_from_entrance / max_dist, 1.0)
        congestion_penalty = 0.20 if util >= 0.85 else 0.0
        raw_score = (
            utilization_weight * (1.0 - util)
            + distance_weight * (1.0 - norm_dist)
            - congestion_penalty
        )
        score = round(max(0.0, raw_score) * 100.0, 2)
        if util < 0.5:
            reason = f"Low congestion ({util * 100:.0f}% used) & {f.distance_from_entrance:.0f}m from gate"
        elif util < 0.85:
            reason = f"Balanced capacity ({f.available_capacity} free) at {f.distance_from_entrance:.0f}m"
        else:
            reason = f"High occupancy ({util * 100:.0f}% used); penalized to distribute load"
        decisions.append(
            FloorBalanceDecision(
                floor_id=f.floor_id,
                floor_level=f.floor_level,
                name=f.name,
                available_capacity=f.available_capacity,
                utilization_pct=round(util * 100.0, 1),
                distance_from_entrance=f.distance_from_entrance,
                greedy_score=score,
                reason=reason,
            )
        )

    heap_sort_inplace(decisions, key=lambda d: d.greedy_score, reverse=True)
    return decisions


def is_slot_compatible(
    slot: SlotCandidate,
    vehicle_type: str,
    restricted_floor_ids: Optional[set[str]] = None,
) -> bool:
    """Enforce hard constraints: availability, floor access, and vehicle compatibility."""
    if slot.status != "AVAILABLE":
        return False
    if restricted_floor_ids and slot.floor_id in restricted_floor_ids:
        return False
    vtype = vehicle_type.upper()
    if vtype not in VEHICLE_COMPATIBILITY:
        return False
    allowed_slot_types = VEHICLE_COMPATIBILITY[vtype]
    if slot.slot_type.upper() in allowed_slot_types:
        return True
    # Also allow EV vehicles in EV-equipped slots regardless of label
    if vtype == "EV" and slot.has_ev_charger:
        return True
    return False


def compute_slot_score(
    slot: SlotCandidate,
    max_distance: float,
    preference: str,
    vehicle_type: str,
    target_floor_id: Optional[str] = None,
) -> ScoredSlot:
    """Compute normalized suitability score in [0, 100].

    Weights:
        - Distance from entrance: 0.45 (or 0.60 if preference == NEAR_ENTRANCE)
        - Floor utilization balance: 0.25 (or 0.40 if preference == LOW_CONGESTION)
        - User preference & feature match: 0.30
    """
    pref = preference.upper() if preference else "BALANCED"
    if pref not in VALID_PREFERENCES:
        pref = "BALANCED"

    w_dist = 0.45
    w_util = 0.25
    w_pref = 0.30
    if pref == "NEAR_ENTRANCE":
        w_dist, w_util, w_pref = 0.60, 0.20, 0.20
    elif pref == "LOW_CONGESTION":
        w_dist, w_util, w_pref = 0.30, 0.50, 0.20

    denom = max_distance if max_distance > 0 else 1.0
    dist_score = max(0.0, 1.0 - min(slot.distance_from_entrance / denom, 1.0))
    util_score = max(0.0, 1.0 - min(max(slot.floor_utilization, 0.0), 1.0))

    # Preference matching sub-score in [0, 1]
    pref_match = 0.5
    if pref == "COVERED":
        pref_match = 1.0 if slot.is_covered else 0.15
    elif pref == "EV_CHARGING":
        pref_match = 1.0 if slot.has_ev_charger else 0.10
    elif pref == "NEAR_ELEVATOR":
        pref_match = 1.0 if slot.near_elevator else 0.25
    elif pref == "NEAR_ENTRANCE":
        pref_match = dist_score
    elif pref == "LOW_CONGESTION":
        pref_match = util_score
    else:  # BALANCED
        bonus = 0.0
        if slot.is_covered:
            bonus += 0.2
        if slot.near_elevator:
            bonus += 0.2
        if vehicle_type.upper() == "EV" and slot.has_ev_charger:
            bonus += 0.3
        pref_match = min(1.0, 0.45 + bonus)

    floor_bonus = 0.05 if (target_floor_id and slot.floor_id == target_floor_id) else 0.0
    combined = (
        w_dist * dist_score
        + w_util * util_score
        + w_pref * pref_match
        + floor_bonus
    )
    total = round(min(1.0, combined) * 100.0, 2)

    return ScoredSlot(
        slot=slot,
        total_score=total,
        distance_score=round(dist_score * 100.0, 1),
        utilization_score=round(util_score * 100.0, 1),
        preference_score=round(pref_match * 100.0, 1),
        floor_balance_bonus=round(floor_bonus * 100.0, 1),
    )


def recommend_slots_topk(
    slots: list[SlotCandidate],
    k: int = 5,
    vehicle_type: str = "SEDAN",
    preference: str = "BALANCED",
    floors: Optional[list[FloorMetrics]] = None,
    restricted_floor_ids: Optional[set[str]] = None,
) -> tuple[list[ScoredSlot], Optional[FloorBalanceDecision], int]:
    """Recommend Top-K slots using a Bounded Min-Heap.

    Returns:
        (top_k_slots, greedy_top_floor, eligible_count)

    Complexity:
        - Floor load balancing: O(F)
        - Hard-constraint filtering + max distance scan: O(N)
        - Scoring + Bounded Min-Heap Top-K selection: O(N log K)
        - Auxiliary Space: O(K) for heap (plus O(N) if filtered list materialized,
          or O(K) by streaming directly after max-distance pass).
    """
    if k <= 0 or not slots:
        return [], None, 0

    vtype = vehicle_type.upper()
    if vtype not in VALID_VEHICLE_TYPES:
        raise ValueError(f"Invalid vehicle type: {vehicle_type}")

    top_floor: Optional[FloorBalanceDecision] = None
    if floors:
        floor_decisions = balance_floors_greedy(floors)
        if floor_decisions:
            top_floor = floor_decisions[0]

    # Pass 1: O(N) scan for max distance among eligible candidates (O(1) extra space)
    eligible_count = 0
    max_dist = 1.0
    for s in slots:
        if is_slot_compatible(s, vtype, restricted_floor_ids):
            eligible_count += 1
            if s.distance_from_entrance > max_dist:
                max_dist = s.distance_from_entrance

    if eligible_count == 0:
        return [], top_floor, 0

    # Pass 2: Stream scoring directly into BoundedMinHeap -> O(N log K) time, O(K) space
    heap: BoundedMinHeap[ScoredSlot] = BoundedMinHeap(
        capacity=k, is_worse=_is_worse_scored_slot
    )
    target_floor_id = top_floor.floor_id if top_floor else None
    for s in slots:
        if not is_slot_compatible(s, vtype, restricted_floor_ids):
            continue
        scored = compute_slot_score(
            slot=s,
            max_distance=max_dist,
            preference=preference,
            vehicle_type=vtype,
            target_floor_id=target_floor_id,
        )
        heap.offer(scored)

    return heap.extract_best_first(), top_floor, eligible_count


def recommend_slots_full_sort(
    slots: list[SlotCandidate],
    k: int = 5,
    vehicle_type: str = "SEDAN",
    preference: str = "BALANCED",
    restricted_floor_ids: Optional[set[str]] = None,
) -> list[ScoredSlot]:
    """Full-Sort baseline (O(N log N) via Heap Sort) for DAA benchmarking comparison."""
    if k <= 0 or not slots:
        return []
    vtype = vehicle_type.upper()
    eligible = [s for s in slots if is_slot_compatible(s, vtype, restricted_floor_ids)]
    if not eligible:
        return []
    max_dist = max((s.distance_from_entrance for s in eligible), default=1.0) or 1.0
    scored = [
        compute_slot_score(s, max_dist, preference, vtype) for s in eligible
    ]
    heap_sort_inplace(
        scored,
        key=lambda x: (x.total_score, -x.slot.distance_from_entrance),
        reverse=True,
    )
    return scored[:k]
