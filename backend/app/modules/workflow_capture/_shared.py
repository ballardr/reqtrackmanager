"""
Module: modules.workflow_capture._shared

Who owns a record, and the gates on changing one.

RBAC: reading needs membership of the project or organisation and the matching sub-component (the routers' own
dependencies). Changing a project's workflow needs the `workflow_author` role or the Fine-Grained Access Control atom
for the record type; a project manager satisfies the role. Changing an organisation's workflow needs
`org_workflow_author` or the same atom held at organisation scope; an organisation administrator satisfies the role.

Dependencies: core `services.rbac`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TypedDict

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, and_, or_
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import is_org_module_subcomponent_enabled
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_AUTHOR_ROLE,
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    WORKFLOW_AUTHOR_ROLE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.services.lookups import project_or_404
from app.services.rbac import get_effective_permissions, permission_satisfied, user_satisfies_module_role


class AuditPlace(TypedDict, total=False):
    """The `services.audit.log_event` argument that places an event, one of the two."""

    project_id: uuid.UUID
    organization_id: uuid.UUID


@dataclass(frozen=True)
class RecordOwner:
    """Who owns a workflow: a project, or (without `project`) the organisation.

    Attributes:
        organization_id: The owning organisation (also the project's organisation).
        project: The owning project, or `None` for an organisation-owned record.
        organization: The organisation row, set for an organisation-owned record (it numbers the codes).
    """

    organization_id: uuid.UUID
    project: Project | None = None
    organization: Organization | None = None

    @classmethod
    def of_project(cls, project: Project) -> RecordOwner:
        """The owner of a project's own records."""
        return cls(project.organization_id, project)

    @classmethod
    def of_organization(cls, organization: Organization) -> RecordOwner:
        """The owner of organisation-owned records."""
        return cls(organization.id, None, organization)

    @property
    def project_id(self) -> uuid.UUID | None:
        """The owning project's id, or `None`."""
        return self.project.id if self.project is not None else None

    @property
    def code_owner(self) -> Project | Organization:
        """The row whose counter numbers the owner's records."""
        owner = self.project if self.project is not None else self.organization
        assert owner is not None
        return owner

    @property
    def columns(self) -> dict[str, uuid.UUID | None]:
        """The owner columns a new record is created with."""
        return {"project_id": self.project_id, "organization_id": None if self.project is not None else self.organization_id}

    @property
    def place(self) -> AuditPlace:
        """The audit-event field that places a record: its project, or its organisation."""
        return {"project_id": self.project.id} if self.project is not None else {"organization_id": self.organization_id}

    def holds(self, model: type[Workflow] | type[WorkflowStep]) -> ColumnElement[bool]:
        """The condition selecting this owner's rows of `model`."""
        if self.project is not None:
            return model.project_id == self.project.id
        return model.organization_id == self.organization_id


def organization_workflows_enabled(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation's own workflows are switched on."""
    return is_org_module_subcomponent_enabled(
        db, organization_id, WORKFLOW_CAPTURE_MODULE_KEY, ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY
    )


def visible_to(
    db: Session, model: type[Workflow] | type[WorkflowStep], project_id: uuid.UUID, organization_id: uuid.UUID,
) -> ColumnElement[bool]:
    """The condition selecting the rows a project reads: its own, and the organisation's while those are switched on."""
    own = model.project_id == project_id
    if not organization_workflows_enabled(db, organization_id):
        return own
    return or_(own, and_(model.organization_id == organization_id, model.project_id.is_(None)))


def may_author(db: Session, user: User, owner: RecordOwner, permission: str) -> bool:
    """Whether `user` may change `owner`'s records of the type `permission` names."""
    role = WORKFLOW_AUTHOR_ROLE if owner.project is not None else ORG_WORKFLOW_AUTHOR_ROLE
    if user_satisfies_module_role(
        db, user, WORKFLOW_CAPTURE_MODULE_KEY, role, organization_id=owner.organization_id, project_id=owner.project_id,
    ):
        return True
    held = get_effective_permissions(db, user.id, organization_id=owner.organization_id, project_id=owner.project_id)
    return permission_satisfied(held, permission)


def require_author(db: Session, user: User, owner: RecordOwner, permission: str) -> None:
    """Refuses a change by someone who may not author the owner's records.

    Raises:
        HTTPException: 403.
    """
    if may_author(db, user, owner, permission):
        return
    name = "Workflow Author" if owner.project is not None else "Organisation Workflow Author"
    raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only a {name} (or an administrator) may do this.")


def project_owner(db: Session, project_id: uuid.UUID) -> RecordOwner:
    """The owner for the project in the URL.

    Raises:
        HTTPException: 404 if the project does not exist.
    """
    return RecordOwner.of_project(project_or_404(db, project_id))


def organization_owner(db: Session, organization_id: uuid.UUID) -> RecordOwner:
    """The owner for the organisation in the URL.

    Raises:
        HTTPException: 404 if the organisation does not exist.
    """
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")
    return RecordOwner.of_organization(organization)
