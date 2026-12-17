"""Pydantic schemas (request/response contracts)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, model_validator

from models import FEEDBACK_VERDICTS, RAPID_KINDS, RAPID_STATUSES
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

JOB_EMPLOYMENT_TYPES = {"Full-time", "Part-time", "Contract", "Internship"}
JOB_WORK_MODES = {"On-site", "Hybrid", "Remote"}
JOB_STATUSES = {"open", "closed"}
JOB_SEEKER_STATUSES = {"Seeking work", "Open to opportunities", "Employed"}


def _areas(value: list[str]) -> list[str]:
    areas = []
    seen = set()
    for area in value:
        cleaned = area.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            areas.append(cleaned)
    return areas


# --- Users ---
class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    mobile: str = Field(..., min_length=6, max_length=20)
    email: Optional[str] = Field(None, max_length=160)


class LocalJobOpeningIn(BaseModel):
    title: str = Field(..., min_length=3, max_length=160)
    organisation: str = Field(..., min_length=2, max_length=160)
    description: str = Field(..., min_length=10, max_length=3000)
    employment_type: str
    work_mode: str
    locality: str = Field(..., min_length=2, max_length=120)
    areas: list[str] = Field(..., min_length=1, max_length=12)
    salary_min: Optional[int] = Field(None, ge=0, le=100_000_000)
    salary_max: Optional[int] = Field(None, ge=0, le=100_000_000)
    application_url: Optional[str] = Field(None, max_length=500)
    application_contact: Optional[str] = Field(None, max_length=160)
    closing_date: Optional[datetime] = None
    status: str = "open"

    @model_validator(mode="after")
    def _validate(self):
        if self.employment_type not in JOB_EMPLOYMENT_TYPES:
            raise ValueError("invalid_employment_type")
        if self.work_mode not in JOB_WORK_MODES:
            raise ValueError("invalid_work_mode")
        if self.status not in JOB_STATUSES:
            raise ValueError("invalid_job_status")
        if self.salary_min is not None and self.salary_max is not None:
            if self.salary_min > self.salary_max:
                raise ValueError("salary_range_invalid")
        if not self.application_url and not self.application_contact:
            raise ValueError("application_contact_required")
        if self.application_url:
            parsed = urlparse(self.application_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("application_url_invalid")
        self.areas = _areas(self.areas)
        if not self.areas:
            raise ValueError("preferred_areas_required")
        return self


class LocalJobOpeningOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    organisation: str
    description: str
    employment_type: str
    work_mode: str
    locality: str
    areas: list[str]
    salary_min: Optional[int]
    salary_max: Optional[int]
    application_url: Optional[str]
    application_contact: Optional[str]
    closing_date: Optional[datetime]
    status: str
    is_verified: bool
    verified_at: Optional[datetime]
    created_at: datetime


class JobSeekerProfileIn(BaseModel):
    preferred_areas: list[str] = Field(..., min_length=1, max_length=12)
    skills: str = Field(..., min_length=2, max_length=1000)
    education: Optional[str] = Field(None, max_length=255)
    experience: Optional[str] = Field(None, max_length=2000)
    employment_status: str

    @model_validator(mode="after")
    def _validate(self):
        if self.employment_status not in JOB_SEEKER_STATUSES:
            raise ValueError("invalid_employment_status")
        self.preferred_areas = _areas(self.preferred_areas)
        if not self.preferred_areas:
            raise ValueError("preferred_areas_required")
        return self


class JobSeekerProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    display_name: str
    email: Optional[str]
    mobile: Optional[str]
    preferred_areas: list[str]
    skills: str
    education: Optional[str]
    experience: Optional[str]
    employment_status: str
    is_verified: bool
    verified_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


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
    # Notification consent. These are the account owner's own switches and are
    # only ever applied to their own account (PATCH /api/auth/me). `sms_consent`
    # records or withdraws an explicit opt-in; it is never set by registration.
    notify_email: Optional[bool] = None
    sms_consent: Optional[bool] = None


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
    sms_consent: bool = False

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
    # Opaque public-asset code from a scanned QR (never a database id).
    asset_code: Optional[str] = Field(None, max_length=24)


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


class MyComplaintOut(ComplaintOut):
    """A signed-in reporter's complaint with their own repair-feedback status."""

    verification_state: str = "not_resolved"
    feedback_verdict: Optional[str] = None
    feedback_note: Optional[str] = None
    feedback_created_at: Optional[datetime] = None


class ComplaintAdminOut(ComplaintOut):
    """Authorized view for the authority dashboard — adds citizen contact."""

    citizen_name: Optional[str] = None
    citizen_mobile: Optional[str] = None
    citizen_email: Optional[str] = None
    assigned_account_id: Optional[int] = None
    citizen_reported_unsolved: bool = False
    unsolved_feedback_note: Optional[str] = None
    priority_vote_count: int = 0


class PriorityComplaintOut(ComplaintOut):
    priority_vote_count: int = 0
    has_voted: bool = False


