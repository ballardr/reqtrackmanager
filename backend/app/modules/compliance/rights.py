"""
Module: modules.compliance.rights

What a person may do to compliance evidence, for its page (`ModuleDefinition.record_rights`).

Responsibilities:
- `may_manage_evidence`, `is_compliance_officer`: the two gates of the evidence routes as a yes or no.
- `RECORD_RIGHTS`: the provider by record type.

Design decisions:
- Creating evidence and changing its content also admit a `(compliance_evidence, manage)` grant; revalidation, files and
  links need the Compliance Officer role, so they are a right of their own.

Dependencies: `services.rbac`, `services.record_rights`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.compliance.models import ComplianceEvidence
from app.modules.compliance.service import ARTEFACT_TYPE_EVIDENCE, COMPLIANCE_EVIDENCE_MANAGE_PERMISSION, COMPLIANCE_MODULE_KEY
from app.modules.seams import RecordRightsProvider
from app.services.rbac import get_effective_permissions, permission_satisfied, user_satisfies_module_role
from app.services.record_rights import names

EDIT, OFFICER = "edit", "officer"


def is_compliance_officer(db: Session, user: User, project: Project) -> bool:
    """Whether the person holds the Compliance Officer role in the project: the gate of revalidation, files and links."""
    return user_satisfies_module_role(
        db, user, COMPLIANCE_MODULE_KEY, "compliance_officer", organization_id=project.organization_id, project_id=project.id,
    )


def may_manage_evidence(db: Session, user: User, project: Project) -> bool:
    """Whether the person may create evidence and change its content: the Compliance Officer role, or a
    `(compliance_evidence, manage)` grant."""
    if is_compliance_officer(db, user, project):
        return True
    held = get_effective_permissions(db, user.id, organization_id=project.organization_id, project_id=project.id)
    return permission_satisfied(held, COMPLIANCE_EVIDENCE_MANAGE_PERMISSION)


def _evidence(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (the content) and officer (revalidation, files and links)."""
    evidence = db.get(ComplianceEvidence, record_id)
    if evidence is None or evidence.project_id != project.id:
        return frozenset()
    return names(edit=may_manage_evidence(db, user, project), officer=is_compliance_officer(db, user, project))


RECORD_RIGHTS = {ARTEFACT_TYPE_EVIDENCE: RecordRightsProvider(frozenset({EDIT, OFFICER}), _evidence)}
