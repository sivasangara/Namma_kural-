"""Civic transparency scorecard (feature 3) — aggregates, computed live.

Every figure on the public page is derived here, from rows already in the
database, on each request. Nothing is stored, cached or invented:

  * aggregates only. The payload is built from `count`/`group by` style
    arithmetic over status, category, severity, the internal department record
    and the locality label. There is no code path in this module that puts a
    citizen name, phone number, e-mail address, complaint text, photo, precise
    address, account, role or credential into the response;
  * a metric with no data is `None`, never `0`. "Not available" and "none"
    are different facts, and the page has to be able to tell them apart;
  * `definitions` states the rule behind each figure in the same order the
    page shows it, so a reader can check the arithmetic;
  * `limitations` are stable codes (the client translates them) for what the
    figures cannot support: citizens report problems themselves, nothing here
    is confirmed by a government system, and sample records are counted.

Publication itself is an operator decision, held in `app_settings` and written
only by an administrator: the scorecard can be switched off, the reporting
window changed, and the department/area/trend sections hidden individually.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import settings
from models import (
    Account,
    AppSetting,
    CitizenFeedback,
    Complaint,
    Department,
    EscalationEvent,
    RepairEvidence,
    ReviewRequest,
    utcnow,
)
from schemas import (
    CATEGORIES,
    SEVERITIES,
    STATUSES,
    PublicationSettingsIn,
    PublicationSettingsOut,
    TransparencyOut,
)

# The scorecard reads its own switches from the shared settings table.
SETTING_PREFIX = "transparency."

# The one `status` column decides these groups. Anything else is counted
# nowhere in a rate, so an unexpected value can never inflate a figure.
OPEN_STATUSES = ("Reported", "Verified", "Assigned", "In Progress")
FINISHED_STATUSES = ("Resolved", "Rejected")

# Window bounds, mirrored from the API schema so a hand-edited settings row
# outside them still produces a usable page.
WINDOW_MIN = 7
WINDOW_MAX = 730
# A public page listing every locality that ever appeared is a directory, not
# a summary, so the area table is capped and the cap is stated openly.
MAX_AREAS = 15

DEFAULT_SETTINGS = {
    "published": True,
    "window_days": settings.TRANSPARENCY_WINDOW_DAYS,
    "show_departments": True,
    "show_areas": True,
    "show_trends": True,
}

# The rule behind each number, in code rather than prose: the client renders
# the label in the reader's language and shows this formula unchanged.
DEFINITIONS = {
    "period": "complaint.created_at >= generated_at - {window_days} days (UTC)",
    "totals.complaints": "count(complaints in period)",
    "totals.open": "count(status in {opened})",
    "totals.resolved": "count(status = Resolved)",
    "totals.rejected": "count(status = Rejected)",
    "totals.high_severity": "count(severity = High)",
    "totals.sample_records": "count(is_demo = true)",
    "totals.reopened": "sum(complaint.reopened_count)",
    "totals.resolution_rate_percent": "100 * resolved / complaints; null when complaints = 0",
    "totals.median_resolution_hours": "median(resolved_at - created_at) over complaints in "
    "period carrying both timestamps; hours",
    "totals.measurable_resolutions": "count(resolved_at and created_at both present)",
    "status_counts": "count in period grouped by the single current status column",
    "share": "100 * group count / totals.complaints, drawn as a bar of the same "
    "width; the page works this out from the two figures published above",
    "category_counts": "count in period grouped by complaint.category",
    "severity_counts": "count in period grouped by complaint.severity",
    "department_performance": "count in period grouped by the internal department record set "
    "on this system; a null name means never assigned here. Not a ranking.",
    "department_performance.overdue_now": "count(status not finished and due_at < generated_at)",
    "department_performance.resolved_in_time": "count(resolved_at <= due_at, both present)",
    "area_performance": "count in period grouped by complaint.locality, top {max_areas} by "
    "report count; a null area means the locality was not recorded",
    "monthly_trend": "received = count(created_at in month); resolved = count(resolved_at in "
    "month); a month with no complaints is a real 0",
    "deadlines.with_target": "count(due_at present)",
    "deadlines.without_target": "count(due_at is null) — missing data, not zero targets",
    "deadlines.resolved_in_time": "count(resolved_at <= due_at, both present)",
    "deadlines.resolved_late": "count(resolved_at > due_at, both present)",
    "deadlines.resolved_without_target": "count(resolved_at present, due_at null)",
    "deadlines.overdue_now": "count(status not finished, due_at < generated_at)",
    "deadlines.due_ahead": "count(status not finished, due_at >= generated_at)",
    "deadlines.in_time_percent": "100 * resolved_in_time / (resolved_in_time + resolved_late); "
    "excludes resolved_without_target; null when that sum is 0",
    "deadlines.escalation_events": "count(escalation_events rows for complaints in period)",
    "deadlines.complaints_escalated": "count(distinct complaint among those events)",
    "deadlines.highest_level": "max(escalation_events.level), 0 when there are no events",
    "feedback.evidence_records": "count(repair_evidence rows for complaints in period)",
    "feedback.responses": "count(citizen_feedback rows for complaints in period)",
    "feedback.complete": "count(verdict = complete)",
    "feedback.remains": "count(verdict = remains)",
    "feedback.complete_percent": "100 * complete / responses; null when responses = 0. Only "
    "citizens who were asked and chose to answer appear here.",
    "feedback.review_requests": "count(review_requests rows for complaints in period)",
    "feedback.reviews_accepted": "count(status = accepted), which reopened the complaint",
    "feedback.reopened": "same as totals.reopened — reopens actually recorded",
}


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    """Columns are naive UTC; compare against UTC, never against local time."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _percent(part: int, whole: int) -> Optional[float]:
    if not whole:
        return None
    return round(100.0 * part / whole, 1)