class PriorityVoteOut(BaseModel):
    complaint_code: str
    locality: str
    priority_vote_count: int
    has_voted: bool = True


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


ROUTE_HAZARD_TYPES = {
    "traffic",
    "roadblock",
    "waterlogging",
    "road_damage",
    "other",
}


class RouteHazardCreate(BaseModel):
    hazard_type: str = Field(..., min_length=1, max_length=32)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)

    @model_validator(mode="after")
    def _check(self) -> "RouteHazardCreate":
        if self.hazard_type not in ROUTE_HAZARD_TYPES:
            raise ValueError("invalid_hazard_type")
        if not _within_pilot(self.latitude, self.longitude):
            raise ValueError("outside_pilot_area")
        return self


class RoadQualityCell(BaseModel):
    latitude: float
    longitude: float
    locality: Optional[str]
    road_quality_score: int = Field(..., ge=0, le=100)
    active_damage_reports: int = Field(..., ge=1)
    high_reports: int = Field(..., ge=0)


class RoadDnaCell(BaseModel):
    latitude: float
    longitude: float
    locality: Optional[str]
    road_quality_score: int = Field(..., ge=0, le=100)
    total_reports: int = Field(..., ge=1)
    active_damage_reports: int = Field(..., ge=0)
    resolved_reports: int = Field(..., ge=0)
    repair_records: int = Field(..., ge=0)
    issue_history: dict[str, int]
    first_report_at: datetime
    last_report_at: datetime
    last_repair_at: Optional[datetime]
    future_risk_score: int = Field(..., ge=0, le=100)
    future_risk_level: str
    includes_weather_data: bool = False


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
    complaint_code: Optional[str] = None
    has_before_photo: bool = False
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
    completed_complaints: int = 0
    performance_level: int = Field(1, ge=1, le=5)
    government_posting_consideration: bool = False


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
    is_active: bool = True
    open_tasks: int = 0
    completed_tasks: int = 0


# --- Repair verification (feature 1) ---
class ComplaintAssignIn(BaseModel):
    """Internal assignment for this prototype.

    Naming a department or officer here does not mean a real government office
    was notified; the UI says so as well.
    """

    department_id: Optional[int] = None
    account_id: Optional[int] = None
    remarks: Optional[str] = Field(None, max_length=500)

    @model_validator(mode="after")
    def _needs_a_target(self):
        if self.department_id is None and self.account_id is None:
            raise ValueError("assignment_needs_department_or_officer")
        return self


class RepairEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    description: str
    completion_note: Optional[str]
    completed_at: datetime
    recorded_by_label: Optional[str]
    recorded_by_role: Optional[str]
    is_demo: bool
    superseded_by_id: Optional[int]
    # A mechanical flag shown as "please check this yourself". It never claims
    # that an AI comparison proves a repair is genuine.
    suggestion: Optional[str]
    suggestion_note: Optional[str]
    has_after: bool = False
    has_before: bool = False
    # Only issued to accounts allowed to see this complaint's evidence.
    after_url: Optional[str] = None
    before_url: Optional[str] = None
    original_url: Optional[str] = None
    after_bytes: Optional[int]
    after_mime: Optional[str]


class RepairEvidenceOCRResult(BaseModel):
    status: str
    code: Optional[str] = None
    text: Optional[str] = None


class RepairEvidenceOCROut(BaseModel):
    engine: str = "tesseract"
    languages: str
    before: RepairEvidenceOCRResult
    after: RepairEvidenceOCRResult
    review_only: bool = True


class CitizenFeedbackIn(BaseModel):
    verdict: str
    note: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode="after")
    def _check(self):
        if self.verdict not in FEEDBACK_VERDICTS:
            raise ValueError("feedback_verdict_invalid")
        if self.verdict == "remains" and not (self.note or "").strip():
            raise ValueError("feedback_note_required")
        return self


class CitizenFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    evidence_id: Optional[int]
    verdict: str
    note: Optional[str]
    reviewer_label: Optional[str]
    created_at: datetime


class ReviewRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    evidence_id: Optional[int]
    feedback_id: Optional[int]
    reason: Optional[str]
    status: str
    handle_note: Optional[str]
    handled_at: Optional[datetime]
    created_at: datetime


class ReviewHandleIn(BaseModel):
    note: str = Field(..., min_length=3, max_length=1000)


class NotificationOut(BaseModel):
    """Masked, truthful delivery state for one complaint."""

    model_config = ConfigDict(from_attributes=True)

    event: str
    channel: str
    language: str
    recipient_hint: Optional[str]
    status: str
    attempts: int
    error_code: Optional[str]
    created_at: datetime
    sent_at: Optional[datetime]


