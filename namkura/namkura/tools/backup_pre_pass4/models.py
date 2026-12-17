"""SQLAlchemy ORM models.

Tables: users, complaints, status_updates, departments, locations, accounts,
audit_logs.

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

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="complaints")
    status_updates: Mapped[list["StatusUpdate"]] = relationship(
        back_populates="complaint", cascade="all, delete-orphan", order_by="StatusUpdate.created_at"
    )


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

    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)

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