def _hours(items) -> list[float]:
    """Resolution hours for the records that genuinely carry both stamps."""
    out: list[float] = []
    for r in items:
        created, done = _utc(r.created_at), _utc(r.resolved_at)
        if created is None or done is None:
            continue
        delta = (done - created).total_seconds() / 3600.0
        if delta < 0:
            continue
        out.append(delta)
    return out


def _median_hours(items) -> Optional[float]:
    vals = _hours(items)
    return round(float(median(vals)), 1) if vals else None


def _measurable(items) -> int:
    """Resolved records a resolution time could be computed from at all."""
    return sum(
        1
        for r in items
        if r.status == "Resolved" and _utc(r.created_at) and _utc(r.resolved_at)
    )


def _month(value: Optional[datetime]) -> Optional[str]:
    return value.strftime("%Y-%m") if value else None


def _month_keys(start: datetime, end: datetime) -> list[str]:
    """Every calendar month in the window, so an empty month shows as 0."""
    keys: list[str] = []
    cursor = start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    while cursor <= end:
        keys.append(cursor.strftime("%Y-%m"))
        cursor = (cursor.replace(day=28) + timedelta(days=7)).replace(day=1)
    return keys


# ------------------------------ publication --------------------------------
def _definitions(cfg: PublicationSettingsOut) -> dict:
    """The rules with this period's real numbers filled into them."""
    return {
        key: (
            value.format(
                window_days=cfg.window_days,
                max_areas=MAX_AREAS,
                opened=", ".join(OPEN_STATUSES),
            )
            if "{" in value
            else value
        )
        for key, value in DEFINITIONS.items()
    }


def _sections(cfg: PublicationSettingsOut, *, shown: int = 0, total_groups: int = 0) -> dict:
    """Which blocks this payload carries, and how much of the area table was cut.

    The page needs to tell "an administrator is not publishing this" apart from
    "there is nothing to show", and a truncated table has to say it is truncated.
    """
    return {
        "departments": cfg.show_departments,
        "areas": cfg.show_areas,
        "trends": cfg.show_trends,
        "areas_shown": shown,
        "areas_total": total_groups,
    }


