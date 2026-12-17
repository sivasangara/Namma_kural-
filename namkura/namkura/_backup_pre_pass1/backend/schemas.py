"""Pydantic schemas (request/response contracts)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

# Allowed vocabularies ------------------------------------------------------

SEVERITIES = {"High", "Medium", "Low"}
STATUSES = {
    "Reported",
    "Verified",
    "Assigned",
    "In Progress",
    "Resolved",
    "Rejected",
}
CATEGORIES = {
    "Road",
    "Garbage",
    "Water",
    "Drainage",
    "Street Light",
    "Tree",
    "Public Safety",
    "Other",
}


# --- Users ---
class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    mobile: str = Field(..., min_length=6, max_length=20)
    email: Optional[str] = Field(None, max_length=160)


# --- AI ---
class AIAnalyzeRequest(BaseModel):
    # Optional citizen hint used by the Prototype analyzer to simulate a
    # detection. Ignored when a real model (AI_MODE=yolo) is connected.
    hint: Optional[str] = None


class AIAnalyzeResponse(BaseModel):
    detected_issue: str
    category: str
    confidence: float
    severity: str
    severity_reason: str
    mode: str  # "prototype" | "yolo"
    label: str  # human-facing label, e.g. "Prototype AI Analysis"


# --- Complaints ---
class ComplaintCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    mobile: str = Field(..., min_length=6, max_length=20)
    email: Optional[str] = None

    category: str
    description: Optional[str] = None
    ai_detected_issue: Optional[str] = None
    ai_confidence: Optional[float] = None
    ai_mode: Optional[str] = "prototype"
    severity: str = "Medium"
    severity_reason: Optional[str] = None

    latitude: float
    longitude: float
    gps_accuracy: Optional[float] = None
    address: Optional[str] = None
    locality: Optional[str] = None
    taluk: Optional[str] = None
    district: Optional[str] = None
    zone: Optional[str] = None
    ward: Optional[str] = None

    image_url: Optional[str] = None


class StatusUpdateCreate(BaseModel):
    status: str
    remarks: Optional[str] = None
    updated_by: Optional[str] = "Authority"


class StatusUpdateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    remarks: Optional[str]
    updated_by: Optional[str]
    created_at: datetime


class ComplaintOut(BaseModel):
    """Public-safe complaint representation.

    Citizen contact details (name/mobile/email) are intentionally NOT included.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_code: str
    category: str
    description: Optional[str]
    ai_detected_issue: Optional[str]
    ai_confidence: Optional[float]
    ai_mode: Optional[str]
    severity: str
    severity_reason: Optional[str]
    latitude: float
    longitude: float
    gps_accuracy: Optional[float]
    address: Optional[str]
    locality: Optional[str]
    taluk: Optional[str]
    district: Optional[str]
    zone: Optional[str]
    ward: Optional[str]
    suggested_authority: Optional[str]
    status: str
    image_url: Optional[str]
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    status_history: list[StatusUpdateOut] = []


class ComplaintAdminOut(ComplaintOut):
    """Authorized view for the authority dashboard — adds citizen contact."""

    citizen_name: Optional[str] = None
    citizen_mobile: Optional[str] = None
    citizen_email: Optional[str] = None


class ComplaintCreated(BaseModel):
    complaint_code: str
    message: str
    complaint: ComplaintOut


# --- Map ---
class MapMarker(BaseModel):
    complaint_code: str
    category: str
    severity: str
    status: str
    locality: Optional[str]
    latitude: float
    longitude: float
    created_at: datetime
    is_demo: bool


# --- Analytics ---
class AnalyticsResponse(BaseModel):
    totals: dict
    by_category: dict
    by_severity: dict
    by_status: dict
    by_locality: dict
    over_time: list
    avg_resolution_hours: Optional[float]
    hotspots: list
    recurring: list
    is_computed: bool
    note: str


# --- Departments / routing ---
class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: str
    description: Optional[str]
    active: bool


class DepartmentUpsert(BaseModel):
    name: str
    category: str
    description: Optional[str] = None
    active: bool = True


# --- Locations ---
class LocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    locality: str
    taluk: Optional[str]
    district: Optional[str]
    zone: Optional[str]
    ward: Optional[str]
    latitude: float
    longitude: float


class LocationUpsert(BaseModel):
    locality: str
    taluk: Optional[str] = None
    district: Optional[str] = None
    zone: Optional[str] = None
    ward: Optional[str] = None
    latitude: float
    longitude: float


# --- Reverse geocode ---
class ReverseGeocodeResponse(BaseModel):
    latitude: float
    longitude: float
    address: Optional[str]
    locality: Optional[str]
    taluk: Optional[str]
    district: Optional[str]
    zone: Optional[str]
    ward: Optional[str]
    source: str  # "nominatim" | "offline" | "unavailable"
