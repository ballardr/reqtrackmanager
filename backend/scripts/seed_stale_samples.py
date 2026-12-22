"""
Module: scripts.seed_stale_samples

Gives a seeded project a stale record policy and one draft requirement that has had no activity for longer than its
reminder threshold, so the Lifecycle settings, the record page's stale standing and the health figure have a stale record
to show.

Responsibilities:
- `seed_stale_sample`: sets the project's thresholds for requirements through the API, then moves the instants of one
  requirement into the past.

Design decisions:
- The record's own last-change instant, its versions' and the audit events about it are moved directly in the database: the
  API stamps every change with the current time, and a record's staleness is read from exactly those instants.
- The policy is set on one project, never on the organisation, so no other seeded record is reminded about.
- The record stays a draft with no reminder sent; the daily sweep sends the first reminder, so the seeded state shows an
  overdue reminder rather than a finished one.

Dependencies: the `app` package (session, `Requirement`, `RequirementVersion`, `AuditEvent`); the backend directory is added to the import path.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

REMIND_AFTER_DAYS = 14
ABANDON_AFTER_DAYS = 60
IDLE_DAYS = 20


def seed_stale_sample(base: str, headers: dict, project_id: str, requirement_id: str) -> None:
    """Sets the project's stale thresholds for requirements and makes one draft requirement stale.

    Args:
        base: The API root, for example `http://localhost:8000/api/v1`.
        headers: Authorisation headers of a person who may change the project's settings.
        project_id: The project holding the requirement.
        requirement_id: A draft requirement of the project.

    Raises:
        requests.HTTPError: The policy could not be set.
        LookupError: The requirement does not exist.
    """
    from sqlalchemy import update

    from app.database import SessionLocal
    from app.models.audit import AuditEvent
    from app.models.requirement import Requirement, RequirementVersion
    from app.seeding.http import web

    response = web.post(
        f"{base}/projects/{project_id}/stale-policy",
        json={
            "artefact_type": "requirement", "remind_after_days": REMIND_AFTER_DAYS,
            "abandon_after_days": ABANDON_AFTER_DAYS, "post_comment": False,
        },
        headers=headers, timeout=30,
    )
    response.raise_for_status()
    record = uuid.UUID(requirement_id)
    past = datetime.now(UTC) - timedelta(days=IDLE_DAYS)
    db = SessionLocal()
    try:
        if db.get(Requirement, record) is None:
            raise LookupError(f"requirement {requirement_id} does not exist")
        db.execute(update(Requirement).where(Requirement.id == record).values(updated_at=past))
        db.execute(update(RequirementVersion).where(RequirementVersion.requirement_id == record).values(created_at=past, valid_from=past))
        db.execute(update(AuditEvent).where(AuditEvent.entity_id == requirement_id).values(created_at=past))
        db.commit()
    finally:
        db.close()
