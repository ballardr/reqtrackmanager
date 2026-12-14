"""
Module: modules.workflow_capture.long_text

Which long free-text columns of this module's tables hold Markdown. Wired into `ModuleDefinition.markdown_fields`;
`tests/test_long_text_inventory.py` fails for a long-text column of these tables that is declared nowhere.

Design decisions:
- A workflow's purpose, description and default failure mode may show pictures from the workflow's own attachments; a step has no attachments.
- A version's note is plain text, as every change note is.

Dependencies: this module's models and `modules.registry` (the declaration shapes).
"""

from __future__ import annotations

from app.modules.registry import MarkdownField, MarkdownImages, markdown_columns
from app.modules.workflow_capture.constants import TEXT_MAX, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.models import Workflow, WorkflowStep

PICTURES = MarkdownImages(WORKFLOW_ARTEFACT_TYPE, Workflow.id)

MARKDOWN_FIELDS: tuple[MarkdownField, ...] = (
    *markdown_columns(
        Workflow, "purpose", "description", "default_failure_description", limit=TEXT_MAX, images=PICTURES,
    ),
    *markdown_columns(WorkflowStep, "description", limit=TEXT_MAX),
)

PLAIN_TEXT_FIELDS: dict[str, str] = {
    "workflow_versions.comment": "A short note on why a version was kept.",
    "workflow_type_definitions.definition": "Configuration text shown in a picker or tooltip.",
    "project_workflow_types.definition": "Configuration text shown in a picker or tooltip.",
}
