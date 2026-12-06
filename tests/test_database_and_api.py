"""Integration, RBAC, and atomic concurrency tests for ParkWise DB & API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from parkwise.api.app import create_app


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_parkwise.db"
    app = create_app(db_path=db_file)
    with TestClient(app) as tc:
        yield tc


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()


def test_auth_and_rbac_protection(client: TestClient):
    # Register a new driver
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "new.driver@comsats.edu.pk",
            "full_name": "Test Driver",
            "password": "Password123",
            "vehicle_type": "SEDAN",
            "license_plate": "ISB-777",
        },
    )
    assert reg.status_code == 201
    driver_token = reg.json()["access_token"]

    # Driver cannot access admin endpoints
    admin_resp = client.get(
        "/api/admin/dashboard",
        headers={"Authorization": f"Bearer {driver_token}"},
    )
    assert admin_resp.status_code == 403

    # Admin can access admin endpoints
    admin_login = _login(client, "admin@parkwise.edu.pk", "Admin@123")
    admin_token = admin_login["access_token"]
    ok_resp = client.get(
        "/api/admin/dashboard",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["global_kpis"]["total_slots"] >= 100


def test_driver_recommendation_navigation_reservation_lifecycle(client: TestClient):
    login = _login(client, "saad.nafees@comsats.edu.pk", "Driver@123")
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    # 1. Recommend top-5 slots
    rec_resp = client.post(
        "/api/recommendations",
        headers=headers,
        json={
            "facility_id": "fac-cui-central",
            "vehicle_type": "SEDAN",
            "preference": "BALANCED",
            "k": 5,
        },
    )
    assert rec_resp.status_code == 200
    rec_data = rec_resp.json()
    assert len(rec_data["recommendations"]) == 5
    chosen_slot_id = rec_data["recommendations"][0]["slot_id"]

    # 2. Shortest-path A* + Dijkstra verification
    nav_resp = client.get(
        f"/api/navigation/fac-cui-central/{chosen_slot_id}", headers=headers
    )
    assert nav_resp.status_code == 200
    nav_data = nav_resp.json()
    assert nav_data["reachable"] is True
    assert nav_data["algorithm_comparison"]["optimal_cost_verified"] is True
    assert len(nav_data["directions"]) >= 1

    # 3. Reserve slot
    res_resp = client.post(
        "/api/reservations",
        headers=headers,
        json={"slot_id": chosen_slot_id, "vehicle_type": "SEDAN"},
    )
    assert res_resp.status_code == 201
    res_id = res_resp.json()["reservation_id"]

    # 4. Duplicate reservation on same slot fails with 409 Conflict
    dup_resp = client.post(
        "/api/reservations",
        headers=headers,
        json={"slot_id": chosen_slot_id, "vehicle_type": "SEDAN"},
    )
    assert dup_resp.status_code == 409

    # 5. Cancel reservation restores slot availability
    cancel_resp = client.post(
        f"/api/reservations/{res_id}/cancel", headers=headers
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    # 6. Predictions endpoint returns O(1) forecasts
    pred_resp = client.get("/api/predictions/fac-cui-central?hours_ahead=4")
    assert pred_resp.status_code == 200
    assert len(pred_resp.json()["horizon"]) == 4


def test_concurrent_reservation_conflict_prevention(tmp_path):
    db_file = tmp_path / "concurrent_parkwise.db"
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        d1 = _login(client, "saad.nafees@comsats.edu.pk", "Driver@123")["access_token"]
        d2 = _login(client, "eruj.kashif@comsats.edu.pk", "Driver@123")["access_token"]

        # Pick an available EV slot (compatible with both SEDAN and EV)
        slots_resp = client.get("/api/facilities/fac-cui-central/slots")
        ev_avail = [
            s for s in slots_resp.json()["slots"]
            if s["slot_type"] == "EV" and s["status"] == "AVAILABLE"
        ]
        assert len(ev_avail) >= 1
        target_slot_id = ev_avail[0]["id"]

        def attempt(token: str, vtype: str) -> int:
            r = client.post(
                "/api/reservations",
                headers={"Authorization": f"Bearer {token}"},
                json={"slot_id": target_slot_id, "vehicle_type": vtype},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(attempt, d1, "SEDAN")
            f2 = pool.submit(attempt, d2, "EV")
            codes = sorted([f1.result(), f2.result()])

        assert codes == [201, 409]


def test_admin_crud_and_search_comparison(client: TestClient):
    admin = _login(client, "admin@parkwise.edu.pk", "Admin@123")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    search_resp = client.get(
        "/api/admin/search-slot?slot_code=CUI-F1-A03", headers=headers
    )
    assert search_resp.status_code == 200
    sdata = search_resp.json()
    assert sdata["found"] is True
    assert sdata["comparisons"]["hash_table"]["comparisons"] == 1

    # Add a new slot
    create_slot = client.post(
        "/api/admin/slots",
        headers=headers,
        json={
            "facility_id": "fac-cui-central",
            "floor_id": "floor-cui-3",
            "slot_code": "CUI-F3-Z99",
            "slot_type": "STANDARD",
            "is_covered": False,
            "has_ev_charger": False,
            "near_elevator": False,
            "distance_from_entrance": 88.0,
            "x": 50.0,
            "y": 20.0,
        },
    )
    assert create_slot.status_code == 201
    new_slot_id = create_slot.json()["id"]

    # Toggle slot status to MAINTENANCE
    patch_resp = client.patch(
        f"/api/admin/slots/{new_slot_id}/status",
        headers=headers,
        json={"status": "MAINTENANCE"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "MAINTENANCE"