class RepairViewOut(BaseModel):
    """Everything one viewer is permitted to see about a repair.

    Capability flags are computed by the route from the authenticated account,
    so the frontend never has to guess — and never grants anything by itself.
    """

    complaint_code: str
    status: str
    category: str
    severity: str
    description: Optional[str]
    locality: Optional[str]
    address: Optional[str]
    department_name: Optional[str]
    officer_name: Optional[str]
    created_at: datetime
    due_at: Optional[datetime]
    resolved_at: Optional[datetime]
    escalation_level: int
    reopened_count: int
    has_original_photo: bool
    # A seeded demonstration record must stay visibly one, at every step.
    is_demo: bool = False
    verification_state: str
    can_view_evidence: bool
    can_upload_evidence: bool
    can_set_resolved: bool
    can_give_feedback: bool
    can_handle_review: bool
    is_owner: bool
    evidence: list[RepairEvidenceOut] = []
    feedback: list[CitizenFeedbackOut] = []
    review_requests: list[ReviewRequestOut] = []
    notifications: list[NotificationOut] = []


# --- Deadlines & escalation (feature 2) ---
class DeadlineRuleIn(BaseModel):
    category: Optional[str] = None
    severity: Optional[str] = None
    department_id: Optional[int] = None
    deadline_hours: int = Field(..., ge=1, le=24 * 365)
    escalation_interval_hours: int = Field(24, ge=1, le=24 * 30)
    max_level: int = Field(2, ge=1, le=5)
    active: bool = True

    @model_validator(mode="after")
    def _check(self):
        if self.category is not None and self.category not in CATEGORIES:
            raise ValueError("rule_category_invalid")
        if self.severity is not None and self.severity not in SEVERITIES:
            raise ValueError("rule_severity_invalid")
        return self


class DeadlineRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: Optional[str]
    severity: Optional[str]
    department_id: Optional[int]
    deadline_hours: int
    escalation_interval_hours: int
    max_level: int
    active: bool
    updated_at: datetime


class DeadlineItemOut(BaseModel):
    """One complaint against its deadline, in UTC; the browser renders local time."""

    complaint_code: str
    category: str
    severity: str
    status: str
    locality: Optional[str]
    department_name: Optional[str]
    officer_name: Optional[str]
    created_at: datetime
    due_at: Optional[datetime]
    overdue_at: Optional[datetime]
    resolved_at: Optional[datetime]
    escalation_level: int
    remaining_seconds: Optional[int]
    state: str  # no_deadline | open | approaching | overdue | met | closed
    is_demo: bool


class EscalationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    complaint_code: Optional[str] = None
    level: int
    reason: str
    recipient_label: Optional[str]
    recipient_role: Optional[str]
    detail: Optional[str]
    created_at: datetime


class DeadlineOverviewOut(BaseModel):
    tracked: int
    approaching: int
    overdue: int
    met: int
    no_deadline: int
    scheduler: dict
    items: list[DeadlineItemOut]
    recent_escalations: list[EscalationOut]


# --- Public transparency (feature 3) ---
class TransparencyOut(BaseModel):
    """Aggregates only. There is no field in here that can carry a record.

    `published` mirrors the operator switch so the page can explain why it is
    empty; `sections` mirrors the effective flags so the page hides exactly the
    blocks the server left out, instead of guessing.
    """

    published: bool
    period: dict
    generated_at: datetime
    definitions: dict
    sections: dict
    totals: dict
    status_counts: dict
    category_counts: dict
    severity_counts: dict
    department_performance: list[dict]
    area_performance: list[dict]
    monthly_trend: list[dict]
    deadlines: dict
    feedback: dict
    limitations: list[str]
    is_sample_data: bool


class PublicationSettingsIn(BaseModel):
    published: bool
    window_days: int = Field(90, ge=7, le=730)
    show_departments: bool = True
    show_areas: bool = True
    show_trends: bool = True


class PublicationSettingsOut(PublicationSettingsIn):
    updated_at: Optional[datetime] = None


# --- Public assets & QR (feature 5) ---
ASSET_CATEGORIES = {
    "Road",
    "Street Light",
    "Drain",
    "Park",
    "Toilet",
    "Bus Stop",
    "Building",
    "Water",
    "Waste",
    "Other",
}


class PublicAssetIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    category: str
    description: Optional[str] = Field(None, max_length=1000)
    address: Optional[str] = Field(None, max_length=255)
    locality: Optional[str] = Field(None, max_length=120)
    ward: Optional[str] = Field(None, max_length=60)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    active: bool = True

    @model_validator(mode="after")
    def _check(self):
        if self.category not in ASSET_CATEGORIES:
            raise ValueError("asset_category_invalid")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("asset_coordinates_incomplete")
        return self


class PublicAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_code: str
    name: str
    category: str
    description: Optional[str]
    address: Optional[str]
    locality: Optional[str]
    ward: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    active: bool
    is_demo: bool
    created_at: datetime
    open_complaints: int = 0
    total_complaints: int = 0


class PublicAssetPublicOut(BaseModel):
    """What the scan page may show — no ids, no admin URLs, no tokens."""

    asset_code: str
    name: str
    category: str
    description: Optional[str]
    address: Optional[str]
    locality: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    active: bool
    is_demo: bool


class AssetQrOut(BaseModel):
    asset_code: str
    url: str
    svg: str
    instructions_en: str
    instructions_ta: str
