"""
Module: modules.compliance.lifecycles

The approval state of a project's compliance assessment as a `LifecycleDefinition`, so a project can turn off the
submit-for-approval step and an organisation can require it (`services.lifecycles`).

Responsibilities:
- `APPROVAL_TRANSITIONS`: the moves the submit, approve and reject actions make, the one table the routes enforce through
  `services.lifecycles.check_move`.
- Declare the path (needs assessment, assessed, pending approval, approved), Pending approval optional and Approved gated:
  turning the submit step off lets an assessed requirement be approved or rejected directly, still behind the approver's
  right and approval separation.
- `_entry_guard`: the checks of the routes, for a skip of steps (an approver for a decision, an officer to submit).

Design decisions:
- Rejected and Withdrawn are off the path. The moves the system makes (a fresh assessment returns the state to Assessed; a
  material change moves a pending or approved assessment to Needs assessment) are
  not moves the engine checks: an approval must never survive a change of what was approved, whatever a project turned off.
- The assessment's creator for approval separation is the person who last assessed it (`ProjectComplianceRequirement.
  creator_id` names `assessed_by`).

Dependencies: `enums`, `labels`, `approval`, `models`, `services.lifecycles`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.compliance.approval import require_assessment_approver
from app.modules.compliance.enums import ComplianceApprovalState
from app.modules.compliance.labels import COMPLIANCE_APPROVAL_STATE_LABEL, COMPLIANCE_EVIDENCE_STATUS_LABEL
from app.modules.compliance.models import (
    ARTEFACT_TYPE_EVIDENCE,
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT,
    ComplianceEvidence,
    ProjectCompliance,
    ProjectComplianceRequirement,
)
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_REJECTED,
    STATE_KIND_UNDER_REVIEW,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import table_from_enum
from app.services.rbac import user_satisfies_module_role

_S = ComplianceApprovalState

APPROVAL_TRANSITIONS: dict[ComplianceApprovalState, set[ComplianceApprovalState]] = {
    _S.NEEDS_ASSESSMENT: {_S.ASSESSED},
    _S.ASSESSED: {_S.PENDING_APPROVAL},
    _S.PENDING_APPROVAL: {_S.APPROVED, _S.REJECTED},
    _S.APPROVED: {_S.WITHDRAWN},
    _S.REJECTED: {_S.NEEDS_ASSESSMENT},
    _S.WITHDRAWN: {_S.APPROVED, _S.NEEDS_ASSESSMENT},
}


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the assessment into `state`: an approver for a decision, a Compliance Officer
    to submit for approval.

    Raises:
        HTTPException: 403 when the person lacks the right.
    """
    if state in (_S.APPROVED.value, _S.REJECTED.value, _S.WITHDRAWN.value):
        require_assessment_approver(db, user, project.id)
    elif not user_satisfies_module_role(
        db, user, "compliance", "compliance_officer", organization_id=project.organization_id, project_id=project.id,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")


def _access() -> StateAccess:
    """The `StateAccess` of an assessment: its approval state is a column, moved here for Withdraw, Reinstate and Restart,
    which write the reason, the outcome and the audit event themselves (`services.withdrawal`)."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        pcr = db.get(ProjectComplianceRequirement, record_id)
        return None if pcr is None else pcr.approval_state.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        pcr = db.get(ProjectComplianceRequirement, record_id)
        if pcr is None:
            raise ValueError("The assessment does not exist.")
        pcr.approval_state = _S(target)
        pcr.approval_decided_at = datetime.now(UTC)
        pcr.approval_decided_by = user.id
        pcr.decision_note = note or ""

    def project_id(db: Session, record_id: uuid.UUID) -> uuid.UUID | None:
        return db.scalar(
            select(ProjectCompliance.project_id)
            .join(ProjectComplianceRequirement, ProjectComplianceRequirement.project_compliance_id == ProjectCompliance.id)
            .where(ProjectComplianceRequirement.id == record_id)
        )

    return StateAccess(current=current, move=move, project_id=project_id)


EVIDENCE_TRANSITIONS: dict[str, frozenset[str]] = {
    "active": frozenset({"withdrawn"}),
    "withdrawn": frozenset({"active"}),
}

#: Types that have working states but no Abandon: the assessment is created once for each requirement of an adopted standard,
#: and applicability already says a requirement does not apply.
NOT_ABANDONABLE: dict[str, str] = {
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT: (
        "The system creates one assessment for each requirement of an adopted standard, and Not applicable (with its "
        "required reason) already says a requirement does not apply."
    ),
}


def _evidence_entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` is not a Compliance Officer of the project: withdrawing and reinstating evidence is the
    officer's right, as archiving it was.

    Raises:
        HTTPException: 403 when the person lacks the role.
    """
    if not user_satisfies_module_role(
        db, user, "compliance", "compliance_officer", organization_id=project.organization_id, project_id=project.id,
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")


def _evidence_access() -> StateAccess:
    """The `StateAccess` of evidence: its status is a column, moved for Withdraw and Reinstate (`services.withdrawal`)."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        evidence = db.get(ComplianceEvidence, record_id)
        return None if evidence is None else evidence.status

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        evidence = db.get(ComplianceEvidence, record_id)
        if evidence is None:
            raise ValueError("The evidence does not exist.")
        evidence.status = target

    return StateAccess(current=current, move=move)


LIFECYCLES: dict[str, LifecycleDefinition] = {
    ARTEFACT_TYPE_EVIDENCE: LifecycleDefinition(
        label="Compliance evidence", path=("active",), transitions=EVIDENCE_TRANSITIONS,
        labels=COMPLIANCE_EVIDENCE_STATUS_LABEL, entry_guard=_evidence_entry_guard, record_model=ComplianceEvidence,
        state_kinds={"active": STATE_KIND_APPROVED, "withdrawn": STATE_KIND_WITHDRAWN}, access=_evidence_access(),
    ),
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT: LifecycleDefinition(
        label="Compliance requirement assessment",
        path=(_S.NEEDS_ASSESSMENT.value, _S.ASSESSED.value, _S.PENDING_APPROVAL.value, _S.APPROVED.value),
        transitions=table_from_enum(APPROVAL_TRANSITIONS), labels=COMPLIANCE_APPROVAL_STATE_LABEL,
        optional=(_S.PENDING_APPROVAL.value,), gated=(_S.APPROVED.value,), entry_guard=_entry_guard,
        record_model=ProjectComplianceRequirement, access=_access(),
        state_kinds={
            _S.PENDING_APPROVAL.value: STATE_KIND_UNDER_REVIEW,
            _S.APPROVED.value: STATE_KIND_APPROVED, _S.WITHDRAWN.value: STATE_KIND_WITHDRAWN,
            _S.REJECTED.value: STATE_KIND_REJECTED,
        },
        notifies_itself="Submitting tells the compliance officers, and a decision tells the assessor.",
    ),
}
