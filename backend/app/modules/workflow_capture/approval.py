"""
Module: modules.workflow_capture.approval

Who may approve a workflow. Approval is always required for the move into Approved.

Responsibilities:
- Answer whether a person may approve (`may_approve`, `require_approver`).
- Hold an approval made through the MCP server to the project's and organisation's AI approval switches (`require_ai_approval`).

Design decisions:
- Approvers are the holders of the Workflow Approver role (a project manager or organisation administrator satisfies it),
  the type's approval permission and whoever an approval policy names. Whether the creator may approve is the platform's
  approval separation setting, applied by `transitions`.

Dependencies: core `services.approval_policy`, `rbac`.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_APPROVER_ROLE,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)
from app.services import approval_policy
from app.services.rbac import require_ai_approvals_enabled, user_satisfies_module_role


def _holds_approver_role(db: Session, user: User, owner: RecordOwner) -> bool:
    role = WORKFLOW_APPROVER_ROLE if owner.project is not None else ORG_WORKFLOW_APPROVER_ROLE
    return user_satisfies_module_role(
        db, user, WORKFLOW_CAPTURE_MODULE_KEY, role, organization_id=owner.organization_id, project_id=owner.project_id,
    )


def may_approve(db: Session, user: User, owner: RecordOwner) -> bool:
    """Whether `user` may approve the owner's workflows."""
    return approval_policy.may_approve(
        db, user, artefact_type=WORKFLOW_ARTEFACT_TYPE, organization_id=owner.organization_id,
        project_id=owner.project_id, default=_holds_approver_role(db, user, owner),
    )


def require_approver(db: Session, user: User, owner: RecordOwner) -> None:
    """Refuses an approval by someone who may not approve.

    Raises:
        HTTPException: 403.
    """
    name = "Workflow Approver" if owner.project is not None else "Organisation Workflow Approver"
    approval_policy.require_approver(
        db, user, artefact_type=WORKFLOW_ARTEFACT_TYPE, organization_id=owner.organization_id,
        project_id=owner.project_id, default=_holds_approver_role(db, user, owner),
        denied=f"Only a {name} (or an administrator) may approve a workflow.",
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
