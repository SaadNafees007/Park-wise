"""Pydantic request validation schemas for ParkWise API."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    full_name: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=6, max_length=100)
    vehicle_type: Literal["SEDAN", "SUV", "EV", "MOTORCYCLE", "ACCESSIBLE"] = "SEDAN"
    license_plate: str = Field(default="", max_length=24)
    preferred_preference: Literal[
        "BALANCED", "NEAR_ENTRANCE", "COVERED", "EV_CHARGING", "NEAR_ELEVATOR", "LOW_CONGESTION"
    ] = "BALANCED"


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=4, max_length=100)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=80)
    vehicle_type: Literal["SEDAN", "SUV", "EV", "MOTORCYCLE", "ACCESSIBLE"]
    license_plate: str = Field(default="", max_length=24)
    preferred_preference: Literal[
        "BALANCED", "NEAR_ENTRANCE", "COVERED", "EV_CHARGING", "NEAR_ELEVATOR", "LOW_CONGESTION"
    ]


class RecommendationRequest(BaseModel):
    facility_id: str = Field(..., min_length=1)
    vehicle_type: Literal["SEDAN", "SUV", "EV", "MOTORCYCLE", "ACCESSIBLE"] = "SEDAN"
    preference: Literal[
        "BALANCED", "NEAR_ENTRANCE", "COVERED", "EV_CHARGING", "NEAR_ELEVATOR", "LOW_CONGESTION"
    ] = "BALANCED"
    k: int = Field(default=5, ge=1, le=20)
    entrance_node_id: Optional[str] = None


class ReservationCreateRequest(BaseModel):
    slot_id: str = Field(..., min_length=1)
    vehicle_type: Literal["SEDAN", "SUV", "EV", "MOTORCYCLE", "ACCESSIBLE"] = "SEDAN"
    duration_minutes: int = Field(default=120, ge=15, le=720)


class AdminFacilityCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=3, max_length=100)
    address: str = Field(..., min_length=3, max_length=200)
    description: str = Field(default="", max_length=300)


class AdminFloorCreateRequest(BaseModel):
    facility_id: str = Field(..., min_length=1)
    floor_level: int = Field(..., ge=1, le=20)
    name: str = Field(..., min_length=2, max_length=80)
    distance_from_entrance: float = Field(..., ge=1.0, le=1000.0)


class AdminFloorRestrictionRequest(BaseModel):
    is_restricted: bool


class AdminSlotCreateRequest(BaseModel):
    facility_id: str = Field(..., min_length=1)
    floor_id: str = Field(..., min_length=1)
    slot_code: str = Field(..., min_length=2, max_length=24)
    slot_type: Literal["STANDARD", "LARGE", "EV", "ACCESSIBLE", "MOTORCYCLE", "COVERED"] = "STANDARD"
    is_covered: bool = False
    has_ev_charger: bool = False
    near_elevator: bool = False
    distance_from_entrance: float = Field(default=25.0, ge=1.0, le=2000.0)
    x: float = Field(default=40.0, ge=0.0, le=100.0)
    y: float = Field(default=20.0, ge=0.0, le=100.0)


class AdminSlotStatusRequest(BaseModel):
    status: Literal["AVAILABLE", "OCCUPIED", "RESERVED", "MAINTENANCE"]


class BenchmarkRunRequest(BaseModel):
    suite: Literal["all", "sorting", "searching", "recommendation", "pathfinding"] = "all"
    distribution: Literal["random", "sorted", "reverse_sorted", "duplicate_heavy"] = "random"
    include_50k: bool = True
    facility_id: Optional[str] = None
