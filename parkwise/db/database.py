"""SQLite Database Manager with normalized schema, indexes, and atomic transactions."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "parkwise.db"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('DRIVER', 'ADMIN')),
    vehicle_type TEXT NOT NULL DEFAULT 'SEDAN',
    license_plate TEXT NOT NULL DEFAULT '',
    preferred_preference TEXT NOT NULL DEFAULT 'BALANCED',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS administrators (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL DEFAULT 'Facility Operations',
    access_level TEXT NOT NULL DEFAULT 'SUPER_ADMIN',
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS parking_facilities (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    total_floors INTEGER NOT NULL CHECK (total_floors >= 1),
    entrance_node_id TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS floors (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL,
    floor_level INTEGER NOT NULL,
    name TEXT NOT NULL,
    total_capacity INTEGER NOT NULL DEFAULT 0,
    distance_from_entrance REAL NOT NULL DEFAULT 10.0,
    is_restricted INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (facility_id, floor_level),
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS parking_slots (
    id TEXT PRIMARY KEY,
    slot_code TEXT NOT NULL UNIQUE,
    facility_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    slot_type TEXT NOT NULL CHECK (slot_type IN ('STANDARD', 'LARGE', 'EV', 'ACCESSIBLE', 'MOTORCYCLE', 'COVERED')),
    status TEXT NOT NULL CHECK (status IN ('AVAILABLE', 'OCCUPIED', 'RESERVED', 'MAINTENANCE')),
    is_covered INTEGER NOT NULL DEFAULT 0,
    has_ev_charger INTEGER NOT NULL DEFAULT 0,
    near_elevator INTEGER NOT NULL DEFAULT 0,
    distance_from_entrance REAL NOT NULL DEFAULT 20.0,
    node_id TEXT NOT NULL DEFAULT '',
    x REAL NOT NULL DEFAULT 0.0,
    y REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    FOREIGN KEY (floor_id) REFERENCES floors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    slot_id TEXT NOT NULL,
    facility_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    cancelled_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (slot_id) REFERENCES parking_slots(id) ON DELETE CASCADE,
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    FOREIGN KEY (floor_id) REFERENCES floors(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_active_slot_reservation
    ON reservations(slot_id) WHERE status = 'ACTIVE';

CREATE TABLE IF NOT EXISTS parking_history (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    reservation_id TEXT,
    slot_id TEXT NOT NULL,
    slot_code TEXT NOT NULL,
    facility_name TEXT NOT NULL,
    floor_name TEXT NOT NULL,
    action TEXT NOT NULL,
    distance_meters REAL NOT NULL DEFAULT 0.0,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS occupancy_history (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    occupied_count INTEGER NOT NULL,
    reserved_count INTEGER NOT NULL,
    total_capacity INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,
    hour_bucket INTEGER NOT NULL,
    recorded_at TEXT NOT NULL,
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    FOREIGN KEY (floor_id) REFERENCES floors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS occupancy_aggregates (
    bucket_key TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    day_of_week INTEGER NOT NULL,
    hour_bucket INTEGER NOT NULL,
    sample_count INTEGER NOT NULL,
    occupancy_rate_sum REAL NOT NULL,
    ewma_rate REAL NOT NULL,
    last_observed_rate REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS navigation_nodes (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL,
    floor_id TEXT NOT NULL,
    floor_level INTEGER NOT NULL,
    node_type TEXT NOT NULL,
    label TEXT NOT NULL,
    x REAL NOT NULL,
    y REAL NOT NULL,
    slot_id TEXT,
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    FOREIGN KEY (floor_id) REFERENCES floors(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS navigation_edges (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL,
    from_node_id TEXT NOT NULL,
    to_node_id TEXT NOT NULL,
    weight REAL NOT NULL CHECK (weight >= 0),
    instruction TEXT NOT NULL DEFAULT 'Proceed',
    is_ramp INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    FOREIGN KEY (from_node_id) REFERENCES navigation_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (to_node_id) REFERENCES navigation_nodes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_slots_facility_floor_status
    ON parking_slots(facility_id, floor_id, status);
CREATE INDEX IF NOT EXISTS idx_slots_code
    ON parking_slots(slot_code);
CREATE INDEX IF NOT EXISTS idx_reservations_user_status
    ON reservations(user_id, status);
CREATE INDEX IF NOT EXISTS idx_reservations_facility_status
    ON reservations(facility_id, status);
CREATE INDEX IF NOT EXISTS idx_history_user_time
    ON parking_history(user_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_occupancy_fac_floor_time
    ON occupancy_history(facility_id, floor_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_nav_nodes_facility
    ON navigation_nodes(facility_id, floor_id);
CREATE INDEX IF NOT EXISTS idx_nav_edges_facility_from
    ON navigation_edges(facility_id, from_node_id);
"""


class Database:
    """Thread-safe SQLite wrapper supporting explicit immediate transactions."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = str(db_path)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def init_schema(self) -> None:
        conn = self.connect()
        try:
            conn.executescript(SCHEMA_SQL)
        finally:
            conn.close()

    @contextmanager
    def transaction(self, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;" if immediate else "BEGIN;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()
