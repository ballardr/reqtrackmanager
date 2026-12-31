"""
Module: services.managed_grants

Keeps the groups that registered requirements (`ModuleDefinition.managed_group_providers`) demand of projects, and
locks what they grant.

Responsibilities:
- Reconcile a project or an organisation: ask every provider what the project must hold now, create the project groups
  requirements define, grant their roles, withdraw what is not required, and report each access change.
- Preview a change: apply it and the reconciliation inside a savepoint that is rolled back.
- Answer what is locked, so the group and role routes refuse to alter what a requirement owns.
- Say why a group, or a person through a group, has access: by a requirement, on the group's own account, or both.
- Refuse a change that widens a requirement beyond the roles its author may grant, where the organisation asks for
  that check (`grant_authority`).
- Carry a requirement's project group through project bundles and template copies.

Design decisions:
- A grant is an ordinary row of the role tables (`OrgGroupProjectRole`, `ProjectGroupRole`, `GroupModuleRole`,
  `ProjectGroupModuleRole`, `GroupCustomRoleGrant`, `ProjectGroupCustomRoleGrant`), so permission resolution is
  unchanged and cannot disagree with this file. `ManagedGrant` only records who owns each row.
- A role granted before a requirement named it is marked `preexisting` and is kept on withdrawal.
- Withdrawing never leaves a project without a project manager: that one role stays as an ordinary grant.
- The authority check compares what a requirement reaches before and after a change, whatever is switched off in a
  project, so a role cannot be arranged now and take effect once a module is switched on. The right itself is
  `services.rbac`'s role-granting rule. Narrowing is never checked.
- A requirement never takes over a project group it did not create: a taken name gets a suffix.
- Core names no module: providers are read from the registry.
- Every grant and withdrawal writes an audit event, and the project's managers are told when the actor is not one of
  them (`services.membership_notifications`).
- Functions flush and never commit.

Dependencies: `modules.registry` (providers, module availability), `services.rbac`, `services.audit`,
`services.membership_notifications`, `services.engagement`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.custom_role import CustomRoleDefinition, GroupCustomRoleGrant, ProjectGroupCustomRoleGrant
from app.models.enums import ProjectRole
from app.models.managed_grant import SOURCE_NAME_MAX_LENGTH, ManagedGrant, ManagedProjectGroup
from app.models.module_role import GroupModuleRole, ProjectGroupModuleRole
from app.models.organization import Organization, OrgGroup
from app.models.project import OrgGroupProjectRole, Project, ProjectGroup, ProjectGroupMember, ProjectGroupRole
from app.models.user import User
from app.modules import registry
from app.modules.seams import EVERY_PROJECT, ApproverRole, ManagedGroupProvider, RequiredGroup, RequirementReach
from app.services import configuration_enforcement, engagement, group_audit, rbac
from app.services.audit import log_event
from app.services.group_audit import GroupRef, GroupSource
from app.services.membership_notifications import (
    actor_bypasses_project_managers,
    notify_managers_of_member_change,
)

#: `(group_type, group_id, kind, role_key)`: one role of one group.
RoleKey = tuple[str, uuid.UUID, str, str]

ORG_GROUP = "org_group"
PROJECT_GROUP = "project_group"
PRESENCE = "group"
AUDIT_ENTITY_TYPE = group_audit.MANAGED_ACCESS_ENTITY_TYPE

_PROJECT_GROUP_NAME_MAX_LENGTH = 255

#: How many project names a refusal lists for one role before counting the rest.
_NAMES_IN_REFUSAL = 5


@dataclass(frozen=True)
class RoleChange:
    """One role a group gains, loses or keeps.

    Attributes:
        group_name: The group.
        role_label: The role's display name.
        source_name: The requirement's source.
    """

    group_name: str
    role_label: str
    source_name: str


@dataclass
class ProjectAccessChange:
    """What a reconciliation does to one project.

    Attributes:
        project_id: The project.
        project_name: Its name.
        created_groups: Project groups created, by name.
        added: Roles granted.
        removed: Roles withdrawn.
        kept: Project manager roles left in place so the project keeps a manager.
    """

    project_id: uuid.UUID
    project_name: str
    created_groups: list[str] = field(default_factory=list)
    added: list[RoleChange] = field(default_factory=list)
    removed: list[RoleChange] = field(default_factory=list)
    kept: list[RoleChange] = field(default_factory=list)

    @property
    def changes_access(self) -> bool:
        """Whether anyone's access, or the project's groups, differ afterwards."""
        return bool(self.created_groups or self.added or self.removed)

    @property
    def is_empty(self) -> bool:
        """Whether there is nothing to report."""
        return not (self.changes_access or self.kept)


# --- The underlying role rows -------------------------------------------------------------------


def _role_row_query(project: Project, group_type: str, group_id: uuid.UUID, kind: str, role_key: str) -> tuple[Any, list[Any], dict[str, Any]]:
    """The role table, the filters naming one role of one group and the values that create it."""
    if kind == "project":
        role = ProjectRole(role_key)
        if group_type == ORG_GROUP:
            values: dict[str, Any] = {"org_group_id": group_id, "project_id": project.id, "role": role}
            model: Any = OrgGroupProjectRole
        else:
            values = {"project_group_id": group_id, "role": role}
            model = ProjectGroupRole
    elif kind == "module":
        module_key, _, name = role_key.partition(":")
        values = {"module_key": module_key, "role_key": name}
        if group_type == ORG_GROUP:
            values |= {"org_group_id": group_id, "project_id": project.id, "organization_id": project.organization_id}
            model = GroupModuleRole
        else:
            values |= {"project_group_id": group_id}
            model = ProjectGroupModuleRole
    else:
        values = {"custom_role_id": uuid.UUID(role_key)}
        if group_type == ORG_GROUP:
            values |= {"org_group_id": group_id, "project_id": project.id, "organization_id": project.organization_id}
            model = GroupCustomRoleGrant
        else:
            values |= {"project_group_id": group_id}
            model = ProjectGroupCustomRoleGrant
    filters = [getattr(model, column) == value for column, value in values.items()]
    if kind != "project" and group_type == ORG_GROUP:
        filters.append(model.scope_entity_id.is_(None))
    return model, filters, values


def _role_exists(db: Session, project: Project, group_type: str, group_id: uuid.UUID, kind: str, role_key: str) -> bool:
    model, filters, _ = _role_row_query(project, group_type, group_id, kind, role_key)
    return db.scalar(select(model.id).where(*filters)) is not None


def _add_role(db: Session, project: Project, group_type: str, group_id: uuid.UUID, kind: str, role_key: str) -> None:
    model, _, values = _role_row_query(project, group_type, group_id, kind, role_key)
    db.add(model(**values))
    db.flush()


def _delete_role(db: Session, project: Project, group_type: str, group_id: uuid.UUID, kind: str, role_key: str) -> None:
    model, filters, _ = _role_row_query(project, group_type, group_id, kind, role_key)
    db.execute(delete(model).where(*filters))
    db.flush()


# --- Labels and availability --------------------------------------------------------------------


def role_labels(db: Session, organization_id: uuid.UUID) -> dict[tuple[str, str], str]:
    """The display name of every project-scoped role a group can be given, by `(kind, key)`."""
    from app.services.approval_policy import role_options

    return {(o.role.kind, o.role.key): o.label for o in role_options(db, organization_id) if o.scope == "project"}


def role_available(db: Session, project: Project, role: ApproverRole) -> bool:
    """Whether the role can be granted in the project: a fixed project role, a project-scoped role of a module that is on
    for the project, or a project-scoped custom role of its organisation."""
    if role.kind == "project":
        return role.key in {r.value for r in ProjectRole}
    if role.kind == "module":
        module_key, _, role_key = role.key.partition(":")
        definition = registry.get_module(module_key)
        if definition is None or not any(r.role_key == role_key and r.scope == "project" for r in definition.roles):
            return False
        return registry.is_module_enabled_for_project(db, project.id, module_key)
    try:
        role_id = uuid.UUID(role.key)
    except ValueError:
        return False
    custom = db.get(CustomRoleDefinition, role_id)
    return custom is not None and custom.organization_id == project.organization_id and custom.scope == "project"


# --- Reconciliation -----------------------------------------------------------------------------


def _group_name(db: Session, group_type: str, group_id: uuid.UUID) -> str:
    model = OrgGroup if group_type == ORG_GROUP else ProjectGroup
    return db.scalar(select(model.name).where(model.id == group_id)) or ""


def _free_group_name(db: Session, project_id: uuid.UUID, wanted: str, source_name: str, *, own_id: uuid.UUID | None = None) -> str:
    """`wanted`, or `wanted (source)` and then `wanted (source 2)` and so on while another project group has the name."""
    taken_query = select(func.lower(ProjectGroup.name)).where(ProjectGroup.project_id == project_id)
    if own_id is not None:
        taken_query = taken_query.where(ProjectGroup.id != own_id)
    taken = set(db.scalars(taken_query))
    candidate = wanted[:_PROJECT_GROUP_NAME_MAX_LENGTH]
    attempt = 1
    while candidate.lower() in taken:
        suffix = f" ({source_name})" if attempt == 1 else f" ({source_name} {attempt})"
        candidate = wanted[: _PROJECT_GROUP_NAME_MAX_LENGTH - len(suffix)] + suffix
        attempt += 1
    return candidate


def _defined_group(
    db: Session, project: Project, source_key: str, required: RequiredGroup, wanted: set[tuple[str, uuid.UUID]],
    change: ProjectAccessChange, actor_id: uuid.UUID | None, record: bool,
) -> ProjectGroup:
    """The project group of a requirement that defines its own, created or renamed as needed."""
    name = required.group_name or ""
    mapping = db.scalar(select(ManagedProjectGroup).where(
        ManagedProjectGroup.project_id == project.id, ManagedProjectGroup.source_key == source_key,
        ManagedProjectGroup.requirement_id == required.requirement_id,
    ))
    if mapping is None:
        # A requirement removed and added back under the same name finds the group it left behind.
        for candidate in db.scalars(select(ManagedProjectGroup).where(
            ManagedProjectGroup.project_id == project.id, ManagedProjectGroup.source_key == source_key,
            ManagedProjectGroup.source_id == required.source_id,
        ).order_by(ManagedProjectGroup.created_at, ManagedProjectGroup.id)):
            if candidate.requested_name.lower() == name.lower() and (source_key, candidate.requirement_id) not in wanted:
                candidate.requirement_id = required.requirement_id
                db.flush()
                mapping = candidate
                break
    if mapping is None:
        group = ProjectGroup(project_id=project.id, name=_free_group_name(db, project.id, name, required.source_name))
        db.add(group)
        db.flush()
        db.add(ManagedProjectGroup(
            project_id=project.id, source_key=source_key, source_id=required.source_id,
            requirement_id=required.requirement_id, requested_name=name, project_group_id=group.id,
        ))
        db.flush()
        change.created_groups.append(group.name)
        if record:
            group_audit.record(
                db, GroupRef.of(db, group), "created", actor_id=actor_id, source=GroupSource.SYSTEM,
                after={"name": group.name}, name=group.name, required_by=required.source_name,
            )
        return group
    # The record is removed with its group, so the group is there.
    group = db.get_one(ProjectGroup, mapping.project_group_id)
    if mapping.requested_name != name:
        previous = group.name
        group.name = _free_group_name(db, project.id, name, required.source_name, own_id=group.id)
        mapping.requested_name = name
        db.flush()
        if record:
            group_audit.record(
                db, GroupRef.of(db, group), "renamed", actor_id=actor_id, source=GroupSource.SYSTEM,
                before={"name": previous}, after={"name": group.name}, required_by=required.source_name,
            )
    return group


GrantKey = tuple[str, uuid.UUID, str, uuid.UUID, str, str]
"""`(source_key, requirement_id, group_type, group_id, kind, role_key)`."""


def _key_of(row: ManagedGrant) -> GrantKey:
    return (row.source_key, row.requirement_id, row.group_type, row.group_id, row.kind, row.role_key)


def _owners(db: Session, project_id: uuid.UUID, group_type: str, group_id: uuid.UUID, kind: str, role_key: str) -> list[ManagedGrant]:
    """Every requirement's record of one role of one group in the project."""
    return list(db.scalars(select(ManagedGrant).where(
        ManagedGrant.project_id == project_id, ManagedGrant.group_type == group_type, ManagedGrant.group_id == group_id,
        ManagedGrant.kind == kind, ManagedGrant.role_key == role_key,
    ).order_by(ManagedGrant.created_at, ManagedGrant.id)))


