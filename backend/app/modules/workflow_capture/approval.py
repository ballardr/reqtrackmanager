"""
Module: modules.workflow_capture.approval

Whether a workflow needs approval before it becomes active, and who may approve it.

Responsibilities:
- Resolve the setting for a project or for the organisation's own workflows (`resolve`).
- Write the organisation's default and a project's choice.
- Answer whether a person may approve (`may_approve`, `require_approver`).
- Hold an approval made through the MCP server to the project's and organisation's AI approval switches (`require_ai_approval`).

Design decisions:
- Nothing chosen means no approval. Inheritance and the organisation's lock are those of every setting (`settings`).
- A project whose approval policy names the only people who may approve a workflow requires approval whatever the
  setting says (integrity: switching the setting off must not bypass the policy).
- Approvers are the holders of the Workflow Approver role (a project manager or organisation administrator satisfies it),
  the type's approval permission and whoever an approval policy names. Whether the creator may approve is the platform's
  approval separation setting, applied by `transitions`.

Dependencies: `settings`; core `services.approval_policy`, `rbac`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture import settings
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_APPROVER_ROLE,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)
from app.services import approval_policy
from app.services.rbac import require_ai_approvals_enabled, user_satisfies_module_role

Source = Literal["project", "parent_project", "organization", "default", "policy"]


@dataclass(frozen=True)
class ResolvedApproval:
    """The setting as it applies to one owner.

    Attributes:
        required: Whether a workflow needs approval.
        source: Where that came from.
        own: The project's own stored choice, or `None` (always `None` for the organisation).
        organization_default: The organisation's default, `False` when it has not chosen.
        locked: Whether the organisation's default binds every project.
    """

    required: bool
    source: Source
    own: bool | None
    organization_default: bool
    locked: bool


def resolve(db: Session, owner: RecordOwner) -> ResolvedApproval:
    """The setting that applies to the owner's workflows."""
    found = settings.resolve(db, owner, settings.APPROVAL_REQUIRED)
    required = found.value == "true"
    source: Source = found.source
    own = None if found.own is None else found.own == "true"
    default = found.organization_value == "true"
    if (
        owner.project is not None and not required
        and approval_policy.restriction(db, owner.project.id, WORKFLOW_ARTEFACT_TYPE) is not None
    ):
        required, source = True, "policy"
    return ResolvedApproval(required, source, own, default, found.locked)


def set_organization_default(
    db: Session, organization: Organization, *, required: bool, locked: bool, actor_id: uuid.UUID,
) -> None:
    """Sets the organisation's default and whether projects are bound by it. The caller commits."""
    settings.set_organization(
        db, organization, settings.APPROVAL_REQUIRED, str(required).lower(), locked=locked, actor_id=actor_id,
    )


def set_project_choice(db: Session, project: Project, required: bool | None, *, actor_id: uuid.UUID) -> None:
    """Sets the project's own choice, or removes it (`None`) so the project inherits. The caller commits.

    Raises:
        HTTPException: 409 when choosing while the organisation's default is locked; removing a choice is always accepted.
    """
    value = None if required is None else str(required).lower()
    settings.set_project(db, project, settings.APPROVAL_REQUIRED, value, actor_id=actor_id)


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
