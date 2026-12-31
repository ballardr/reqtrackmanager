"""
Module: modules.decisions.tests.type_helpers

Test helper that gives a project's first Decision type as the project row a `Decision` stores, for tests that insert a
Decision directly instead of through the create endpoint.
"""

from __future__ import annotations

import uuid

from app.database import SessionLocal
from app.models.project import Project
from app.modules.decisions.service import DECISION_TYPES
from tests.db_helpers import must_get


def first_decision_type_row_id(project_id: uuid.UUID) -> uuid.UUID:
    """The first enabled Decision type of the project's effective list, as the `ProjectDecisionType` id.

    Args:
        project_id: The project.

    Returns:
        The row id (the passthrough row is created and committed when the type has none yet).
    """
    db = SessionLocal()
    try:
        project = must_get(db, Project, project_id)
        entry = next(e for e in DECISION_TYPES.resolve_effective(db, project.id, project.organization_id) if e.is_enabled)
        row_id = DECISION_TYPES.usable_row_id(db, project.id, project.organization_id, entry.id)
        db.commit()
        return row_id
    finally:
        db.close()
