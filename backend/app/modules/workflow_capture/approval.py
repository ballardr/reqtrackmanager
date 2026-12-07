"""
Module: modules.workflow_capture.approval

Whether a workflow needs approval before it becomes active, and who may approve it.

Responsibilities:
- Resolve the setting for a project or for the organisation's own workflows (`resolve`).
- Write the organisation's default and a project's choice, each with one audit event.
- Answer whether a person may approve (`may_approve`, `require_approver`).
- Carry the choices in bundles.

Design decisions:
- Nothing chosen means no approval. A project follows its own choice, else its nearest ancestor project's, else the
  organisation's default. An organisation's locked default binds every project; the projects' choices are kept and
  apply again when the lock is removed.
- A project whose approval policy names the only people who may approve a workflow requires approval whatever the
  setting says (integrity: switching the setting off must not bypass the policy).
- An organisation-owned workflow follows the organisation's default alone.
- Approvers are the holders of the Workflow Approver role (a project manager or organisation administrator satisfies it),
  the type's approval permission and whoever an approval policy names. Whether the creator may approve is the platform's
  approval separation setting, applied by `transitions`.

Dependencies: core `services.approval_policy`, `rbac`, `project_hierarchy`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import (
    APPROVAL_SETTING_ENTITY_TYPE,
    ORG_WORKFLOW_APPROVER_ROLE,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)
from app.modules.workflow_capture.models import WorkflowApprovalSetting
from app.services import approval_policy
from app.services.audit import change_detail, log_event
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import user_satisfies_module_role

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


def _organization_row(db: Session, organization_id: uuid.UUID) -> WorkflowApprovalSetting | None:
    return db.scalar(select(WorkflowApprovalSetting).where(
        WorkflowApprovalSetting.organization_id == organization_id, WorkflowApprovalSetting.project_id.is_(None),
    ))


def _project_row(db: Session, project_id: uuid.UUID) -> WorkflowApprovalSetting | None:
    return db.scalar(select(WorkflowApprovalSetting).where(WorkflowApprovalSetting.project_id == project_id))


def resolve(db: Session, owner: RecordOwner) -> ResolvedApproval:
    """The setting that applies to the owner's workflows."""
    chain = [] if owner.project is None else get_project_chain_ids(db, owner.project.id)
    # query-order-ok: fills a dict keyed by project id, which is unique within the organisation's rows
    found = {
        row.project_id: row for row in db.scalars(select(WorkflowApprovalSetting).where(
            WorkflowApprovalSetting.organization_id == owner.organization_id,
            or_(WorkflowApprovalSetting.project_id.is_(None), WorkflowApprovalSetting.project_id.in_(chain)),
        ))
    }
    organization = found.get(None)
    default = organization.approval_required if organization else False
    locked = organization.locked if organization else False
    source: Source = "organization" if organization else "default"
    if owner.project is None:
        return ResolvedApproval(default, source, None, default, locked)
    own_row = found.get(owner.project.id)
    own = None if own_row is None else own_row.approval_required
    required = default
    if not locked:
        for project_id in chain:
            if project_id in found:
                required = found[project_id].approval_required
                source = "project" if project_id == owner.project.id else "parent_project"
                break
    if not required and approval_policy.restriction(db, owner.project.id, WORKFLOW_ARTEFACT_TYPE) is not None:
        required, source = True, "policy"
    return ResolvedApproval(required, source, own, default, locked)


def set_organization_default(
    db: Session, organization: Organization, *, required: bool, locked: bool, actor_id: uuid.UUID,
) -> None:
    """Sets the organisation's default and whether projects are bound by it. The caller commits."""
    row = _organization_row(db, organization.id)
    before = None if row is None else {"approval_required": row.approval_required, "locked": row.locked}
    after = {"approval_required": required, "locked": locked}
    if before == after:
        return
    if row is None:
        db.add(WorkflowApprovalSetting(organization_id=organization.id, project_id=None, **after))
    else:
        row.approval_required, row.locked = required, locked
    log_event(
        db, entity_type=APPROVAL_SETTING_ENTITY_TYPE, entity_id=organization.id, action="updated", actor_id=actor_id,
        organization_id=organization.id, detail=change_detail(before, after),
    )
    db.flush()


def set_project_choice(db: Session, project: Project, required: bool | None, *, actor_id: uuid.UUID) -> None:
    """Sets the project's own choice, or removes it (`None`) so the project inherits. The caller commits.

    Raises:
        HTTPException: 409 when choosing while the organisation's default is locked; removing a choice is always accepted.
    """
    organization = _organization_row(db, project.organization_id)
    if required is not None and organization is not None and organization.locked:
        raise HTTPException(status.HTTP_409_CONFLICT, "The organisation does not let projects change this setting.")
    row = _project_row(db, project.id)
    before = None if row is None else row.approval_required
    if before == required:
        return
    if required is None:
        assert row is not None
        db.delete(row)
    elif row is None:
        db.add(WorkflowApprovalSetting(
            organization_id=project.organization_id, project_id=project.id, approval_required=required,
        ))
    else:
        row.approval_required = required
    log_event(
        db, entity_type=APPROVAL_SETTING_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail=change_detail({"approval_required": before}, {"approval_required": required}),
    )
    db.flush()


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


# --- Bundles ---------------------------------------------------------------


def export_project_choice(db: Session, project: Project) -> dict[str, Any]:
    """The project's own choice as a bundle entry; `None` means it inherits."""
    row = _project_row(db, project.id)
    return {"approval_required": None if row is None else row.approval_required}


def import_project_choice(db: Session, project: Project, entry: dict[str, Any] | None) -> None:
    """Stores a bundle's choice as written: an organisation's lock still beats it when the setting is resolved."""
    required = (entry or {}).get("approval_required")
    if not isinstance(required, bool) or _project_row(db, project.id) is not None:
        return
    db.add(WorkflowApprovalSetting(
        organization_id=project.organization_id, project_id=project.id, approval_required=required,
    ))
    db.flush()


def export_organization_default(db: Session, organization: Organization) -> dict[str, Any] | None:
    """The organisation's default as a bundle entry, or `None` when it has not chosen."""
    row = _organization_row(db, organization.id)
    return None if row is None else {"approval_required": row.approval_required, "locked": row.locked}


def import_organization_default(db: Session, organization: Organization, entry: dict[str, Any] | None) -> None:
    """Stores a bundle's default where the organisation has none of its own."""
    if not entry or _organization_row(db, organization.id) is not None:
        return
    db.add(WorkflowApprovalSetting(
        organization_id=organization.id, project_id=None, approval_required=bool(entry.get("approval_required")),
        locked=bool(entry.get("locked")),
    ))
    db.flush()
