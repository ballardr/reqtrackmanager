"""
Module: services.group_membership

The only place that adds or removes the rows of a group's membership (`OrgGroupMember`, `ProjectGroupMember`) and that
deletes a group, so every change from every path (a person, single sign-on, directory provisioning, an import, a
template, a leaving or removed member) records one audit event per member per group.

Responsibilities:
- `add_member` / `remove_member`: one change to one group; a change with no effect records nothing.
- `remove_user_from_organization_groups` / `remove_user_from_project_groups`: the memberships a person loses when they
  leave, are removed from or are deactivated in an organisation.
- `delete_group`: records what deleting a group takes away from other groups (a nesting in a parent organisation group
  or project group, a manager entry) before the database cascade removes it, then the deletion itself.

Design decisions:
- The guards (same organisation, active account, cycle, last manager, module hooks) stay with the caller that knows
  the request; this module only writes and records. A test (`tests/test_group_audit_coverage.py`) fails for any other
  module that constructs or deletes a membership row.
- Events hold identifiers only (`services.group_audit`); a removal caused by a deleted account or organisation
  membership is recorded with the source that caused it.

Dependencies: `models.organization`, `models.project`, `models.group_manager`, `services.group_audit`.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.group_manager import GroupManager
from app.models.organization import OrgGroup, OrgGroupMember
from app.models.project import ProjectGroup, ProjectGroupMember
from app.services.group_audit import GroupRef, GroupSource, record

MemberType = Literal["user", "org_group", "source_project"]


@dataclass(frozen=True)
class Member:
    """What a group holds as a member.

    Attributes:
        type: `user`; `org_group` (a group nested in it); or `source_project` (a project group only: that project's
            direct members).
        id: The user's, group's or project's id.
    """

    type: MemberType
    id: UUID


def _find(db: Session, group: OrgGroup | ProjectGroup, member: Member) -> OrgGroupMember | ProjectGroupMember | None:
    """The membership row of `member` in `group`, or `None`.

    Raises:
        ValueError: An organisation group given a source project.
    """
    if isinstance(group, OrgGroup):
        if member.type == "source_project":
            raise ValueError("An organisation group holds users and organisation groups.")
        org_column = OrgGroupMember.user_id if member.type == "user" else OrgGroupMember.member_org_group_id
        return db.scalar(select(OrgGroupMember).where(OrgGroupMember.org_group_id == group.id, org_column == member.id))
    project_column = {
        "user": ProjectGroupMember.user_id, "org_group": ProjectGroupMember.org_group_id,
        "source_project": ProjectGroupMember.source_project_id,
    }[member.type]
    return db.scalar(
        select(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id, project_column == member.id)
    )


def add_member(
    db: Session, group: OrgGroup | ProjectGroup, member: Member, *, actor_id: UUID | None, source: GroupSource,
    **context: object,
) -> bool:
    """Adds a member to a group and records it.

    Args:
        db: Active session; the caller commits.
        group: The group.
        member: The user, nested organisation group or source project.
        actor_id: The person making the change; `None` for provisioning or the system.
        source: How the change came about.
        context: Identifiers added to the event (the requirement that gave a group its members ...).

    Returns:
        `True` when the member was added; `False` when it already was (nothing is recorded).

    Raises:
        ValueError: An organisation group given a source project.
    """
    if _find(db, group, member) is not None:
        return False
    if isinstance(group, OrgGroup):
        db.add(OrgGroupMember(
            org_group_id=group.id,
            user_id=member.id if member.type == "user" else None,
            member_org_group_id=member.id if member.type == "org_group" else None,
        ))
    else:
        db.add(ProjectGroupMember(
            project_group_id=group.id,
            user_id=member.id if member.type == "user" else None,
            org_group_id=member.id if member.type == "org_group" else None,
            source_project_id=member.id if member.type == "source_project" else None,
        ))
    db.flush()
    record(
        db, GroupRef.of(db, group), "member_added", actor_id=actor_id, source=source,
        after={"member_type": member.type, "member_id": str(member.id)},
        member_type=member.type, member_id=str(member.id), **context,
    )
    return True


def remove_member(
    db: Session, group: OrgGroup | ProjectGroup, member: Member, *, actor_id: UUID | None, source: GroupSource,
    **context: object,
) -> bool:
    """Removes a member from a group and records it.

    Args:
        db: Active session; the caller commits.
        group: The group.
        member: The user, nested organisation group or source project.
        actor_id: The person making the change; `None` for provisioning or the system.
        source: How the change came about.
        context: Identifiers added to the event.

    Returns:
        `True` when the member was removed; `False` when it was not a member (nothing is recorded).
    """
    row = _find(db, group, member)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    record(
        db, GroupRef.of(db, group), "member_removed", actor_id=actor_id, source=source,
        before={"member_type": member.type, "member_id": str(member.id)},
        member_type=member.type, member_id=str(member.id), **context,
    )
    return True


def remove_user_from_organization_groups(
    db: Session, user_id: UUID, organization_id: UUID, *, actor_id: UUID | None, source: GroupSource,
) -> int:
    """Removes a person from every organisation group of one organisation, one recorded change per group.

    Args:
        db: Active session; the caller commits.
        user_id: The person.
        organization_id: The organisation.
        actor_id: The person acting, or `None`.
        source: Why the memberships end.

    Returns:
        The number of memberships removed.
    """
    groups = db.scalars(
        select(OrgGroup).join(OrgGroupMember, OrgGroupMember.org_group_id == OrgGroup.id)
        .where(OrgGroupMember.user_id == user_id, OrgGroup.organization_id == organization_id)
        .order_by(OrgGroup.name, OrgGroup.id)
    ).all()
    for group in groups:
        remove_member(db, group, Member("user", user_id), actor_id=actor_id, source=source)
    return len(groups)


def remove_user_from_project_groups(
    db: Session, user_id: UUID, project_ids: Collection[UUID], *, actor_id: UUID | None, source: GroupSource,
) -> int:
    """Removes a person from every project group of the given projects, one recorded change per group.

    Args:
        db: Active session; the caller commits.
        user_id: The person.
        project_ids: The projects whose groups are left.
        actor_id: The person acting, or `None`.
        source: Why the memberships end.

    Returns:
        The number of memberships removed.
    """
    if not project_ids:
        return 0
    groups = db.scalars(
        select(ProjectGroup).join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
        .where(ProjectGroupMember.user_id == user_id, ProjectGroup.project_id.in_(project_ids))
        .order_by(ProjectGroup.name, ProjectGroup.id)
    ).all()
    for group in groups:
        remove_member(db, group, Member("user", user_id), actor_id=actor_id, source=source)
    return len(groups)


def delete_group(
    db: Session, group: OrgGroup | ProjectGroup, *, actor_id: UUID | None, source: GroupSource,
    action: str = "deleted", **context: object,
) -> None:
    """Deletes a group and records it, with what the deletion takes from other groups.

    A group's own members are counted in the event, not listed. The memberships the group holds in other groups (an
    organisation group nested in a parent organisation group or in a project group) and its manager entries on other
    groups cascade at the database; each is recorded against the group that loses it, before the cascade runs.

    Args:
        db: Active session; the caller commits.
        group: The group to delete (the caller has run every guard).
        actor_id: The person deleting, or `None` for provisioning.
        source: How the deletion came about.
        action: The action recorded (`deleted`, or the provisioning channel's own name).
        context: Further values for the event's detail (what was reassigned, the roles it held).
    """
    ref = GroupRef.of(db, group)
    if isinstance(group, OrgGroup):
        member_count = db.scalar(
            select(func.count()).select_from(OrgGroupMember).where(OrgGroupMember.org_group_id == group.id)
        ) or 0
        parents = db.scalars(
            select(OrgGroup).join(OrgGroupMember, OrgGroupMember.org_group_id == OrgGroup.id)
            .where(OrgGroupMember.member_org_group_id == group.id).order_by(OrgGroup.name, OrgGroup.id)
        ).all()
        project_parents = db.scalars(
            select(ProjectGroup).join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
            .where(ProjectGroupMember.org_group_id == group.id).order_by(ProjectGroup.name, ProjectGroup.id)
        ).all()
        affected: list[OrgGroup | ProjectGroup] = [*parents, *project_parents]
        for parent in affected:
            record(
                db, GroupRef.of(db, parent), "member_removed", actor_id=actor_id, source=source,
                before={"member_type": "org_group", "member_id": str(group.id)},
                member_type="org_group", member_id=str(group.id), cause="group_deleted",
            )
        db.execute(delete(OrgGroupMember).where(OrgGroupMember.member_org_group_id == group.id))
        db.execute(delete(OrgGroupMember).where(OrgGroupMember.org_group_id == group.id))
        db.execute(delete(ProjectGroupMember).where(ProjectGroupMember.org_group_id == group.id))
        _record_managed_by_group(db, group, actor_id=actor_id, source=source, kind="manager_org_group_id")
    else:
        member_count = db.scalar(
            select(func.count()).select_from(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id)
        ) or 0
        _record_managed_by_group(db, group, actor_id=actor_id, source=source, kind="manager_project_group_id")
    record(db, ref, action, actor_id=actor_id, source=source, before={"name": group.name}, member_count=member_count, **context)
    db.delete(group)


def _record_managed_by_group(
    db: Session, group: OrgGroup | ProjectGroup, *, actor_id: UUID | None, source: GroupSource, kind: str,
) -> None:
    """Records the removal of the manager entries that name a deleted group as a manager, against each managed group."""
    column = getattr(GroupManager, kind)
    entries = db.scalars(
        select(GroupManager).where(column == group.id).order_by(GroupManager.created_at, GroupManager.id)
    ).all()
    manager_type = "org_group" if kind == "manager_org_group_id" else "project_group"
    for entry in entries:
        managed: OrgGroup | ProjectGroup | None = None
        if entry.org_group_id is not None:
            managed = db.get(OrgGroup, entry.org_group_id)
        elif entry.project_group_id is not None:
            managed = db.get(ProjectGroup, entry.project_group_id)
        if managed is None:
            continue
        record(
            db, GroupRef.of(db, managed), "manager_removed", actor_id=actor_id, source=source,
            before={"manager_type": manager_type, "manager_id": str(group.id), "may_appoint": entry.may_appoint},
            manager_type=manager_type, manager_id=str(group.id), may_appoint=entry.may_appoint, cause="group_deleted",
        )
