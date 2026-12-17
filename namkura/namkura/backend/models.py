"""SQLAlchemy ORM models.

Tables: users, complaints, status_updates, departments, locations, accounts,
audit_logs, repair_evidence, citizen_feedback, review_requests, deadline_rules,
escalation_events, notifications, public_assets, job_locks, app_settings,
route_hazard_reports.

Note (per spec): revenue/taluk information and GCC zone/ward information are
kept as SEPARATE fields. They are not the same administrative structure.

`users` holds the citizen contact profile captured on the public report form
(name / mobile / email) and is matched by mobile — it is not a login.
`accounts` holds real credentials and roles. An account may link to a `users`
row via `user_id` so a signed-in citizen's earlier and later reports are the
same person's.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --- Roles -----------------------------------------------------------------
# Enforced on the backend (auth.require_role), never by hiding frontend buttons.
ROLE_CITIZEN = "citizen"
ROLE_VOLUNTEER = "volunteer"
ROLE_GOV_STAFF = "gov_staff"
ROLE_PROJECT_MANAGER = "project_manager"
ROLE_ADMIN = "admin"

ROLES: tuple[str, ...] = (
    ROLE_CITIZEN,
    ROLE_VOLUNTEER,
    ROLE_GOV_STAFF,
    ROLE_PROJECT_MANAGER,
    ROLE_ADMIN,
)
# Roles allowed to act on complaints/projects on behalf of an authority.
STAFF_ROLES: tuple[str, ...] = (ROLE_GOV_STAFF, ROLE_PROJECT_MANAGER, ROLE_ADMIN)

LANGUAGES: tuple[str, ...] = ("en", "ta")


class Account(Base):
    """A login identity with a role and a bcrypt password hash."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    # Login identifiers. Both are optional individually (a citizen may register
    # with mobile only) but are unique when present.
    email: Mapped[str | None] = mapped_column(
        String(160), unique=True, nullable=True, index=True
    )
    mobile: Mapped[str | None] = mapped_column(
        String(20), unique=True, nullable=True, index=True
    )
    username: Mapped[str | None] = mapped_column(
        String(60), unique=True, nullable=True, index=True
    )

    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=ROLE_CITIZEN, index=True)
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_terms_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Notification consent. Both default off: an account is only mailed or
    # messaged about its own reports once the person has asked for it, and
    # `sms_consent_at` is set by an explicit opt-in, never by registration.
    notify_email: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sms_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # One-time tokens are stored hashed, so a database leak does not allow an
    # attacker to take over an account.
    verification_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reset_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Incremented on logout and on password change. It is part of every session
    # token, so an issued token stops working immediately afterwards.
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Linked citizen contact profile (users table) and, for staff, the
    # department they belong to.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    profile: Mapped["User | None"] = relationship()


