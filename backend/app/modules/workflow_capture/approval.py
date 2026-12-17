"""
Module: modules.workflow_capture.approval

Who may approve a workflow. Approval is always required for the move into Approved.

Responsibilities:
- Answer whether a person may approve (`may_approve`, `require_approver`, and `may_approve_some` for a screen that asks
  before any workflow is chosen).
- Hold an approval made through the MCP server to the project's and organisation's AI approval switches (`require_ai_approval`).

Design decisions:
- Approvers are the holders of the Workflow Approver role (a project manager or organisation administrator satisfies it),
  the type's approval permission and whoever an approval policy names. Whether the creator may approve is the platform's
  approval separation setting, applied by `transitions`.
- An approval permission may be scoped to one workflow type (`workflow:approve_baseline:<type>`): a check for a given
  workflow passes its type name, so the right for that type or the right for every type admits.

Dependencies: core `services.approval_policy`, `rbac`.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.enums import PermissionLevel
from app.models.user import User
from app.modules.workflow_capture import workflow_types
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_APPROVER_ROLE,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)
from app.modules.workflow_capture.models import Workflow
from app.services import approval_policy
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, require_ai_approvals_enabled, user_satisfies_module_role


def _holds_approver_role(db: Session, user: User, owner: RecordOwner) -> bool:
    role = WORKFLOW_APPROVER_ROLE if owner.project is not None else ORG_WORKFLOW_APPROVER_ROLE
    return user_satisfies_module_role(
        db, user, WORKFLOW_CAPTURE_MODULE_KEY, role, organization_id=owner.organization_id, project_id=owner.project_id,
    )


def may_approve(db: Session, user: User, owner: RecordOwner, workflow: Workflow | None = None) -> bool:
    """Whether `user` may approve the owner's workflows: those of every type, or (with `workflow`) that workflow, whose
    type may scope the person's approval right."""
    return approval_policy.may_approve(
        db, user, artefact_type=WORKFLOW_ARTEFACT_TYPE, organization_id=owner.organization_id,
        project_id=owner.project_id, default=_holds_approver_role(db, user, owner),
        subtype=None if workflow is None else workflow_types.name_of(db, workflow),
    )


def may_approve_some(db: Session, user: User, owner: RecordOwner) -> bool:
    """Whether `user` may approve at least the workflows of some type: they may approve every type, or hold the approval
    right for one type and no restriction limits approval to others."""
    if may_approve(db, user, owner):
        return True
    if owner.project_id is not None and approval_policy.restriction(db, owner.project_id, WORKFLOW_ARTEFACT_TYPE) is not None:
        return False
    held = get_effective_permissions(db, user.id, organization_id=owner.organization_id, project_id=owner.project_id)
    prefix = encode_permission(WORKFLOW_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value)
    return any(atom.startswith(prefix) for atom in held)


def require_approver(db: Session, user: User, owner: RecordOwner, workflow: Workflow | None = None) -> None:
    """Refuses an approval by someone who may not approve (the workflow's type, when given, may scope the right).

    Raises:
        HTTPException: 403.
    """
    name = "Workflow Approver" if owner.project is not None else "Organisation Workflow Approver"
    approval_policy.require_approver(
        db, user, artefact_type=WORKFLOW_ARTEFACT_TYPE, organization_id=owner.organization_id,
        project_id=owner.project_id, default=_holds_approver_role(db, user, owner),
        denied=f"Only a {name} (or an administrator) may approve a workflow.",
        subtype=None if workflow is None else workflow_types.name_of(db, workflow),
    )


def require_ai_approval(db: Session, owner: RecordOwner, channel: str) -> None:
    """Refuses an approval made through the MCP server unless the project and its organisation both allow AI approval. A
    request from the application is never refused here, and an organisation's own workflows are not reachable through MCP.

    Args:
        db: Database session.
        owner: Whose workflow is approved.
        channel: `get_request_channel`'s answer, `"mcp"` or `"ui"`.

    Raises:
        HTTPException: 403 naming the switch that is off.
    """
    if channel == "mcp" and owner.project is not None:
        require_ai_approvals_enabled(db, owner.project)
