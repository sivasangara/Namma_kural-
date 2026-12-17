"""Pydantic schemas (request/response contracts)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models import RAPID_KINDS, RAPID_STATUSES
from validators import EMAIL_RE, normalize_mobile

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


# --- Accounts, login, registration ---
# The client never supplies a role. Registration always yields a citizen, and
# only an existing admin can change a role (routes/admin.py).
class RegisterRequest(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=160)
    email: Optional[str] = Field(None, max_length=160)
    mobile: Optional[str] = Field(None, min_length=10, max_length=20)
    password: str = Field(..., min_length=8, max_length=300)
    confirm_password: str = Field(..., min_length=8, max_length=300)
    preferred_language: str = Field("en", max_length=8)
    consent_terms: bool = False

    @model_validator(mode="after")
    def _validate(self) -> "RegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("passwords_do_not_match")
        if not self.consent_terms:
            raise ValueError("consent_required")
        if not self.email and not self.mobile:
            raise ValueError("email_or_mobile_required")
        if self.email and not EMAIL_RE.match(self.email.strip().lower()):
            raise ValueError("invalid_email")
        if self.mobile and not normalize_mobile(self.mobile):
            raise ValueError("invalid_mobile")
        return self


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=200)
    password: str = Field(..., min_length=1, max_length=300)
    remember: bool = False


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    display_name: str
    role: str
    preferred_language: str
    is_verified: bool
    email: Optional[str] = None
    mobile: Optional[str] = None
    username: Optional[str] = None


class LoginResponse(BaseModel):
    token: str
    expires_at: int
    account: AccountOut
    message: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=200)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=300)
    confirm_password: str = Field(..., min_length=8, max_length=300)

    @model_validator(mode="after")
    def _validate(self) -> "ResetPasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("passwords_do_not_match")
        return self


class VerifyAccountRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=300)
    new_password: str = Field(..., min_length=8, max_length=300)
    confirm_password: str = Field(..., min_length=8, max_length=300)

    @model_validator(mode="after")
    def _validate(self) -> "ChangePasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("passwords_do_not_match")
        if self.new_password == self.current_password:
            raise ValueError("password_unchanged")
        return self


class ProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(None, min_length=2, max_length=160)
    preferred_language: Optional[str] = Field(None, max_length=8)


class AccountAdminUpdate(BaseModel):
    """Admin-only account management. Nothing here accepts a password."""

    role: Optional[str] = None
    department_id: Optional[int] = None
    is_active: Optional[bool] = None


# --- Auth ---
class EmailTokenRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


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
    # `updated_by` is deliberately not accepted: the server records the
    # authenticated staff account, so an update can never be attributed to
    # someone who did not make it.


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


# --- Namma AI assistant ---
class AssistantTurn(BaseModel):
    """One earlier message in the conversation.

    History is a convenience, not a source of truth: the route caps how many
    turns it accepts and how long each may be, and nothing in it can change
    what the caller is allowed to see.
    """

    role: str = Field("user", max_length=16)
    text: str = Field(..., max_length=1200)


class AssistantChatRequest(BaseModel):
    question: str = Field(..., max_length=600)
    language: str = Field("en", max_length=8)
    history: list[AssistantTurn] = Field(default_factory=list, max_length=8)


# --- Government projects / budget transparency ---
PROJECT_STATUSES = {
    "Planned", "Approved", "Ongoing", "Partially Completed", "Completed", "Stalled",
}


class ProjectOut(BaseModel):
    """Public-safe project + budget view. The three money fields stay separate
    and are Optional: a NULL means 'Not available' in the UI, never 0."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    reference_code: Optional[str]
    title: str
    description: Optional[str]
    category: str
    department_id: Optional[int]
    executing_agency: Optional[str]
    contractor: Optional[str]
    locality: Optional[str]
    taluk: Optional[str]
    district: Optional[str]
    zone: Optional[str]
    ward: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    sanctioned_amount: Optional[float]
    released_amount: Optional[float]
    spent_amount: Optional[float]
    financial_year: Optional[str]
    status: str
    start_date: Optional[datetime]
    target_end_date: Optional[datetime]
    completion_percent: Optional[float]
    source_label: Optional[str]
    source_url: Optional[str]
    is_verified: bool
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class ProjectUpsert(BaseModel):
    """Admin/staff write payload. Money fields are optional and kept separate;
    an omitted amount stays NULL (UI shows 'Not available'), it is not zeroed.
    """

    title: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    category: str = Field(..., min_length=1, max_length=64)
    department_id: Optional[int] = None
    executing_agency: Optional[str] = Field(None, max_length=160)
    contractor: Optional[str] = Field(None, max_length=200)
    reference_code: Optional[str] = Field(None, max_length=64)
    locality: Optional[str] = Field(None, max_length=120)
    taluk: Optional[str] = Field(None, max_length=120)
    district: Optional[str] = Field(None, max_length=120)
    zone: Optional[str] = Field(None, max_length=120)
    ward: Optional[str] = Field(None, max_length=60)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    sanctioned_amount: Optional[float] = Field(None, ge=0)
    released_amount: Optional[float] = Field(None, ge=0)
    spent_amount: Optional[float] = Field(None, ge=0)
    financial_year: Optional[str] = Field(None, max_length=20)
    status: str = "Planned"
    start_date: Optional[datetime] = None
    target_end_date: Optional[datetime] = None
    completion_percent: Optional[float] = Field(None, ge=0, le=100)
    source_label: Optional[str] = Field(None, max_length=200)
    source_url: Optional[str] = Field(None, max_length=400)
    is_verified: bool = False
    is_demo: bool = False

    @model_validator(mode="after")
    def _check(self) -> "ProjectUpsert":
        if self.status not in PROJECT_STATUSES:
            raise ValueError("invalid_project_status")
        return self