def get_settings(db: Session) -> PublicationSettingsOut:
    """The operator's switches, with the shipped defaults underneath."""
    rows = db.query(AppSetting).filter(AppSetting.key.like(SETTING_PREFIX + "%")).all()
    values = {row.key[len(SETTING_PREFIX):]: row for row in rows if len(row.key) > len(SETTING_PREFIX)}

    def flag(name: str) -> bool:
        row = values.get(name)
        if row is None:
            return bool(DEFAULT_SETTINGS[name])
        return row.value.strip().lower() in ("1", "true", "yes", "on")

    row = values.get("window_days")
    try:
        window = int((row.value if row else DEFAULT_SETTINGS["window_days"]).strip())
    except (AttributeError, ValueError):
        window = int(DEFAULT_SETTINGS["window_days"])
    window = max(WINDOW_MIN, min(WINDOW_MAX, window))

    stamps = [_utc(r.updated_at) for r in rows if r.updated_at]
    return PublicationSettingsOut(
        published=flag("published"),
        window_days=window,
        show_departments=flag("show_departments"),
        show_areas=flag("show_areas"),
        show_trends=flag("show_trends"),
        updated_at=max(stamps) if stamps else None,
    )


def save_settings(
    db: Session, payload: PublicationSettingsIn, *, admin: Account
) -> PublicationSettingsOut:
    """Write every switch, then hand back what the page will now see.

    Booleans are stored as `true`/`false` and the window as a plain number, so
    the row is readable by anyone inspecting the database directly.
    """
    for name, value in payload.model_dump().items():
        text = ("true" if value else "false") if isinstance(value, bool) else str(int(value))
        key = SETTING_PREFIX + name
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=text, updated_by=admin.id))
        else:
            row.value = text
            row.updated_by = admin.id
    db.commit()
    return get_settings(db)


def _empty(cfg: PublicationSettingsOut, now: datetime) -> TransparencyOut:
    """The shape of the scorecard with every number withheld.

    Switching publication off has to switch the *figures* off, not just the
    page, so this is what the public endpoint returns while an administrator
    keeps the scorecard closed. The definitions come back unchanged: they are
    rules, not data, and the page still explains how it would be calculated.
    """
    return TransparencyOut(
        published=False,
        period={
            "window_days": cfg.window_days,
            "start": now - timedelta(days=cfg.window_days),
            "end": now,
            "timezone": "UTC",
        },
        generated_at=now,
        definitions=_definitions(cfg),
        sections=_sections(cfg),
        totals={
            "complaints": None,
            "open": None,
            "resolved": None,
            "rejected": None,
            "high_severity": None,
            "sample_records": None,
            "reopened": None,
            "resolution_rate_percent": None,
            "median_resolution_hours": None,
            "measurable_resolutions": None,
        },
        status_counts={},
        category_counts={},
        severity_counts={},
        department_performance=[],
        area_performance=[],
        monthly_trend=[],
        deadlines={
            key: None
            for key in (
                "with_target", "without_target", "resolved_in_time", "resolved_late",
                "resolved_without_target", "in_time_percent", "overdue_now", "due_ahead",
                "escalation_events", "complaints_escalated", "highest_level",
            )
        },
        feedback={
            key: None
            for key in (
                "evidence_records", "responses", "complete", "remains",
                "complete_percent", "review_requests", "reviews_open",
                "reviews_accepted", "reviews_rejected", "reopened",
            )
        },
        limitations=["not_published"],
        is_sample_data=False,
    )


