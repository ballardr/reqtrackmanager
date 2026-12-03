"""
Module: services.people_lookup

The lookups that let an AI client (and any API caller) fill a person or group field of a record: who the caller is, which
users and groups a record of a project accepts, and a project's members with its groups.

Responsibilities:
- `current_person`: the caller's identifier, name and handle in an organisation.
- `find_assignees`: the users, organisation groups and project groups `principals.validate_principal` accepts for a record
  of a project, matched by name, handle or email address, with project roles only for a caller who may read them.
- `project_directory`: a project's members with their effective roles, and its groups with their members.

Design decisions:
- No result carries an email address. The match may use it (the organisation directory shows it to every member), but the
  result goes to an AI provider, and a name with a handle tells two people apart.
- The user match uses the same rule as the picker (`UserOrgRole` membership of the organisation, archived people left
  out), so a result is always accepted by `validate_principal`.
- Project roles in `find_assignees` and the member list follow `member_role_visibility.caller_may_see`; the groups, with
  their roles and members, stay visible to every viewer as `GET /projects/{id}/groups` already shows them.

Dependencies: `services.principals`, `services.handles`, `services.member_role_visibility`, `services.rbac`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.organization import OrgGroup, UserOrgRole
from app.models.project import Project, ProjectGroup, ProjectGroupMember, ProjectGroupRole
from app.models.user import User
from app.schemas.people_lookup import (
    AssigneeOut,
    CurrentPersonOut,
    DirectoryGroupOut,
    DirectoryMemberOut,
    DirectoryMemberRoleOut,
    ProjectDirectoryOut,
)
from app.services import handles, member_role_visibility
from app.services.rbac import get_effective_project_roles

MAX_ASSIGNEE_LIMIT = 100
DEFAULT_ASSIGNEE_LIMIT = 20


def _like(term: str) -> str:
    """A `LIKE` pattern matching `term` anywhere, with the wildcard characters in `term` taken literally."""
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def current_person(db: Session, organization_id: uuid.UUID, user: User) -> CurrentPersonOut:
    """The caller as a member of an organisation.

    Args:
        db: The session.
        organization_id: The organisation the caller was already checked as a member of.
        user: The caller.

    Returns:
        The caller's identifier, display name and handle (`None` while handles are off).
    """
    return CurrentPersonOut(
        user_id=user.id, display_name=user.display_name, organization_id=organization_id,
        handle=handles.handle_for(db, organization_id, user.id),
    )


def find_assignees(
    db: Session, viewer: User, project: Project, *, search: str | None, limit: int = DEFAULT_ASSIGNEE_LIMIT,
) -> list[AssigneeOut]:
    """The users and groups a record of `project` accepts, filtered by `search`.

    Args:
        db: The session.
        viewer: The caller, already checked as a viewer of the project.
        project: The record's project.
        search: A fragment of a name, a handle (with or without `@`) or an email address; `None` lists the first results.
        limit: The most results of each kind returned (1 to `MAX_ASSIGNEE_LIMIT`).

    Returns:
        Users first, then organisation groups, then project groups, each by name; at most `limit` of each kind.
    """
    limit = max(1, min(limit, MAX_ASSIGNEE_LIMIT))
    needle = (search or "").strip().lower()
    organization_id = project.organization_id

    conditions = [UserOrgRole.organization_id == organization_id, User.is_archived.is_(False)]
    if needle:
        by_handle = handles.search_user_ids(db, organization_id, needle)
        pattern = _like(needle)
        matches = [User.display_name.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\")]
        if by_handle:
            matches.append(User.id.in_(by_handle))
        conditions.append(or_(*matches))
    users = list(db.scalars(
        select(User).join(UserOrgRole, UserOrgRole.user_id == User.id).where(*conditions).distinct()
        .order_by(User.display_name, User.id).limit(limit)
    ))
    handle_of = handles.visible_handles(db, organization_id, [u.id for u in users])
    show_roles = member_role_visibility.caller_may_see(db, viewer, project)
    results: list[AssigneeOut] = []
    for user in users:
        roles = member_role_visibility.ranked_roles(get_effective_project_roles(db, user.id, project.id)) if show_roles else None
        results.append(AssigneeOut(
            type="user", id=user.id, display_name=user.display_name, handle=handle_of.get(user.id),
            is_service_account=user.is_service_account,
            has_access=bool(roles) if roles is not None else None, project_roles=roles,
        ))

    group_pattern = _like(needle)
    org_groups = select(OrgGroup).where(OrgGroup.organization_id == organization_id)
    project_groups = select(ProjectGroup).where(ProjectGroup.project_id == project.id)
    if needle:
        org_groups = org_groups.where(OrgGroup.name.ilike(group_pattern, escape="\\"))
        project_groups = project_groups.where(ProjectGroup.name.ilike(group_pattern, escape="\\"))
    for group in db.scalars(org_groups.order_by(OrgGroup.name, OrgGroup.id).limit(limit)):
        results.append(AssigneeOut(type="org_group", id=group.id, display_name=group.name))
    for project_group in db.scalars(project_groups.order_by(ProjectGroup.name, ProjectGroup.id).limit(limit)):
        results.append(AssigneeOut(type="project_group", id=project_group.id, display_name=project_group.name))
    return results


def project_directory(
    db: Session, viewer: User, project: Project, *, search: str | None, limit: int | None, offset: int,
) -> ProjectDirectoryOut:
    """A project's members with their effective roles and its groups with their members.

    Args:
        db: The session.
        viewer: The caller, already checked as a viewer of the project.
        project: The project.
        search: A fragment of a member's name or handle; it filters the members only.
        limit: The most members returned; `None` returns every match.
        offset: The members skipped.

    Returns:
        The directory; the member list is left out (`members_withheld`) when the project's setting limits it to managers
        and the viewer is not one.
    """
    groups = _groups(db, project)
    if not member_role_visibility.caller_may_see(db, viewer, project):
        return ProjectDirectoryOut(members=None, members_withheld=True, total_members=None, groups=groups)
    rows = member_role_visibility.member_roles(db, project, search=search)
    page = rows if limit is None else rows[offset:offset + limit]
    return ProjectDirectoryOut(
        members=[
            DirectoryMemberRoleOut(
                user_id=row.user_id, display_name=row.display_name, handle=row.handle,
                is_service_account=row.is_service_account, roles=row.roles, module_roles=row.module_roles,
            )
            for row in page
        ],
        members_withheld=False, total_members=len(rows), groups=groups,
    )


def _groups(db: Session, project: Project) -> list[DirectoryGroupOut]:
    """Every project group with its roles, its direct people and its nested organisation groups, by name."""
    groups = list(db.scalars(select(ProjectGroup).where(ProjectGroup.project_id == project.id).order_by(ProjectGroup.name, ProjectGroup.id)))
    if not groups:
        return []
    ids = [g.id for g in groups]
    roles: dict[uuid.UUID, list] = {}
    for group_id, role in db.execute(
        select(ProjectGroupRole.project_group_id, ProjectGroupRole.role).where(ProjectGroupRole.project_group_id.in_(ids))
        .order_by(ProjectGroupRole.project_group_id, ProjectGroupRole.role)
    ):
        roles.setdefault(group_id, []).append(role)
    people: dict[uuid.UUID, list[User]] = {}
    nested: dict[uuid.UUID, list[dict[str, str]]] = {}
    for group_id, user, org_group in db.execute(
        select(ProjectGroupMember.project_group_id, User, OrgGroup)
        .outerjoin(User, User.id == ProjectGroupMember.user_id)
        .outerjoin(OrgGroup, OrgGroup.id == ProjectGroupMember.org_group_id)
        .where(ProjectGroupMember.project_group_id.in_(ids))
        .order_by(ProjectGroupMember.project_group_id, User.display_name, OrgGroup.name, ProjectGroupMember.id)
    ):
        if user is not None:
            people.setdefault(group_id, []).append(user)
        elif org_group is not None:
            nested.setdefault(group_id, []).append({"id": str(org_group.id), "name": org_group.name})
    handle_of = handles.visible_handles(db, project.organization_id, {u.id for users in people.values() for u in users})
    return [
        DirectoryGroupOut(
            id=g.id, name=g.name, roles=roles.get(g.id, []),
            members=[DirectoryMemberOut(user_id=u.id, display_name=u.display_name, handle=handle_of.get(u.id)) for u in people.get(g.id, [])],
            organization_groups=nested.get(g.id, []),
        )
        for g in groups
    ]