def _members_of(db: Session, group_type: str, group_id: uuid.UUID) -> set[uuid.UUID]:
    if group_type == ORG_GROUP:
        return rbac.effective_org_group_member_ids(db, group_id)
    return rbac.effective_project_group_member_ids(db, group_id)


def _has_manager(db: Session, project_id: uuid.UUID) -> tuple[bool, bool]:
    """Whether anyone holds the manager role at all, and whether the project still has a directly assigned manager."""
    return (
        bool(rbac.get_project_users_by_role(db, project_id, ProjectRole.PROJECT_MANAGER)),
        bool(rbac.get_effective_project_managers(db, project_id)),
    )


def reconcile_project(
    db: Session, project: Project, *, actor: User | None, record: bool = True, notify_managers: bool = True,
) -> ProjectAccessChange:
    """Makes a project's managed groups and roles equal what the providers require of it now.

    Args:
        db: Active session (flushed, not committed).
        project: The project.
        actor: The person whose change led here, or `None` for the system.
        record: Whether to write audit events, notify managers and clear the subscriptions of people who lose access.
            `False` only for a preview that is rolled back.
        notify_managers: Whether the project's managers are told. A notification can send email at once, so a caller
            that may still abandon the transaction passes `False`.

    Returns:
        What changed.
    """
    db.flush()
    change = ProjectAccessChange(project_id=project.id, project_name=project.name)
    required: dict[tuple[str, uuid.UUID], RequiredGroup] = {}
    for source_key, provider in registry.get_managed_group_providers():
        for demanded in provider.required_groups(db, project):
            required[(source_key, demanded.requirement_id)] = demanded
    current = {_key_of(r): r for r in db.scalars(select(ManagedGrant).where(ManagedGrant.project_id == project.id))}
    if not required and not current:
        return change

    rbac.lock_project_for_update(db, project.id)
    actor_id = actor.id if actor is not None else None
    notify = record and notify_managers and actor is not None and actor_bypasses_project_managers(db, actor, project)
    labels = role_labels(db, project.organization_id)

    desired: dict[GrantKey, str] = {}
    for (source_key, requirement_id), wanted in sorted(required.items(), key=lambda item: (item[1].source_name, str(item[0]))):
        if wanted.org_group_id is not None:
            org_group = db.get(OrgGroup, wanted.org_group_id)
            if org_group is None or org_group.organization_id != project.organization_id:
                continue
            group_type, group_id = ORG_GROUP, org_group.id
        else:
            group_type = PROJECT_GROUP
            group_id = _defined_group(db, project, source_key, wanted, set(required), change, actor_id, record).id
        source_name = wanted.source_name[:SOURCE_NAME_MAX_LENGTH]
        desired[(source_key, requirement_id, group_type, group_id, PRESENCE, "")] = source_name
        for role in wanted.roles:
            if role_available(db, project, role):
                desired[(source_key, requirement_id, group_type, group_id, role.kind, role.key)] = source_name

    def describe(group_type: str, group_id: uuid.UUID, kind: str, role_key: str, source_name: str) -> RoleChange:
        return RoleChange(
            group_name=_group_name(db, group_type, group_id), role_label=labels.get((kind, role_key), role_key),
            source_name=source_name,
        )

    def report(action: str, row: ManagedGrant, entry: RoleChange) -> None:
        if not record:
            return
        log_event(
            db, entity_type=AUDIT_ENTITY_TYPE, entity_id=row.group_id, action=action, actor_id=actor_id,
            organization_id=project.organization_id, project_id=project.id, organization_control=True,
            detail={
                "group_type": row.group_type, "group_name": entry.group_name, "kind": row.kind,
                "role_key": row.role_key, "required_by": row.source_name,
            },
        )
        if notify and actor is not None and action in ("granted", "withdrawn"):
            notify_managers_of_member_change(
                db, project=project, actor=actor, verb="Added" if action == "granted" else "Removed",
                target=f"group {entry.group_name}",
                role=ProjectRole(row.role_key) if row.kind == "project" else None,
                detail=(
                    f"(required by {row.source_name})" if row.kind == "project"
                    else f"with the {entry.role_label} role (required by {row.source_name})"
                ),
            )

    # Grants come before withdrawals, so a role moving between requirements never lapses in between.
    for key, source_name in desired.items():
        existing = current.get(key)
        if existing is not None:
            existing.source_name = source_name
            _, _, group_type, group_id, kind, role_key = key
            if kind != PRESENCE and not _role_exists(db, project, group_type, group_id, kind, role_key):
                # The role was removed outside these routes: it is still required, so it is granted again.
                _add_role(db, project, group_type, group_id, kind, role_key)
                entry = describe(group_type, group_id, kind, role_key, source_name)
                change.added.append(entry)
                report("granted", existing, entry)
            continue
        source_key, requirement_id, group_type, group_id, kind, role_key = key
        preexisting = False
        inserted = False
        if kind != PRESENCE:
            owners = _owners(db, project.id, group_type, group_id, kind, role_key)
            if owners:
                preexisting = owners[0].preexisting
            elif _role_exists(db, project, group_type, group_id, kind, role_key):
                preexisting = True
            else:
                _add_role(db, project, group_type, group_id, kind, role_key)
                inserted = True
        row = ManagedGrant(
            project_id=project.id, source_key=source_key, requirement_id=requirement_id, source_name=source_name,
            group_type=group_type, group_id=group_id, kind=kind, role_key=role_key, preexisting=preexisting,
        )
        db.add(row)
        db.flush()
        if inserted:
            entry = describe(group_type, group_id, kind, role_key, source_name)
            change.added.append(entry)
            report("granted", row, entry)

    affected: set[uuid.UUID] = set()
    withdrawn = sorted(
        (row for key, row in current.items() if key not in desired),
        key=lambda r: (r.kind == PRESENCE, r.source_name, r.kind, r.role_key),
    )
    for row in withdrawn:
        entry = describe(row.group_type, row.group_id, row.kind, row.role_key, row.source_name)
        db.delete(row)
        db.flush()
        if row.kind == PRESENCE or row.preexisting or _owners(db, project.id, row.group_type, row.group_id, row.kind, row.role_key):
            continue
        if not _role_exists(db, project, row.group_type, row.group_id, row.kind, row.role_key):
            continue
        manager_role = row.kind == "project" and row.role_key == ProjectRole.PROJECT_MANAGER.value
        before = _has_manager(db, project.id) if manager_role else (False, False)
        members = _members_of(db, row.group_type, row.group_id)
        _delete_role(db, project, row.group_type, row.group_id, row.kind, row.role_key)
        if manager_role:
            after = _has_manager(db, project.id)
            if (before[0] and not after[0]) or (before[1] and not after[1]):
                _add_role(db, project, row.group_type, row.group_id, row.kind, row.role_key)
                change.kept.append(entry)
                report("manager_role_kept", row, entry)
                continue
        affected |= members
        change.removed.append(entry)
        report("withdrawn", row, entry)

    if record:
        for user_id in affected:
            if not rbac.get_effective_project_roles(db, user_id, project.id):
                engagement.remove_subscriptions_and_favorites_for_projects(db, user_id, [project.id])
    db.flush()
    return change


