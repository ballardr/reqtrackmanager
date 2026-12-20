"""
Module: services.terminology

Writes a project's terminology overrides (the project's own words for its nouns, for example "Stage" as "Horizon").

Responsibilities:
- `set_terminology`: replaces the overrides and records one audit event.

Design decisions:
- One writer serves the project route and governance, so a value applied by a profile is audited like a person's edit.
- The set of overridable nouns is fixed (`schemas.project.TERMINOLOGY_KEYS`); the schema validates it at the route.

Dependencies: `models.project`, `services.audit`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.services.audit import log_event


def set_terminology(db: Session, project: Project, terminology: dict[str, str], *, actor_id: uuid.UUID | None) -> None:
    """Replaces the project's terminology overrides and records `terminology_updated`. Flushed, not committed.

    Args:
        db: Active session.
        project: The project.
        terminology: The full set of overrides (noun key to the project's word).
        actor_id: The acting user, or `None` for the system.
    """
    project.terminology = dict(terminology)
    log_event(
        db, entity_type="project", entity_id=project.id, action="terminology_updated", actor_id=actor_id,
        project_id=project.id, organization_id=project.organization_id,
    )
    db.flush()