class AuditLog(Base):
    """Append-only trail of privileged and security-relevant actions."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    actor_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    mobile: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    complaints: Mapped[list["Complaint"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_code: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    # Set when the report was made by a signed-in account. Existing rows keep
    # NULL, so historical complaints are never reassigned to someone else.
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    # Consent for SMS updates on this complaint; separate from account-wide
    # consent so anonymous reporters can opt in explicitly.
    sms_consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_detected_issue: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ai_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    severity_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    gps_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Locality (readable area name, e.g. "Karapakkam")
    locality: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # Revenue administration (separate from GCC zone/ward)
    taluk: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # GCC civic administration
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ward: Mapped[str | None] = mapped_column(String(60), nullable=True)

    suggested_authority: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Reported", index=True)
    image_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # --- Accountability columns (additive; old rows stay NULL/unassigned) ----
    # `department_id`/`assigned_account_id` are the *internal* assignment the
    # repair workflow needs. They are set only by staff on this system; the
    # free-text `suggested_authority` above is unchanged, so nothing that reads
    # it today breaks. An assignment here is never a claim that a real
    # government department has received the complaint.
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True, index=True
    )
    assigned_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Deadline bookkeeping. `due_at` is computed by the server from the
    # configured rule at assignment time; an absent deadline means "no rule was
    # ever applied", which the UI shows as "Not available" rather than as
    # overdue.
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    overdue_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Set by the server when a Resolved transition actually lands (with proof).
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reopened_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Public asset the report was raised against (see PublicAsset below).
    asset_id: Mapped[int | None] = mapped_column(
        ForeignKey("public_assets.id"), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="complaints")
    status_updates: Mapped[list["StatusUpdate"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan", order_by="StatusUpdate.created_at"
    )


class AreaPriorityVote(Base):
    """A signed-in account's single active priority choice in one locality."""

    __tablename__ = "area_priority_votes"
    __table_args__ = (
        UniqueConstraint("account_id", "area_key", name="uq_priority_vote_account_area"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False, index=True
    )
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    area_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class StatusUpdate(Base):
    __tablename__ = "status_updates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    complaint: Mapped["Complaint"] = relationship(back_populates="status_updates")


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Location(Base):
    """Reference localities for the pilot area (Sholinganallur taluk dataset).

    Coordinates are approximate locality centroids used only to label a
    report's locality offline and for the manual-location picker. Ward numbers
    are intentionally left configurable/empty — they must be sourced from the
    current official GCC data via the admin screen, not hardcoded here.
    """

    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    locality: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    taluk: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ward: Mapped[str | None] = mapped_column(String(60), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)


class LocalJobOpening(Base):
    """A local vacancy published only after an authority verifies it."""

    __tablename__ = "local_job_openings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    organisation: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    employment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    work_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    locality: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    areas: Mapped[str] = mapped_column(Text, nullable=False)
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    application_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    application_contact: Mapped[str | None] = mapped_column(String(160), nullable=True)
    closing_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", index=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    verified_by_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by_account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class JobSeekerProfile(Base):
    """Private job-seeker preferences visible only to authorised government staff."""

    __tablename__ = "job_seeker_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False, unique=True, index=True
    )
    preferred_areas: Mapped[str] = mapped_column(Text, nullable=False)
    skills: Mapped[str] = mapped_column(Text, nullable=False)
    education: Mapped[str | None] = mapped_column(String(255), nullable=True)
    experience: Mapped[str | None] = mapped_column(Text, nullable=True)
    employment_status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    verified_by_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class Project(Base):
    """A government works / construction project, published for budget
    transparency ("Where is our public money going?").

    Deliberate design, tied to the non-negotiables:
      * The three money fields are kept SEPARATE — sanctioned, released and
        spent are different facts. A gap between them is NOT proof of
        corruption, so nothing here computes a "loss"; the API only returns
        the raw figures and the UI shows the caveat.
      * Money is NULL when it is not known. The UI must render "Not available",
        never 0, so an unknown is never mistaken for "nothing spent".
      * `is_demo` marks a clearly-labelled sample so demonstration rows can
        never be read as real government data. `is_verified` records whether a
        figure was confirmed against an official source (`source_url`).
      * Only staff/admin write here (enforced in the route), and every change
        is audit-logged.
    """

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reference_code: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )
    executing_agency: Mapped[str | None] = mapped_column(String(160), nullable=True)
    contractor: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Locality + the two separate administrative layers (as on Complaint).
    locality: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    taluk: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ward: Mapped[str | None] = mapped_column(String(60), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Strictly separated financial figures, in Indian Rupees. NULL = unknown.
    sanctioned_amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    released_amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    spent_amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    financial_year: Mapped[str | None] = mapped_column(String(20), nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Planned", index=True)
    start_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    target_end_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completion_percent: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Provenance: where the figure came from and whether it was confirmed.
    source_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


# ---------------------------------------------------------------------------
# Volunteer network + rapid response to public-order incidents
#
# Read the docstring on RapidResponse before changing anything here: the
# 5-minute figure is a TARGET the prototype measures, never a promise it can
# keep. Whether a volunteer actually reached the place is only ever known from
# the transition a real person recorded, and an incident nobody took is
# escalated to the authority queue instead of being reported as "handled".
# ---------------------------------------------------------------------------

# Incident kinds a citizen may raise for a rapid volunteer response. These are
# public-order / public-space situations, NOT a substitute for the police.
RAPID_KINDS: tuple[str, ...] = (
    "fight",                    # a physical altercation in progress
    "crowd",                    # an unplanned crowd gathering
    "unauthorised_barricade",   # barrier/barricade with no government sanction
    "obstruction",              # something blocking a public way or entrance
    "other",
)

# Lifecycle of one rapid response. "Reported" is what the citizen sees until a
# real volunteer accepts; nothing advances on its own.
RAPID_STATUSES: tuple[str, ...] = (
    "Reported",      # raised by a citizen, waiting for a volunteer
    "Acknowledged",  # a volunteer accepted the task
    "On Scene",      # the volunteer recorded that they arrived
    "Cleared",       # the volunteer recorded the outcome
    "Escalated",     # no volunteer took it in time -> authority queue
    "Cancelled",     # reporter or staff closed it
)


class VolunteerProfile(Base):
    """Duty state for an account the admin has moved to the volunteer role.

    The role itself lives on `accounts.role` and is only ever set by an admin
    (routes/admin.py PATCH /accounts/{id}) — a profile cannot grant it.
    Location is reported by the volunteer while on duty and is never collected
    silently: `latitude`/`longitude` only exist if the volunteer chose to share
    them, and matching falls back to the service area when they are absent.
    """

    __tablename__ = "volunteer_profiles"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), primary_key=True
    )
    service_area: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)

    on_duty: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duty_since: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # How far the volunteer is willing to travel for one task.
    radius_km: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)

    # Set when an admin confirmed the volunteer's identity documents. Nothing
    # in the UI claims a volunteer is government-approved unless this is true.
    identity_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class VolunteerApplication(Base):
    """A citizen asking to serve as a volunteer. Approval is an admin action.

    Storing the request rather than flipping the role directly keeps the rule
    "users must not give themselves privileged roles" true even for this flow:
    registering or applying changes nothing about what the account can do.
    """

    __tablename__ = "volunteer_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    mobile: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    service_area: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", index=True
    )  # pending | approved | rejected
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class RapidResponse(Base):
    """One public-order incident raised by a citizen for volunteer response.

    Honesty rules baked into the columns:
      * `ack_deadline` is created_at + the configured target (5 minutes by
        default). It is a measurement deadline: passing it sets
        `escalated_at` and the status becomes "Escalated". The UI must call it
        a target and show what actually happened, never "help is on the way".
      * Every timestamp below is written only when a person performs that step.
      * `distance_km` is straight-line distance from the volunteer's last
        self-reported position; it is an estimate and labelled as one, never a
        route or travel time.
    """

    __tablename__ = "rapid_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    response_code: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    # Optional link when the same situation was also filed as a complaint.
    complaint_id: Mapped[int | None] = mapped_column(
        ForeignKey("complaints.id"), nullable=True, index=True
    )
    complaint: Mapped["Complaint | None"] = relationship()

    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    before_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    before_mime: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locality: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    taluk: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ward: Mapped[str | None] = mapped_column(String(60), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="Reported", index=True
    )
    target_seconds: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    ack_deadline: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    assigned_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Distance recorded at the moment of assignment (straight-line estimate).
    distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    outcome_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # How many on-duty volunteers the matcher saw when the report arrived.
    # Stored so the citizen's screen can say what was actually true at the
    # time, instead of implying a responder was found.
    volunteers_notified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    events: Mapped[list["RapidResponseEvent"]] = relationship(
        back_populates="response",
        cascade="all, delete-orphan",
        order_by="RapidResponseEvent.created_at",
    )


