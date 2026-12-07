"""
Module: modules.workflow_capture.summaries

The `ArtefactSummaryProvider`s for the `workflow` and `workflow_step` artefact types, so core (the link graph, the
"Add a link" finder, comments) and other modules can label, status-badge and visibility-check a record without importing
its models.

Responsibilities:
- Build an `ArtefactSummary` (`WFL-001 title`, `STP-001 name`, status, archived flag) with a `status` facet, and offer
  one-query batch lookups for a viewing project.

Design decisions:
- A project sees its own records and its organisation's while the organisation's workflows are switched on, since every
  organisation member may read them. While they are switched off, the organisation's records are not listed at all.
- A step has no status of its own: it follows its workflow. A deleted step is not a record: it is neither offered nor
  resolved.

Dependencies: this module's models and `_shared`; `modules.registry` for the summary dataclasses;
`services.summary_facets`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import ArtefactSummary, ArtefactSummaryProvider, BrowseLevel
from app.modules.workflow_capture._shared import organization_workflows_enabled, visible_to
from app.modules.workflow_capture.enums import WORKFLOW_STATUS_LABEL, WorkflowStatus
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowStep
from app.services.summary_facets import status_facet

BROWSE_LEVELS = (BrowseLevel("status", "Status"),)

_ARCHIVED = WorkflowStatus.ARCHIVED.value


def _summary(record: Workflow | WorkflowStep, label: str, status: str) -> ArtefactSummary:
    """One record's summary."""
    return ArtefactSummary(
        id=record.id, project_id=record.project_id, organization_id=record.organization_id, label=label, status=status,
        is_archived=status == _ARCHIVED, facets={"status": status_facet(status, WORKFLOW_STATUS_LABEL)},
    )


def _workflows(db: Session, *conditions: Any) -> list[ArtefactSummary]:
    """Summaries of the workflows meeting `conditions`, ordered by code."""
    rows = db.scalars(select(Workflow).where(*conditions).order_by(Workflow.unique_code, Workflow.id))
    return [_summary(w, f"{w.unique_code} {w.title}", w.status) for w in rows]


def _steps(db: Session, *conditions: Any) -> list[ArtefactSummary]:
    """Summaries of the live steps meeting `conditions`, ordered by code, with their workflows' statuses."""
    rows = db.execute(
        select(WorkflowStep, Workflow.status)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowStep.diagram_id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .where(WorkflowStep.removed_at.is_(None), *conditions)
        .order_by(WorkflowStep.unique_code, WorkflowStep.id)
    ).all()
    return [_summary(step, f"{step.unique_code} {step.name}", status) for step, status in rows]


def _organization_of(db: Session, project_id: UUID) -> UUID:
    """The project's organisation."""
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    assert organization_id is not None
    return organization_id


def _get_workflow(db: Session, workflow_id: UUID) -> ArtefactSummary | None:
    return next(iter(_workflows(db, Workflow.id == workflow_id)), None)


def _list_workflows(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    condition = visible_to(db, Workflow, project_id, _organization_of(db, project_id))
    return _workflows(db, condition, Workflow.status != _ARCHIVED)


def _many_workflows(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    return _workflows(db, Workflow.id.in_(ids), visible_to(db, Workflow, project_id, _organization_of(db, project_id)))


def _org_workflows(db: Session, organization_id: UUID) -> list[ArtefactSummary]:
    if not organization_workflows_enabled(db, organization_id):
        return []
    return _workflows(db, Workflow.organization_id == organization_id)


def _get_step(db: Session, step_id: UUID) -> ArtefactSummary | None:
    return next(iter(_steps(db, WorkflowStep.id == step_id)), None)


def _list_project_steps(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    condition = visible_to(db, WorkflowStep, project_id, _organization_of(db, project_id))
    return _steps(db, condition, Workflow.status != _ARCHIVED)


def _many_steps(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    return _steps(db, WorkflowStep.id.in_(ids), visible_to(db, WorkflowStep, project_id, _organization_of(db, project_id)))


def _org_steps(db: Session, organization_id: UUID) -> list[ArtefactSummary]:
    if not organization_workflows_enabled(db, organization_id):
        return []
    return _steps(db, WorkflowStep.organization_id == organization_id)


WORKFLOW_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_workflow, list_for_project=_list_workflows, get_many_in_project=_many_workflows,
    list_for_organization=_org_workflows, browse_levels=BROWSE_LEVELS,
)
STEP_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_step, list_for_project=_list_project_steps, get_many_in_project=_many_steps,
    list_for_organization=_org_steps, browse_levels=BROWSE_LEVELS,
)
