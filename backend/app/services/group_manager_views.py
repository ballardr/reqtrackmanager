"""
Module: services.group_manager_views

Builds the response bodies of the group manager routes (`routers.orgs.groups`, `routers.projects.groups`): a group's
managers with what the caller may do, and the "Groups I manage" list with each group's members resolved for display.

Responsibilities: resolve names and handles in bulk, apply the visibility rule (the access a group grants is shown
only to someone who administers or manages it).

Dependencies: `services.group_managers`, `services.principals`, `services.handles`.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import PrincipalType
from app.models.group_manager import GroupManager
from app.models.organization import OrgGroup, OrgGroupMember
from app.models.project import Project, ProjectGroup, ProjectGroupMember
from app.models.user import User
from app.schemas.group_manager import (
    AccessLineOut,
    GroupManagerOut,
    GroupManagersOut,
    ManagedGroupMemberOut,
    ManagedGroupOut,
)
from app.schemas.principal import PrincipalRef
from app.services import group_managers as gm
from app.services import handles
from app.services.group_audit import entry_principal
from app.services.principals import principal_labels


def _manager_outs(db: Session, managed: gm.ManagedGroup, entries: list[GroupManager]) -> list[GroupManagerOut]:
    """The entries resolved for display, in the order given."""
    refs = [entry_principal(e) for e in entries]
    appointers = [PrincipalRef(type=PrincipalType.USER, id=e.appointed_by_id) for e in entries if e.appointed_by_id]
    labels = principal_labels(db, [*refs, *appointers])
    user_handles = handles.visible_handles(db, managed.organization_id, [r.id for r in refs if r.type is PrincipalType.USER])
    return [
        GroupManagerOut(
            id=entry.id, principal=labels[(ref.type.value, ref.id)],
            handle=user_handles.get(ref.id) if ref.type is PrincipalType.USER else None,
            may_appoint=entry.may_appoint,
            appointed_by=labels[(PrincipalType.USER.value, entry.appointed_by_id)] if entry.appointed_by_id else None,
            created_at=entry.created_at,
        )
        for entry, ref in zip(entries, refs, strict=True)
    ]


def _access_outs(db: Session, managed: gm.ManagedGroup) -> list[AccessLineOut]:
    """What the group grants, as response lines."""
    return [
        AccessLineOut(label=line.label, project_id=line.project_id, project_name=line.project_name, via=line.via)
        for line in gm.granted_access(db, managed)
    ]


def managers_out(db: Session, managed: gm.ManagedGroup, caller: User) -> GroupManagersOut:
    """A group's managers and the caller's rights; the access it grants only when the caller administers or manages it."""
    rights = gm.group_rights(db, caller, managed)
    return GroupManagersOut(
        managers=_manager_outs(db, managed, gm.entries_of(db, managed)),
        synced=managed.synced,
        can_change_members=rights.can_change_members,
        can_appoint=rights.can_appoint,
        access=_access_outs(db, managed) if rights.can_change_members else None,
    )


def _members_of(db: Session, managed: gm.ManagedGroup) -> list[ManagedGroupMemberOut]:
    """The group's direct members resolved for display: users, nested organisation groups and project rosters."""
    if managed.kind == "org_group":
        org_rows = db.execute(
            select(OrgGroupMember.user_id, OrgGroupMember.member_org_group_id).where(OrgGroupMember.org_group_id == managed.id)
            .order_by(OrgGroupMember.created_at, OrgGroupMember.id)
        ).all()
        user_ids = [u for u, _ in org_rows if u is not None]
        group_ids = [g for _, g in org_rows if g is not None]
        project_ids: list[UUID] = []
    else:
        rows = db.execute(
            select(ProjectGroupMember.user_id, ProjectGroupMember.org_group_id, ProjectGroupMember.source_project_id)
            .where(ProjectGroupMember.project_group_id == managed.id)
            .order_by(ProjectGroupMember.created_at, ProjectGroupMember.id)
        ).all()
        user_ids = [r[0] for r in rows if r[0] is not None]
        group_ids = [r[1] for r in rows if r[1] is not None]
        project_ids = [r[2] for r in rows if r[2] is not None]
    labels = principal_labels(
        db, [*(PrincipalRef(type=PrincipalType.USER, id=u) for u in user_ids),
             *(PrincipalRef(type=PrincipalType.ORG_GROUP, id=g) for g in group_ids)],
    )
    user_handles = handles.visible_handles(db, managed.organization_id, user_ids)
    project_names = {
        p.id: p.name for p in db.scalars(select(Project).where(Project.id.in_(project_ids)).order_by(Project.name, Project.id))
    } if project_ids else {}
    out = [
        ManagedGroupMemberOut(type="user", id=u, label=labels[("user", u)].label, handle=user_handles.get(u)) for u in user_ids
    ]
    out += [ManagedGroupMemberOut(type="org_group", id=g, label=labels[("org_group", g)].label) for g in group_ids]
    out += [ManagedGroupMemberOut(type="project", id=p, label=project_names.get(p, "")) for p in project_ids]
    return out


def members_out(db: Session, managed: gm.ManagedGroup, caller: User) -> list[ManagedGroupMemberOut]:
    """A group's direct members resolved for display, for a caller who may change them (an administrator or a manager).

    Raises:
        HTTPException: 403 when the caller may not change the group's members.
    """
    gm.require_member_rights(db, caller, managed)
    return _members_of(db, managed)


def managed_group_out(db: Session, managed: gm.ManagedGroup, caller: User) -> ManagedGroupOut:
    """One group of the "Groups I manage" list."""
    rights = gm.group_rights(db, caller, managed)
    entries = gm.entries_of(db, managed)
    return ManagedGroupOut(
        kind=managed.kind, id=managed.id, name=managed.name, organization_id=managed.organization_id,
        project_id=managed.project.id if managed.project else None,
        project_name=managed.project.name if managed.project else None,
        synced=managed.synced, can_appoint=rights.can_appoint, manager_count=len(entries),
        members=_members_of(db, managed), managers=_manager_outs(db, managed, entries),
        access=_access_outs(db, managed),
    )


def managed_groups_out(db: Session, caller: User, organization_id: UUID) -> list[ManagedGroupOut]:
    """Every group of the organisation the caller manages (organisation groups, then project groups, by name)."""
    org_ids, project_group_ids = gm.managed_group_ids(db, caller, organization_id)
    out: list[ManagedGroupOut] = []
    for group in db.scalars(select(OrgGroup).where(OrgGroup.id.in_(org_ids)).order_by(OrgGroup.name, OrgGroup.id)):
        out.append(managed_group_out(db, gm.ManagedGroup("org_group", group, organization_id), caller))
    rows = db.execute(
        select(ProjectGroup, Project).join(Project, Project.id == ProjectGroup.project_id)
        .where(ProjectGroup.id.in_(project_group_ids)).order_by(Project.name, ProjectGroup.name, ProjectGroup.id)
    ).all()
    for group, project in rows:
        out.append(managed_group_out(db, gm.ManagedGroup("project_group", group, organization_id, project), caller))
    return out
