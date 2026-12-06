"""Core Parking Business Logic orchestrating SQLite and ParkWise DAA Engine."""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from parkwise.algorithms.data_structures import AdjacencyListGraph, GraphNode
from parkwise.algorithms.pathfinding import astar_shortest_path, dijkstra_shortest_path
from parkwise.algorithms.prediction import AvailabilityPredictor, BucketAggregate
from parkwise.algorithms.recommendation import (
    VALID_PREFERENCES,
    VALID_VEHICLE_TYPES,
    FloorMetrics,
    SlotCandidate,
    balance_floors_greedy,
    is_slot_compatible,
    recommend_slots_topk,
)
from parkwise.algorithms.searching import HashSlotIndex, binary_search, linear_search
from parkwise.algorithms.sorting import heap_sort_inplace, merge_sort
from parkwise.db.database import Database


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


class ConflictError(Exception):
    """Raised when a reservation conflicts with an existing booking or invalid state."""


class NotFoundError(Exception):
    """Raised when a requested resource does not exist."""


class ValidationError(Exception):
    """Raised on invalid domain inputs."""


class ParkingService:
    """Thread-safe service synchronizing SQLite with in-memory Hash Index, Graphs, and Predictor."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.RLock()
        self.slot_id_index: HashSlotIndex[SlotCandidate] = HashSlotIndex(
            id_getter=lambda s: s.slot_id
        )
        self.slot_code_index: HashSlotIndex[SlotCandidate] = HashSlotIndex(
            id_getter=lambda s: s.slot_code
        )
        self.facility_graphs: dict[str, AdjacencyListGraph] = {}
        self.predictor = AvailabilityPredictor(ewma_alpha=0.35)
        self.refresh_in_memory_structures()

    def refresh_in_memory_structures(self) -> None:
        """Load Hash Indexes, Adjacency List Graphs, and O(1) Prediction Aggregates from SQLite."""
        with self._lock:
            conn = self.db.connect()
            try:
                # 1. Load slots into Hash Indexes
                slot_rows = conn.execute(
                    """SELECT s.*, f.floor_level, f.name AS floor_name, f.total_capacity
                       FROM parking_slots s
                       JOIN floors f ON s.floor_id = f.id"""
                ).fetchall()
                floor_util_map = self._compute_floor_utilization_map(conn)
                candidates = [
                    self._row_to_slot_candidate(r, floor_util_map.get(r["floor_id"], 0.0))
                    for r in slot_rows
                ]
                self.slot_id_index.rebuild(candidates)
                self.slot_code_index.rebuild(candidates)

                # 2. Load facility navigation graphs (Adjacency List)
                self.facility_graphs.clear()
                fac_rows = conn.execute("SELECT id FROM parking_facilities").fetchall()
                for frow in fac_rows:
                    fid = frow["id"]
                    graph = AdjacencyListGraph(floor_height_meters=4.0)
                    node_rows = conn.execute(
                        "SELECT * FROM navigation_nodes WHERE facility_id = ?", (fid,)
                    ).fetchall()
                    for nr in node_rows:
                        graph.add_node(
                            GraphNode(
                                node_id=nr["id"],
                                floor_id=nr["floor_id"],
                                floor_level=nr["floor_level"],
                                node_type=nr["node_type"],
                                label=nr["label"],
                                x=nr["x"],
                                y=nr["y"],
                                slot_id=nr["slot_id"],
                            )
                        )
                    edge_rows = conn.execute(
                        "SELECT * FROM navigation_edges WHERE facility_id = ?", (fid,)
                    ).fetchall()
                    for er in edge_rows:
                        if graph.get_node(er["from_node_id"]) and graph.get_node(er["to_node_id"]):
                            graph.add_edge(
                                from_node_id=er["from_node_id"],
                                to_node_id=er["to_node_id"],
                                weight=er["weight"],
                                instruction=er["instruction"],
                                is_ramp=bool(er["is_ramp"]),
                                bidirectional=False,
                            )
                    self.facility_graphs[fid] = graph

                # 3. Load O(1) occupancy prediction aggregates
                self.predictor.clear()
                agg_rows = conn.execute("SELECT * FROM occupancy_aggregates").fetchall()
                for ar in agg_rows:
                    self.predictor.load_aggregate(
                        BucketAggregate(
                            key=ar["bucket_key"],
                            facility_id=ar["facility_id"],
                            floor_id=ar["floor_id"],
                            day_of_week=ar["day_of_week"],
                            hour_bucket=ar["hour_bucket"],
                            sample_count=ar["sample_count"],
                            occupancy_rate_sum=ar["occupancy_rate_sum"],
                            ewma_rate=ar["ewma_rate"],
                            last_observed_rate=ar["last_observed_rate"],
                        )
                    )
            finally:
                conn.close()

    @staticmethod
    def _compute_floor_utilization_map(conn: sqlite3.Connection) -> dict[str, float]:
        rows = conn.execute(
            """SELECT floor_id,
                      COUNT(*) AS total,
                      SUM(CASE WHEN status IN ('OCCUPIED', 'RESERVED') THEN 1 ELSE 0 END) AS busy
               FROM parking_slots
               GROUP BY floor_id"""
        ).fetchall()
        out: dict[str, float] = {}
        for r in rows:
            total = r["total"] or 1
            out[r["floor_id"]] = (r["busy"] or 0) / total
        return out

    @staticmethod
    def _row_to_slot_candidate(row: sqlite3.Row, floor_util: float) -> SlotCandidate:
        return SlotCandidate(
            slot_id=row["id"],
            slot_code=row["slot_code"],
            facility_id=row["facility_id"],
            floor_id=row["floor_id"],
            floor_level=row["floor_level"],
            floor_name=row["floor_name"],
            slot_type=row["slot_type"],
            status=row["status"],
            is_covered=bool(row["is_covered"]),
            has_ev_charger=bool(row["has_ev_charger"]),
            near_elevator=bool(row["near_elevator"]),
            distance_from_entrance=float(row["distance_from_entrance"]),
            node_id=row["node_id"],
            x=float(row["x"]),
            y=float(row["y"]),
            floor_utilization=floor_util,
        )

    def _get_floor_metrics(
        self, conn: sqlite3.Connection, facility_id: str
    ) -> list[FloorMetrics]:
        rows = conn.execute(
            """SELECT f.*,
                      COUNT(s.id) AS actual_total,
                      SUM(CASE WHEN s.status = 'OCCUPIED' THEN 1 ELSE 0 END) AS occ_cnt,
                      SUM(CASE WHEN s.status = 'RESERVED' THEN 1 ELSE 0 END) AS res_cnt,
                      SUM(CASE WHEN s.status = 'AVAILABLE' THEN 1 ELSE 0 END) AS avail_cnt
               FROM floors f
               LEFT JOIN parking_slots s ON s.floor_id = f.id
               WHERE f.facility_id = ?
               GROUP BY f.id
               ORDER BY f.floor_level ASC""",
            (facility_id,),
        ).fetchall()
        return [
            FloorMetrics(
                floor_id=r["id"],
                floor_level=r["floor_level"],
                name=r["name"],
                total_capacity=r["actual_total"] or r["total_capacity"] or 0,
                occupied_slots=r["occ_cnt"] or 0,
                reserved_slots=r["res_cnt"] or 0,
                available_capacity=r["avail_cnt"] or 0,
                distance_from_entrance=float(r["distance_from_entrance"]),
                is_restricted=bool(r["is_restricted"]),
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Facilities, Floors, and Slots
    # ------------------------------------------------------------------
    def list_facilities(self) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """SELECT pf.*,
                          COUNT(s.id) AS total_slots,
                          SUM(CASE WHEN s.status = 'AVAILABLE' THEN 1 ELSE 0 END) AS available_slots,
                          SUM(CASE WHEN s.status = 'OCCUPIED' THEN 1 ELSE 0 END) AS occupied_slots,
                          SUM(CASE WHEN s.status = 'RESERVED' THEN 1 ELSE 0 END) AS reserved_slots
                   FROM parking_facilities pf
                   LEFT JOIN parking_slots s ON s.facility_id = pf.id
                   GROUP BY pf.id
                   ORDER BY pf.name ASC"""
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "code": r["code"],
                    "name": r["name"],
                    "address": r["address"],
                    "total_floors": r["total_floors"],
                    "entrance_node_id": r["entrance_node_id"],
                    "description": r["description"],
                    "total_slots": r["total_slots"] or 0,
                    "available_slots": r["available_slots"] or 0,
                    "occupied_slots": r["occupied_slots"] or 0,
                    "reserved_slots": r["reserved_slots"] or 0,
                }
                for r in rows
            ]
        finally:
            conn.close()

    def get_facility_details(self, facility_id: str) -> dict[str, Any]:
        conn = self.db.connect()
        try:
            fac = conn.execute(
                "SELECT * FROM parking_facilities WHERE id = ?", (facility_id,)
            ).fetchone()
            if not fac:
                raise NotFoundError("Parking facility not found")
            floors = self._get_floor_metrics(conn, facility_id)
            balance = balance_floors_greedy(floors)
            balance_by_id = {b.floor_id: b for b in balance}

            now = _now_utc()
            floor_list = []
            for f in floors:
                pred = self.predictor.predict(
                    facility_id=facility_id,
                    floor_id=f.floor_id,
                    day_of_week=now.weekday(),
                    hour_bucket=(now.hour + 1) % 24,
                    total_capacity=f.total_capacity,
                    current_occupied=f.occupied_slots + f.reserved_slots,
                )
                b = balance_by_id.get(f.floor_id)
                floor_list.append(
                    {
                        "id": f.floor_id,
                        "floor_level": f.floor_level,
                        "name": f.name,
                        "total_capacity": f.total_capacity,
                        "occupied_slots": f.occupied_slots,
                        "reserved_slots": f.reserved_slots,
                        "available_capacity": f.available_capacity,
                        "utilization_pct": round(f.utilization_ratio * 100.0, 1),
                        "distance_from_entrance": f.distance_from_entrance,
                        "is_restricted": f.is_restricted,
                        "greedy_score": b.greedy_score if b else 0.0,
                        "greedy_reason": b.reason if b else "Floor restricted or full",
                        "next_hour_prediction": {
                            "predicted_available_slots": pred.predicted_available_slots,
                            "predicted_occupancy_pct": pred.predicted_occupancy_pct,
                            "reliability": pred.reliability_label,
                            "sample_count": pred.sample_count,
                        },
                    }
                )

            entrances = conn.execute(
                """SELECT id, label, floor_id, floor_level, x, y
                   FROM navigation_nodes
                   WHERE facility_id = ? AND node_type = 'entrance'""",
                (facility_id,),
            ).fetchall()

            return {
                "id": fac["id"],
                "code": fac["code"],
                "name": fac["name"],
                "address": fac["address"],
                "total_floors": fac["total_floors"],
                "entrance_node_id": fac["entrance_node_id"],
                "description": fac["description"],
                "entrances": [dict(e) for e in entrances],
                "floors": floor_list,
            }
        finally:
            conn.close()

    def get_slots(
        self,
        facility_id: str,
        floor_id: Optional[str] = None,
        sort_by: str = "slot_code",
        sort_algo: str = "heap",
    ) -> dict[str, Any]:
        conn = self.db.connect()
        try:
            query = """SELECT s.*, f.floor_level, f.name AS floor_name
                       FROM parking_slots s
                       JOIN floors f ON s.floor_id = f.id
                       WHERE s.facility_id = ?"""
            params: list[Any] = [facility_id]
            if floor_id:
                query += " AND s.floor_id = ?"
                params.append(floor_id)
            rows = conn.execute(query, params).fetchall()
            util_map = self._compute_floor_utilization_map(conn)
            slots = [
                {
                    "id": r["id"],
                    "slot_code": r["slot_code"],
                    "facility_id": r["facility_id"],
                    "floor_id": r["floor_id"],
                    "floor_level": r["floor_level"],
                    "floor_name": r["floor_name"],
                    "slot_type": r["slot_type"],
                    "status": r["status"],
                    "is_covered": bool(r["is_covered"]),
                    "has_ev_charger": bool(r["has_ev_charger"]),
                    "near_elevator": bool(r["near_elevator"]),
                    "distance_from_entrance": float(r["distance_from_entrance"]),
                    "node_id": r["node_id"],
                    "x": float(r["x"]),
                    "y": float(r["y"]),
                    "floor_utilization_pct": round(util_map.get(r["floor_id"], 0.0) * 100.0, 1),
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

            key_fn = (
                (lambda s: s["distance_from_entrance"])
                if sort_by == "distance"
                else (lambda s: s["slot_code"])
            )
            t0 = time.perf_counter()
            if sort_algo == "merge":
                slots = merge_sort(slots, key=key_fn)
                algo_name = "Merge Sort (O(N log N), O(N) space)"
            else:
                heap_sort_inplace(slots, key=key_fn)
                algo_name = "Heap Sort (O(N log N), O(1) space)"
            sort_ms = round((time.perf_counter() - t0) * 1000.0, 4)

            nodes = []
            if floor_id:
                nrows = conn.execute(
                    "SELECT * FROM navigation_nodes WHERE facility_id = ? AND floor_id = ?",
                    (facility_id, floor_id),
                ).fetchall()
                nodes = [dict(n) for n in nrows]

            return {
                "slots": slots,
                "nodes": nodes,
                "sort_algorithm": algo_name,
                "sort_time_ms": sort_ms,
                "count": len(slots),
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Slot Recommendation (Bounded Min-Heap + Greedy Floor Balancing)
    # ------------------------------------------------------------------
    def recommend(
        self,
        facility_id: str,
        vehicle_type: str = "SEDAN",
        preference: str = "BALANCED",
        k: int = 5,
        entrance_node_id: Optional[str] = None,
    ) -> dict[str, Any]:
        vtype = vehicle_type.upper()
        if vtype not in VALID_VEHICLE_TYPES:
            raise ValidationError(f"Unsupported vehicle type: {vehicle_type}")
        pref = preference.upper()
        if pref not in VALID_PREFERENCES:
            pref = "BALANCED"

        conn = self.db.connect()
        try:
            fac = conn.execute(
                "SELECT * FROM parking_facilities WHERE id = ?", (facility_id,)
            ).fetchone()
            if not fac:
                raise NotFoundError("Facility not found")

            floors = self._get_floor_metrics(conn, facility_id)
            restricted_ids = {f.floor_id for f in floors if f.is_restricted}
            util_map = {f.floor_id: f.utilization_ratio for f in floors}

            rows = conn.execute(
                """SELECT s.*, f.floor_level, f.name AS floor_name
                   FROM parking_slots s
                   JOIN floors f ON s.floor_id = f.id
                   WHERE s.facility_id = ?""",
                (facility_id,),
            ).fetchall()
            candidates = [
                self._row_to_slot_candidate(r, util_map.get(r["floor_id"], 0.0))
                for r in rows
            ]

            t0 = time.perf_counter()
            top_k, greedy_floor, eligible_count = recommend_slots_topk(
                slots=candidates,
                k=max(1, min(k, 20)),
                vehicle_type=vtype,
                preference=pref,
                floors=floors,
                restricted_floor_ids=restricted_ids,
            )
            rec_ms = round((time.perf_counter() - t0) * 1000.0, 4)

            floor_rankings = balance_floors_greedy(floors)
            graph = self.facility_graphs.get(facility_id)
            src_node = entrance_node_id or fac["entrance_node_id"]

            recommendations = []
            for rank_idx, scored in enumerate(top_k, start=1):
                slot = scored.slot
                nav_preview = None
                if graph and src_node and slot.node_id:
                    astar_res = astar_shortest_path(graph, src_node, slot.node_id)
                    if astar_res.reachable:
                        nav_preview = {
                            "distance_meters": astar_res.total_distance,
                            "astar_nodes_explored": astar_res.nodes_explored,
                            "astar_time_ms": astar_res.execution_time_ms,
                        }
                recommendations.append(
                    {
                        "rank": rank_idx,
                        "slot_id": slot.slot_id,
                        "slot_code": slot.slot_code,
                        "floor_id": slot.floor_id,
                        "floor_level": slot.floor_level,
                        "floor_name": slot.floor_name,
                        "slot_type": slot.slot_type,
                        "is_covered": slot.is_covered,
                        "has_ev_charger": slot.has_ev_charger,
                        "near_elevator": slot.near_elevator,
                        "distance_from_entrance": slot.distance_from_entrance,
                        "node_id": slot.node_id,
                        "total_score": scored.total_score,
                        "score_breakdown": {
                            "distance_score": scored.distance_score,
                            "utilization_score": scored.utilization_score,
                            "preference_score": scored.preference_score,
                            "floor_balance_bonus": scored.floor_balance_bonus,
                        },
                        "navigation_preview": nav_preview,
                    }
                )

            return {
                "facility_id": facility_id,
                "vehicle_type": vtype,
                "preference": pref,
                "k": k,
                "eligible_candidates": eligible_count,
                "algorithm": "Bounded Min-Heap Top-K (O(N log K), O(K) space) + Greedy Floor Balancing (O(F))",
                "execution_time_ms": rec_ms,
                "recommended_floor": {
                    "floor_id": greedy_floor.floor_id,
                    "name": greedy_floor.name,
                    "greedy_score": greedy_floor.greedy_score,
                    "reason": greedy_floor.reason,
                }
                if greedy_floor
                else None,
                "floor_rankings": [
                    {
                        "floor_id": b.floor_id,
                        "floor_level": b.floor_level,
                        "name": b.name,
                        "available_capacity": b.available_capacity,
                        "utilization_pct": b.utilization_pct,
                        "greedy_score": b.greedy_score,
                        "reason": b.reason,
                    }
                    for b in floor_rankings
                ],
                "recommendations": recommendations,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Shortest-Path Navigation (A* + Dijkstra Reference)
    # ------------------------------------------------------------------
    def navigate_to_slot(
        self,
        facility_id: str,
        slot_id: str,
        entrance_node_id: Optional[str] = None,
    ) -> dict[str, Any]:
        slot_res = self.slot_id_index.lookup(slot_id)
        if not slot_res.found or slot_res.item is None:
            # Fallback to DB check if cache stale
            self.refresh_in_memory_structures()
            slot_res = self.slot_id_index.lookup(slot_id)
            if not slot_res.found or slot_res.item is None:
                raise NotFoundError("Target parking slot not found")

        slot = slot_res.item
        if slot.facility_id != facility_id:
            raise ValidationError("Slot does not belong to selected facility")

        graph = self.facility_graphs.get(facility_id)
        if graph is None:
            raise NotFoundError("Facility navigation graph not found")

        conn = self.db.connect()
        try:
            fac = conn.execute(
                "SELECT entrance_node_id FROM parking_facilities WHERE id = ?",
                (facility_id,),
            ).fetchone()
            if not fac:
                raise NotFoundError("Facility not found")
            src_node = entrance_node_id or fac["entrance_node_id"]
        finally:
            conn.close()

        astar = astar_shortest_path(graph, src_node, slot.node_id)
        dijkstra = dijkstra_shortest_path(graph, src_node, slot.node_id)

        return {
            "facility_id": facility_id,
            "slot_id": slot.slot_id,
            "slot_code": slot.slot_code,
            "source_node_id": src_node,
            "target_node_id": slot.node_id,
            "reachable": astar.reachable,
            "total_distance_meters": astar.total_distance,
            "estimated_drive_seconds": round((astar.total_distance or 0.0) / 3.5, 1)
            if astar.reachable
            else None,
            "path_nodes": [
                {
                    "node_id": n.node_id,
                    "floor_id": n.floor_id,
                    "floor_level": n.floor_level,
                    "node_type": n.node_type,
                    "label": n.label,
                    "x": n.x,
                    "y": n.y,
                }
                for n in astar.path_nodes
            ],
            "directions": [
                {
                    "step_number": st.step_number,
                    "floor_id": st.floor_id,
                    "floor_level": st.floor_level,
                    "instruction": st.instruction,
                    "distance_meters": st.distance_meters,
                    "is_ramp": st.is_ramp,
                }
                for st in astar.directions
            ],
            "algorithm_comparison": {
                "astar": {
                    "distance": astar.total_distance,
                    "nodes_explored": astar.nodes_explored,
                    "edges_relaxed": astar.edges_relaxed,
                    "execution_time_ms": astar.execution_time_ms,
                    "complexity": "Worst-case O((V + E) log V), heuristic-guided",
                },
                "dijkstra": {
                    "distance": dijkstra.total_distance,
                    "nodes_explored": dijkstra.nodes_explored,
                    "edges_relaxed": dijkstra.edges_relaxed,
                    "execution_time_ms": dijkstra.execution_time_ms,
                    "complexity": "O((V + E) log V)",
                },
                "optimal_cost_verified": astar.total_distance == dijkstra.total_distance,
            },
        }

    # ------------------------------------------------------------------
    # Reservations (Atomic Transactions & Conflict Prevention)
    # ------------------------------------------------------------------
    def reserve_slot(
        self,
        user_id: str,
        slot_id: str,
        vehicle_type: str = "SEDAN",
        duration_minutes: int = 120,
    ) -> dict[str, Any]:
        vtype = vehicle_type.upper()
        if vtype not in VALID_VEHICLE_TYPES:
            raise ValidationError(f"Unsupported vehicle type: {vehicle_type}")

        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        expires_iso = (now_dt + timedelta(minutes=max(15, min(duration_minutes, 720)))).isoformat()
        res_id = f"res-{uuid.uuid4().hex[:12]}"

        with self._lock:
            try:
                with self.db.transaction(immediate=True) as conn:
                    row = conn.execute(
                        """SELECT s.*, f.floor_level, f.name AS floor_name, f.is_restricted,
                                  pf.name AS facility_name
                           FROM parking_slots s
                           JOIN floors f ON s.floor_id = f.id
                           JOIN parking_facilities pf ON s.facility_id = pf.id
                           WHERE s.id = ?""",
                        (slot_id,),
                    ).fetchone()
                    if not row:
                        raise NotFoundError("Parking slot not found")
                    if row["is_restricted"]:
                        raise ConflictError("Floor is currently restricted by administrator")
                    if row["status"] != "AVAILABLE":
                        raise ConflictError(
                            f"Slot {row['slot_code']} is currently {row['status']} and cannot be reserved"
                        )

                    candidate = self._row_to_slot_candidate(row, 0.0)
                    if not is_slot_compatible(candidate, vtype):
                        raise ValidationError(
                            f"Vehicle type {vtype} is incompatible with {row['slot_type']} slot {row['slot_code']}"
                        )

                    active_check = conn.execute(
                        "SELECT id FROM reservations WHERE slot_id = ? AND status = 'ACTIVE'",
                        (slot_id,),
                    ).fetchone()
                    if active_check:
                        raise ConflictError("Slot already has an active reservation")

                    conn.execute(
                        """INSERT INTO reservations
                           (id, user_id, slot_id, facility_id, floor_id, vehicle_type, status, created_at, expires_at)
                           VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)""",
                        (
                            res_id,
                            user_id,
                            slot_id,
                            row["facility_id"],
                            row["floor_id"],
                            vtype,
                            now_iso,
                            expires_iso,
                        ),
                    )
                    conn.execute(
                        "UPDATE parking_slots SET status = 'RESERVED', updated_at = ? WHERE id = ?",
                        (now_iso, slot_id),
                    )
                    conn.execute(
                        """INSERT INTO parking_history
                           (id, user_id, reservation_id, slot_id, slot_code, facility_name, floor_name, action, distance_meters, timestamp)
                           VALUES (?, ?, ?, ?, ?, ?, ?, 'RESERVED', ?, ?)""",
                        (
                            f"hist-{uuid.uuid4().hex[:12]}",
                            user_id,
                            res_id,
                            slot_id,
                            row["slot_code"],
                            row["facility_name"],
                            row["floor_name"],
                            float(row["distance_from_entrance"]),
                            now_iso,
                        ),
                    )
                    self._record_floor_snapshot_in_tx(conn, row["facility_id"], row["floor_id"], now_dt)
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Concurrent reservation conflict detected") from exc

            self.refresh_in_memory_structures()

        return {
            "reservation_id": res_id,
            "slot_id": slot_id,
            "slot_code": row["slot_code"],
            "facility_id": row["facility_id"],
            "facility_name": row["facility_name"],
            "floor_id": row["floor_id"],
            "floor_name": row["floor_name"],
            "vehicle_type": vtype,
            "status": "ACTIVE",
            "created_at": now_iso,
            "expires_at": expires_iso,
        }

    def cancel_reservation(
        self, user_id: str, reservation_id: str, is_admin: bool = False
    ) -> dict[str, Any]:
        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        with self._lock:
            with self.db.transaction(immediate=True) as conn:
                res = conn.execute(
                    """SELECT r.*, s.slot_code, s.distance_from_entrance,
                              pf.name AS facility_name, f.name AS floor_name
                       FROM reservations r
                       JOIN parking_slots s ON r.slot_id = s.id
                       JOIN parking_facilities pf ON r.facility_id = pf.id
                       JOIN floors f ON r.floor_id = f.id
                       WHERE r.id = ?""",
                    (reservation_id,),
                ).fetchone()
                if not res:
                    raise NotFoundError("Reservation not found")
                if not is_admin and res["user_id"] != user_id:
                    raise ConflictError("Not authorized to cancel this reservation")
                if res["status"] != "ACTIVE":
                    raise ConflictError(f"Reservation is already {res['status']}")

                conn.execute(
                    "UPDATE reservations SET status = 'CANCELLED', cancelled_at = ? WHERE id = ?",
                    (now_iso, reservation_id),
                )
                conn.execute(
                    """UPDATE parking_slots
                       SET status = 'AVAILABLE', updated_at = ?
                       WHERE id = ? AND status = 'RESERVED'""",
                    (now_iso, res["slot_id"]),
                )
                conn.execute(
                    """INSERT INTO parking_history
                       (id, user_id, reservation_id, slot_id, slot_code, facility_name, floor_name, action, distance_meters, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'CANCELLED', ?, ?)""",
                    (
                        f"hist-{uuid.uuid4().hex[:12]}",
                        res["user_id"],
                        reservation_id,
                        res["slot_id"],
                        res["slot_code"],
                        res["facility_name"],
                        res["floor_name"],
                        float(res["distance_from_entrance"]),
                        now_iso,
                    ),
                )
                self._record_floor_snapshot_in_tx(conn, res["facility_id"], res["floor_id"], now_dt)

            self.refresh_in_memory_structures()

        return {"reservation_id": reservation_id, "status": "CANCELLED", "slot_id": res["slot_id"]}

    def complete_reservation(
        self, user_id: str, reservation_id: str, is_admin: bool = False
    ) -> dict[str, Any]:
        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        with self._lock:
            with self.db.transaction(immediate=True) as conn:
                res = conn.execute(
                    """SELECT r.*, s.slot_code, s.distance_from_entrance,
                              pf.name AS facility_name, f.name AS floor_name
                       FROM reservations r
                       JOIN parking_slots s ON r.slot_id = s.id
                       JOIN parking_facilities pf ON r.facility_id = pf.id
                       JOIN floors f ON r.floor_id = f.id
                       WHERE r.id = ?""",
                    (reservation_id,),
                ).fetchone()
                if not res:
                    raise NotFoundError("Reservation not found")
                if not is_admin and res["user_id"] != user_id:
                    raise ConflictError("Not authorized to complete this reservation")
                if res["status"] != "ACTIVE":
                    raise ConflictError(f"Reservation is already {res['status']}")

                conn.execute(
                    "UPDATE reservations SET status = 'COMPLETED', completed_at = ? WHERE id = ?",
                    (now_iso, reservation_id),
                )
                conn.execute(
                    "UPDATE parking_slots SET status = 'AVAILABLE', updated_at = ? WHERE id = ?",
                    (now_iso, res["slot_id"]),
                )
                conn.execute(
                    """INSERT INTO parking_history
                       (id, user_id, reservation_id, slot_id, slot_code, facility_name, floor_name, action, distance_meters, timestamp)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'COMPLETED', ?, ?)""",
                    (
                        f"hist-{uuid.uuid4().hex[:12]}",
                        res["user_id"],
                        reservation_id,
                        res["slot_id"],
                        res["slot_code"],
                        res["facility_name"],
                        res["floor_name"],
                        float(res["distance_from_entrance"]),
                        now_iso,
                    ),
                )
                self._record_floor_snapshot_in_tx(conn, res["facility_id"], res["floor_id"], now_dt)

            self.refresh_in_memory_structures()

        return {"reservation_id": reservation_id, "status": "COMPLETED", "slot_id": res["slot_id"]}

    def _record_floor_snapshot_in_tx(
        self, conn: sqlite3.Connection, facility_id: str, floor_id: str, now_dt: datetime
    ) -> None:
        counts = conn.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN status = 'OCCUPIED' THEN 1 ELSE 0 END) AS occ,
                      SUM(CASE WHEN status = 'RESERVED' THEN 1 ELSE 0 END) AS res
               FROM parking_slots WHERE floor_id = ?""",
            (floor_id,),
        ).fetchone()
        total = counts["total"] or 0
        occ = counts["occ"] or 0
        res = counts["res"] or 0
        dow = now_dt.weekday()
        hr = now_dt.hour
        conn.execute(
            """INSERT INTO occupancy_history
               (id, facility_id, floor_id, occupied_count, reserved_count, total_capacity, day_of_week, hour_bucket, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), facility_id, floor_id, occ, res, total, dow, hr, now_dt.isoformat()),
        )
        agg = self.predictor.record_observation(
            facility_id=facility_id,
            floor_id=floor_id,
            day_of_week=dow,
            hour_bucket=hr,
            occupied_count=occ + res,
            total_capacity=total,
        )
        conn.execute(
            """INSERT INTO occupancy_aggregates
               (bucket_key, facility_id, floor_id, day_of_week, hour_bucket, sample_count, occupancy_rate_sum, ewma_rate, last_observed_rate)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(bucket_key) DO UPDATE SET
                 sample_count = excluded.sample_count,
                 occupancy_rate_sum = excluded.occupancy_rate_sum,
                 ewma_rate = excluded.ewma_rate,
                 last_observed_rate = excluded.last_observed_rate""",
            (
                agg.key,
                agg.facility_id,
                agg.floor_id,
                agg.day_of_week,
                agg.hour_bucket,
                agg.sample_count,
                agg.occupancy_rate_sum,
                agg.ewma_rate,
                agg.last_observed_rate,
            ),
        )

    def get_user_reservations(self, user_id: str) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """SELECT r.*, s.slot_code, s.slot_type, s.distance_from_entrance, s.node_id,
                          pf.name AS facility_name, f.name AS floor_name, f.floor_level
                   FROM reservations r
                   JOIN parking_slots s ON r.slot_id = s.id
                   JOIN parking_facilities pf ON r.facility_id = pf.id
                   JOIN floors f ON r.floor_id = f.id
                   WHERE r.user_id = ?
                   ORDER BY r.created_at DESC""",
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_user_history(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """SELECT * FROM parking_history
                   WHERE user_id = ?
                   ORDER BY timestamp DESC
                   LIMIT ?""",
                (user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Predictions & Analytics
    # ------------------------------------------------------------------
    def predict_facility_availability(
        self, facility_id: str, hours_ahead: int = 6
    ) -> dict[str, Any]:
        conn = self.db.connect()
        try:
            fac = conn.execute(
                "SELECT id, name FROM parking_facilities WHERE id = ?", (facility_id,)
            ).fetchone()
            if not fac:
                raise NotFoundError("Facility not found")
            floors = self._get_floor_metrics(conn, facility_id)
        finally:
            conn.close()

        now = _now_utc()
        horizon = []
        for h in range(1, max(1, min(hours_ahead, 24)) + 1):
            target_dt = now + timedelta(hours=h)
            dow = target_dt.weekday()
            hr = target_dt.hour
            floor_preds = []
            total_cap = 0
            total_pred_avail = 0
            for f in floors:
                p = self.predictor.predict(
                    facility_id=facility_id,
                    floor_id=f.floor_id,
                    day_of_week=dow,
                    hour_bucket=hr,
                    total_capacity=f.total_capacity,
                    current_occupied=f.occupied_slots + f.reserved_slots,
                )
                total_cap += f.total_capacity
                total_pred_avail += p.predicted_available_slots
                floor_preds.append(
                    {
                        "floor_id": f.floor_id,
                        "floor_name": f.name,
                        "actual_available_now": f.available_capacity,
                        "predicted_available_slots": p.predicted_available_slots,
                        "predicted_occupancy_pct": p.predicted_occupancy_pct,
                        "historical_mean_pct": p.historical_mean_pct,
                        "ewma_pct": p.ewma_pct,
                        "sample_count": p.sample_count,
                        "reliability": p.reliability_label,
                        "confidence_score": p.confidence_score,
                    }
                )
            horizon.append(
                {
                    "hours_ahead": h,
                    "target_hour": f"{hr:02d}:00 UTC",
                    "day_of_week": target_dt.strftime("%A"),
                    "total_capacity": total_cap,
                    "predicted_total_available": total_pred_avail,
                    "predicted_occupancy_pct": round(
                        ((total_cap - total_pred_avail) / total_cap) * 100.0, 1
                    )
                    if total_cap > 0
                    else 0.0,
                    "is_prediction": True,
                    "floors": floor_preds,
                }
            )
        return {
            "facility_id": facility_id,
            "facility_name": fac["name"],
            "note": "Predicted values use O(1) precomputed historical time-bucket means and EWMA. Actual availability is tracked separately.",
            "horizon": horizon,
        }

    # ------------------------------------------------------------------
    # Admin Operations & Live Slot Search Comparison
    # ------------------------------------------------------------------
    def admin_dashboard_summary(self, facility_id: Optional[str] = None) -> dict[str, Any]:
        facilities = self.list_facilities()
        selected_id = facility_id or (facilities[0]["id"] if facilities else None)
        conn = self.db.connect()
        try:
            total_slots = sum(f["total_slots"] for f in facilities)
            avail_slots = sum(f["available_slots"] for f in facilities)
            occ_slots = sum(f["occupied_slots"] for f in facilities)
            res_slots = sum(f["reserved_slots"] for f in facilities)
            active_res = conn.execute(
                """SELECT r.*, u.full_name AS driver_name, u.email AS driver_email,
                          s.slot_code, pf.name AS facility_name, f.name AS floor_name
                   FROM reservations r
                   JOIN users u ON r.user_id = u.id
                   JOIN parking_slots s ON r.slot_id = s.id
                   JOIN parking_facilities pf ON r.facility_id = pf.id
                   JOIN floors f ON r.floor_id = f.id
                   ORDER BY r.created_at DESC
                   LIMIT 50"""
            ).fetchall()

            hourly_trend = []
            if selected_id:
                trows = conn.execute(
                    """SELECT hour_bucket,
                              ROUND(AVG(CAST(occupied_count + reserved_count AS REAL) / NULLIF(total_capacity, 0)) * 100, 1) AS avg_occ_pct,
                              COUNT(*) AS observations
                       FROM occupancy_history
                       WHERE facility_id = ?
                       GROUP BY hour_bucket
                       ORDER BY hour_bucket ASC""",
                    (selected_id,),
                ).fetchall()
                hourly_trend = [dict(r) for r in trows]

            return {
                "global_kpis": {
                    "total_facilities": len(facilities),
                    "total_slots": total_slots,
                    "available_slots": avail_slots,
                    "occupied_slots": occ_slots,
                    "reserved_slots": res_slots,
                    "occupancy_pct": round(
                        ((occ_slots + res_slots) / total_slots) * 100.0, 1
                    )
                    if total_slots > 0
                    else 0.0,
                },
                "facilities": facilities,
                "selected_facility": self.get_facility_details(selected_id)
                if selected_id
                else None,
                "recent_reservations": [dict(r) for r in active_res],
                "hourly_occupancy_trend": hourly_trend,
                "hash_index_stats": {
                    "indexed_slots": len(self.slot_id_index),
                    "load_factor": round(self.slot_id_index.load_factor, 3),
                    "collisions": self.slot_id_index.collisions,
                },
            }
        finally:
            conn.close()

    def admin_search_slot(self, slot_code: str) -> dict[str, Any]:
        """Compare Hash Index O(1), Binary Search O(log N), and Linear Search O(N) on live slots."""
        target = slot_code.strip().upper()
        all_slots = list(self.slot_code_index._table.values())

        t0 = time.perf_counter()
        hash_res = self.slot_code_index.lookup(target)
        hash_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)

        sorted_slots = merge_sort(all_slots, key=lambda s: s.slot_code)
        t0 = time.perf_counter()
        bin_res = binary_search(sorted_slots, target, key=lambda s: s.slot_code)
        bin_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)

        t0 = time.perf_counter()
        lin_res = linear_search(all_slots, target, key=lambda s: s.slot_code)
        lin_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)

        found_item = hash_res.item
        return {
            "query": target,
            "found": hash_res.found,
            "collection_size": len(all_slots),
            "slot": {
                "slot_id": found_item.slot_id,
                "slot_code": found_item.slot_code,
                "facility_id": found_item.facility_id,
                "floor_name": found_item.floor_name,
                "slot_type": found_item.slot_type,
                "status": found_item.status,
                "distance_from_entrance": found_item.distance_from_entrance,
            }
            if found_item
            else None,
            "comparisons": {
                "hash_table": {"time_us": hash_us, "comparisons": hash_res.comparisons, "complexity": "O(1) expected"},
                "binary_search": {"time_us": bin_us, "comparisons": bin_res.comparisons, "complexity": "O(log N)"},
                "linear_search": {"time_us": lin_us, "comparisons": lin_res.comparisons, "complexity": "O(N)"},
            },
        }

    def admin_update_slot_status(self, slot_id: str, new_status: str) -> dict[str, Any]:
        status = new_status.upper()
        if status not in {"AVAILABLE", "OCCUPIED", "RESERVED", "MAINTENANCE"}:
            raise ValidationError("Invalid slot status")
        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        with self._lock:
            with self.db.transaction(immediate=True) as conn:
                row = conn.execute(
                    "SELECT * FROM parking_slots WHERE id = ?", (slot_id,)
                ).fetchone()
                if not row:
                    raise NotFoundError("Slot not found")
                if status != "RESERVED":
                    conn.execute(
                        "UPDATE reservations SET status = 'CANCELLED', cancelled_at = ? WHERE slot_id = ? AND status = 'ACTIVE'",
                        (now_iso, slot_id),
                    )
                conn.execute(
                    "UPDATE parking_slots SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now_iso, slot_id),
                )
                self._record_floor_snapshot_in_tx(conn, row["facility_id"], row["floor_id"], now_dt)
            self.refresh_in_memory_structures()
        return {"slot_id": slot_id, "status": status}

    def admin_create_facility(self, code: str, name: str, address: str, description: str = "") -> dict[str, Any]:
        now = _now_utc().isoformat()
        fac_id = f"fac-{uuid.uuid4().hex[:8]}"
        floor_id = f"floor-{uuid.uuid4().hex[:8]}"
        gate_id = f"{fac_id}-gate"
        with self._lock:
            try:
                with self.db.transaction(immediate=True) as conn:
                    conn.execute(
                        """INSERT INTO parking_facilities
                           (id, code, name, address, total_floors, entrance_node_id, description, created_at)
                           VALUES (?, ?, ?, ?, 1, ?, ?, ?)""",
                        (fac_id, code.strip().upper(), name.strip(), address.strip(), gate_id, description.strip(), now),
                    )
                    conn.execute(
                        """INSERT INTO floors
                           (id, facility_id, floor_level, name, total_capacity, distance_from_entrance, is_restricted, created_at)
                           VALUES (?, ?, 1, 'Floor 1 — Ground', 0, 10.0, 0, ?)""",
                        (floor_id, fac_id, now),
                    )
                    conn.execute(
                        """INSERT INTO navigation_nodes
                           (id, facility_id, floor_id, floor_level, node_type, label, x, y, slot_id)
                           VALUES (?, ?, ?, 1, 'entrance', 'Main Entrance', 4.0, 20.0, NULL)""",
                        (gate_id, fac_id, floor_id),
                    )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Facility code already exists") from exc
            self.refresh_in_memory_structures()
        return {"id": fac_id, "code": code.strip().upper(), "name": name.strip()}

    def admin_create_floor(
        self, facility_id: str, floor_level: int, name: str, distance_from_entrance: float
    ) -> dict[str, Any]:
        now = _now_utc().isoformat()
        floor_id = f"floor-{uuid.uuid4().hex[:8]}"
        with self._lock:
            try:
                with self.db.transaction(immediate=True) as conn:
                    fac = conn.execute(
                        "SELECT id, entrance_node_id FROM parking_facilities WHERE id = ?",
                        (facility_id,),
                    ).fetchone()
                    if not fac:
                        raise NotFoundError("Facility not found")
                    conn.execute(
                        """INSERT INTO floors
                           (id, facility_id, floor_level, name, total_capacity, distance_from_entrance, is_restricted, created_at)
                           VALUES (?, ?, ?, ?, 0, ?, 0, ?)""",
                        (floor_id, facility_id, floor_level, name.strip(), distance_from_entrance, now),
                    )
                    conn.execute(
                        "UPDATE parking_facilities SET total_floors = (SELECT COUNT(*) FROM floors WHERE facility_id = ?) WHERE id = ?",
                        (facility_id, facility_id),
                    )
                    # Add floor hub node connected to entrance so slots on this floor are navigable
                    hub_id = f"{floor_id}-hub"
                    conn.execute(
                        """INSERT INTO navigation_nodes
                           (id, facility_id, floor_id, floor_level, node_type, label, x, y, slot_id)
                           VALUES (?, ?, ?, ?, 'ramp', ?, 12.0, 20.0, NULL)""",
                        (hub_id, facility_id, floor_id, floor_level, f"Floor {floor_level} Ramp Hub"),
                    )
                    if fac["entrance_node_id"]:
                        w = max(10.0, distance_from_entrance)
                        conn.execute(
                            """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
                               VALUES (?, ?, ?, ?, ?, ?, 1)""",
                            (str(uuid.uuid4()), facility_id, fac["entrance_node_id"], hub_id, w, f"Take ramp to {name}"),
                        )
                        conn.execute(
                            """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
                               VALUES (?, ?, ?, ?, ?, ?, 1)""",
                            (str(uuid.uuid4()), facility_id, hub_id, fac["entrance_node_id"], w, "Exit via Main Gate"),
                        )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Floor level already exists in this facility") from exc
            self.refresh_in_memory_structures()
        return {"id": floor_id, "facility_id": facility_id, "floor_level": floor_level, "name": name}

    def admin_toggle_floor_restriction(self, floor_id: str, is_restricted: bool) -> dict[str, Any]:
        with self._lock:
            with self.db.transaction(immediate=True) as conn:
                res = conn.execute(
                    "UPDATE floors SET is_restricted = ? WHERE id = ?",
                    (1 if is_restricted else 0, floor_id),
                )
                if res.rowcount == 0:
                    raise NotFoundError("Floor not found")
            self.refresh_in_memory_structures()
        return {"floor_id": floor_id, "is_restricted": is_restricted}

    def admin_create_slot(
        self,
        facility_id: str,
        floor_id: str,
        slot_code: str,
        slot_type: str,
        is_covered: bool,
        has_ev_charger: bool,
        near_elevator: bool,
        distance_from_entrance: float,
        x: float = 40.0,
        y: float = 20.0,
    ) -> dict[str, Any]:
        now = _now_utc().isoformat()
        slot_id = f"slot-{uuid.uuid4().hex[:8]}"
        node_id = f"node-{slot_id}"
        code = slot_code.strip().upper()
        stype = slot_type.upper()
        if stype not in {"STANDARD", "LARGE", "EV", "ACCESSIBLE", "MOTORCYCLE", "COVERED"}:
            raise ValidationError("Invalid slot_type")

        with self._lock:
            try:
                with self.db.transaction(immediate=True) as conn:
                    fl = conn.execute(
                        "SELECT id, floor_level, facility_id FROM floors WHERE id = ? AND facility_id = ?",
                        (floor_id, facility_id),
                    ).fetchone()
                    if not fl:
                        raise NotFoundError("Floor not found in facility")

                    # Connect to nearest existing non-slot node on same floor (or facility entrance)
                    anchor = conn.execute(
                        """SELECT id, x, y, floor_level FROM navigation_nodes
                           WHERE facility_id = ? AND floor_id = ? AND node_type != 'slot'
                           LIMIT 1""",
                        (facility_id, floor_id),
                    ).fetchone()
                    if not anchor:
                        anchor = conn.execute(
                            """SELECT id, x, y, floor_level FROM navigation_nodes
                               WHERE facility_id = ? LIMIT 1""",
                            (facility_id,),
                        ).fetchone()

                    conn.execute(
                        """INSERT INTO navigation_nodes
                           (id, facility_id, floor_id, floor_level, node_type, label, x, y, slot_id)
                           VALUES (?, ?, ?, ?, 'slot', ?, ?, ?, ?)""",
                        (node_id, facility_id, floor_id, fl["floor_level"], code, x, y, slot_id),
                    )
                    if anchor:
                        edge_w = round(max(4.0, ((x - anchor["x"]) ** 2 + (y - anchor["y"]) ** 2 + ((fl["floor_level"] - anchor["floor_level"]) * 4.0) ** 2) ** 0.5), 2)
                        conn.execute(
                            """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
                               VALUES (?, ?, ?, ?, ?, ?, 0)""",
                            (str(uuid.uuid4()), facility_id, anchor["id"], node_id, edge_w, f"Park in {code}"),
                        )
                        conn.execute(
                            """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
                               VALUES (?, ?, ?, ?, ?, ?, 0)""",
                            (str(uuid.uuid4()), facility_id, node_id, anchor["id"], edge_w, "Return to aisle"),
                        )

                    conn.execute(
                        """INSERT INTO parking_slots
                           (id, slot_code, facility_id, floor_id, slot_type, status, is_covered, has_ev_charger, near_elevator, distance_from_entrance, node_id, x, y, updated_at)
                           VALUES (?, ?, ?, ?, ?, 'AVAILABLE', ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            slot_id,
                            code,
                            facility_id,
                            floor_id,
                            stype,
                            1 if is_covered else 0,
                            1 if has_ev_charger else 0,
                            1 if near_elevator else 0,
                            distance_from_entrance,
                            node_id,
                            x,
                            y,
                            now,
                        ),
                    )
                    conn.execute(
                        "UPDATE floors SET total_capacity = (SELECT COUNT(*) FROM parking_slots WHERE floor_id = ?) WHERE id = ?",
                        (floor_id, floor_id),
                    )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"Slot code {code} already exists") from exc
            self.refresh_in_memory_structures()
        return {"id": slot_id, "slot_code": code, "floor_id": floor_id, "status": "AVAILABLE"}
