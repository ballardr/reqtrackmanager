"""
Module: modules.workflow_capture.report_fields

The `ReportFieldProvider`s for the module's artefact types, so custom report layouts can print and group workflows and
steps.

Design decisions:
- The searchable text fields, a workflow's perspective and owner (a principal, shown by name) and a step's type.

Dependencies: this module's models, labels and search declarations; `services.report_fields` (builders).
"""

from __future__ import annotations

from app.modules.registry import ReportField, ReportFieldProvider
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.enums import FLOW_ROLE_LABEL, PERSPECTIVE_LABEL, STEP_TYPE_LABEL
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.modules.workflow_capture.search import SEARCH_PROVIDERS
from app.services.report_fields import from_search, principal_field

REPORT_FIELDS: dict[str, ReportFieldProvider] = {
    WORKFLOW_ARTEFACT_TYPE: from_search(
        SEARCH_PROVIDERS[WORKFLOW_ARTEFACT_TYPE],
        ReportField("perspective", "Perspective", Workflow.perspective, kind="enum", labels=PERSPECTIVE_LABEL),
        principal_field("owner", "Owner", Workflow.owner_type, Workflow.owner_id),
        core_fields=("purpose", "description", "default_failure", "perspective", "owner"),
    ),
    STEP_ARTEFACT_TYPE: from_search(
        SEARCH_PROVIDERS[STEP_ARTEFACT_TYPE],
        ReportField("step_type", "Step type", WorkflowStep.step_type, kind="enum", labels=STEP_TYPE_LABEL),
        ReportField("flow_role", "Flow role", WorkflowStep.flow_role, kind="enum", labels=FLOW_ROLE_LABEL),
        core_fields=("description", "step_type", "flow_role"),
    ),
}
