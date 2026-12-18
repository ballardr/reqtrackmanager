"""
Module: services.org_membership

The one rule for pulling an existing platform account into an organisation it does not belong to yet.

Responsibilities: decide whether an organisation may take an existing account (`external_account_refusal`,
`assert_may_add_account`) for every path that acts on an administrator's say-so (role grant by user id, SCIM
provisioning, organisation bundle merge); remove an account from one organisation without touching its standing
elsewhere (`remove_member_from_organization`, what "deactivate" means for an account the organisation does not
wholly own); report whether another organisation holds an account (`belongs_elsewhere`), which also bounds an
organisation administrator's actions on it (`deactivate`, SCIM).

Design decisions:
- A `User` is global and organisation membership scopes an administrator's authority over it, so adding an
  account hands that organisation's administrators authority over it. An organisation that has not opted in to
  external users (`Organization.external_user_policy` is `DISABLED`, the default) may not take an account
  another organisation holds (a platform administrator's account included). An account in no organisation is
  unclaimed and may be taken (self-signup accounts await assignment).
- A banned account is never added (the rule of `assign_org_role` and the project by-email route, shared here).
- Callers authorise the acting administrator; this module judges only the target account.

Dependencies: `models.organization`, `models.user`, `models.enums`.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models.enums import ExternalUserPolicy, PrincipalType
from app.models.group_manager import GroupManager
from app.models.organization import Organization, OrgGroup, UserOrgRole
from app.models.project import Project, ProjectGroup, UserProjectRole
from app.models.user import User
from app.schemas.principal import PrincipalRef
from app.services import engagement
from app.services.audit import log_event
from app.services.group_audit import GroupRef, GroupSource, record_manager
from app.services.group_membership import remove_user_from_organization_groups, remove_user_from_project_groups
from app.services.rbac import (
    get_effective_org_roles,
    get_effective_project_managers,
    lock_organization_for_update,
    lock_projects_for_update,
    projects_where_manager,
)


def belongs_elsewhere(db: Session, user_id: UUID, organization_id: UUID) -> bool:
    """Whether the account holds a role in any organisation other than `organization_id`.

    Args:
        db: Active session.
        user_id: The account.
        organization_id: The organisation being acted in.

    Returns:
        True when another organisation also has a claim on the account.
    """
    return (
        db.scalar(
            select(UserOrgRole.id).where(UserOrgRole.user_id == user_id, UserOrgRole.organization_id != organization_id).limit(1)
        )
        is not None
    )


def holds_org_role(db: Session, user_id: UUID, organization_id: UUID) -> bool:
    """Whether the account holds any directly granted role in the organisation."""
    return (
        db.scalar(
            select(UserOrgRole.id).where(UserOrgRole.user_id == user_id, UserOrgRole.organization_id == organization_id).limit(1)
        )
        is not None
    )


def external_account_refusal(db: Session, org: Organization, target: User) -> str | None:
    """Why `org` may not take `target` as a member, or `None` when it may.

    Args:
        db: Active session.
        org: The organisation that would gain the member.
        target: The existing account.

    Returns:
        A message for the caller to report, or `None` when the account is already a member, is unclaimed, or
        the organisation allows external users. A service user is never taken by another organisation.
    """
    if holds_org_role(db, target.id, org.id):
        return None
    if target.is_service_account:
        return "A service user belongs to one organisation and cannot be added to another."
    if target.is_banned:
        return "This user has been banned by a server admin and cannot be granted a role."
    if belongs_elsewhere(db, target.id, org.id) and org.external_user_policy == ExternalUserPolicy.DISABLED:
        return "This organisation does not allow external users."
    return None


def assert_account_active(db: Session, user_id: UUID) -> None:
    """Raises 409 when the account is deactivated, so no role or membership is granted to someone who cannot
    sign in (it would be inert, yet show up in member lists and as a manager or reviewer nobody can reach).

    Args:
        db: Active session.
        user_id: The account about to be granted a role or membership.

    Raises:
        HTTPException: 403 when the account is banned (the same refusal every grant path already gave); 409
            when it is deactivated or archived. A missing account is left to the caller's own not-found handling.
    """
    user = db.get(User, user_id)
    if user is not None and user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This user has been banned by a server admin and cannot be granted a role.")
    if user is not None and (not user.is_active or user.is_archived):
        raise HTTPException(status.HTTP_409_CONFLICT, "This user is deactivated and cannot be granted a role or membership.")


def assert_may_add_account(db: Session, org: Organization, target: User) -> None:
    """Raises 403 unless `org` may take `target` as a member (see `external_account_refusal`).

    Args:
        db: Active session.
        org: The organisation that would gain the member.
        target: The existing account.

    Raises:
        HTTPException: 403 with the refusal message.
    """
    refusal = external_account_refusal(db, org, target)
    if refusal is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, refusal)


def sole_managed_projects(db: Session, user_id: UUID, projects: Sequence[Project]) -> list[str]:
    """Locks the projects and names those the user alone manages, so removing them would leave none (C-U-08).

    A role held only through a nested organisation group makes the user a manager here although
    `get_effective_project_managers` does not list it: removing the membership ends that role too.

    Args:
        db: Active session; the project rows stay locked until its transaction ends.
        user_id: The user about to leave.
        projects: The organisation's projects, archived ones included.

    Returns:
        The names of the projects no one else manages, in the order given.
    """
    ids = [project.id for project in projects]
    lock_projects_for_update(db, ids)
    managed = projects_where_manager(db, user_id, ids)
    return [
        project.name for project in projects
        if project.id in managed and not (get_effective_project_managers(db, project.id) - {user_id})
    ]


def remove_manager_entries_for_user(
    db: Session, user_id: UUID, organization_id: UUID, *, actor_id: UUID | None = None,
) -> int:
    """Deletes the group manager entries that name a person in one organisation (its organisation groups and the
    project groups of its projects), when they leave or are removed from it, recording each against its group. An
    entry never blocks the removal.

    Args:
        db: Active session; the caller commits.
        user_id: The person.
        organization_id: The organisation they leave.
        actor_id: The person acting, or `None` for a provisioning channel.

    Returns:
        The number of entries removed.
    """
    org_groups = select(OrgGroup.id).where(OrgGroup.organization_id == organization_id)
    project_groups = (
        select(ProjectGroup.id).join(Project, Project.id == ProjectGroup.project_id)
        .where(Project.organization_id == organization_id)
    )
    entries = db.scalars(
        select(GroupManager).where(
            GroupManager.manager_user_id == user_id,
            or_(GroupManager.org_group_id.in_(org_groups), GroupManager.project_group_id.in_(project_groups)),
        ).order_by(GroupManager.created_at, GroupManager.id)
    ).all()
    for entry in entries:
        group = (
            db.get(OrgGroup, entry.org_group_id) if entry.org_group_id is not None
            else db.get(ProjectGroup, entry.project_group_id) if entry.project_group_id is not None else None
        )
        if group is not None:
            record_manager(
                db, GroupRef.of(db, group), "manager_removed", PrincipalRef(type=PrincipalType.USER, id=user_id),
                may_appoint=entry.may_appoint, actor_id=actor_id, source=GroupSource.ORGANISATION_MEMBERSHIP,
            )
        db.delete(entry)
    return len(entries)


def remove_member_from_organization(
    db: Session, organization_id: UUID, user_id: UUID, *, actor_id: UUID | None, action: str = "removed_from_organization",
) -> None:
    """Removes a user's membership of one organisation and commits; the account itself is untouched.

    Deletes every direct project role and project-group membership across the organisation's projects, every
    membership of its org groups, every group manager entry naming the user, the user's subscriptions and favourites on
    its projects, and finally their organisation roles. Locks the organisation, then its projects before the sole-manager check, so two
    concurrent removals cannot each count the other as the remaining manager.

    Args:
        db: Active session.
        organization_id: The organisation to remove the user from.
        user_id: The user.
        actor_id: The administrator acting, or `None` for a provisioning channel (SCIM) with no user behind it.
        action: The audit action recorded.

    Raises:
        HTTPException: 404 if the user holds no role in the organisation; 409 if they are the sole manager of
            a project (someone else has to be made manager first).
    """
    lock_organization_for_update(db, organization_id)
    if not get_effective_org_roles(db, user_id, organization_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found in this organisation.")

    projects = db.scalars(select(Project).where(Project.organization_id == organization_id).order_by(Project.name, Project.id)).all()
    blocking_projects = sole_managed_projects(db, user_id, projects)
    if blocking_projects:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This user is the sole manager of: " + ", ".join(blocking_projects) + ". Assign another manager first.",
        )

    project_ids = [p.id for p in projects]
    if project_ids:
        db.execute(
            delete(UserProjectRole).where(
                UserProjectRole.user_id == user_id, UserProjectRole.project_id.in_(project_ids)
            )
        )
        remove_user_from_project_groups(
            db, user_id, project_ids, actor_id=actor_id, source=GroupSource.ORGANISATION_MEMBERSHIP,
        )
    remove_user_from_organization_groups(
        db, user_id, organization_id, actor_id=actor_id, source=GroupSource.ORGANISATION_MEMBERSHIP,
    )
    remove_manager_entries_for_user(db, user_id, organization_id, actor_id=actor_id)
    engagement.remove_subscriptions_and_favorites_for_projects(db, user_id, project_ids, organization_id=organization_id)
    db.execute(
        delete(UserOrgRole).where(UserOrgRole.user_id == user_id, UserOrgRole.organization_id == organization_id)
    )
    log_event(
        db, entity_type="user_org_role", entity_id=user_id, action=action, actor_id=actor_id, organization_id=organization_id,
    )
    db.commit()
