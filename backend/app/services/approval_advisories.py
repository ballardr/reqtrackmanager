"""
Module: services.approval_advisories

What an approver should know before approving one record, from every module that has something to say about it.

Responsibilities:
- `advisories_of`: asks every registered provider in effect for the project (`ModuleDefinition.approval_advisories`).

Design decisions:
- An advisory informs and never refuses. A rule that must refuse belongs to the approval policy or a governance seam.
- Core holds no advisory of its own and imports no module; a project with no module that registers one gets an empty answer.
- The caller has checked that the viewer may read the record. A provider names nothing the viewer may not view.

Dependencies: `modules.registry`, `services.governance_seams` (whether a module's part is in effect).
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import ApprovalAdvisory
from app.services.governance_seams import registration_active


def advisories_of(db: Session, project: Project, artefact_type: str, record_id: uuid.UUID, viewer: User) -> list[ApprovalAdvisory]:
    """What `viewer` should know before the record is approved.

    Args:
        db: Active session (read only).
        project: The record's project.
        artefact_type: The record type.
        record_id: The record, which the viewer may read.
        viewer: The person who would approve it.

    Returns:
        The advisories in the order of the providers, each of which orders its own.
    """
    return [
        advisory for module_key, provider in registry.get_approval_advisory_providers()
        if artefact_type in provider.artefact_types and registration_active(db, project.id, module_key, provider.sub_component)
        for advisory in provider.advisories(db, project, artefact_type, record_id, viewer)
    ]
