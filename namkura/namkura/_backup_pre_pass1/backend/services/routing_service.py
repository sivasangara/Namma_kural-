"""Department routing service.

Maps a complaint category to a "Suggested Authority" using the configurable
`departments` table. Wording is deliberately generic ("Suggested Authority",
"Demo Routing") because the prototype does NOT deliver complaints to any real
government department and does NOT assert official departmental responsibilities.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session
from models import Department
import reference_data as ref

DEMO_ROUTING_SUFFIX = " (Demo Routing)"


def suggested_authority(db: Session, category: str) -> str:
    """Look up an active department for the category, else use the default table."""
    dept: Optional[Department] = (
        db.query(Department)
        .filter(Department.category == category, Department.active.is_(True))
        .first()
    )
    if dept:
        name = dept.name
    else:
        name = ref.DEFAULT_DEPARTMENTS.get(category, ("Appropriate local authority", ""))[0]
    if DEMO_ROUTING_SUFFIX not in name:
        name = f"{name}{DEMO_ROUTING_SUFFIX}"
    return name


def category_for_issue(issue: Optional[str]) -> str:
    if not issue:
        return "Other"
    return ref.ISSUE_TO_CATEGORY.get(issue, "Other")
