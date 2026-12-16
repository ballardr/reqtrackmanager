"""
Module: modules.workflow_capture.report_fields

The `ReportFieldProvider`s for the module's artefact types, so custom report layouts can print and group workflows and
steps.

Design decisions:
- The searchable text fields, a workflow's owner (a principal, shown by name), its type (a name from either tier) and a step's type.

Dependencies: this module's models, labels and search declarations; `services.report_fields` (builders).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import ReportField, ReportFieldProvider
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.enums import EVENT_TRIGGER_LABEL, FLOW_ROLE_LABEL, STEP_TYPE_LABEL
from app.modules.workflow_capture.models import ProjectWorkflowType, Workflow, WorkflowStep, WorkflowTypeDefinition
from app.modules.workflow_capture.search import SEARCH_PROVIDERS
from app.modules.workflow_capture.workflow_types import WORKFLOW_TYPES
from app.services.report_fields import from_search, principal_field


def _type_domain(db: Session, project_ids: Sequence[uuid.UUID]) -> list[str]:
    """The workflow type names the reported projects offer, for a run-time variable's options."""
    names: set[str] = set()
    for project_id in project_ids:
        project = db.get(Project, project_id)
        if project is not None:
            names.update(
                e.name for e in WORKFLOW_TYPES.resolve_effective(db, project.id, project.organization_id) if e.is_enabled
            )
    return sorted(names, key=str.casefold)


_TYPE_NAME = func.coalesce(
    select(func.coalesce(ProjectWorkflowType.name_override, WorkflowTypeDefinition.name))
    .select_from(ProjectWorkflowType)
    .outerjoin(WorkflowTypeDefinition, WorkflowTypeDefinition.id == ProjectWorkflowType.org_type_id)
    .where(ProjectWorkflowType.id == Workflow.project_type_id)
    .scalar_subquery(),
    select(WorkflowTypeDefinition.name).where(WorkflowTypeDefinition.id == Workflow.org_type_id).scalar_subquery(),
)

REPORT_FIELDS: dict[str, ReportFieldProvider] = {
    WORKFLOW_ARTEFACT_TYPE: from_search(
        SEARCH_PROVIDERS[WORKFLOW_ARTEFACT_TYPE],
        principal_field("owner", "Owner", Workflow.owner_type, Workflow.owner_id),
        ReportField("workflow_type", "Workflow type", _TYPE_NAME, "text", domain=_type_domain),
        core_fields=("purpose", "description", "default_failure", "owner", "workflow_type"),
    ),
    STEP_ARTEFACT_TYPE: from_search(
        SEARCH_PROVIDERS[STEP_ARTEFACT_TYPE],
        ReportField("step_type", "Step type", WorkflowStep.step_type, kind="enum", labels=STEP_TYPE_LABEL),
        ReportField("flow_role", "Flow role", WorkflowStep.flow_role, kind="enum", labels=FLOW_ROLE_LABEL),
        ReportField("trigger", "Trigger", WorkflowStep.trigger, kind="enum", labels=EVENT_TRIGGER_LABEL),
        ReportField("trigger_detail", "Waits for", WorkflowStep.trigger_detail, "text"),
        core_fields=("description", "step_type", "flow_role", "trigger", "trigger_detail"),
    ),
}