def organisation_is_managed(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation has any requirement or any record of one, so a reconciliation has something to do."""
    if any(provider.has_requirements(db, organization_id) for _, provider in registry.get_managed_group_providers()):
        return True
    return db.scalar(
        select(ManagedGrant.id).join(Project, Project.id == ManagedGrant.project_id)
        .where(Project.organization_id == organization_id).limit(1)
    ) is not None


def reconcile_organization(
    db: Session, organization_id: uuid.UUID, *, actor: User | None, record: bool = True, notify_managers: bool = True,
) -> list[ProjectAccessChange]:
    """`reconcile_project` for every project of the organisation, archived ones included.

    Returns:
        The projects where something changed, ordered by name.
    """
    db.flush()
    if not organisation_is_managed(db, organization_id):
        return []
    # In id order, the order every bulk project lock is taken in (`rbac.lock_projects_for_update`).
    projects = db.scalars(select(Project).where(Project.organization_id == organization_id).order_by(Project.id)).all()
    changes = [
        reconcile_project(db, project, actor=actor, record=record, notify_managers=notify_managers) for project in projects
    ]
    return sorted((c for c in changes if not c.is_empty), key=lambda c: (c.project_name.casefold(), str(c.project_id)))


def reconcile_all(db: Session) -> None:
    """Reconciles every organisation (required groups, and the configuration requirements that write a value) and commits each
    one: the scheduled safety net for a change no route reconciled."""
    for organization_id in db.scalars(select(Organization.id).order_by(Organization.id)).all():
        reconcile_organization(db, organization_id, actor=None)
        configuration_enforcement.reconcile_organization(db, organization_id, actor=None)
        db.commit()


# --- What the routes call -----------------------------------------------------------------------


def sync_project(db: Session, project: Project, *, actor: User | None, by_token: bool = False) -> None:
    """Reconciles one project after a change to it, in the caller's transaction. A token's change sends no notification:
    it is refused if it would alter access.

    Raises:
        HTTPException: 403 when the request used a personal access token and the change would alter access.
    """
    change = reconcile_project(db, project, actor=actor, notify_managers=not by_token)
    refuse_access_change_by_token([change], by_token=by_token)
    configuration_enforcement.sync_project(db, project, actor=actor)


def sync_organization(db: Session, organization_id: uuid.UUID, *, actor: User | None, by_token: bool = False) -> None:
    """`sync_project` for every project of the organisation."""
    changes = reconcile_organization(db, organization_id, actor=actor, notify_managers=not by_token)
    refuse_access_change_by_token(changes, by_token=by_token)
    configuration_enforcement.sync_organization(db, organization_id, actor=actor)


def sync_every_organization(db: Session, *, actor: User | None, by_token: bool = False) -> None:
    """`sync_organization` for every organisation, after a server-wide change of module state."""
    db.flush()
    for organization_id in db.scalars(select(Organization.id).order_by(Organization.id)).all():
        sync_organization(db, organization_id, actor=actor, by_token=by_token)


def preview(db: Session, organization_id: uuid.UUID, change: Callable[[], None]) -> list[ProjectAccessChange]:
    """What a change would do to access, without making it.

    Args:
        db: Active session.
        organization_id: The organisation.
        change: Makes the change (without committing). It runs inside a savepoint that is always rolled back.

    Returns:
        The projects whose access would differ or where a manager role would be kept.

    Raises:
        HTTPException: Whatever `change` raises for an invalid change.
    """
    db.flush()
    savepoint = db.begin_nested()
    try:
        change()
        db.flush()
        return reconcile_organization(db, organization_id, actor=None, record=False)
    finally:
        savepoint.rollback()


def refuse_access_change_by_token(changes: Iterable[ProjectAccessChange], *, by_token: bool) -> None:
    """Refuses a change made with a personal access token when it would change who has access: granting and
    withdrawing roles needs a signed-in person (as `deps.refuse_personal_access_token`).

    Args:
        changes: What the reconciliation did (not yet committed; the caller's transaction is abandoned).
        by_token: Whether the request used a personal access token.

    Raises:
        HTTPException: 403.
    """
    if by_token and any(c.changes_access for c in changes):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This change would grant or withdraw project access through required groups, which a personal access token "
            "cannot do. Sign in to make it.",
        )


# --- Authority ----------------------------------------------------------------------------------


Reaches = dict[tuple[str, uuid.UUID], RequirementReach]


def _reaches(db: Session, providers: Sequence[tuple[str, ManagedGroupProvider]], organization_id: uuid.UUID) -> Reaches:
    return {
        (source_key, reach.requirement_id): reach
        for source_key, provider in providers for reach in provider.reach(db, organization_id)
    }


def _future_widened(before: RequirementReach | None, after: RequirementReach) -> bool:
    """Whether `after` brings in a later project that `before` did not."""
    if not after.future:
        return False
    if before is None:
        return True
    if EVERY_PROJECT not in before.future and after.future - before.future:
        return True
    return bool(before.future_excluded - after.future_excluded)


def _widening(before: Reaches, after: Reaches) -> tuple[dict[ApproverRole, set[uuid.UUID]], set[ApproverRole]]:
    """The roles `after` gives that `before` did not: per role the existing projects, and the roles newly given to
    projects created later."""
    existing: dict[ApproverRole, set[uuid.UUID]] = {}
    later: set[ApproverRole] = set()
    for key, now in after.items():
        old = before.get(key)
        old_roles = set(old.roles) if old is not None else set()
        old_projects: frozenset[uuid.UUID] = old.project_ids if old is not None else frozenset()
        for role in now.roles:
            gained = now.project_ids - old_projects if role in old_roles else now.project_ids
            if gained:
                existing.setdefault(role, set()).update(gained)
        if _future_widened(old, now):
            later.update(now.roles)
        elif now.future:
            later.update(set(now.roles) - old_roles)
    return existing, later


def _require_authority(db: Session, organization_id: uuid.UUID, actor: User, before: Reaches, after: Reaches) -> None:
    """Refuses unless `actor` may grant every role the change adds.

    Raises:
        HTTPException: 403 naming each role refused and where.
    """
    existing, later = _widening(before, after)
    if (not existing and not later) or rbac.may_grant_organization_roles(db, actor, organization_id):
        return
    labels = role_labels(db, organization_id)

    def label(role: ApproverRole) -> str:
        return labels.get((role.kind, role.key), role.key)

    wanted = {project_id for ids in existing.values() for project_id in ids}
    projects = {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(wanted)))}
    refused: list[str] = []
    for role, project_ids in sorted(existing.items(), key=lambda item: label(item[0]).casefold()):
        names = sorted(
            (
                projects[i].name for i in project_ids
                if not rbac.may_grant_project_role(db, actor, projects[i], custom_role=role.kind == "custom")
            ),
            key=str.casefold,
        )
        if names:
            more = len(names) - _NAMES_IN_REFUSAL
            rest = f" and {more} more" if more > 0 else ""
            refused.append(f"{label(role)} in {', '.join(names[:_NAMES_IN_REFUSAL])}{rest}")
    refused.extend(f"{label(role)} in projects created later" for role in sorted(later, key=lambda r: label(r).casefold()))
    if refused:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Nothing was changed. You may not grant these roles: {'; '.join(refused)}. An organisation administrator, "
            "or a person who may grant these roles, can make this change.",
        )


@contextmanager
def grant_authority(db: Session, organization_id: uuid.UUID, actor: User, *, always: bool = False) -> Iterator[None]:
    """Runs a change to what requirements demand and refuses it when it widens one beyond what `actor` may grant.
    Does nothing for an organisation that does not ask for the check, unless `always` is set.

    Wrap the change itself, before it is reconciled: a refusal then leaves nothing granted and nobody notified.

    Args:
        db: Active session (flushed, not committed; a refusal leaves the caller's transaction to be abandoned).
        organization_id: The organisation.
        actor: The person making the change.
        always: Make the check whatever the organisation chose, for a change made by a person who holds no
            organisation-wide right (a project's own profile).

    Raises:
        HTTPException: 403 on leaving the block, naming the roles and projects refused.
    """
    providers = [
        (key, provider) for key, provider in registry.get_managed_group_providers()
        if always or provider.authority_checked(db, organization_id)
    ]
    if not providers:
        yield
        return
    db.flush()
    before = _reaches(db, providers, organization_id)
    yield
    db.flush()
    _require_authority(db, organization_id, actor, before, _reaches(db, providers, organization_id))


# --- Locks --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Locks:
    """What requirements own in one project.

    Attributes:
        groups: The sources requiring each `(group_type, group_id)`.
        roles: The sources holding each `(group_type, group_id, kind, role_key)`.
        preexisting: The required roles a group was given before a requirement named them.
    """

    groups: Mapping[tuple[str, uuid.UUID], tuple[str, ...]]
    roles: Mapping[RoleKey, tuple[str, ...]]
    preexisting: frozenset[RoleKey] = frozenset()

    def sources(self, group_type: str, group_id: uuid.UUID) -> tuple[str, ...]:
        """The sources requiring the group (empty when it is not required)."""
        return self.groups.get((group_type, group_id), ())

    def added_directly(self, role: RoleKey) -> bool:
        """Whether a role a group holds exists on its own account: no requirement holds it, or the group had it before
        one did."""
        return role not in self.roles or role in self.preexisting


def locks_for(db: Session, project_id: uuid.UUID) -> Locks:
    """The project's locked groups and roles, in one read."""
    groups: dict[tuple[str, uuid.UUID], set[str]] = {}
    roles: dict[RoleKey, set[str]] = {}
    preexisting: set[RoleKey] = set()
    for row in db.scalars(select(ManagedGrant).where(ManagedGrant.project_id == project_id)):  # query-order-ok: collected into name sets
        if row.kind == PRESENCE:
            groups.setdefault((row.group_type, row.group_id), set()).add(row.source_name)
        else:
            key = (row.group_type, row.group_id, row.kind, row.role_key)
            roles.setdefault(key, set()).add(row.source_name)
            if row.preexisting:
                preexisting.add(key)
    return Locks(
        groups={key: tuple(sorted(names)) for key, names in groups.items()},
        roles={key: tuple(sorted(names)) for key, names in roles.items()},
        preexisting=frozenset(preexisting),
    )


# --- Why a group, or a person through one, has access -------------------------------------------


def _held_role_keys(db: Session, project_id: uuid.UUID, group_type: str, group_ids: Collection[uuid.UUID]) -> Iterator[RoleKey]:
    """Every project, module and custom role the groups hold in the project, in no particular order."""
    if group_type == ORG_GROUP:
        project_roles = select(OrgGroupProjectRole.org_group_id, OrgGroupProjectRole.role).where(
            OrgGroupProjectRole.project_id == project_id, OrgGroupProjectRole.org_group_id.in_(group_ids))
        module_roles = select(GroupModuleRole.org_group_id, GroupModuleRole.module_key, GroupModuleRole.role_key).where(
            GroupModuleRole.project_id == project_id, GroupModuleRole.scope_entity_id.is_(None),
            GroupModuleRole.org_group_id.in_(group_ids))
        custom_roles = select(GroupCustomRoleGrant.org_group_id, GroupCustomRoleGrant.custom_role_id).where(
            GroupCustomRoleGrant.project_id == project_id, GroupCustomRoleGrant.scope_entity_id.is_(None),
            GroupCustomRoleGrant.org_group_id.in_(group_ids))
    else:
        project_roles = select(ProjectGroupRole.project_group_id, ProjectGroupRole.role).where(
            ProjectGroupRole.project_group_id.in_(group_ids))
        module_roles = select(
            ProjectGroupModuleRole.project_group_id, ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key,
        ).where(ProjectGroupModuleRole.project_group_id.in_(group_ids))
        custom_roles = select(ProjectGroupCustomRoleGrant.project_group_id, ProjectGroupCustomRoleGrant.custom_role_id).where(
            ProjectGroupCustomRoleGrant.project_group_id.in_(group_ids))
    for group_id, role in db.execute(project_roles):  # query-order-ok: tested one by one, collected into a set
        yield group_type, group_id, "project", role.value
    for group_id, module_key, role_key in db.execute(module_roles):  # query-order-ok: tested one by one, collected into a set
        yield group_type, group_id, "module", f"{module_key}:{role_key}"
    for group_id, custom_role_id in db.execute(custom_roles):  # query-order-ok: tested one by one, collected into a set
        yield group_type, group_id, "custom", str(custom_role_id)


def groups_added_directly(
    db: Session, project_id: uuid.UUID, group_type: str, group_ids: Collection[uuid.UUID], locks: Locks,
) -> set[uuid.UUID]:
    """Which of the groups are in the project on their own account: every group nothing requires, and a required one
    that also holds a role no requirement gave it, or that it held before one did.

    Args:
        db: Active session.
        project_id: The project.
        group_type: `ORG_GROUP` or `PROJECT_GROUP`.
        group_ids: The groups asked about.
        locks: `locks_for` of the project.

    Returns:
        The ids among `group_ids` added directly.
    """
    required = {group_id for group_id in group_ids if locks.sources(group_type, group_id)}
    direct = set(group_ids) - required
    if required:
        direct.update(key[1] for key in _held_role_keys(db, project_id, group_type, required) if locks.added_directly(key))
    return direct


@dataclass(frozen=True)
class AccessRequirement:
    """Why a person holds a role through a group.

    Attributes:
        required_by: The sources requiring the group's role; empty when none does.
        added_directly: The role also exists on the group's own account; always true when `required_by` is empty.
    """

    required_by: tuple[str, ...] = ()
    added_directly: bool = True


def access_requirements(db: Session, project_id: uuid.UUID) -> Callable[[str, uuid.UUID | None, ProjectRole], AccessRequirement]:
    """A lookup of the requirement behind each group-sourced entry of
    `rbac.get_effective_project_members_with_provenance`, reading the project's records once.

    Args:
        db: Active session.
        project_id: The project.

    Returns:
        `(kind, via_group_id, role)` of a provenance entry to its `AccessRequirement`. For `direct_org_group` the role is
        that of the project groups the organisation group is nested in.
    """
    locks = locks_for(db, project_id)
    nesting: dict[tuple[uuid.UUID, ProjectRole], list[uuid.UUID]] = {}
    if locks.roles:
        for org_group_id, role, project_group_id in db.execute(  # query-order-ok: collected into lists read as sets
            select(ProjectGroupMember.org_group_id, ProjectGroupRole.role, ProjectGroup.id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupRole.project_group_id)
            .join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
            .where(ProjectGroup.project_id == project_id, ProjectGroupMember.org_group_id.is_not(None))
        ):
            nesting.setdefault((org_group_id, role), []).append(project_group_id)

    def of(kind: str, via_group_id: uuid.UUID | None, role: ProjectRole) -> AccessRequirement:
        if not locks.roles or via_group_id is None:
            return AccessRequirement()
        if kind == "direct_org_group_role":
            held: list[RoleKey] = [(ORG_GROUP, via_group_id, "project", role.value)]
        elif kind == "direct_org_group":
            held = [(PROJECT_GROUP, group_id, "project", role.value) for group_id in nesting.get((via_group_id, role), [])]
        else:
            held = [(PROJECT_GROUP, via_group_id, "project", role.value)]
        names = {name for key in held for name in locks.roles.get(key, ())}
        if not names:
            return AccessRequirement()
        return AccessRequirement(required_by=tuple(sorted(names)), added_directly=any(locks.added_directly(k) for k in held))

    return of


def _locked(what: str, sources: Sequence[str]) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        f"{what} is required by {', '.join(sources)} and cannot be changed in the project.",
    )


def require_group_not_required(db: Session, project_id: uuid.UUID, group_id: uuid.UUID) -> None:
    """Refuses to delete a project group a requirement holds.

    Raises:
        HTTPException: 409 naming the sources.
    """
    sources = locks_for(db, project_id).sources(PROJECT_GROUP, group_id)
    if sources:
        raise _locked("This group", sources)


def require_role_change_allowed(
    db: Session, project_id: uuid.UUID, group_type: str, group_id: uuid.UUID, kind: str, role_key: str,
) -> None:
    """Refuses to change a role of a required group: any role of a project group a requirement defines, and a required
    role of an organisation group.

    Raises:
        HTTPException: 409 naming the sources.
    """
    locks = locks_for(db, project_id)
    if group_type == PROJECT_GROUP:
        sources = locks.sources(PROJECT_GROUP, group_id)
        if sources:
            raise _locked("The roles of this group are set by what requires it. The group", sources)
        return
    sources = locks.roles.get((group_type, group_id, kind, role_key), ())
    if sources:
        raise _locked("This role of the group", sources)


def requirements_naming_org_group(db: Session, org_group_id: uuid.UUID) -> list[str]:
    """The names of every source that requires the organisation group."""
    return sorted({
        name for _, provider in registry.get_managed_group_providers()
        for name in provider.names_requiring_org_group(db, org_group_id)
    })


def requirements_naming_custom_role(db: Session, custom_role_id: uuid.UUID) -> list[str]:
    """The names of every source whose required groups hold the custom role."""
    return sorted({
        name for _, provider in registry.get_managed_group_providers()
        for name in provider.names_requiring_custom_role(db, custom_role_id)
    })


# --- Bundles and template copies ----------------------------------------------------------------


def managed_role_rows(db: Session, project_id: uuid.UUID) -> set[tuple[uuid.UUID, str, str]]:
    """`(group_id, kind, role_key)` of every role a requirement itself granted in the project: left out of bundles and
    template copies, which receive their requirements' roles from the organisation they arrive in."""
    return set(db.execute(
        select(ManagedGrant.group_id, ManagedGrant.kind, ManagedGrant.role_key).where(
            ManagedGrant.project_id == project_id, ManagedGrant.kind != PRESENCE, ManagedGrant.preexisting.is_(False),
        )
    ).tuples().all())


def export_references(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, dict[str, str]]:
    """The bundle reference of the requirement behind each project group a requirement defines, by group id."""
    providers = dict(registry.get_managed_group_providers())
    references: dict[uuid.UUID, dict[str, str]] = {}
    # query-order-ok: fills a dict keyed by group id
    for mapping in db.scalars(select(ManagedProjectGroup).where(ManagedProjectGroup.project_id == project_id)):
        provider = providers.get(mapping.source_key)
        reference = None if provider is None else provider.portable_ref(db, mapping.requirement_id)
        if reference is not None:
            references[mapping.project_group_id] = {"provider": mapping.source_key, **reference}
    return references


def import_reference(db: Session, project: Project, group: ProjectGroup, reference: Mapping[str, Any]) -> bool:
    """Records that an imported project group belongs to the requirement a bundle reference names, so reconciliation
    uses it instead of creating a second group.

    Returns:
        `False` when the organisation has no such requirement; the group then stays an ordinary group without roles from
        the requirement.
    """
    source_key = str(reference.get("provider", ""))
    provider = dict(registry.get_managed_group_providers()).get(source_key)
    found = None if provider is None else provider.resolve_ref(db, project, reference)
    if found is None:
        return False
    taken = db.scalar(select(ManagedProjectGroup.id).where(
        ManagedProjectGroup.project_id == project.id, ManagedProjectGroup.source_key == source_key,
        ManagedProjectGroup.requirement_id == found.requirement_id,
    ))
    if taken is not None:
        return False
    db.add(ManagedProjectGroup(
        project_id=project.id, source_key=source_key, source_id=found.source_id, requirement_id=found.requirement_id,
        requested_name=found.group_name, project_group_id=group.id,
    ))
    db.flush()
    return True


def copy_group_records(db: Session, source_project_id: uuid.UUID, new_project_id: uuid.UUID, group_ids: Mapping[uuid.UUID, uuid.UUID]) -> None:
    """Carries each requirement's project group to a project made from a template.

    Args:
        group_ids: The template's group ids mapped to the copies.
    """
    # query-order-ok: each mapping is copied independently
    for mapping in db.scalars(select(ManagedProjectGroup).where(ManagedProjectGroup.project_id == source_project_id)):
        new_group_id = group_ids.get(mapping.project_group_id)
        if new_group_id is None:
            continue
        db.add(ManagedProjectGroup(
            project_id=new_project_id, source_key=mapping.source_key, source_id=mapping.source_id,
            requirement_id=mapping.requirement_id, requested_name=mapping.requested_name, project_group_id=new_group_id,
        ))
    db.flush()
