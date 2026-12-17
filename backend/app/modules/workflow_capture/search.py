"""
Module: modules.workflow_capture.search

The `ArtefactSearchProvider`s for the `workflow` and `workflow_step` artefact types, so the global search finds them by
code, name, tags and descriptive text.

Design decisions:
- Opt-in fields: a workflow's purpose, description and default failure mode, a step's description. Comments are matched only when a person asks
  for them. Neither record has a personal-data or Restricted-classified column.
- A step has no status of its own: it follows its workflow, and a result opens the workflow. A deleted step is not found.

Dependencies: this module's models and labels; `modules.registry` (provider types).
"""

from __future__ import annotations

from app.models.record_comment import RecordComment
from app.modules.registry import ArtefactSearchProvider, SearchColumns, SearchComments, SearchField
from app.modules.workflow_capture.constants import (
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
)
from app.modules.workflow_capture.enums import WORKFLOW_STATUS_LABEL, WorkflowStatus
from app.modules.workflow_capture.models import Workflow, WorkflowStep

_IS_ARCHIVED = Workflow.status == WorkflowStatus.ARCHIVED.value


def _comments(artefact_type: str) -> SearchComments:
    """The shared record comments of one type, matched only when a person asks for comments."""
    return SearchComments(
        RecordComment, RecordComment.record_id, RecordComment.body, RecordComment.created_at,
        where=(RecordComment.artefact_type == artefact_type,),
    )


SEARCH_PROVIDERS: dict[str, ArtefactSearchProvider] = {
    WORKFLOW_ARTEFACT_TYPE: ArtefactSearchProvider(
        from_clause=Workflow.__table__,
        columns=SearchColumns(
            id=Workflow.id, project_id=Workflow.project_id, code=Workflow.unique_code, title=Workflow.title,
            status=Workflow.served_status, is_archived=_IS_ARCHIVED, updated_at=Workflow.updated_at,
            organization_id=Workflow.organization_id, version=Workflow.row_version,
        ),
        fields=(
            SearchField("purpose", "Purpose", Workflow.purpose, markdown=True),
            SearchField("description", "Description", Workflow.description, markdown=True),
            SearchField(
                "default_failure", "Default failure mode", Workflow.default_failure_description, markdown=True,
            ),
        ),
        status_labels=WORKFLOW_STATUS_LABEL,
        organization_owned=True,
        organization_subcomponent=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
        comments=_comments(WORKFLOW_ARTEFACT_TYPE),
    ),
    STEP_ARTEFACT_TYPE: ArtefactSearchProvider(
        from_clause=WorkflowStep.__table__
        .join(Workflow.__table__, Workflow.id == WorkflowStep.workflow_id),
        columns=SearchColumns(
            id=WorkflowStep.id, project_id=WorkflowStep.project_id, code=WorkflowStep.unique_code, title=WorkflowStep.name,
            status=Workflow.served_status, is_archived=_IS_ARCHIVED, updated_at=WorkflowStep.updated_at,
            organization_id=WorkflowStep.organization_id, owner_id=WorkflowStep.workflow_id,
            version=WorkflowStep.row_version,
        ),
        fields=(
            SearchField("description", "Description", WorkflowStep.description, markdown=True),
            SearchField("waits_for", "Waits for", WorkflowStep.trigger_detail),
        ),
        where=(WorkflowStep.removed_at.is_(None),),
        status_labels=WORKFLOW_STATUS_LABEL,
        organization_owned=True,
        organization_subcomponent=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
        open_owner_type=WORKFLOW_ARTEFACT_TYPE,
        comments=_comments(STEP_ARTEFACT_TYPE),
    ),
}
