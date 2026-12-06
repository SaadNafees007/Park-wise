"""FastAPI Application Factory & REST API for ParkWise."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from parkwise.algorithms.benchmarks import (
    ALGORITHM_CATALOG,
    benchmark_pathfinding,
    benchmark_recommendation,
    benchmark_searching,
    benchmark_sorting,
)
from parkwise.api.schemas import (
    AdminFacilityCreateRequest,
    AdminFloorCreateRequest,
    AdminFloorRestrictionRequest,
    AdminSlotCreateRequest,
    AdminSlotStatusRequest,
    BenchmarkRunRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RecommendationRequest,
    RegisterRequest,
    ReservationCreateRequest,
)
from parkwise.db.database import DEFAULT_DB_PATH, Database
from parkwise.db.seed import seed_database
from parkwise.services.auth import (
    AuthUser,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from parkwise.services.parking_service import (
    ConflictError,
    NotFoundError,
    ParkingService,
    ValidationError,
)

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


def create_app(db_path: str | Path = DEFAULT_DB_PATH) -> FastAPI:
    db = Database(db_path=db_path)
    seed_database(db)
    service = ParkingService(db)

    app = FastAPI(
        title="ParkWise — Smart Parking Slot Prediction & Navigation System",
        description="CSC301 Design and Analysis of Algorithms Project (COMSATS University Islamabad)",
        version="1.0.0",
    )
    app.state.db = db
    app.state.service = service

    def get_current_user(
        authorization: Optional[str] = Header(default=None),
    ) -> AuthUser:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid Authorization header",
            )
        token = authorization.split(" ", 1)[1].strip()
        user = decode_access_token(token)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            )
        return user

    def require_admin(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrator privileges required",
            )
        return user

    # ------------------------------------------------------------------
    # Static & Page Routes
    # ------------------------------------------------------------------
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def root_page():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/driver", include_in_schema=False)
    def driver_page():
        return FileResponse(STATIC_DIR / "driver.html")

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(STATIC_DIR / "admin.html")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "system": "ParkWise DAA Engine"}

    # ------------------------------------------------------------------
    # Authentication & Profile
    # ------------------------------------------------------------------
    @app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
    def register(req: RegisterRequest):
        email = req.email.strip().lower()
        if "@" not in email or "." not in email:
            raise HTTPException(status_code=400, detail="Invalid email format")
        uid = f"user-{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        try:
            with db.transaction(immediate=True) as conn:
                conn.execute(
                    """INSERT INTO users
                       (id, email, full_name, password_hash, role, vehicle_type, license_plate, preferred_preference, created_at)
                       VALUES (?, ?, ?, ?, 'DRIVER', ?, ?, ?, ?)""",
                    (
                        uid,
                        email,
                        req.full_name.strip(),
                        hash_password(req.password),
                        req.vehicle_type,
                        req.license_plate.strip().upper(),
                        req.preferred_preference,
                        now,
                    ),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Email is already registered")

        auth_user = AuthUser(
            user_id=uid, email=email, full_name=req.full_name.strip(), role="DRIVER"
        )
        token = create_access_token(auth_user)
        return {
            "access_token": token,
            "user": {
                "id": uid,
                "email": email,
                "full_name": req.full_name.strip(),
                "role": "DRIVER",
                "vehicle_type": req.vehicle_type,
                "license_plate": req.license_plate.strip().upper(),
                "preferred_preference": req.preferred_preference,
            },
        }

    @app.post("/api/auth/login")
    def login(req: LoginRequest):
        email = req.email.strip().lower()
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()
        finally:
            conn.close()
        if not row or not verify_password(req.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        auth_user = AuthUser(
            user_id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            role=row["role"],
        )
        token = create_access_token(auth_user)
        return {
            "access_token": token,
            "user": {
                "id": row["id"],
                "email": row["email"],
                "full_name": row["full_name"],
                "role": row["role"],
                "vehicle_type": row["vehicle_type"],
                "license_plate": row["license_plate"],
                "preferred_preference": row["preferred_preference"],
            },
        }

    @app.get("/api/auth/me")
    def get_me(user: AuthUser = Depends(get_current_user)):
        conn = db.connect()
        try:
            row = conn.execute(
                """SELECT id, email, full_name, role, vehicle_type, license_plate, preferred_preference, created_at
                   FROM users WHERE id = ?""",
                (user.user_id,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="User not found")
            return dict(row)
        finally:
            conn.close()

    @app.put("/api/auth/profile")
    def update_profile(
        req: ProfileUpdateRequest, user: AuthUser = Depends(get_current_user)
    ):
        with db.transaction(immediate=True) as conn:
            conn.execute(
                """UPDATE users
                   SET full_name = ?, vehicle_type = ?, license_plate = ?, preferred_preference = ?
                   WHERE id = ?""",
                (
                    req.full_name.strip(),
                    req.vehicle_type,
                    req.license_plate.strip().upper(),
                    req.preferred_preference,
                    user.user_id,
                ),
            )
            row = conn.execute(
                """SELECT id, email, full_name, role, vehicle_type, license_plate, preferred_preference
                   FROM users WHERE id = ?""",
                (user.user_id,),
            ).fetchone()
        return dict(row)

    # ------------------------------------------------------------------
    # Facilities, Slots, Recommendations, Navigation, Reservations, Predictions
    # ------------------------------------------------------------------
    @app.get("/api/facilities")
    def list_facilities():
        return {"facilities": service.list_facilities()}

    @app.get("/api/facilities/{facility_id}")
    def get_facility(facility_id: str):
        try:
            return service.get_facility_details(facility_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/facilities/{facility_id}/slots")
    def get_facility_slots(
        facility_id: str,
        floor_id: Optional[str] = Query(default=None),
        sort_by: str = Query(default="slot_code", pattern="^(slot_code|distance)$"),
        sort_algo: str = Query(default="heap", pattern="^(heap|merge)$"),
    ):
        return service.get_slots(
            facility_id=facility_id,
            floor_id=floor_id,
            sort_by=sort_by,
            sort_algo=sort_algo,
        )

    @app.post("/api/recommendations")
    def get_recommendations(
        req: RecommendationRequest, user: AuthUser = Depends(get_current_user)
    ):
        try:
            return service.recommend(
                facility_id=req.facility_id,
                vehicle_type=req.vehicle_type,
                preference=req.preference,
                k=req.k,
                entrance_node_id=req.entrance_node_id,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/navigation/{facility_id}/{slot_id}")
    def navigate(
        facility_id: str,
        slot_id: str,
        entrance_node_id: Optional[str] = Query(default=None),
        user: AuthUser = Depends(get_current_user),
    ):
        try:
            return service.navigate_to_slot(
                facility_id=facility_id,
                slot_id=slot_id,
                entrance_node_id=entrance_node_id,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/reservations", status_code=status.HTTP_201_CREATED)
    def create_reservation(
        req: ReservationCreateRequest, user: AuthUser = Depends(get_current_user)
    ):
        try:
            return service.reserve_slot(
                user_id=user.user_id,
                slot_id=req.slot_id,
                vehicle_type=req.vehicle_type,
                duration_minutes=req.duration_minutes,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/reservations/my")
    def my_reservations(user: AuthUser = Depends(get_current_user)):
        return {"reservations": service.get_user_reservations(user.user_id)}

    @app.post("/api/reservations/{reservation_id}/cancel")
    def cancel_my_reservation(
        reservation_id: str, user: AuthUser = Depends(get_current_user)
    ):
        try:
            return service.cancel_reservation(
                user_id=user.user_id,
                reservation_id=reservation_id,
                is_admin=(user.role == "ADMIN"),
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.post("/api/reservations/{reservation_id}/complete")
    def complete_my_reservation(
        reservation_id: str, user: AuthUser = Depends(get_current_user)
    ):
        try:
            return service.complete_reservation(
                user_id=user.user_id,
                reservation_id=reservation_id,
                is_admin=(user.role == "ADMIN"),
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.get("/api/history/my")
    def my_history(user: AuthUser = Depends(get_current_user)):
        return {"history": service.get_user_history(user.user_id)}

    @app.get("/api/predictions/{facility_id}")
    def get_predictions(
        facility_id: str, hours_ahead: int = Query(default=6, ge=1, le=24)
    ):
        try:
            return service.predict_facility_availability(
                facility_id=facility_id, hours_ahead=hours_ahead
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    # ------------------------------------------------------------------
    # Administrator Endpoints
    # ------------------------------------------------------------------
    @app.get("/api/admin/dashboard")
    def admin_dashboard(
        facility_id: Optional[str] = Query(default=None),
        admin: AuthUser = Depends(require_admin),
    ):
        return service.admin_dashboard_summary(facility_id=facility_id)

    @app.get("/api/admin/search-slot")
    def admin_search_slot(
        slot_code: str = Query(..., min_length=1),
        admin: AuthUser = Depends(require_admin),
    ):
        return service.admin_search_slot(slot_code=slot_code)

    @app.post("/api/admin/facilities", status_code=status.HTTP_201_CREATED)
    def admin_add_facility(
        req: AdminFacilityCreateRequest, admin: AuthUser = Depends(require_admin)
    ):
        try:
            return service.admin_create_facility(
                code=req.code,
                name=req.name,
                address=req.address,
                description=req.description,
            )
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.post("/api/admin/floors", status_code=status.HTTP_201_CREATED)
    def admin_add_floor(
        req: AdminFloorCreateRequest, admin: AuthUser = Depends(require_admin)
    ):
        try:
            return service.admin_create_floor(
                facility_id=req.facility_id,
                floor_level=req.floor_level,
                name=req.name,
                distance_from_entrance=req.distance_from_entrance,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.patch("/api/admin/floors/{floor_id}/restriction")
    def admin_restrict_floor(
        floor_id: str,
        req: AdminFloorRestrictionRequest,
        admin: AuthUser = Depends(require_admin),
    ):
        try:
            return service.admin_toggle_floor_restriction(
                floor_id=floor_id, is_restricted=req.is_restricted
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/admin/slots", status_code=status.HTTP_201_CREATED)
    def admin_add_slot(
        req: AdminSlotCreateRequest, admin: AuthUser = Depends(require_admin)
    ):
        try:
            return service.admin_create_slot(
                facility_id=req.facility_id,
                floor_id=req.floor_id,
                slot_code=req.slot_code,
                slot_type=req.slot_type,
                is_covered=req.is_covered,
                has_ev_charger=req.has_ev_charger,
                near_elevator=req.near_elevator,
                distance_from_entrance=req.distance_from_entrance,
                x=req.x,
                y=req.y,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.patch("/api/admin/slots/{slot_id}/status")
    def admin_change_slot_status(
        slot_id: str,
        req: AdminSlotStatusRequest,
        admin: AuthUser = Depends(require_admin),
    ):
        try:
            return service.admin_update_slot_status(
                slot_id=slot_id, new_status=req.status
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/admin/reservations/{reservation_id}/cancel")
    def admin_cancel_reservation(
        reservation_id: str, admin: AuthUser = Depends(require_admin)
    ):
        try:
            return service.cancel_reservation(
                user_id=admin.user_id, reservation_id=reservation_id, is_admin=True
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.get("/api/admin/algorithms/catalog")
    def admin_algorithm_catalog(admin: AuthUser = Depends(require_admin)):
        return {"algorithms": ALGORITHM_CATALOG}

    @app.post("/api/admin/benchmarks/run")
    def admin_run_benchmarks(
        req: BenchmarkRunRequest, admin: AuthUser = Depends(require_admin)
    ):
        sizes = [100, 1000, 10000, 50000] if req.include_50k else [100, 1000, 10000]
        payload: dict = {
            "distribution": req.distribution,
            "sizes": sizes,
        }
        if req.suite in ("all", "sorting"):
            payload["sorting"] = benchmark_sorting(
                sizes=sizes, distribution=req.distribution, repeats=2
            )
        if req.suite in ("all", "searching"):
            payload["searching"] = benchmark_searching(
                sizes=sizes, queries_per_size=150
            )
        if req.suite in ("all", "recommendation"):
            payload["recommendation"] = benchmark_recommendation(sizes=sizes, k=5)
        if req.suite in ("all", "pathfinding"):
            fac_id = req.facility_id or "fac-cui-central"
            graph = service.facility_graphs.get(fac_id)
            src = "cui-f1-gate-main" if fac_id == "fac-cui-central" else None
            targets = (
                ["cui-f1-s-a04", "cui-f2-s-b08", "cui-f3-s-a10"]
                if fac_id == "fac-cui-central"
                else None
            )
            payload["pathfinding"] = benchmark_pathfinding(
                graph=graph, source_node_id=src, target_node_ids=targets
            )
        return payload

    return app
