"""
Module: modules.workflow_capture.attachments

The files attached to a workflow, through the shared attachment operations (`services.module_attachments`), and the
file-ownership hook core's download endpoint asks.

Design decisions:
- A workflow's comments are the generic record comments, so the kit names no comment tables.
- Audit events carry the file id, never the filename: a workflow and its files may name real people.
- An organisation workflow's file is an organisation shared resource (read with organisation membership); a project
  workflow's file is read with access to the project, which `resolve_file_owner_project_id` names.

Dependencies: `models`, core `services.module_attachments`, `modules.registry` (the report provider type).
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.modules.registry import RecordAttachmentProvider
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.models import Workflow, WorkflowFile
from app.services.module_attachments import AttachmentKit, resolve_file_project_id

WORKFLOW_ATTACHMENTS = AttachmentKit(
    artefact_type=WORKFLOW_ARTEFACT_TYPE, label="Workflow", comment_model=None, comment_file_model=None,
    file_model=WorkflowFile, fk="workflow_id", comment_out=None, log_filenames=False,
)

RECORD_ATTACHMENTS: dict[str, RecordAttachmentProvider] = {
    WORKFLOW_ARTEFACT_TYPE: RecordAttachmentProvider(WorkflowFile, WorkflowFile.workflow_id),
}

NO_RECORD_ATTACHMENTS: dict[str, str] = {
    STEP_ARTEFACT_TYPE: "A step has no attachments of its own; files are attached to its workflow.",
}


def resolve_file_owner_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """`ModuleDefinition.resolve_file_owner_project_id`: the project of the project workflow a file is attached to,
    else `None`."""
    return resolve_file_project_id(db, WORKFLOW_ATTACHMENTS, Workflow, file_id)