# --------------------------------- metrics ---------------------------------
def build(db: Session, cfg: Optional[PublicationSettingsOut] = None) -> TransparencyOut:
    cfg = cfg or get_settings(db)
    now = utcnow()
    if not cfg.published:
        return _empty(cfg, now)
    window = cfg.window_days
    # The timestamp columns hold naive UTC, so the window bound is compared as
    # naive UTC too. Binding a tz-aware value here would make the result depend
    # on how the driver serialises the offset instead of on the clock.
    bound = (now - timedelta(days=window)).replace(tzinfo=None)

    records = (
        db.query(
            Complaint.id,
            Complaint.status,
            Complaint.category,
            Complaint.severity,
            Complaint.locality,
            Complaint.department_id,
            Complaint.is_demo,
            Complaint.created_at,
            Complaint.resolved_at,
            Complaint.due_at,
            Complaint.reopened_count,
        )
        .filter(Complaint.created_at >= bound)
        .all()
    )
    period_ids = select(Complaint.id).where(Complaint.created_at >= bound).scalar_subquery()

    total = len(records)
    status_counts = Counter(r.status for r in records)
    category_counts = Counter(r.category for r in records)
    severity_counts = Counter(r.severity for r in records)
    sample_records = sum(1 for r in records if r.is_demo)

    resolved = status_counts.get("Resolved", 0)
    rejected = status_counts.get("Rejected", 0)
    open_now = sum(status_counts.get(s, 0) for s in OPEN_STATUSES)
    # A status this build does not know about is shown in the table but kept out
    # of every rate, so an upgrade cannot silently change a published figure.
    unaccounted = total - (resolved + rejected + open_now)

    measurable = _measurable(records)
    durations = len(_hours(records))
    missing_stamps = max(0, resolved - measurable)
    clock_skipped = max(0, measurable - durations)

    in_time = sum(
        1
        for r in records
        if r.resolved_at and r.due_at and _utc(r.resolved_at) <= _utc(r.due_at)
    )
    late = sum(
        1
        for r in records
        if r.resolved_at and r.due_at and _utc(r.resolved_at) > _utc(r.due_at)
    )
    resolved_without_target = sum(1 for r in records if r.resolved_at and not r.due_at)
    with_target = sum(1 for r in records if r.due_at)
    overdue_now = sum(
        1
        for r in records
        if r.status not in FINISHED_STATUSES and r.due_at and _utc(r.due_at) < now
    )
    due_ahead = sum(
        1
        for r in records
        if r.status not in FINISHED_STATUSES and r.due_at and _utc(r.due_at) >= now
    )
    reopens = sum(int(r.reopened_count or 0) for r in records)

    # ---- departments -------------------------------------------------------
    dept_ids = {r.department_id for r in records if r.department_id}
    names = (
        {
            d.id: d.name
            for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()
        }
        if dept_ids
        else {}
    )
    by_dept: dict[Optional[int], list] = defaultdict(list)
    for r in records:
        by_dept[r.department_id].append(r)

    department_performance = [
        {
            "department": names.get(did) if did else None,
            "assigned": len(items),
            "resolved": sum(1 for i in items if i.status == "Resolved"),
            "rejected": sum(1 for i in items if i.status == "Rejected"),
            "open": sum(1 for i in items if i.status in OPEN_STATUSES),
            "overdue_now": sum(
                1
                for i in items
                if i.status not in FINISHED_STATUSES
                and i.due_at
                and _utc(i.due_at) < now
            ),
            "resolved_in_time": sum(
                1
                for i in items
                if i.resolved_at and i.due_at and _utc(i.resolved_at) <= _utc(i.due_at)
            ),
            "median_resolution_hours": _median_hours(items),
        }
        for did, items in by_dept.items()
    ]
    department_performance.sort(key=lambda x: (-x["assigned"], x["department"] or ""))

    # ---- areas -------------------------------------------------------------
    by_area: dict[Optional[str], list] = defaultdict(list)
    for r in records:
        by_area[r.locality].append(r)
    area_rows = [
        {
            "area": area,
            "reports": len(items),
            "resolved": sum(1 for i in items if i.status == "Resolved"),
            "open": sum(1 for i in items if i.status in OPEN_STATUSES),
            "overdue_now": sum(
                1
                for i in items
                if i.status not in FINISHED_STATUSES
                and i.due_at
                and _utc(i.due_at) < now
            ),
        }
        for area, items in by_area.items()
    ]
    area_rows.sort(key=lambda x: (-x["reports"], x["area"] or ""))
    areas_truncated = len(area_rows) > MAX_AREAS
    area_performance = area_rows[:MAX_AREAS]

    # ---- trend -------------------------------------------------------------
    received_by_month = Counter(_month(_utc(r.created_at)) for r in records)
    resolved_by_month = Counter(_month(_utc(r.resolved_at)) for r in records)
    monthly_trend = [
        {
            "month": key,
            "received": received_by_month.get(key, 0),
            "resolved": resolved_by_month.get(key, 0),
        }
        for key in _month_keys(now - timedelta(days=window), now)
    ]

    # ---- escalation history, feedback, evidence ----------------------------
    events, highest = db.query(
        func.count(EscalationEvent.id), func.max(EscalationEvent.level)
    ).filter(EscalationEvent.complaint_id.in_(period_ids)).one()
    escalated = (
        db.query(func.count(func.distinct(EscalationEvent.complaint_id)))
        .filter(EscalationEvent.complaint_id.in_(period_ids))
        .scalar()
    )
    verdicts = dict(
        db.query(CitizenFeedback.verdict, func.count())
        .filter(CitizenFeedback.complaint_id.in_(period_ids))
        .group_by(CitizenFeedback.verdict)
        .all()
    )
    reviews = dict(
        db.query(ReviewRequest.status, func.count())
        .filter(ReviewRequest.complaint_id.in_(period_ids))
        .group_by(ReviewRequest.status)
        .all()
    )
    evidence_rows = (
        db.query(func.count(RepairEvidence.id))
        .filter(RepairEvidence.complaint_id.in_(period_ids))
        .scalar()
    )

    complete = int(verdicts.get("complete", 0))
    remains = int(verdicts.get("remains", 0))
    responses = sum(int(v) for v in verdicts.values())
    reviews_total = sum(int(v) for v in reviews.values())

    limitations = [
        "aggregate_only",
        "self_reported",
        "no_official_integration",
        "target_not_statutory",
        "assignment_internal",
        "time_basis_utc",
    ]
    if not total:
        limitations.append("no_data")
    if sample_records:
        limitations.append("includes_sample_records")
    if total and sample_records == total:
        limitations.append("only_sample_records")
    if total < settings.TRANSPARENCY_MIN_SAMPLE:
        limitations.append("small_sample")
    if with_target < total:
        limitations.append("missing_targets")
    if missing_stamps:
        limitations.append("missing_resolution_stamps")
    if clock_skipped:
        limitations.append("clock_skipped")
    if responses:
        limitations.append("feedback_self_selected")
    if areas_truncated:
        limitations.append("areas_truncated")
    if unaccounted:
        limitations.append("unknown_status")

    return TransparencyOut(
        published=cfg.published,
        period={
            "window_days": window,
            "start": now - timedelta(days=window),
            "end": now,
            "timezone": "UTC",
        },
        generated_at=now,
        definitions=_definitions(cfg),
        sections=_sections(
            cfg, shown=len(area_performance), total_groups=len(area_rows)
        ),
        totals={
            "complaints": total,
            "open": open_now,
            "resolved": resolved,
            "rejected": rejected,
            "high_severity": severity_counts.get("High", 0),
            "sample_records": sample_records,
            "reopened": reopens,
            "resolution_rate_percent": _percent(resolved, total),
            "median_resolution_hours": _median_hours(records),
            "measurable_resolutions": measurable,
        },
        status_counts={
            **{s: status_counts.get(s, 0) for s in sorted(STATUSES)},
            **{s: n for s, n in status_counts.items() if s not in STATUSES},
        },
        category_counts={
            **{c: category_counts.get(c, 0) for c in sorted(CATEGORIES)},
            **{c: n for c, n in category_counts.items() if c not in CATEGORIES},
        },
        severity_counts={
            **{s: severity_counts.get(s, 0) for s in ("High", "Medium", "Low")},
            **{s: n for s, n in severity_counts.items() if s not in SEVERITIES},
        },
        department_performance=department_performance if cfg.show_departments else [],
        area_performance=area_performance if cfg.show_areas else [],
        monthly_trend=monthly_trend if cfg.show_trends else [],
        deadlines={
            "with_target": with_target,
            "without_target": total - with_target,
            "resolved_in_time": in_time,
            "resolved_late": late,
            "resolved_without_target": resolved_without_target,
            "in_time_percent": _percent(in_time, in_time + late),
            "overdue_now": overdue_now,
            "due_ahead": due_ahead,
            "escalation_events": int(events or 0),
            "complaints_escalated": int(escalated or 0),
            "highest_level": int(highest or 0),
        },
        feedback={
            "evidence_records": int(evidence_rows or 0),
            "responses": responses,
            "complete": complete,
            "remains": remains,
            "complete_percent": _percent(complete, responses),
            "review_requests": reviews_total,
            "reviews_open": int(reviews.get("open", 0)),
            "reviews_accepted": int(reviews.get("accepted", 0)),
            "reviews_rejected": int(reviews.get("rejected", 0)),
            "reopened": reopens,
        },
        limitations=limitations,
        is_sample_data=sample_records > 0,
    )
