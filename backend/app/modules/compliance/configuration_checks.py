"""
Module: modules.compliance.configuration_checks

The project configuration check the Compliance module registers (`ModuleDefinition.configuration_checks`): a standard is
assigned to the project.

Responsibilities:
- `check_standard_assigned`: fails when the project has no assignment of a standard version that is still active.

Design decisions:
- An archived assignment (a project that stopped tracking a standard) does not count, so a project cannot satisfy the
  requirement with a standard it no longer follows.
- The check judges the project only; it names no record, so a failure is a fact about the project.

Dependencies: `models`, `modules.seams`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.compliance.models import ProjectCompliance
from app.modules.seams import ConfigurationFailure, ProjectConfigurationCheck


def check_standard_assigned(db: Session, project_id: uuid.UUID) -> Sequence[ConfigurationFailure]:
    """Whether the project has a standard assigned.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        One failure when no active assignment exists, otherwise none.
    """
    assigned = db.scalar(
        select(ProjectCompliance.id)
        .where(ProjectCompliance.project_id == project_id, ProjectCompliance.is_archived.is_(False)).limit(1)
    )
    return [] if assigned is not None else [ConfigurationFailure("No compliance standard is assigned to the project.")]


CONFIGURATION_CHECKS: tuple[ProjectConfigurationCheck, ...] = (
    ProjectConfigurationCheck(
        key="standard_assigned", name="A compliance standard is assigned",
        description="Passes when the project has at least one compliance standard assigned that it still follows.",
        check=check_standard_assigned, audit_entity_types=("project_compliance",),
    ),
)