# --- Citizen rapid reports + volunteer response ----------------------------
# The vocabularies live in models.py (they are part of the schema), imported
# there so a request can never invent a status the table does not know.
RAPID_KIND_SET = set(RAPID_KINDS)
RAPID_STATUS_SET = set(RAPID_STATUSES)

# Sholinganallur pilot area. A report outside it is refused rather than
# matched to volunteers who have no chance of reaching it.
PILOT_BOUNDS = {  # (min_lat, max_lat, min_lng, max_lng)
    "min_lat": 12.80, "max_lat": 13.30, "min_lng": 79.85, "max_lng": 80.45
}


def _within_pilot(lat: float, lng: float) -> bool:
    return (
        PILOT_BOUNDS["min_lat"] <= lat <= PILOT_BOUNDS["max_lat"]
        and PILOT_BOUNDS["min_lng"] <= lng <= PILOT_BOUNDS["max_lng"]
    )


class RapidReportCreate(BaseModel):
    """Citizen rapid report. There is no `status` field: the lifecycle is
    driven only by actions real accounts take on the server."""

    kind: str = Field(..., min_length=1, max_length=32)
    description: str = Field(..., min_length=5, max_length=1000)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    address: Optional[str] = Field(None, max_length=255)
    locality: Optional[str] = Field(None, max_length=120)
    taluk: Optional[str] = Field(None, max_length=120)
    district: Optional[str] = Field(None, max_length=120)
    zone: Optional[str] = Field(None, max_length=120)
    ward: Optional[str] = Field(None, max_length=60)

    @model_validator(mode="after")
    def _check(self) -> "RapidReportCreate":
        if self.kind not in RAPID_KIND_SET:
            raise ValueError("invalid_rapid_kind")
        if not _within_pilot(self.latitude, self.longitude):
            raise ValueError("outside_pilot_area")
        return self


class RapidActionIn(BaseModel):
    """Note attached to one lifecycle step (who did what, in their words)."""

    note: Optional[str] = Field(None, max_length=500)


class RapidResponseEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    note: Optional[str]
    actor_label: Optional[str]
    actor_role: Optional[str]
    created_at: datetime


class RapidResponseOut(BaseModel):
    """Public-safe view of one rapid report.

    The reporter's identity is never included, and the countdown fields are
    computed on the server at read time so the browser cannot be shown a
    status the database does not hold. `seconds_remaining` is negative once the
    target has passed — the UI must then show the escalation, not "still
    coming". Nothing here claims a person is on the way.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    response_code: str
    kind: str
    description: str
    latitude: float
    longitude: float
    address: Optional[str]
    locality: Optional[str]
    taluk: Optional[str]
    district: Optional[str]
    zone: Optional[str]
    ward: Optional[str]
    status: str
    target_seconds: int
    ack_deadline: datetime
    acknowledged_at: Optional[datetime]
    arrived_at: Optional[datetime]
    cleared_at: Optional[datetime]
    escalated_at: Optional[datetime]
    cancelled_at: Optional[datetime]
    assigned_name: Optional[str] = None
    distance_km: Optional[float]
    volunteers_notified: int
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    events: list[RapidResponseEventOut] = []

    # computed by the route, never stored
    seconds_remaining: Optional[int] = None
    target_passed: bool = False
    response_made: bool = False


class RapidReportAdminOut(RapidResponseOut):
    """Staff view — adds the reporter so the authority can follow up."""

    reporter_name: Optional[str] = None
    reporter_mobile: Optional[str] = None
    reporter_email: Optional[str] = None


class VolunteerDutyUpdate(BaseModel):
    """The volunteer's own duty state.

    Location is opt-in: `share_location` false (or coordinates absent) keeps the
    last reported position untouched and matching falls back to service area.
    """

    on_duty: bool
    share_location: bool = False
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    radius_km: Optional[float] = Field(None, ge=0.2, le=25)

    @model_validator(mode="after")
    def _check(self) -> "VolunteerDutyUpdate":
        if self.share_location and (self.latitude is None or self.longitude is None):
            raise ValueError("location_required")
        if not self.share_location and (self.latitude is not None or self.longitude is not None):
            # Ignored rather than trusted: a client cannot push coordinates it
            # did not knowingly share.
            self.latitude = None
            self.longitude = None
        return self


class VolunteerMeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_id: int
    display_name: str = ""
    role: str = ""
    service_area: Optional[str]
    on_duty: bool
    duty_since: Optional[datetime]
    latitude: Optional[float]
    longitude: Optional[float]
    location_at: Optional[datetime]
    radius_km: float
    identity_verified: bool
    open_tasks: int = 0
    completed_tasks: int = 0


class VolunteerApplicationCreate(BaseModel):
    """Applying is not becoming: this changes no role and grants no access."""

    full_name: str = Field(..., min_length=2, max_length=160)
    mobile: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=160)
    service_area: Optional[str] = Field(None, max_length=120)
    reason: Optional[str] = Field(None, max_length=800)

    @model_validator(mode="after")
    def _check(self) -> "VolunteerApplicationCreate":
        if self.mobile:
            self.mobile = normalize_mobile(self.mobile)
        return self


class VolunteerApplicationOut(BaseModel):
    """Own view of an application. Contact details are only echoed to staff."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    service_area: Optional[str]
    reason: Optional[str]
    status: str
    review_note: Optional[str]
    created_at: datetime
    reviewed_at: Optional[datetime]
    account_id: Optional[int] = None
    mobile: Optional[str] = None
    email: Optional[str] = None


class VolunteerApplicationReview(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class VolunteerRosterOut(BaseModel):
    """Admin/staff roster. A volunteer's exact position is not published —
    only whether they are on duty and their own service area."""

    model_config = ConfigDict(from_attributes=True)

    account_id: int
    display_name: str = ""
    service_area: Optional[str]
    on_duty: bool
    duty_since: Optional[datetime]
    radius_km: float
    identity_verified: bool
    open_tasks: int = 0
    completed_tasks: int = 0