class RouteHazardReport(Base):
    """Short-lived, unverified public pointer to a road hazard."""

    __tablename__ = "route_hazard_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hazard_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class RapidResponseEvent(Base):
    """The visible timeline of one rapid response.

    One row per real transition, with the account that made it. This is what
    the citizen, the volunteer console and the authority queue all render, so
    nobody can be shown as having "arrived" without a recorded action.
    """

    __tablename__ = "rapid_response_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    response_id: Mapped[int] = mapped_column(
        ForeignKey("rapid_responses.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    actor_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    response: Mapped["RapidResponse"] = relationship(back_populates="events")


# ---------------------------------------------------------------------------
# Civic accountability: repair evidence, citizen verification, deadlines,
# escalations, notifications and public assets.
#
# The honesty rules that governed the earlier tables apply here too and are the
# reason these columns exist:
#   * A `Resolved` complaint is only ever reachable through a `RepairEvidence`
#     row, so "resolved" always means "an authorised person uploaded proof and
#     wrote what was done" — never a status typed into a form.
#   * Evidence files live outside the static frontend directory and are served
#     only after an ownership/role check on the server.
#   * Every timestamp is written by the server at the moment the action really
#     happened. No row here claims anything was delivered, escalated or
#     confirmed unless the matching record says it was.
#   * A citizen's verdict is stored as their opinion ("the repair looks
#     complete" / "the problem remains"). It never rewrites the authority's
#     status by itself; it opens a review request an authorised user decides on.
# ---------------------------------------------------------------------------

# What the citizen can say about a repair, and how a review request ends.
FEEDBACK_VERDICTS: tuple[str, ...] = ("complete", "remains")
REVIEW_STATUSES: tuple[str, ...] = ("open", "accepted", "rejected")


class RepairEvidence(Base):
    """The after-repair proof attached when a complaint was resolved.

    `original_image_url` is copied from the complaint at resolve time, so the
    before/after pair the citizen sees is the pair that existed then — a later
    edit of the complaint record cannot silently change the comparison.

    `suggestion` is a mechanical flag, not a judgement: it records that two
    files were byte-identical, or that no original photo exists to compare
    against. It is rendered as "check this one yourself" and never as proof
    that a repair is or is not genuine.
    """

    __tablename__ = "repair_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    # Stored relative to the private evidence directory — never a filesystem
    # path the client can supply or read.
    after_file: Mapped[str] = mapped_column(String(255), nullable=False)
    after_mime: Mapped[str | None] = mapped_column(String(64), nullable=True)
    after_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    before_mime: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_image_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    description: Mapped[str] = mapped_column(Text, nullable=False)
    completion_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Recorded by the server, not by the uploader.
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    recorded_by_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    recorded_by_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    recorded_by_role: Mapped[str | None] = mapped_column(String(32), nullable=True)

    suggestion: Mapped[str | None] = mapped_column(String(48), nullable=True)
    suggestion_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Kept when a complaint is reopened, so the verification history survives;
    # `superseded_by_id` points at the evidence that replaced it.
    superseded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_evidence.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class CitizenFeedback(Base):
    """One citizen's verdict on a repair, in their own words.

    Only the account that owns the complaint may write here (checked in the
    route), and the row records who said it, so a verdict can never be
    attributed to another citizen.
    """

    __tablename__ = "citizen_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    evidence_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_evidence.id"), nullable=True, index=True
    )
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ReviewRequest(Base):
    """"The problem is still there" — queued for an authorised decision.

    Creating one does not reopen anything by itself. A staff or admin account
    accepts it (complaint goes back to In Progress, evidence kept and marked
    superseded) or rejects it with a reason. Both outcomes are audited.
    """

    __tablename__ = "review_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    evidence_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_evidence.id"), nullable=True
    )
    feedback_id: Mapped[int | None] = mapped_column(
        ForeignKey("citizen_feedback.id"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raised_by_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", index=True
    )
    handled_by_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True
    )
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    handle_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class DeadlineRule(Base):
    """How long a complaint may stay unresolved before it counts as overdue.

    The most specific matching rule wins: category + severity + department,
    then category + severity, then category, then the default row (all three
    nullable). A rule is an internal service target for this prototype — it is
    not a statutory deadline and is never presented as one.
    """

    __tablename__ = "deadline_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True
    )
    deadline_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=72)
    # Repeat interval for further escalation levels, and how many levels exist.
    escalation_interval_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=24
    )
    max_level: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class EscalationEvent(Base):
    """One recorded escalation of one complaint, at one level.

    `dedup_key` is unique on purpose: the sweep runs on a timer, so without it
    the same overdue complaint would notify the same officer every minute.
    Repeated notifications are therefore impossible by construction, and the
    history the UI shows is exactly the set of events that occurred.
    """

    __tablename__ = "escalation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        ForeignKey("complaints.id"), nullable=False, index=True
    )
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    recipient_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    recipient_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )


