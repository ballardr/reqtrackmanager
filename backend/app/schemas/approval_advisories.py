"""
Module: schemas.approval_advisories

Response model of `GET /projects/{project_id}/artefacts/{artefact_type}/{artefact_id}/approval-advisories`.

Responsibilities:
- Mirror `modules.seams.ApprovalAdvisory`.

External dependencies: pydantic.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ApprovalAdvisoryOut(BaseModel):
    """Something an approver should know before approving the record. It never stops the approval.

    `record_type`, `record_id` and `project_id` name the record it is about, when it is about one."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    text: str
    record_type: str | None
    record_id: UUID | None
    project_id: UUID | None
