"""
Module: modules.traceability.required_groups

The groups a governance profile requires projects to hold: an existing organisation group, or a project group the
profile defines and project managers populate, each with its project, module or custom roles.

Responsibilities:
- Add, change and remove a profile's required groups, validating the group and roles and writing one audit event each
  with the group's name and roles before and after.
- Say where each requirement reaches, for the check of the author's right to grant its roles.
- Answer the core `managed_group_providers` contract (`services.managed_grants`): what a project must hold from the
  profiles that apply to it, and the references a project bundle carries.
- Count, export and import a profile's rows for the profile screens and the organisation bundle.

Design decisions:
- Which profiles apply is `profile_resolution`'s decision (mode, targets, exemptions, the project's choices), and the
  requirement is in force only while the `required_groups` part is in effect for the project, so switching the module
  or the part off in a project withdraws it as it does every other policy.
- This file only states what is required. Granting, locking and withdrawal are core (`services.managed_grants`).
- A required group holds at least one role, each project-scoped; an organisation group of another organisation is
  refused.
- A bundle carries a role by kind and key (a custom role by name) and an organisation group by name.

Dependencies: `modules.traceability.models`, `profile_resolution`, `grant_authority`, `services.approval_policy` (the
role vocabulary), `services.audit`, `modules.registry`, `modules.seams`. It is imported while the module registers, so it
never imports `services.managed_grants`, which reaches the notification service and so back into the registry.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.custom_role import CustomRoleDefinition
from app.models.organization import OrgGroup
from app.models.project import Project
from app.modules import registry
from app.modules.seams import (
    EVERY_PROJECT,
    ApproverRole,
    ManagedGroupProvider,
    RequiredGroup,
    RequirementReach,
    ResolvedRequirement,
)
from app.modules.traceability import grant_authority
from app.modules.traceability._shared import REQUIRED_GROUPS, TRACEABILITY_MODULE_KEY, removal_actor_id
from app.modules.traceability.enums import ProfileMode, ProfileTargetKind
from app.modules.traceability.models import (
    REQUIRED_GROUP_NAME_MAX_LENGTH,
    GovernanceProfile,
    GovernanceRequiredGroup,
    GovernanceRequiredGroupRole,
)
from app.modules.traceability.profile_resolution import (
    ancestors_by_project,
    applicable_profiles,
    blocked_owners_by_project,
    outcome_for,
    rows_for_all_profiles,
)
from app.services import approval_policy as core_approval
from app.services.audit import change_detail, log_event

AUDIT_ENTITY_TYPE = "governance_profile"
KIND_REQUIRED_GROUP = "required_group"


@dataclass(frozen=True)
class RequiredGroupSpec:
    """What a person asks a profile to require.

    Attributes:
        org_group_id: An existing organisation group, or `None`.
        group_name: The name of a project group to define, or `None`.
        roles: The roles the group holds in each project.
    """

    org_group_id: uuid.UUID | None
    group_name: str | None
    roles: tuple[ApproverRole, ...]


@dataclass(frozen=True)
class RequiredGroupRow:
    """A stored required group with its roles and, for an organisation group, its name."""

    row: GovernanceRequiredGroup
    org_group_name: str | None
    roles: tuple[ApproverRole, ...]


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def role_options(db: Session, organization_id: uuid.UUID) -> list[core_approval.RoleOption]:
    """The roles a required group can hold: the project roles and every project-scoped module and custom role."""
    return [o for o in core_approval.role_options(db, organization_id) if o.scope == "project"]


def _validated(
    db: Session, profile: GovernanceProfile, spec: RequiredGroupSpec, *, except_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, str | None, list[ApproverRole]]:
    """The group and roles to store.

    Raises:
        HTTPException: 422 for a group of another organisation, a name that is empty or too long, not exactly one kind
            of group, no role or a role the organisation cannot use; 409 when the profile already requires the group.
    """
    if (spec.org_group_id is None) == (spec.group_name is None):
        raise _unprocessable("Choose an existing organisation group or name a new project group, not both.")
    name: str | None = None
    existing = select(GovernanceRequiredGroup.id).where(GovernanceRequiredGroup.profile_id == profile.id)
    if spec.org_group_id is not None:
        group = db.get(OrgGroup, spec.org_group_id)
        if group is None or group.organization_id != profile.organization_id:
            raise _unprocessable("The group does not belong to this organisation.")
        existing = existing.where(GovernanceRequiredGroup.org_group_id == spec.org_group_id)
    else:
        name = (spec.group_name or "").strip()
        if not name or len(name) > REQUIRED_GROUP_NAME_MAX_LENGTH:
            raise _unprocessable(f"A group name needs between 1 and {REQUIRED_GROUP_NAME_MAX_LENGTH} characters.")
        existing = existing.where(func.lower(GovernanceRequiredGroup.group_name) == name.lower())
    if except_id is not None:
        existing = existing.where(GovernanceRequiredGroup.id != except_id)
    if db.scalar(existing) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The profile already requires this group.")
    if not spec.roles:
        raise _unprocessable("Give the group at least one role.")
    allowed = {(o.role.kind, o.role.key) for o in role_options(db, profile.organization_id)}
    roles: list[ApproverRole] = []
    for role in spec.roles:
        if (role.kind, role.key) not in allowed:
            raise _unprocessable("A role is not available to a project of this organisation.")
        if role not in roles:
            roles.append(role)
    return spec.org_group_id, name, roles


def _write_roles(db: Session, row: GovernanceRequiredGroup, roles: Sequence[ApproverRole]) -> None:
    existing = {
        (r.role_kind, r.role_key): r
        for r in db.scalars(select(GovernanceRequiredGroupRole).where(GovernanceRequiredGroupRole.required_group_id == row.id))
    }
    wanted = {(r.kind, r.key): r for r in roles}
    for key, role_row in existing.items():
        if key not in wanted:
            db.delete(role_row)
    for key, role in wanted.items():
        if key not in existing:
            db.add(GovernanceRequiredGroupRole(
                required_group_id=row.id, role_kind=role.kind, role_key=role.key,
                custom_role_id=uuid.UUID(role.key) if role.kind == core_approval.KIND_CUSTOM else None,
            ))
    db.flush()


def values_of(db: Session, row: GovernanceRequiredGroup) -> dict[str, Any]:
    """A required group as the audit trail records it: its group by id and name and its roles by key and name."""
    labels = {(o.role.kind, o.role.key): o.label for o in role_options(db, db.get_one(GovernanceProfile, row.profile_id).organization_id)}
    org_group = None if row.org_group_id is None else db.get(OrgGroup, row.org_group_id)
    return {
        "group_type": "org_group" if row.org_group_id else "project_group",
        "org_group_id": None if row.org_group_id is None else str(row.org_group_id),
        "group_name": row.group_name if org_group is None else org_group.name,
        "roles": [
            {"role": f"{r.kind}:{r.key}", "name": labels.get((r.kind, r.key), r.key)}
            for r in _roles_by_group(db, [row.id]).get(row.id, [])
        ],
    }


def _audit(
    db: Session, profile: GovernanceProfile, required_group_id: uuid.UUID, action: str, before: dict[str, Any] | None,
    after: dict[str, Any] | None, actor_id: uuid.UUID,
) -> None:
    log_event(
        db, entity_type=AUDIT_ENTITY_TYPE, entity_id=profile.id, action=action, actor_id=actor_id,
        organization_id=profile.organization_id,
        detail=change_detail(before, after, name=profile.name, required_group_id=str(required_group_id)),
    )


def add(db: Session, *, profile: GovernanceProfile, spec: RequiredGroupSpec, actor_id: uuid.UUID) -> GovernanceRequiredGroup:
    """Adds a required group to a profile (flushed, not committed).

    Raises:
        HTTPException: As `_validated`.
    """
    org_group_id, name, roles = _validated(db, profile, spec, except_id=None)
    row = GovernanceRequiredGroup(profile_id=profile.id, org_group_id=org_group_id, group_name=name)
    db.add(row)
    db.flush()
    _write_roles(db, row, roles)
    _audit(db, profile, row.id, "required_group_added", None, values_of(db, row), actor_id)
    return row


def get_or_404(db: Session, profile: GovernanceProfile, required_group_id: uuid.UUID) -> GovernanceRequiredGroup:
    """The profile's required group.

    Raises:
        HTTPException: 404 when the profile has none with that id.
    """
    row = db.get(GovernanceRequiredGroup, required_group_id)
    if row is None or row.profile_id != profile.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Required group not found.")
    return row


def update(
    db: Session, *, profile: GovernanceProfile, row: GovernanceRequiredGroup, spec: RequiredGroupSpec, actor_id: uuid.UUID,
) -> None:
    """Changes a required group's name or roles. The kind of group and the organisation group itself do not change:
    that is a different requirement.

    Raises:
        HTTPException: 422 for a change of group, or as `_validated`; 409 when the profile already requires the name.
    """
    if (row.org_group_id is None) != (spec.org_group_id is None) or (
        row.org_group_id is not None and row.org_group_id != spec.org_group_id
    ):
        raise _unprocessable("Remove the requirement and add another to require a different group.")
    _, name, roles = _validated(db, profile, spec, except_id=row.id)
    before = values_of(db, row)
    row.group_name = name
    db.flush()
    _write_roles(db, row, roles)
    _audit(db, profile, row.id, "required_group_updated", before, values_of(db, row), actor_id)


def remove(db: Session, *, profile: GovernanceProfile, row: GovernanceRequiredGroup, actor_id: uuid.UUID) -> None:
    """Removes a required group from its profile (flushed, not committed).

    Raises:
        HTTPException: 409 while the profile's approval policy names the group as an approver.
    """
    from app.modules.traceability.approval_policy import types_naming_required_group

    if named_by := types_naming_required_group(db, row.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The profile's approval policy names this group as an approver of: {', '.join(named_by)}. Remove it there first.",
        )
    _audit(db, profile, row.id, "required_group_removed", values_of(db, row), None, actor_id)
    db.delete(row)
    db.flush()


def _roles_by_group(db: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[ApproverRole]]:
    out: dict[uuid.UUID, list[ApproverRole]] = defaultdict(list)
    if not ids:
        return out
    from app.modules.traceability.approval_policy import make_role

    for row in db.scalars(
        select(GovernanceRequiredGroupRole)
        .where(GovernanceRequiredGroupRole.required_group_id.in_(ids))
        .order_by(GovernanceRequiredGroupRole.role_kind, GovernanceRequiredGroupRole.role_key)
    ):
        if (role := make_role(row.role_kind, row.role_key)) is not None:
            out[row.required_group_id].append(role)
    return out


def rows_of(db: Session, profile_ids: Sequence[uuid.UUID]) -> list[RequiredGroupRow]:
    """The required groups of the profiles with their roles, organisation groups first then by name, in a fixed number
    of reads."""
    if not profile_ids:
        return []
    rows = db.execute(  # query-order-ok: sorted below
        select(GovernanceRequiredGroup, OrgGroup.name)
        .outerjoin(OrgGroup, OrgGroup.id == GovernanceRequiredGroup.org_group_id)
        .where(GovernanceRequiredGroup.profile_id.in_(profile_ids))
    ).all()
    roles = _roles_by_group(db, [row.id for row, _ in rows])
    ordered = sorted(rows, key=lambda item: (item[0].group_name is not None, (item[1] or item[0].group_name or "").casefold()))
    return [RequiredGroupRow(row=row, org_group_name=name, roles=tuple(roles.get(row.id, []))) for row, name in ordered]


# --- the core managed group provider --------------------------------------------------------------


def required_groups(db: Session, project: Project) -> list[RequiredGroup]:
    """`ManagedGroupProvider.required_groups`: what the profiles that apply to the project require."""
    if not registry.is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, REQUIRED_GROUPS):
        return []
    names = {applied.profile_id: applied.name for applied in applicable_profiles(db, project.id)}
    return [
        RequiredGroup(
            requirement_id=item.row.id, source_id=item.row.profile_id, source_name=names[item.row.profile_id],
            roles=item.roles, org_group_id=item.row.org_group_id, group_name=item.row.group_name,
        )
        for item in rows_of(db, list(names))
    ]


def reach(db: Session, organization_id: uuid.UUID) -> list[RequirementReach]:
    """`ManagedGroupProvider.reach`: where each required group of the organisation's profiles, and of the profiles its
    projects own, gives its roles, by the profiles' modes, targets, exemptions and the projects' choices alone.

    A profile that is Enforced or Default and reaches every project, or a project with its children, also reaches
    projects created later (a project's profile that reaches its whole subtree is keyed by its owner); an Opt-in
    profile reaches one only once that project chooses it.
    """
    rows = rows_for_all_profiles(db, organization_id)
    requirements = rows_of(db, [p.id for p in rows.profiles])
    if not requirements:
        return []
    projects, ancestors = ancestors_by_project(db, organization_id)
    blocked = blocked_owners_by_project(db, organization_id)
    out: list[RequirementReach] = []
    for profile in rows.profiles:
        own = [item for item in requirements if item.row.profile_id == profile.id]
        if not own:
            continue
        reached = frozenset(
            project_id for project_id in projects
            if outcome_for(rows, profile, project_id, ancestors[project_id], blocked.get(project_id, ())).applies
        )
        future: frozenset[str] = frozenset()
        excluded: frozenset[str] = frozenset()
        if profile.mode != ProfileMode.OPT_IN.value:
            if profile.target_kind == ProfileTargetKind.ALL_PROJECTS.value and profile.project_id is not None:
                future = frozenset({str(profile.project_id)})
            elif profile.target_kind == ProfileTargetKind.ALL_PROJECTS.value:
                future = frozenset({EVERY_PROJECT})
            else:
                future = frozenset(str(t.project_id) for t in rows.targets.get(profile.id, []) if t.include_children)
        if profile.mode == ProfileMode.ENFORCED.value:
            excluded = frozenset(str(e.project_id) for e in rows.exemptions.get(profile.id, []) if e.include_children)
        out.extend(
            RequirementReach(
                requirement_id=item.row.id, roles=item.roles, project_ids=reached, future=future, future_excluded=excluded,
            )
            for item in own
        )
    return out


def has_requirements(db: Session, organization_id: uuid.UUID) -> bool:
    """`ManagedGroupProvider.has_requirements`."""
    return db.scalar(
        select(GovernanceRequiredGroup.id).join(GovernanceProfile, GovernanceProfile.id == GovernanceRequiredGroup.profile_id)
        .where(GovernanceProfile.organization_id == organization_id).limit(1)
    ) is not None


def portable_ref(db: Session, requirement_id: uuid.UUID) -> dict[str, str] | None:
    """`ManagedGroupProvider.portable_ref`: a defined group by its profile's and its own name."""
    found = db.execute(  # query-order-ok: one row, selected by the requirement's primary key
        select(GovernanceProfile.name, GovernanceRequiredGroup.group_name)
        .join(GovernanceRequiredGroup, GovernanceRequiredGroup.profile_id == GovernanceProfile.id)
        .where(GovernanceRequiredGroup.id == requirement_id)
    ).first()
    if found is None or found.group_name is None:
        return None
    return {"profile": found.name, "group": found.group_name}


def resolve_ref(db: Session, project: Project, reference: Mapping[str, Any]) -> ResolvedRequirement | None:
    """`ManagedGroupProvider.resolve_ref`: the project organisation's profile requirement of that name."""
    row = db.scalar(
        select(GovernanceRequiredGroup)
        .join(GovernanceProfile, GovernanceProfile.id == GovernanceRequiredGroup.profile_id)
        .where(
            GovernanceProfile.organization_id == project.organization_id, GovernanceProfile.project_id.is_(None),
            func.lower(GovernanceProfile.name) == str(reference.get("profile", "")).lower(),
            func.lower(GovernanceRequiredGroup.group_name) == str(reference.get("group", "")).lower(),
        )
    )
    if row is None or row.group_name is None:
        return None
    return ResolvedRequirement(requirement_id=row.id, source_id=row.profile_id, group_name=row.group_name)


def names_requiring_org_group(db: Session, org_group_id: uuid.UUID) -> list[str]:
    """`ManagedGroupProvider.names_requiring_org_group`: the profiles that require the group."""
    return list(db.scalars(
        select(GovernanceProfile.name)
        .join(GovernanceRequiredGroup, GovernanceRequiredGroup.profile_id == GovernanceProfile.id)
        .where(GovernanceRequiredGroup.org_group_id == org_group_id).order_by(GovernanceProfile.name)
    ))


def names_requiring_custom_role(db: Session, custom_role_id: uuid.UUID) -> list[str]:
    """`ManagedGroupProvider.names_requiring_custom_role`: the profiles whose required groups hold the role."""
    return list(db.scalars(
        select(GovernanceProfile.name)
        .join(GovernanceRequiredGroup, GovernanceRequiredGroup.profile_id == GovernanceProfile.id)
        .join(GovernanceRequiredGroupRole, GovernanceRequiredGroupRole.required_group_id == GovernanceRequiredGroup.id)
        .where(GovernanceRequiredGroupRole.custom_role_id == custom_role_id)
        .distinct().order_by(GovernanceProfile.name)
    ))


PROVIDER = ManagedGroupProvider(
    key=REQUIRED_GROUPS, required_groups=required_groups, has_requirements=has_requirements,
    portable_ref=portable_ref, resolve_ref=resolve_ref, names_requiring_org_group=names_requiring_org_group,
    names_requiring_custom_role=names_requiring_custom_role, reach=reach, authority_checked=grant_authority.is_required,
)


# --- the profile contributor ----------------------------------------------------------------------


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the groups it requires."""
    return dict(db.execute(
        select(GovernanceRequiredGroup.profile_id, func.count())
        .where(GovernanceRequiredGroup.profile_id.in_(profile_ids))
        .group_by(GovernanceRequiredGroup.profile_id)
    ).tuples().all())


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one entry per required group, an organisation group and a custom role by name."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return []
    custom_names = {
        str(role_id): name
        for role_id, name in db.execute(
            select(CustomRoleDefinition.id, CustomRoleDefinition.name)
            .where(CustomRoleDefinition.organization_id == profile.organization_id)
        ).tuples()
    }
    entries = []
    for item in rows_of(db, [profile_id]):
        roles = [
            {"kind": r.kind, "name": custom_names[r.key]} if r.kind == core_approval.KIND_CUSTOM else {"kind": r.kind, "key": r.key}
            for r in item.roles
            if r.kind != core_approval.KIND_CUSTOM or r.key in custom_names
        ]
        entries.append({
            "kind": KIND_REQUIRED_GROUP, "org_group": item.org_group_name, "group_name": item.row.group_name, "roles": roles,
        })
    return entries


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes the bundle's required groups into the profile; a group the profile already
    requires takes the entry's roles. An organisation group or role the organisation does not have, and an unknown entry,
    are reported and skipped."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    offered: dict[tuple[str, str], core_approval.RoleOption] = {
        (o.role.kind, o.role.key): o for o in role_options(db, profile.organization_id)
    }
    custom_by_name = {o.label: o.role.key for o in offered.values() if o.role.kind == core_approval.KIND_CUSTOM}
    for entry in rows:
        if entry.get("kind") != KIND_REQUIRED_GROUP:
            warn("A required group entry of an unknown kind was not imported.")
            continue
        name = entry.get("group_name")
        org_group_name = entry.get("org_group")
        org_group_id = None
        if org_group_name is not None:
            org_group_id = db.scalar(select(OrgGroup.id).where(
                OrgGroup.organization_id == profile.organization_id, OrgGroup.name == str(org_group_name),
            ))
            if org_group_id is None:
                warn(f"The profile {profile.name!r} requires the group {org_group_name!r}, which does not exist here; it was left out.")
                continue
        roles: list[ApproverRole] = []
        for raw in entry.get("roles") or []:
            kind = str(raw.get("kind", ""))
            key = custom_by_name.get(str(raw.get("name", ""))) if kind == core_approval.KIND_CUSTOM else str(raw.get("key", ""))
            if key is None or (kind, key) not in offered:
                warn(f"A role of a group the profile {profile.name!r} requires is not available here and was left out.")
                continue
            roles.append(offered[(kind, key)].role)
        spec = RequiredGroupSpec(org_group_id, None if name is None else str(name), tuple(roles))
        existing_query = select(GovernanceRequiredGroup).where(GovernanceRequiredGroup.profile_id == profile.id)
        existing = db.scalar(
            existing_query.where(GovernanceRequiredGroup.org_group_id == org_group_id) if org_group_id is not None
            else existing_query.where(func.lower(GovernanceRequiredGroup.group_name) == str(name or "").strip().lower())
        )
        try:
            org_group, group_name, valid = _validated(db, profile, spec, except_id=None if existing is None else existing.id)
        except HTTPException as error:
            warn(f"A group required by the profile {profile.name!r} was not imported: {error.detail}")
            continue
        if existing is None:
            existing = GovernanceRequiredGroup(profile_id=profile.id, org_group_id=org_group, group_name=group_name)
            db.add(existing)
            db.flush()
        _write_roles(db, existing, valid)


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a required group is identified by its organisation group or its project group name."""
    org_group = row.get("org_group")
    return f"org:{str(org_group).casefold()}" if org_group is not None else f"own:{str(row.get('group_name', '')).casefold()}"


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: removes the profile's required groups named by `rows` through `remove`, so each
    removal is audited as on the screen. A group the profile's approval policy still names is reported through `warn` and
    kept."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    held = {
        row_key({"org_group": item.org_group_name, "group_name": item.row.group_name}): item.row
        for item in rows_of(db, [profile_id])
    }
    actor_id = removal_actor_id()
    for entry in rows:
        row = held.get(row_key(entry))
        if row is None:
            warn("A required group was not removed: it does not exist here.")
            continue
        try:
            remove(db, profile=profile, row=row, actor_id=actor_id)
        except HTTPException as error:
            warn(f"A required group of the profile {profile.name!r} was not removed: {error.detail}")
