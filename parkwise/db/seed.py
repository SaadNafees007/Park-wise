"""Simulated Parking Facility, Navigation Graph, and Historical Data Seeder."""

from __future__ import annotations

import math
import random
import uuid
from datetime import datetime, timedelta, timezone

from parkwise.algorithms.prediction import AvailabilityPredictor
from parkwise.db.database import Database
from parkwise.services.auth import hash_password


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dist_3d(x1: float, y1: float, f1: int, x2: float, y2: float, f2: int, fh: float = 4.0) -> float:
    return round(math.sqrt((x1 - x2) ** 2 + (y1 - y2) ** 2 + ((f1 - f2) * fh) ** 2), 2)


def seed_database(db: Database, force: bool = False) -> bool:
    """Populate realistic simulated facilities, multi-floor graphs, slots, users, and history."""
    with db.transaction(immediate=True) as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM parking_facilities").fetchone()["cnt"]
        if existing > 0 and not force:
            return False

        if force:
            for tbl in (
                "navigation_edges",
                "navigation_nodes",
                "occupancy_aggregates",
                "occupancy_history",
                "parking_history",
                "reservations",
                "parking_slots",
                "floors",
                "parking_facilities",
                "administrators",
                "users",
            ):
                conn.execute(f"DELETE FROM {tbl}")

        now = _now_iso()

        # 1. Sample Users & Administrator
        users = [
            (
                "user-driver-1",
                "saad.nafees@comsats.edu.pk",
                "Saad Nafees",
                hash_password("Driver@123"),
                "DRIVER",
                "EV",
                "EV-204",
                "EV_CHARGING",
                now,
            ),
            (
                "user-driver-2",
                "eruj.kashif@comsats.edu.pk",
                "Eruj Kashif",
                hash_password("Driver@123"),
                "DRIVER",
                "SEDAN",
                "ICT-301",
                "BALANCED",
                now,
            ),
            (
                "user-admin-1",
                "admin@parkwise.edu.pk",
                "ParkWise Administrator",
                hash_password("Admin@123"),
                "ADMIN",
                "SEDAN",
                "ADMIN-01",
                "BALANCED",
                now,
            ),
        ]
        conn.executemany(
            """INSERT INTO users
               (id, email, full_name, password_hash, role, vehicle_type, license_plate, preferred_preference, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            users,
        )
        conn.execute(
            """INSERT INTO administrators (id, user_id, department, access_level, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            ("admin-1", "user-admin-1", "Smart Campus Mobility — CUI", "SUPER_ADMIN", now),
        )

        # 2. Facilities
        fac1_id = "fac-cui-central"
        fac2_id = "fac-cui-annex"
        conn.execute(
            """INSERT INTO parking_facilities
               (id, code, name, address, total_floors, entrance_node_id, description, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fac1_id,
                "CUI-CENTRAL",
                "COMSATS Central Smart Plaza",
                "Park Road, Chak Shahzad Campus, Islamabad",
                3,
                "cui-f1-gate-main",
                "3-floor simulated flagship parking plaza with EV bays, covered aisles, and dual ramps.",
                now,
            ),
        )
        conn.execute(
            """INSERT INTO parking_facilities
               (id, code, name, address, total_floors, entrance_node_id, description, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fac2_id,
                "CUI-ANNEX",
                "Academic Block B Annex",
                "Faculty & Engineering Wing, COMSATS Islamabad",
                2,
                "annex-f1-gate",
                "2-floor simulated academic wing parking garage.",
                now,
            ),
        )

        # Build Facility 1 (3 floors x 24 slots = 72 slots, full geometric graph)
        _build_central_plaza(conn, fac1_id, now)
        # Build Facility 2 (2 floors x 16 slots = 32 slots, full geometric graph)
        _build_annex_garage(conn, fac2_id, now)

        # 3. Seed realistic active & historical reservations + parking history
        conn.execute(
            """INSERT INTO reservations
               (id, user_id, slot_id, facility_id, floor_id, vehicle_type, status, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "res-seed-1",
                "user-driver-2",
                "slot-cui-f2-05",
                fac1_id,
                "floor-cui-2",
                "EV",
                "ACTIVE",
                now,
                (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            ),
        )
        conn.execute(
            "UPDATE parking_slots SET status = 'RESERVED' WHERE id = 'slot-cui-f2-05'"
        )
        conn.execute(
            """INSERT INTO parking_history
               (id, user_id, reservation_id, slot_id, slot_code, facility_name, floor_name, action, distance_meters, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "hist-1",
                "user-driver-1",
                None,
                "slot-cui-f1-03",
                "CUI-F1-A03",
                "COMSATS Central Smart Plaza",
                "Floor 1 — Ground",
                "COMPLETED",
                26.0,
                (datetime.now(timezone.utc) - timedelta(days=1, hours=3)).isoformat(),
            ),
        )
        conn.execute(
            """INSERT INTO parking_history
               (id, user_id, reservation_id, slot_id, slot_code, facility_name, floor_name, action, distance_meters, timestamp)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "hist-2",
                "user-driver-2",
                "res-seed-1",
                "slot-cui-f2-05",
                "CUI-F2-A05",
                "COMSATS Central Smart Plaza",
                "Floor 2 — Mezzanine",
                "RESERVED",
                52.5,
                now,
            ),
        )

        # 4. Seed 21 days of historical occupancy observations + precomputed O(1) aggregates
        _seed_occupancy_history(conn)

    return True


def _build_central_plaza(conn, fac_id: str, now: str) -> None:
    floor_defs = [
        ("floor-cui-1", 1, "Floor 1 — Ground", 24, 12.0, 0),
        ("floor-cui-2", 2, "Floor 2 — Mezzanine", 24, 42.0, 0),
        ("floor-cui-3", 3, "Floor 3 — Rooftop", 24, 72.0, 0),
    ]
    for fid, lvl, name, cap, dist, restr in floor_defs:
        conn.execute(
            """INSERT INTO floors (id, facility_id, floor_level, name, total_capacity, distance_from_entrance, is_restricted, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (fid, fac_id, lvl, name, cap, dist, restr, now),
        )

    nodes: list[tuple] = []
    edges: list[tuple] = []

    def add_node(nid: str, fid: str, lvl: int, ntype: str, label: str, x: float, y: float, sid: str | None = None):
        nodes.append((nid, fac_id, fid, lvl, ntype, label, x, y, sid))

    def add_edge(u: str, v: str, x1: float, y1: float, f1: int, x2: float, y2: float, f2: int,
                 instr: str = "Proceed", is_ramp: int = 0, extra_w: float = 0.0, bidir: bool = True):
        w = round(_dist_3d(x1, y1, f1, x2, y2, f2) + extra_w, 2)
        edges.append((str(uuid.uuid4()), fac_id, u, v, w, instr, is_ramp))
        if bidir:
            edges.append((str(uuid.uuid4()), fac_id, v, u, w, instr, is_ramp))

    # Coordinates in meters: width 80m, height 42m.
    # Aisles at y=10 (Aisle A) and y=30 (Aisle B); x-connectors at x=12, x=40, x=68.
    for lvl, fid in [(1, "floor-cui-1"), (2, "floor-cui-2"), (3, "floor-cui-3")]:
        prefix = f"cui-f{lvl}"
        if lvl == 1:
            add_node(f"{prefix}-gate-main", fid, lvl, "entrance", "Main Gate North", 4.0, 20.0)
            add_node(f"{prefix}-gate-east", fid, lvl, "entrance", "East Gate", 76.0, 20.0)

        # Intersections
        add_node(f"{prefix}-j-w", fid, lvl, "intersection", f"F{lvl} West Junction", 12.0, 20.0)
        add_node(f"{prefix}-j-nw", fid, lvl, "turn", f"F{lvl} Aisle A West", 12.0, 10.0)
        add_node(f"{prefix}-j-na", fid, lvl, "intersection", f"F{lvl} Aisle A Mid", 40.0, 10.0)
        add_node(f"{prefix}-j-ne", fid, lvl, "turn", f"F{lvl} Aisle A East", 68.0, 10.0)
        add_node(f"{prefix}-j-sw", fid, lvl, "turn", f"F{lvl} Aisle B West", 12.0, 30.0)
        add_node(f"{prefix}-j-sb", fid, lvl, "intersection", f"F{lvl} Aisle B Mid", 40.0, 30.0)
        add_node(f"{prefix}-j-se", fid, lvl, "turn", f"F{lvl} Aisle B East", 68.0, 30.0)
        add_node(f"{prefix}-j-e", fid, lvl, "intersection", f"F{lvl} East Junction", 68.0, 20.0)
        add_node(f"{prefix}-ramp", fid, lvl, "ramp", f"F{lvl} Spiral Ramp", 74.0, 10.0)
        add_node(f"{prefix}-elev", fid, lvl, "elevator", f"F{lvl} Elevator Lobby", 40.0, 20.0)

        if lvl == 1:
            add_edge(f"{prefix}-gate-main", f"{prefix}-j-w", 4.0, 20.0, lvl, 12.0, 20.0, lvl, "Enter Main Gate")
            add_edge(f"{prefix}-gate-east", f"{prefix}-j-e", 76.0, 20.0, lvl, 68.0, 20.0, lvl, "Enter East Gate")

        # Spine & aisles
        add_edge(f"{prefix}-j-w", f"{prefix}-j-nw", 12.0, 20.0, lvl, 12.0, 10.0, lvl)
        add_edge(f"{prefix}-j-w", f"{prefix}-j-sw", 12.0, 20.0, lvl, 12.0, 30.0, lvl)
        add_edge(f"{prefix}-j-w", f"{prefix}-elev", 12.0, 20.0, lvl, 40.0, 20.0, lvl)
        add_edge(f"{prefix}-elev", f"{prefix}-j-e", 40.0, 20.0, lvl, 68.0, 20.0, lvl)
        add_edge(f"{prefix}-j-nw", f"{prefix}-j-na", 12.0, 10.0, lvl, 40.0, 10.0, lvl)
        add_edge(f"{prefix}-j-na", f"{prefix}-j-ne", 40.0, 10.0, lvl, 68.0, 10.0, lvl)
        add_edge(f"{prefix}-j-sw", f"{prefix}-j-sb", 12.0, 30.0, lvl, 40.0, 30.0, lvl)
        add_edge(f"{prefix}-j-sb", f"{prefix}-j-se", 40.0, 30.0, lvl, 68.0, 30.0, lvl)
        add_edge(f"{prefix}-j-na", f"{prefix}-elev", 40.0, 10.0, lvl, 40.0, 20.0, lvl)
        add_edge(f"{prefix}-elev", f"{prefix}-j-sb", 40.0, 20.0, lvl, 40.0, 30.0, lvl)
        add_edge(f"{prefix}-j-ne", f"{prefix}-j-e", 68.0, 10.0, lvl, 68.0, 20.0, lvl)
        add_edge(f"{prefix}-j-e", f"{prefix}-j-se", 68.0, 20.0, lvl, 68.0, 30.0, lvl)
        add_edge(f"{prefix}-j-ne", f"{prefix}-ramp", 68.0, 10.0, lvl, 74.0, 10.0, lvl)

        # Connect 24 slots per floor (12 along Aisle A, 12 along Aisle B)
        # Floor utilization profile: F1 ~75% occupied, F2 ~46% occupied, F3 ~21% occupied
        occ_counts = {1: 18, 2: 11, 3: 5}
        rng = random.Random(1000 + lvl)
        occupied_indices = set(rng.sample(range(24), occ_counts[lvl]))

        aisle_x_positions = [16.0 + i * 4.5 for i in range(12)]
        # Add aisle waypoint nodes at each bay pair so paths follow aisles cleanly
        prev_a = f"{prefix}-j-nw"
        prev_ax = 12.0
        prev_b = f"{prefix}-j-sw"
        prev_bx = 12.0

        for idx in range(12):
            bx = aisle_x_positions[idx]
            wp_a = f"{prefix}-wpa-{idx+1}"
            wp_b = f"{prefix}-wpb-{idx+1}"
            add_node(wp_a, fid, lvl, "intersection", f"F{lvl} Aisle A Bay {idx+1}", bx, 10.0)
            add_node(wp_b, fid, lvl, "intersection", f"F{lvl} Aisle B Bay {idx+1}", bx, 30.0)
            add_edge(prev_a, wp_a, prev_ax, 10.0, lvl, bx, 10.0, lvl)
            add_edge(prev_b, wp_b, prev_bx, 30.0, lvl, bx, 30.0, lvl)
            prev_a, prev_ax = wp_a, bx
            prev_b, prev_bx = wp_b, bx

            if idx == 5:
                add_edge(wp_a, f"{prefix}-j-na", bx, 10.0, lvl, 40.0, 10.0, lvl)
                add_edge(wp_b, f"{prefix}-j-sb", bx, 30.0, lvl, 40.0, 30.0, lvl)

            # Aisle A slot (upper bay y=4.0)
            s_idx_a = idx
            slot_id_a = f"slot-cui-f{lvl}-{s_idx_a+1:02d}"
            slot_code_a = f"CUI-F{lvl}-A{idx+1:02d}"
            node_a = f"{prefix}-s-a{idx+1:02d}"
            add_node(node_a, fid, lvl, "slot", slot_code_a, bx, 4.0, sid=slot_id_a)
            add_edge(wp_a, node_a, bx, 10.0, lvl, bx, 4.0, lvl, f"Park in {slot_code_a}")

            stype_a = "ACCESSIBLE" if idx == 0 else ("EV" if idx in (4, 5) else ("COVERED" if lvl < 3 else "STANDARD"))
            status_a = "OCCUPIED" if s_idx_a in occupied_indices else "AVAILABLE"
            dist_a = round(abs(bx - 4.0) + 10.0 + (lvl - 1) * 32.0, 1)
            conn.execute(
                """INSERT INTO parking_slots
                   (id, slot_code, facility_id, floor_id, slot_type, status, is_covered, has_ev_charger, near_elevator, distance_from_entrance, node_id, x, y, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    slot_id_a,
                    slot_code_a,
                    fac_id,
                    fid,
                    stype_a,
                    status_a,
                    1 if lvl < 3 else 0,
                    1 if stype_a == "EV" else 0,
                    1 if idx in (5, 6) else 0,
                    dist_a,
                    node_a,
                    bx,
                    4.0,
                    now,
                ),
            )

            # Aisle B slot (lower bay y=36.0)
            s_idx_b = idx + 12
            slot_id_b = f"slot-cui-f{lvl}-{s_idx_b+1:02d}"
            slot_code_b = f"CUI-F{lvl}-B{idx+1:02d}"
            node_b = f"{prefix}-s-b{idx+1:02d}"
            add_node(node_b, fid, lvl, "slot", slot_code_b, bx, 36.0, sid=slot_id_b)
            add_edge(wp_b, node_b, bx, 30.0, lvl, bx, 36.0, lvl, f"Park in {slot_code_b}")

            stype_b = "MOTORCYCLE" if idx == 11 else ("LARGE" if idx in (8, 9) else ("COVERED" if lvl < 3 else "STANDARD"))
            status_b = "OCCUPIED" if s_idx_b in occupied_indices else "AVAILABLE"
            dist_b = round(abs(bx - 4.0) + 16.0 + (lvl - 1) * 32.0, 1)
            conn.execute(
                """INSERT INTO parking_slots
                   (id, slot_code, facility_id, floor_id, slot_type, status, is_covered, has_ev_charger, near_elevator, distance_from_entrance, node_id, x, y, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    slot_id_b,
                    slot_code_b,
                    fac_id,
                    fid,
                    stype_b,
                    status_b,
                    1 if lvl < 3 else 0,
                    0,
                    1 if idx in (5, 6) else 0,
                    dist_b,
                    node_b,
                    bx,
                    36.0,
                    now,
                ),
            )

        add_edge(prev_a, f"{prefix}-j-ne", prev_ax, 10.0, lvl, 68.0, 10.0, lvl)
        add_edge(prev_b, f"{prefix}-j-se", prev_bx, 30.0, lvl, 68.0, 30.0, lvl)

    # Inter-floor spiral ramp edges (weight = 18m >= 4.0m vertical height, admissible!)
    add_edge("cui-f1-ramp", "cui-f2-ramp", 74.0, 10.0, 1, 74.0, 10.0, 2, "Take ramp to Floor 2", is_ramp=1, extra_w=14.0)
    add_edge("cui-f2-ramp", "cui-f3-ramp", 74.0, 10.0, 2, 74.0, 10.0, 3, "Take ramp to Floor 3", is_ramp=1, extra_w=14.0)

    conn.executemany(
        """INSERT INTO navigation_nodes (id, facility_id, floor_id, floor_level, node_type, label, x, y, slot_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        nodes,
    )
    conn.executemany(
        """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        edges,
    )


def _build_annex_garage(conn, fac_id: str, now: str) -> None:
    floor_defs = [
        ("floor-annex-1", 1, "Level 1 — Faculty Bay", 16, 10.0, 0),
        ("floor-annex-2", 2, "Level 2 — Student Wing", 16, 36.0, 0),
    ]
    for fid, lvl, name, cap, dist, restr in floor_defs:
        conn.execute(
            """INSERT INTO floors (id, facility_id, floor_level, name, total_capacity, distance_from_entrance, is_restricted, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (fid, fac_id, lvl, name, cap, dist, restr, now),
        )

    nodes: list[tuple] = []
    edges: list[tuple] = []

    def add_node(nid: str, fid: str, lvl: int, ntype: str, label: str, x: float, y: float, sid: str | None = None):
        nodes.append((nid, fac_id, fid, lvl, ntype, label, x, y, sid))

    def add_edge(u: str, v: str, x1: float, y1: float, f1: int, x2: float, y2: float, f2: int,
                 instr: str = "Proceed", is_ramp: int = 0, extra_w: float = 0.0):
        w = round(_dist_3d(x1, y1, f1, x2, y2, f2) + extra_w, 2)
        edges.append((str(uuid.uuid4()), fac_id, u, v, w, instr, is_ramp))
        edges.append((str(uuid.uuid4()), fac_id, v, u, w, instr, is_ramp))

    for lvl, fid in [(1, "floor-annex-1"), (2, "floor-annex-2")]:
        p = f"annex-f{lvl}"
        if lvl == 1:
            add_node(f"{p}-gate", fid, lvl, "entrance", "Annex Entry Gate", 5.0, 20.0)
        add_node(f"{p}-j-w", fid, lvl, "intersection", f"L{lvl} Entry Junction", 14.0, 20.0)
        add_node(f"{p}-j-e", fid, lvl, "intersection", f"L{lvl} East Turn", 66.0, 20.0)
        add_node(f"{p}-ramp", fid, lvl, "ramp", f"L{lvl} Ramp", 72.0, 20.0)
        if lvl == 1:
            add_edge(f"{p}-gate", f"{p}-j-w", 5.0, 20.0, lvl, 14.0, 20.0, lvl)
        add_edge(f"{p}-j-e", f"{p}-ramp", 66.0, 20.0, lvl, 72.0, 20.0, lvl)

        prev = f"{p}-j-w"
        prev_x = 14.0
        for idx in range(8):
            bx = 20.0 + idx * 6.0
            wp = f"{p}-wp-{idx+1}"
            add_node(wp, fid, lvl, "intersection", f"L{lvl} Lane {idx+1}", bx, 20.0)
            add_edge(prev, wp, prev_x, 20.0, lvl, bx, 20.0, lvl)
            prev, prev_x = wp, bx

            for side_idx, (row_lbl, sy) in enumerate([("N", 10.0), ("S", 30.0)]):
                s_num = idx * 2 + side_idx + 1
                sid = f"slot-anx-f{lvl}-{s_num:02d}"
                scode = f"ANX-L{lvl}-{row_lbl}{idx+1:02d}"
                snid = f"{p}-s-{row_lbl.lower()}{idx+1:02d}"
                add_node(snid, fid, lvl, "slot", scode, bx, sy, sid=sid)
                add_edge(wp, snid, bx, 20.0, lvl, bx, sy, lvl, f"Park in {scode}")
                stype = "EV" if idx == 0 else ("ACCESSIBLE" if idx == 1 else "STANDARD")
                status = "OCCUPIED" if (lvl == 1 and idx < 5) or (lvl == 2 and idx < 2) else "AVAILABLE"
                conn.execute(
                    """INSERT INTO parking_slots
                       (id, slot_code, facility_id, floor_id, slot_type, status, is_covered, has_ev_charger, near_elevator, distance_from_entrance, node_id, x, y, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sid, scode, fac_id, fid, stype, status,
                        1 if lvl == 1 else 0,
                        1 if stype == "EV" else 0,
                        1 if idx == 3 else 0,
                        round(abs(bx - 5.0) + 10.0 + (lvl - 1) * 26.0, 1),
                        snid, bx, sy, now,
                    ),
                )
        add_edge(prev, f"{p}-j-e", prev_x, 20.0, lvl, 66.0, 20.0, lvl)

    add_edge("annex-f1-ramp", "annex-f2-ramp", 72.0, 20.0, 1, 72.0, 20.0, 2, "Take ramp to Level 2", is_ramp=1, extra_w=12.0)

    conn.executemany(
        """INSERT INTO navigation_nodes (id, facility_id, floor_id, floor_level, node_type, label, x, y, slot_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        nodes,
    )
    conn.executemany(
        """INSERT INTO navigation_edges (id, facility_id, from_node_id, to_node_id, weight, instruction, is_ramp)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        edges,
    )


def _seed_occupancy_history(conn) -> None:
    """Generate 21 days of hourly occupancy history and O(1) precomputed aggregates."""
    rng = random.Random(301)
    predictor = AvailabilityPredictor(ewma_alpha=0.35)
    floors = conn.execute("SELECT id, facility_id, floor_level, total_capacity FROM floors").fetchall()
    base_time = datetime.now(timezone.utc) - timedelta(days=21)
    history_rows: list[tuple] = []

    for day_offset in range(21):
        day_dt = base_time + timedelta(days=day_offset)
        dow = day_dt.weekday()
        weekend_factor = 0.55 if dow >= 5 else 1.0

        for hour in range(24):
            # Realistic campus demand curve: peak 09:00-14:00, moderate 15:00-18:00, low night
            if 8 <= hour <= 13:
                base_demand = 0.78
            elif 14 <= hour <= 17:
                base_demand = 0.62
            elif 18 <= hour <= 21:
                base_demand = 0.38
            else:
                base_demand = 0.15

            rec_time = day_dt.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()
            for fl in floors:
                cap = fl["total_capacity"]
                floor_bias = 1.0 if fl["floor_level"] == 1 else (0.78 if fl["floor_level"] == 2 else 0.52)
                noise = rng.uniform(-0.08, 0.08)
                rate = min(0.96, max(0.05, base_demand * weekend_factor * floor_bias + noise))
                occ = round(cap * rate)
                res = max(0, min(cap - occ, round(occ * 0.1)))
                history_rows.append(
                    (
                        str(uuid.uuid4()),
                        fl["facility_id"],
                        fl["id"],
                        occ,
                        res,
                        cap,
                        dow,
                        hour,
                        rec_time,
                    )
                )
                predictor.record_observation(
                    facility_id=fl["facility_id"],
                    floor_id=fl["id"],
                    day_of_week=dow,
                    hour_bucket=hour,
                    occupied_count=occ + res,
                    total_capacity=cap,
                )

    conn.executemany(
        """INSERT INTO occupancy_history
           (id, facility_id, floor_id, occupied_count, reserved_count, total_capacity, day_of_week, hour_bucket, recorded_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        history_rows,
    )

    agg_rows = [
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
        )
        for _, agg in predictor._buckets.items()
    ]
    conn.executemany(
        """INSERT INTO occupancy_aggregates
           (bucket_key, facility_id, floor_id, day_of_week, hour_bucket, sample_count, occupancy_rate_sum, ewma_rate, last_observed_rate)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        agg_rows,
    )
