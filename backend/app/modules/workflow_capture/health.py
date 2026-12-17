"""
Module: modules.workflow_capture.health

Reports the workflows' progress to the governance health view (`modules.seams.HealthProvider`): the share of a project's
workflows that have an approved version.

Design decisions:
- A workflow being revised counts as done, because its approved version is still served. An archived one is set aside, so
  it is left out of the total.

Dependencies: `models`, `enums`, `modules.seams`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.seams import HealthMeasure, HealthProvider
from app.modules.workflow_capture.constants import WORKFLOW_ARTEFACT_TYPE, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import WorkflowStatus
from app.modules.workflow_capture.models import Workflow


def measure_workflows(db: Session, project_id: uuid.UUID) -> HealthMeasure:
    """The project's own workflows that are not archived, of which those with an approved version are done.

    Args:
        db: An active database session (read only).
        project_id: The project.

    Returns:
        The total and how many have an approved version.
    """
    approved = or_(Workflow.status == WorkflowStatus.APPROVED.value, Workflow.approved_version_id.is_not(None))
    total, done = db.execute(
        select(func.count(), func.count().filter(approved))
        .where(Workflow.project_id == project_id, Workflow.status != WorkflowStatus.ARCHIVED.value)
    ).one()
    return HealthMeasure(total=total, done=done)


HEALTH_PROVIDERS: tuple[HealthProvider, ...] = (
    HealthProvider(
        key="workflow", label="Workflows", artefact_type=WORKFLOW_ARTEFACT_TYPE, kind="completion",
        measure=measure_workflows, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
)