# Delivery states a notification can be in. `not_configured` and `disabled` are
# results, not errors: the app records that nothing was sent instead of
# showing the user a success it did not earn.
NOTIFICATION_STATUSES: tuple[str, ...] = (
    "queued", "sent", "failed", "not_configured", "disabled", "skipped",
)


class Notification(Base):
    """One outbound message attempt, kept so the UI can tell the truth.

    The recipient address itself is not stored in the clear — `recipient_hint`
    holds a masked form ("a***@example.com") that is safe to show and log, and
    the real address is re-read from the owner's record at delivery time.
    """

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="complaint", index=True
    )
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    complaint_id: Mapped[int | None] = mapped_column(
        ForeignKey("complaints.id"), nullable=True, index=True
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)  # email | sms
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    recipient_hint: Mapped[str | None] = mapped_column(String(160), nullable=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id"), nullable=True, index=True
    )
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="queued", index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False, index=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PublicAsset(Base):
    """A physical public asset citizens can report against by QR code.

    `asset_code` is a random opaque token and is the only identifier the QR
    code and the public page ever carry — the primary key stays internal, so a
    printed code cannot be enumerated and reveals nothing about the database.
    Coordinates are optional: a location label alone is enough to file against
    an asset, and no route, distance or travel time is ever derived from them.
    """

    __tablename__ = "public_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asset_code: Mapped[str] = mapped_column(
        String(24), unique=True, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locality: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    taluk: Mapped[str | None] = mapped_column(String(120), nullable=True)
    district: Mapped[str | None] = mapped_column(String(120), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ward: Mapped[str | None] = mapped_column(String(60), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    # Demonstrated markers, so a sample asset can never be read as a real
    # government register entry.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class JobLock(Base):
    """Advisory lease for the background sweep.

    Two uvicorn workers (or a reload that briefly overlaps) must not both
    escalate the same complaint. A worker takes the row with a single
    conditional UPDATE, so only the one that moved the expiry forward does the
    work; the lease expires on its own if a worker dies mid-sweep.
    """

    __tablename__ = "job_locks"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_result: Mapped[str | None] = mapped_column(String(200), nullable=True)
    runs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class AppSetting(Base):
    """Operator-configurable switches (transparency publication today).

    Values are strings and each key names what it holds, so the table does not
    need a migration when the next switch appears. Only an admin may write;
    writes are audited like every other privileged change.
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(400), nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )
