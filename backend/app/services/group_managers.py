"""
Module: services.group_managers

Delegated group managers: a user or group that maintains a group's members without any other administrative right,
for organisation groups and project groups alike (`models.group_manager.GroupManager`).

Responsibilities:
- Load a group together with the organisation and project it belongs to (`ManagedGroup`).
- Decide what a caller may do to a group: administrator (always), manager (changes members) and the right to appoint
  managers (`group_rights`).
- Add, change and remove manager entries with the guards and the audit event each change needs.
- List the groups a person manages, the managers of a group and the access a group grants.

Design decisions:
- A group as manager means its effective members (`rbac.effective_org_group_member_ids`,
  `rbac.effective_project_group_member_ids`). A person matched by several entries holds the right to appoint when any
  entry gives it.
- An administrator is the person who administers the group today: an organisation administrator for an organisation
  group, whoever manages the project for a project group. Server administrators have no access inside an
  organisation (I-M-05).
- Managing is not inherited by nested groups: an entry names one group.
- Managing members is granting access, so a manager may add anyone, themselves included; the access a group grants is
  listed for its managers (`granted_access`) and every change is audited with identifiers only.

Dependencies: `services.rbac`, `services.principals`, `services.audit`, `services.org_membership`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.custom_role import CustomRoleDefinition, GroupCustomRoleGrant, ProjectGroupCustomRoleGrant
from app.models.enums import PrincipalType
from app.models.group_manager import GroupManager
from app.models.module_role import GroupModuleRole, ProjectGroupModuleRole
from app.models.organization import OrgGroup
from app.models.project import (
    OrgGroupProjectRole,
    Project,
    ProjectGroup,
    ProjectGroupMember,
    ProjectGroupRole,
)
from app.models.user import User
from app.modules.registry import get_module
from app.schemas.principal import PrincipalRef
from app.services.audit import log_event
from app.services.org_membership import assert_account_active
from app.services.principals import validate_principal
from app.services.rbac import (
    _all_user_org_group_ids,
    _ancestor_org_group_ids,
    can_manage_project_settings,
    effective_org_group_member_ids,
    effective_project_group_member_ids,
    is_org_admin,
)

GroupKind = Literal["org_group", "project_group"]

#: The display name of each project role, for `granted_access`.
_ROLE_LABEL = {
    "project_manager": "Project manager", "project_administrator": "Project administrator",
    "stakeholder": "Stakeholder", "member": "Member",
}


@dataclass(frozen=True)
class ManagedGroup:
    """A group with the context every rule needs.

    Attributes:
        kind: `org_group` or `project_group`.
        group: The `OrgGroup` or `ProjectGroup` row.
        organization_id: The organisation the group belongs to.
        project: The project of a project group; `None` for an organisation group.
    """

    kind: GroupKind
    group: OrgGroup | ProjectGroup
    organization_id: UUID
    project: Project | None = None

    @property
    def id(self) -> UUID:
        """The group's id."""
        return self.group.id

    @property
    def name(self) -> str:
        """The group's name."""
        return self.group.name

    @property
    def synced(self) -> bool:
        """Whether the group's user members come from a directory (single sign-on group sync)."""
        return isinstance(self.group, OrgGroup) and self.group.idp_synced_group_name is not None

    def entity_type(self) -> str:
        """The audit entity type of the group."""
        return self.kind

    @property
    def audit_organization_id(self) -> UUID | None:
        """The organisation recorded on a change to an organisation group (a project group records its project)."""
        return None if self.project is not None else self.organization_id

    @property
    def audit_project_id(self) -> UUID | None:
        """The project recorded on a change to a project group."""
        return self.project.id if self.project is not None else None


@dataclass(frozen=True)
class GroupRights:
    """What a person may do to one group.

    Attributes:
        administrator: Administers the group today (organisation administrator; project manager or administrator).
        manager: Named by a manager entry, directly or through a group.
        may_appoint_entry: Some matching entry carries the right to appoint managers.
    """

    administrator: bool
    manager: bool
    may_appoint_entry: bool

    @property
    def can_change_members(self) -> bool:
        """Whether the person may add and remove members."""
        return self.administrator or self.manager

    @property
    def can_appoint(self) -> bool:
        """Whether the person may add, change and remove managers."""
        return self.administrator or self.may_appoint_entry


def load_org_group(db: Session, organization_id: UUID, group_id: UUID) -> ManagedGroup:
    """Loads an organisation group of `organization_id`.

    Raises:
        HTTPException: 404 when the group is absent or belongs to another organisation.
    """
    group = db.get(OrgGroup, group_id)
    if group is None or group.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation group not found.")
    return ManagedGroup("org_group", group, organization_id)


def load_project_group(db: Session, project: Project, group_id: UUID) -> ManagedGroup:
    """Loads a project group of `project`.

    Raises:
        HTTPException: 404 when the group is absent or belongs to another project.
    """
    group = db.get(ProjectGroup, group_id)
    if group is None or group.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project group not found.")
    return ManagedGroup("project_group", group, project.organization_id, project)


def _group_filter(managed: ManagedGroup):
    """The `GroupManager` column test selecting the entries of one group."""
    if managed.kind == "org_group":
        return GroupManager.org_group_id == managed.id
    return GroupManager.project_group_id == managed.id


def entries_of(db: Session, managed: ManagedGroup) -> list[GroupManager]:
    """The manager entries of a group, oldest first."""
    return list(db.scalars(
        select(GroupManager).where(_group_filter(managed)).order_by(GroupManager.created_at, GroupManager.id)
    ).all())


def _entry_principal(entry: GroupManager) -> PrincipalRef:
    """The user or group an entry names."""
    if entry.manager_user_id is not None:
        return PrincipalRef(type=PrincipalType.USER, id=entry.manager_user_id)
    if entry.manager_org_group_id is not None:
        return PrincipalRef(type=PrincipalType.ORG_GROUP, id=entry.manager_org_group_id)
    assert entry.manager_project_group_id is not None
    return PrincipalRef(type=PrincipalType.PROJECT_GROUP, id=entry.manager_project_group_id)


def entry_principal(entry: GroupManager) -> PrincipalRef:
    """The user or group a manager entry names."""
    return _entry_principal(entry)


def _entry_covers(db: Session, entry: GroupManager, user_id: UUID) -> bool:
    """Whether `user_id` is the entry's user, or an effective member of its group."""
    if entry.manager_user_id is not None:
        return entry.manager_user_id == user_id
    if entry.manager_org_group_id is not None:
        return user_id in effective_org_group_member_ids(db, entry.manager_org_group_id)
    assert entry.manager_project_group_id is not None
    return user_id in effective_project_group_member_ids(db, entry.manager_project_group_id)


def group_rights(db: Session, user: User, managed: ManagedGroup) -> GroupRights:
    """What `user` may do to `managed`.

    Args:
        db: Active session (read only).
        user: The person.
        managed: The group.

    Returns:
        The person's rights; all false for someone with no relation to the group.
    """
    if managed.kind == "org_group":
        administrator = is_org_admin(db, user.id, managed.organization_id)
    else:
        assert managed.project is not None
        administrator = can_manage_project_settings(db, user, managed.project)
    manager = False
    may_appoint = False
    for entry in entries_of(db, managed):
        if _entry_covers(db, entry, user.id):
            manager = True
            may_appoint = may_appoint or entry.may_appoint
    return GroupRights(administrator=administrator, manager=manager, may_appoint_entry=may_appoint)


def require_member_rights(db: Session, user: User, managed: ManagedGroup) -> GroupRights:
    """Admits an administrator or a manager of the group to change its members.

    Raises:
        HTTPException: 403 for anyone else.
    """
    rights = group_rights(db, user, managed)
    if not rights.can_change_members:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient group permissions.")
    return rights


def refuse_synced_user_change(managed: ManagedGroup) -> None:
    """Refuses a manual change to the user members of a group a directory maintains.

    Raises:
        HTTPException: 409 for a group with a single sign-on sync name; its user members are set at each sign-in,
            so a manual change would be reverted.
    """
    if managed.synced:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This group's people come from the directory and cannot be changed here. Nested groups and managers can be.",
        )


def manages_a_project_group(db: Session, user: User, project: Project) -> bool:
    """Whether the person is a manager of at least one group of the project (the gate that lets a manager who
    holds no project role reach the project's group routes; each route then checks the specific group)."""
    group_ids = list(db.scalars(  # query-order-ok: collected into a set of ids
        select(ProjectGroup.id).where(ProjectGroup.project_id == project.id)
    ).all())
    if not group_ids:
        return False
    user_org_groups = _all_user_org_group_ids(db, user.id)
    entries = db.scalars(
        select(GroupManager).where(GroupManager.project_group_id.in_(group_ids))
    ).all()  # query-order-ok: only whether any entry covers the person
    return any(_entry_covers_cached(db, e, user.id, user_org_groups) for e in entries)


def _entry_covers_cached(db: Session, entry: GroupManager, user_id: UUID, user_org_groups: frozenset[UUID]) -> bool:
    """`_entry_covers` using the person's already resolved organisation groups."""
    if entry.manager_user_id is not None:
        return entry.manager_user_id == user_id
    if entry.manager_org_group_id is not None:
        return entry.manager_org_group_id in user_org_groups
    assert entry.manager_project_group_id is not None
    return user_id in effective_project_group_member_ids(db, entry.manager_project_group_id)


def _validate_manager(db: Session, managed: ManagedGroup, principal: PrincipalRef) -> None:
    """The guards on who may be named a manager.

    Raises:
        HTTPException: 400 for a user outside the organisation, a group of another organisation or project, or a
            project group managing an organisation group; 409 for a deactivated or banned account.
    """
    project_id = managed.project.id if managed.project is not None else None
    validate_principal(
        db, principal, organization_id=managed.organization_id, project_id=project_id, field="manager",
    )
    if principal.type is PrincipalType.USER:
        assert_account_active(db, principal.id)


def _entry_columns(principal: PrincipalRef) -> dict[str, UUID]:
    """The `GroupManager` column assignment naming `principal`."""
    column = {
        PrincipalType.USER: "manager_user_id",
        PrincipalType.ORG_GROUP: "manager_org_group_id",
        PrincipalType.PROJECT_GROUP: "manager_project_group_id",
    }[principal.type]
    return {column: principal.id}


def _find_entry(db: Session, managed: ManagedGroup, principal: PrincipalRef) -> GroupManager | None:
    """The existing entry of `principal` on the group."""
    column = getattr(GroupManager, next(iter(_entry_columns(principal))))
    return db.scalar(select(GroupManager).where(_group_filter(managed), column == principal.id))


def _audit_detail(entry: GroupManager, **extra: object) -> dict[str, object]:
    """Identifiers of an entry for the audit event."""
    principal = _entry_principal(entry)
    return {
        "manager_type": principal.type.value, "manager_id": str(principal.id), "may_appoint": entry.may_appoint, **extra,
    }


def add_manager(
    db: Session, managed: ManagedGroup, actor: User, principal: PrincipalRef, may_appoint: bool,
) -> GroupManager:
    """Names a user or group as a manager of the group, or changes an existing entry's right to appoint.

    Args:
        db: Active session; the caller commits.
        managed: The group.
        actor: The person making the change.
        principal: The manager to add.
        may_appoint: Whether the manager may appoint managers.

    Returns:
        The entry.

    Raises:
        HTTPException: 403 when the actor may not appoint; 400 or 409 from `_validate_manager`.
    """
    if not group_rights(db, actor, managed).can_appoint:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient group permissions to appoint managers.")
    _validate_manager(db, managed, principal)
    existing = _find_entry(db, managed, principal)
    if existing is not None:
        if existing.may_appoint != may_appoint:
            before = existing.may_appoint
            existing.may_appoint = may_appoint
            _log(db, managed, actor, "manager_changed", existing, before_may_appoint=before)
        return existing
    group_column = {"org_group": "org_group_id", "project_group": "project_group_id"}[managed.kind]
    entry = GroupManager(
        **{group_column: managed.id}, **_entry_columns(principal), may_appoint=may_appoint, appointed_by_id=actor.id,
    )
    db.add(entry)
    db.flush()
    _log(db, managed, actor, "manager_added", entry)
    return entry


def change_manager(db: Session, managed: ManagedGroup, actor: User, entry_id: UUID, may_appoint: bool) -> GroupManager:
    """Sets an entry's right to appoint managers.

    Raises:
        HTTPException: 404 for an entry of another group; 403 when the actor may not appoint.
    """
    entry = _entry_of_group(db, managed, entry_id)
    if not group_rights(db, actor, managed).can_appoint:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient group permissions to appoint managers.")
    if entry.may_appoint != may_appoint:
        before = entry.may_appoint
        entry.may_appoint = may_appoint
        _log(db, managed, actor, "manager_changed", entry, before_may_appoint=before)
    return entry


def remove_manager(db: Session, managed: ManagedGroup, actor: User, entry_id: UUID) -> None:
    """Removes a manager entry: anyone who may appoint may remove any entry; a manager without that right may remove
    only an entry that names themselves.

    Raises:
        HTTPException: 404 for an entry of another group; 403 otherwise.
    """
    entry = _entry_of_group(db, managed, entry_id)
    if not (group_rights(db, actor, managed).can_appoint or entry.manager_user_id == actor.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient group permissions to remove managers.")
    _log(db, managed, actor, "manager_removed", entry)
    db.delete(entry)


def _entry_of_group(db: Session, managed: ManagedGroup, entry_id: UUID) -> GroupManager:
    """One entry of the group, or 404."""
    entry = db.get(GroupManager, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manager not found.")
    owner = entry.org_group_id if managed.kind == "org_group" else entry.project_group_id
    if owner != managed.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Manager not found.")
    return entry


def _log(db: Session, managed: ManagedGroup, actor: User, action: str, entry: GroupManager, **extra: object) -> None:
    """Writes the audit event of a manager change."""
    log_event(
        db, entity_type=managed.entity_type(), entity_id=managed.id, action=action, actor_id=actor.id,
        organization_id=managed.audit_organization_id, project_id=managed.audit_project_id,
        detail=_audit_detail(entry, **extra),
    )


def manager_counts(db: Session, kind: GroupKind, group_ids: list[UUID]) -> dict[UUID, int]:
    """The number of managers of each group, in one query."""
    if not group_ids:
        return {}
    column = GroupManager.org_group_id if kind == "org_group" else GroupManager.project_group_id
    rows = db.execute(
        select(column, func.count()).where(column.in_(group_ids)).group_by(column).order_by(column)
    ).all()
    return {group_id: count for group_id, count in rows}


def managed_group_ids(db: Session, user: User, organization_id: UUID) -> tuple[set[UUID], set[UUID]]:
    """The organisation groups and project groups of one organisation that the person manages.

    Returns:
        `(organisation group ids, project group ids)`, resolving a group as manager through its effective members.
    """
    user_org_groups = _all_user_org_group_ids(db, user.id)
    org_entries = db.scalars(
        select(GroupManager).join(OrgGroup, OrgGroup.id == GroupManager.org_group_id)
        .where(OrgGroup.organization_id == organization_id)
        .where(or_(GroupManager.manager_user_id == user.id, GroupManager.manager_org_group_id.in_(user_org_groups)))
        .order_by(GroupManager.created_at, GroupManager.id)
    ).all()
    project_entries = db.scalars(
        select(GroupManager).join(ProjectGroup, ProjectGroup.id == GroupManager.project_group_id)
        .join(Project, Project.id == ProjectGroup.project_id)
        .where(Project.organization_id == organization_id)
        .order_by(GroupManager.created_at, GroupManager.id)
    ).all()
    project_group_ids = {
        e.project_group_id for e in project_entries
        if e.project_group_id is not None and _entry_covers_cached(db, e, user.id, user_org_groups)
    }
    return {e.org_group_id for e in org_entries if e.org_group_id is not None}, project_group_ids


@dataclass(frozen=True)
class AccessLine:
    """One thing a group grants: a role, where it applies and how it reaches the group."""

    label: str
    project_id: UUID | None = None
    project_name: str | None = None
    via: str | None = None


def _module_role_label(module_key: str, role_key: str) -> str:
    """`Module: Role` using the module's own names, falling back to the keys."""
    definition = get_module(module_key)
    if definition is None:
        return f"{module_key}: {role_key}"
    role = next((r for r in definition.roles if r.role_key == role_key), None)
    return f"{definition.name}: {role.name if role else role_key}"


def granted_access(db: Session, managed: ManagedGroup) -> list[AccessLine]:
    """The access a group grants, including what it receives through the groups it is nested in: whoever is added to
    the group holds all of it.

    For an organisation group: its project roles, module and custom roles, and the project groups it is nested in,
    for the group itself and each group that contains it. For a project group: its own project, module and custom
    roles.

    Returns:
        Lines ordered by project name then label; empty when the group grants nothing.
    """
    lines: list[AccessLine] = []
    if managed.kind == "project_group":
        assert managed.project is not None
        project = managed.project
        lines += _project_group_lines(db, managed.id, project, via=None)
    else:
        group_ids = {managed.id} | _ancestor_org_group_ids(db, {managed.id})
        names = {g.id: g.name for g in db.scalars(select(OrgGroup).where(OrgGroup.id.in_(group_ids))).all()}
        for group_id in sorted(group_ids, key=lambda g: (g != managed.id, names.get(g, ""), str(g))):
            via = None if group_id == managed.id else f"through the group {names.get(group_id, '')}"
            lines += _org_group_lines(db, group_id, via)
    return sorted(lines, key=lambda line: (line.project_name or "", line.label, line.via or ""))


def _project_group_lines(db: Session, group_id: UUID, project: Project, via: str | None) -> list[AccessLine]:
    """The roles one project group holds in its project."""
    lines = [
        AccessLine(_ROLE_LABEL.get(role.value, role.value), project.id, project.name, via)
        for role in db.scalars(select(ProjectGroupRole.role).where(ProjectGroupRole.project_group_id == group_id).order_by(ProjectGroupRole.role))
    ]
    lines += [
        AccessLine(_module_role_label(module_key, role_key), project.id, project.name, via)
        for module_key, role_key in db.execute(
            select(ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
            .where(ProjectGroupModuleRole.project_group_id == group_id)
            .order_by(ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
        )
    ]
    lines += [
        AccessLine(name, project.id, project.name, via)
        for name in db.scalars(
            select(CustomRoleDefinition.name)
            .join(ProjectGroupCustomRoleGrant, ProjectGroupCustomRoleGrant.custom_role_id == CustomRoleDefinition.id)
            .where(ProjectGroupCustomRoleGrant.project_group_id == group_id)
            .order_by(CustomRoleDefinition.name)
        )
    ]
    return lines


def _org_group_lines(db: Session, group_id: UUID, via: str | None) -> list[AccessLine]:
    """What one organisation group grants: its own roles and the roles of the project groups it is nested in."""
    lines: list[AccessLine] = []
    for role, project in db.execute(
        select(OrgGroupProjectRole.role, Project).join(Project, Project.id == OrgGroupProjectRole.project_id)
        .where(OrgGroupProjectRole.org_group_id == group_id).order_by(Project.name, OrgGroupProjectRole.role)
    ):
        lines.append(AccessLine(_ROLE_LABEL.get(role.value, role.value), project.id, project.name, via))
    for module_key, role_key, project in db.execute(
        select(GroupModuleRole.module_key, GroupModuleRole.role_key, Project)
        .outerjoin(Project, Project.id == GroupModuleRole.project_id)
        .where(GroupModuleRole.org_group_id == group_id)
        .order_by(GroupModuleRole.module_key, GroupModuleRole.role_key)
    ):
        lines.append(AccessLine(
            _module_role_label(module_key, role_key), project.id if project else None, project.name if project else None, via,
        ))
    for name, project in db.execute(
        select(CustomRoleDefinition.name, Project)
        .join(GroupCustomRoleGrant, GroupCustomRoleGrant.custom_role_id == CustomRoleDefinition.id)
        .outerjoin(Project, Project.id == GroupCustomRoleGrant.project_id)
        .where(GroupCustomRoleGrant.org_group_id == group_id).order_by(CustomRoleDefinition.name)
    ):
        lines.append(AccessLine(name, project.id if project else None, project.name if project else None, via))
    nested_in = db.scalars(
        select(ProjectGroupMember.project_group_id).where(ProjectGroupMember.org_group_id == group_id)
        .order_by(ProjectGroupMember.created_at, ProjectGroupMember.id)
    ).all()
    for project_group in db.scalars(select(ProjectGroup).where(ProjectGroup.id.in_(list(nested_in))).order_by(ProjectGroup.name, ProjectGroup.id)):
        project = db.get(Project, project_group.project_id)
        if project is not None:
            suffix = f"the project group {project_group.name}"
            lines += _project_group_lines(db, project_group.id, project, via=f"{via}, nested in {suffix}" if via else f"nested in {suffix}")
    return lines
