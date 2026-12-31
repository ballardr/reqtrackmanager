"""
Module: routers.projects.groups

Project groups (C-U-10/C-U-11): bare-group creation, listing, per-group role grant/revoke (project, module and
custom roles), deletion and membership (user/org-group/source-project) add/remove. A `ProjectGroup` can hold zero,
one or several roles at once, each independently revocable (docs/decisions.md). A group a requirement holds
(`services.managed_grants`) cannot be deleted or have its roles changed here; its members can.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, refuse_personal_access_token
from app.models.custom_role import CustomRoleDefinition, ProjectGroupCustomRoleGrant
from app.models.enums import PrincipalType, ProjectRole
from app.models.module_role import ProjectGroupModuleRole
from app.models.notification import NotificationType
from app.models.organization import OrgGroup, OrgGroupMember
from app.models.project import Project, ProjectGroup, ProjectGroupMember, ProjectGroupRole
from app.models.user import User
from app.modules.registry import (
    get_module,
    is_module_enabled_for_project,
    list_enabled_module_roles,
    run_project_group_deletion_hooks,
)
from app.routers.projects.core import _require_user_in_org
from app.schemas.group_history import GroupHistoryPageOut
from app.schemas.group_manager import (
    GroupManagerCreate,
    GroupManagerOut,
    GroupManagersOut,
    GroupManagerUpdate,
    ManagedGroupMemberOut,
)
from app.schemas.org import ModuleRoleAssign, ModuleRoleGrantOut
from app.schemas.principal import PrincipalRef, PrincipalUsageOut
from app.schemas.project import (
    GroupRoleOptionOut,
    GroupRoleOptionsOut,
    HeldCustomRoleOut,
    ProjectGroupCreate,
    ProjectGroupMemberAdd,
    ProjectGroupOut,
    ProjectGroupRoleAssign,
)
from app.services import (
    engagement,
    group_audit,
    group_history,
    group_managers,
    group_membership,
    managed_grants,
    member_role_visibility,
)
from app.services.downloads import file_response
from app.services.group_audit import GroupRef, GroupSource
from app.services.group_manager_views import managers_out, members_out
from app.services.group_membership import Member
from app.services.list_sort import natural_key, order_records
from app.services.lookups import affected_rows, present, project_or_404
from app.services.managed_grants import PROJECT_GROUP, locks_for, require_group_not_required, require_role_change_allowed
from app.services.membership_notifications import (
    actor_bypasses_project_managers,
    notify_managers_of_member_change,
)
from app.services.notifications import notify
from app.services.principals import compute_usage, prepare_group_deletion
from app.services.rbac import (
    _descendant_org_group_ids,
    _direct_project_member_ids_base,
    get_effective_project_managers,
    get_effective_project_roles,
    is_inherited_manager,
    lock_project_for_update,
    may_grant_organization_roles,
    require_project_manage,
    require_project_manage_or,
    require_project_manage_or_grant_roles,
    require_project_view_or_manage,
)

router = APIRouter(tags=["projects-groups"])


def _manages_a_group(db: Session, user: User, project: Project) -> bool:
    """Admits a manager of any group of the project to the member and manager routes (each route then checks the
    specific group)."""
    return group_managers.manages_a_project_group(db, user, project)


def _reads_groups(db: Session, user: User, project: Project) -> bool:
    """Admits whoever holds a project role, or manages a group of the project, to read a group's managers."""
    return bool(get_effective_project_roles(db, user.id, project.id)) or _manages_a_group(db, user, project)


require_group_member_change = require_project_manage_or(_manages_a_group)
require_group_reader = require_project_manage_or(_reads_groups)

#: The Role column's display name of each project role, in the order its dropdown lists them.
_ROLE_LABELS: dict[ProjectRole, str] = {
    ProjectRole.PROJECT_MANAGER: "Project manager", ProjectRole.PROJECT_ADMINISTRATOR: "Project administrator",
    ProjectRole.STAKEHOLDER: "Stakeholder", ProjectRole.MEMBER: "Member",
}


def _source_label(required: bool, added_directly: bool) -> str:
    """The Source column's text for a project group."""
    if not required:
        return "Direct"
    return "Direct and by policy" if added_directly else "By policy"


@router.post("/{project_id}/groups", response_model=ProjectGroupOut, status_code=status.HTTP_201_CREATED)
def create_project_group(
    payload: ProjectGroupCreate,
    project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Creates a bare project group with no role at all (docs/decisions.md) — a role is a separate, explicit grant added afterward via
    `POST /{project_id}/groups/{group_id}/roles`, symmetric with how
    `create_org_group` already creates an org group bare."""
    group = ProjectGroup(project_id=project.id, name=payload.name)
    db.add(group)
    db.flush()
    group_audit.record(
        db, GroupRef.of(db, group), "created", actor_id=current_user.id, source=GroupSource.MANUAL,
        after={"name": group.name}, name=group.name,
    )
    db.commit()
    db.refresh(group)
    return ProjectGroupOut(id=group.id, name=group.name, roles=[],
                            member_user_ids=[], member_org_group_ids=[], member_source_project_ids=[])


def _held_roles(
    db: Session, project_id: UUID, group_ids: list[UUID],
) -> tuple[dict[UUID, list[ModuleRoleGrantOut]], dict[UUID, list[HeldCustomRoleOut]]]:
    """The module and custom roles of the project's groups, in one read each. The roles a group's module roles also carry
    follow them (`member_role_visibility.carried_grants`)."""
    modules: dict[UUID, list[ModuleRoleGrantOut]] = {}
    customs: dict[UUID, list[HeldCustomRoleOut]] = {}
    if not group_ids:
        return modules, customs
    for group_id, module_key, role_key in db.execute(
        select(ProjectGroupModuleRole.project_group_id, ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
        .where(ProjectGroupModuleRole.project_group_id.in_(group_ids))
        .order_by(ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
    ):
        modules.setdefault(group_id, []).append(ModuleRoleGrantOut(module_key=module_key, role_key=role_key))
    if modules:
        project = project_or_404(db, project_id)
        for grants in modules.values():
            grants += member_role_visibility.carried_grants(db, project, grants)
    for group_id, role_id, name in db.execute(
        select(ProjectGroupCustomRoleGrant.project_group_id, CustomRoleDefinition.id, CustomRoleDefinition.name)
        .join(CustomRoleDefinition, CustomRoleDefinition.id == ProjectGroupCustomRoleGrant.custom_role_id)
        .where(ProjectGroupCustomRoleGrant.project_group_id.in_(group_ids))
        .order_by(CustomRoleDefinition.name)
    ):
        customs.setdefault(group_id, []).append(HeldCustomRoleOut(id=role_id, name=name))
    return modules, customs


@router.get("/{project_id}/groups", response_model=list[ProjectGroupOut])
def list_project_groups(
    project_id: UUID,
    response: Response,
    search: str | None = None,
    sort: str = Query("name", pattern="^(name|roles|source|members)$"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
):
    """Lists a project's groups, each with its resolved member and nested-org-group id lists.

    `search` (case-insensitive name substring) and `limit`/`offset` are optional, as `list_org_groups`:
    omitting `limit` returns every group unpaginated; when given, the pre-slice total is returned via
    `X-Total-Count`. `sort` is `name` (default), `roles` (the joined role names the Role column shows; a group
    with no role sorts last ascending and first descending), `source` (the Source column's text) or `members` (the
    number of user members); `order` sets the direction. Equal values are ordered by name, then id.
    """
    query = select(ProjectGroup).where(ProjectGroup.project_id == project_id)
    if search:
        query = query.where(ProjectGroup.name.ilike(f"%{search}%"))
    descending = order == "desc"
    if sort == "members":
        member_count = (
            select(func.count()).select_from(ProjectGroupMember)
            .where(ProjectGroupMember.project_group_id == ProjectGroup.id, ProjectGroupMember.user_id.is_not(None))
            .correlate(ProjectGroup).scalar_subquery()
        )
        ordering = [member_count.desc() if descending else member_count.asc(), ProjectGroup.name.asc(), ProjectGroup.id.asc()]
    else:
        ordering = [ProjectGroup.name.desc() if descending and sort == "name" else ProjectGroup.name.asc(), ProjectGroup.id.asc()]
    groups = list(db.scalars(query.order_by(*ordering)).all())
    if sort == "roles" and groups:
        held: dict[UUID, set[ProjectRole]] = {}
        for group_id, role in db.execute(  # query-order-ok: collects roles into a set per group
            select(ProjectGroupRole.project_group_id, ProjectGroupRole.role).where(
                ProjectGroupRole.project_group_id.in_([g.id for g in groups])
            )
        ).all():
            held.setdefault(group_id, set()).add(role)
        groups = order_records(
            groups, lambda g: ", ".join(_ROLE_LABELS[r] for r in _ROLE_LABELS if r in held.get(g.id, ())) or None,
            descending=descending, tie_of=lambda g: natural_key(g.name),
        )

    locks = locks_for(db, project_id)
    if sort == "source" and groups:
        direct = managed_grants.groups_added_directly(db, project_id, PROJECT_GROUP, [g.id for g in groups], locks)
        groups = order_records(
            groups, lambda g: _source_label(bool(locks.sources(PROJECT_GROUP, g.id)), g.id in direct),
            descending=descending, tie_of=lambda g: natural_key(g.name),
        )

    response.headers["X-Total-Count"] = str(len(groups))
    if limit is not None:
        groups = groups[offset:offset + limit]

    module_roles, custom_roles = _held_roles(db, project_id, [g.id for g in groups])
    manager_counts = group_managers.manager_counts(db, "project_group", [g.id for g in groups])
    direct = managed_grants.groups_added_directly(db, project_id, PROJECT_GROUP, [g.id for g in groups], locks)
    out = []
    for g in groups:
        members = db.scalars(
            select(ProjectGroupMember)
            .where(ProjectGroupMember.project_group_id == g.id)
            .order_by(ProjectGroupMember.created_at, ProjectGroupMember.id)
        ).all()
        roles = db.scalars(
            select(ProjectGroupRole.role).where(ProjectGroupRole.project_group_id == g.id).order_by(ProjectGroupRole.role)
        ).all()
        out.append(ProjectGroupOut(
            id=g.id, name=g.name, roles=list(roles),
            member_user_ids=[m.user_id for m in members if m.user_id],
            member_org_group_ids=[m.org_group_id for m in members if m.org_group_id],
            member_source_project_ids=[m.source_project_id for m in members if m.source_project_id],
            module_roles=module_roles.get(g.id, []), custom_roles=custom_roles.get(g.id, []),
            required_by=list(locks.sources(PROJECT_GROUP, g.id)), added_directly=g.id in direct,
            manager_count=manager_counts.get(g.id, 0),
        ))
    return out


def _get_group_in_project(db: Session, project_id: UUID, group_id: UUID) -> ProjectGroup:
    """Loads a project group and 404s unless it belongs to `project_id`.

    Without this check, a manager of *some* project (any project — that's
    all `require_project_manage` validates) could pass the `group_id` of a
    *different* project's "Project Managers" group and add themselves as a
    member, inheriting that project's manager role — a privilege escalation
    across the project boundary.
    """
    group = db.get(ProjectGroup, group_id)
    if group is None or group.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project group not found.")
    return group


def _member_label(
    db: Session, *, user_id: UUID | None, org_group_id: UUID | None, source_project_id: UUID | None,
) -> str:
    """Display text for a project-group member (a user, an org group, or a
    source-project roster reference), for manager notifications."""
    if user_id is not None:
        user = db.get(User, user_id)
        return user.display_name if user is not None else "a user"
    if org_group_id is not None:
        org_group = db.get(OrgGroup, org_group_id)
        return f"group {org_group.name}" if org_group is not None else "an organisation group"
    source = db.get(Project, source_project_id) if source_project_id is not None else None
    return f"the members of {source.name}" if source is not None else "a project roster"


@router.post("/{project_id}/groups/{group_id}/roles", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(refuse_personal_access_token)])
def assign_project_group_role(
    project_id: UUID, group_id: UUID, payload: ProjectGroupRoleAssign,
    project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Grants a project group one more role (docs/decisions.md). A group can hold zero, one or several roles,
    each its own independently revocable `ProjectGroupRole` row. Mirrors `assign_group_project_role`
    (`routers.projects.roles`) for a project-group target: the same 204-no-body shape, and no cross-tenant
    check is needed because a `ProjectGroup` belongs to exactly one project (`_get_group_in_project` 404s if
    `group_id` is not in `project_id`).

    Idempotent like `assign_group_project_role`/`assign_project_role`: granting an already-held role is a
    silent no-op with no audit event or commit.
    """
    group = _get_group_in_project(db, project.id, group_id)
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group_id, "project", payload.role.value)
    bypass = actor_bypasses_project_managers(db, current_user, project)
    existing = db.scalar(
        select(ProjectGroupRole).where(
            ProjectGroupRole.project_group_id == group_id, ProjectGroupRole.role == payload.role,
        )
    )
    if existing is None:
        db.add(ProjectGroupRole(project_group_id=group_id, role=payload.role))
        group_audit.record(
            db, GroupRef.of(db, group), "role_granted", actor_id=current_user.id, source=GroupSource.MANUAL,
            after={"role": payload.role.value}, role=payload.role.value,
        )
        if bypass:
            notify_managers_of_member_change(
                db, project=project, actor=current_user, verb="Added", target=f"project group {group.name}",
                role=payload.role,
            )
        db.commit()


@router.delete(
    "/{project_id}/groups/{group_id}/roles/{role}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def revoke_project_group_role(
    project_id: UUID, group_id: UUID, role: ProjectRole,
    project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revokes one role from a project group: the group-scoped C-U-08 guard site, shaped like
    `delete_project_group` (lock the project row, delete, flush, then re-check
    `get_effective_project_managers` before commit) rather than a single-user pre-check, since revoking a
    group's role can remove effective access from every member at once. As `revoke_group_project_role`'s
    guard (`routers.projects.roles`), but a `ProjectGroup`'s direct user members count towards the C-U-08
    floor via `_direct_project_managers` (unlike a nested or direct org group), so this guard matters in
    practice (see docs/decisions.md's identify/verify/remediate entry for this endpoint).
    """
    group = _get_group_in_project(db, project.id, group_id)
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group_id, "project", role.value)
    bypass = actor_bypasses_project_managers(db, current_user, project)
    if role == ProjectRole.PROJECT_MANAGER:
        lock_project_for_update(db, project.id)
    removed = db.execute(
        delete(ProjectGroupRole).where(
            ProjectGroupRole.project_group_id == group_id, ProjectGroupRole.role == role,
        )
    )
    db.flush()
    if role == ProjectRole.PROJECT_MANAGER and not get_effective_project_managers(db, project.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A project must have at least one project manager.")
    if affected_rows(removed):
        group_audit.record(
            db, GroupRef.of(db, group), "role_revoked", actor_id=current_user.id, source=GroupSource.MANUAL,
            before={"role": role.value}, role=role.value,
        )
        if bypass:
            notify_managers_of_member_change(
                db, project=project, actor=current_user, verb="Removed", target=f"project group {group.name}",
                role=role,
            )
        # Same per-member engagement cleanup as `revoke_group_project_role`: a group's role can be one of
        # several sources a member holds it through, so subscriptions/favourites are cleaned up only for
        # someone left with no remaining access.
        affected_user_ids = {
            m.user_id
            for m in db.scalars(
                select(ProjectGroupMember).where(
                    ProjectGroupMember.project_group_id == group_id, ProjectGroupMember.user_id.is_not(None),
                )
            ).all()
            if m.user_id is not None
        }
        for affected_user_id in affected_user_ids:
            if not get_effective_project_roles(db, affected_user_id, project.id):
                engagement.remove_subscriptions_and_favorites_for_projects(db, affected_user_id, [project.id])
    db.commit()


@router.get("/{project_id}/group-role-options", response_model=GroupRoleOptionsOut)
def list_group_role_options(
    project_id: UUID,
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
):
    """The module roles (of modules on for the project) and project-scoped custom roles a project group can be given,
    and whether the caller may grant custom roles (an organisation administrator or a `grant_roles` holder)."""
    project = project_or_404(db, project_id)
    options = [
        GroupRoleOptionOut(
            kind="module", key=f"{module_key}:{role.role_key}",
            label=f"{present_module_name(module_key)}: {role.name}",
        )
        for module_key, role in list_enabled_module_roles(db, project.organization_id, "project")
        if is_module_enabled_for_project(db, project.id, module_key)
    ]
    options += [
        GroupRoleOptionOut(kind="custom", key=str(role.id), label=role.name)
        for role in db.scalars(
            select(CustomRoleDefinition)
            .where(CustomRoleDefinition.organization_id == project.organization_id, CustomRoleDefinition.scope == "project")
            .order_by(CustomRoleDefinition.name)
        )
    ]
    return GroupRoleOptionsOut(options=options, may_grant_custom_roles=may_grant_organization_roles(db, current_user, project.organization_id))


def present_module_name(module_key: str) -> str:
    """The display name of a registered module (its key when it is not registered)."""
    definition = get_module(module_key)
    return definition.name if definition is not None else module_key


@router.post(
    "/{project_id}/groups/{group_id}/module-roles", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def assign_project_group_module_role(
    project_id: UUID, group_id: UUID, payload: ModuleRoleAssign,
    project: Project = Depends(require_project_manage_or_grant_roles),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Grants a project group a project-scoped module role: the group counterpart of `assign_project_module_role`.

    400 if the role is unknown, not project-scoped or its module is off for the project; 409 if the group's roles are
    set by a requirement. Safe to repeat."""
    group = _get_group_in_project(db, project.id, group_id)
    valid = any(
        module_key == payload.module_key and role.role_key == payload.role_key
        for module_key, role in list_enabled_module_roles(db, project.organization_id, "project")
    )
    if not valid or not is_module_enabled_for_project(db, project.id, payload.module_key):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This module role does not exist, is not project-scoped, or its module is not enabled for this project.",
        )
    role_key = f"{payload.module_key}:{payload.role_key}"
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group.id, "module", role_key)
    existing = db.scalar(select(ProjectGroupModuleRole.id).where(
        ProjectGroupModuleRole.project_group_id == group.id, ProjectGroupModuleRole.module_key == payload.module_key,
        ProjectGroupModuleRole.role_key == payload.role_key,
    ))
    if existing is not None:
        return
    bypass = actor_bypasses_project_managers(db, current_user, project)
    db.add(ProjectGroupModuleRole(
        project_group_id=group.id, module_key=payload.module_key, role_key=payload.role_key, granted_by=current_user.id,
    ))
    group_audit.record(
        db, GroupRef.of(db, group), "module_role_granted", actor_id=current_user.id, source=GroupSource.MANUAL,
        after={"module_key": payload.module_key, "role_key": payload.role_key},
        module_key=payload.module_key, role_key=payload.role_key,
    )
    if bypass:
        notify_managers_of_member_change(
            db, project=project, actor=current_user, verb="Added", target=f"project group {group.name}",
            detail=f"with the {payload.role_key} role",
        )
    db.commit()


@router.delete(
    "/{project_id}/groups/{group_id}/module-roles/{module_key}/{role_key}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def revoke_project_group_module_role(
    project_id: UUID, group_id: UUID, module_key: str, role_key: str,
    project: Project = Depends(require_project_manage_or_grant_roles),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revokes a module role from a project group. No-op if it does not hold it; 409 if a requirement sets its roles."""
    group = _get_group_in_project(db, project.id, group_id)
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group.id, "module", f"{module_key}:{role_key}")
    bypass = actor_bypasses_project_managers(db, current_user, project)
    removed = db.execute(delete(ProjectGroupModuleRole).where(
        ProjectGroupModuleRole.project_group_id == group.id, ProjectGroupModuleRole.module_key == module_key,
        ProjectGroupModuleRole.role_key == role_key,
    ))
    if affected_rows(removed):
        group_audit.record(
            db, GroupRef.of(db, group), "module_role_revoked", actor_id=current_user.id, source=GroupSource.MANUAL,
            before={"module_key": module_key, "role_key": role_key}, module_key=module_key, role_key=role_key,
        )
        if bypass:
            notify_managers_of_member_change(
                db, project=project, actor=current_user, verb="Removed", target=f"project group {group.name}",
                detail=f"from the {role_key} role",
            )
    db.commit()


def _project_custom_role(db: Session, project: Project, role_id: UUID) -> CustomRoleDefinition:
    """A project-scoped custom role of the project's organisation, or 404."""
    role = db.get(CustomRoleDefinition, role_id)
    if role is None or role.organization_id != project.organization_id or role.scope != "project":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Custom role not found.")
    return role


def _require_custom_role_grant(db: Session, user: User, project: Project) -> None:
    if not may_grant_organization_roles(db, user, project.organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organisation permissions.")


@router.post(
    "/{project_id}/groups/{group_id}/custom-roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def assign_project_group_custom_role(
    project_id: UUID, group_id: UUID, role_id: UUID,
    project: Project = Depends(require_project_manage_or_grant_roles),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Grants a project group a project-scoped custom role. Needs the right a custom role grant to a person needs (an
    organisation administrator or a `grant_roles` holder) as well as the project gate. Safe to repeat."""
    _require_custom_role_grant(db, current_user, project)
    group = _get_group_in_project(db, project.id, group_id)
    role = _project_custom_role(db, project, role_id)
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group.id, "custom", str(role.id))
    existing = db.scalar(select(ProjectGroupCustomRoleGrant.id).where(
        ProjectGroupCustomRoleGrant.project_group_id == group.id, ProjectGroupCustomRoleGrant.custom_role_id == role.id,
    ))
    if existing is not None:
        return
    bypass = actor_bypasses_project_managers(db, current_user, project)
    db.add(ProjectGroupCustomRoleGrant(project_group_id=group.id, custom_role_id=role.id, granted_by=current_user.id))
    group_audit.record(
        db, GroupRef.of(db, group), "custom_role_granted", actor_id=current_user.id, source=GroupSource.MANUAL,
        after={"custom_role_id": str(role.id)}, custom_role_id=str(role.id), custom_role_name=role.name,
    )
    if bypass:
        notify_managers_of_member_change(
            db, project=project, actor=current_user, verb="Added", target=f"project group {group.name}",
            detail=f"with the {role.name} role",
        )
    db.commit()


@router.delete(
    "/{project_id}/groups/{group_id}/custom-roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def revoke_project_group_custom_role(
    project_id: UUID, group_id: UUID, role_id: UUID,
    project: Project = Depends(require_project_manage_or_grant_roles),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revokes a custom role from a project group, under the same gate as granting it. No-op if it does not hold it."""
    _require_custom_role_grant(db, current_user, project)
    group = _get_group_in_project(db, project.id, group_id)
    role = _project_custom_role(db, project, role_id)
    require_role_change_allowed(db, project.id, PROJECT_GROUP, group.id, "custom", str(role.id))
    bypass = actor_bypasses_project_managers(db, current_user, project)
    removed = db.execute(delete(ProjectGroupCustomRoleGrant).where(
        ProjectGroupCustomRoleGrant.project_group_id == group.id, ProjectGroupCustomRoleGrant.custom_role_id == role.id,
    ))
    if affected_rows(removed):
        group_audit.record(
            db, GroupRef.of(db, group), "custom_role_revoked", actor_id=current_user.id, source=GroupSource.MANUAL,
            before={"custom_role_id": str(role.id)}, custom_role_id=str(role.id), custom_role_name=role.name,
        )
        if bypass:
            notify_managers_of_member_change(
                db, project=project, actor=current_user, verb="Removed", target=f"project group {group.name}",
                detail=f"from the {role.name} role",
            )
    db.commit()


@router.get("/{project_id}/groups/{group_id}/usage", response_model=PrincipalUsageOut)
def read_project_group_usage(
    project_id: UUID, group_id: UUID,
    project: Project = Depends(require_project_manage),
    db: Session = Depends(get_db),
):
    """What still names this project group as an owner/assignee
    (`services.principals.compute_usage`) — shown by the delete dialog.

    Raises:
        HTTPException: 404 if the group isn't in this project.
    """
    _get_group_in_project(db, project.id, group_id)
    return compute_usage(db, PrincipalRef(type=PrincipalType.PROJECT_GROUP, id=group_id))


@router.delete("/{project_id}/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_group(
    project_id: UUID, group_id: UUID,
    replacement_type: PrincipalType | None = Query(None),
    replacement_id: UUID | None = Query(None),
    clear_optional: bool = Query(False),
    project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deletes a project group entirely; its `ProjectGroupMember` rows go with it via `ondelete="CASCADE"`.
    No group is specially protected from deletion; the C-U-08 guard below applies identically to every group.

    Same C-U-08 guard as `assign_project_group_role`/`revoke_project_group_role`, shaped for a whole-group
    removal: if this group holds a `PROJECT_MANAGER` grant (checked against `ProjectGroupRole`), the project
    row is locked first, then the group (and every membership/role under it) is deleted and flushed, then
    `get_effective_project_managers` is re-checked before commit. The check runs after the delete is flushed
    because a whole-group delete removes every membership at once, so a pre-check would have to reproduce
    "what would managers look like without this group".

    Records that name the group as an owner/assignee (`services.principals`) block the delete (409) unless
    `replacement_type`/`replacement_id` names a user, org group or project group of this project to take over
    every one of them, or `clear_optional` empties the optional fields (a mandatory field always needs a
    replacement).
    """
    group = _get_group_in_project(db, project.id, group_id)
    require_group_not_required(db, project.id, group.id)
    if (block_message := run_project_group_deletion_hooks(db, group.id)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, block_message)
    if (replacement_type is None) != (replacement_id is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "replacement_type and replacement_id go together.")
    handed_over = prepare_group_deletion(
        db, PrincipalRef(type=PrincipalType.PROJECT_GROUP, id=group_id), organization_id=project.organization_id,
        project_id=project.id, actor_id=current_user.id, clear_optional=clear_optional,
        replacement=PrincipalRef(type=replacement_type, id=replacement_id) if replacement_type and replacement_id else None,
    )
    bypass = actor_bypasses_project_managers(db, current_user, project)

    group_roles = list(
        db.scalars(
            select(ProjectGroupRole.role).where(ProjectGroupRole.project_group_id == group_id).order_by(ProjectGroupRole.role)
        ).all()
    )
    is_manager_group = ProjectRole.PROJECT_MANAGER in group_roles
    if is_manager_group:
        lock_project_for_update(db, project.id)

    group_membership.delete_group(
        db, group, actor_id=current_user.id, source=GroupSource.MANUAL, name=group.name,
        roles=[r.value for r in group_roles],
        records_reassigned=handed_over.reassigned, records_cleared=handed_over.cleared,
    )
    db.flush()
    if is_manager_group and not get_effective_project_managers(db, project.id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A project must have at least one project manager.")
    if bypass:
        notify_managers_of_member_change(
            db, project=project, actor=current_user, verb="Deleted", target=f"project group {group.name}",
        )
    db.commit()


@router.post("/{project_id}/groups/{group_id}/members", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(refuse_personal_access_token)])
def add_project_group_member(
    project_id: UUID, group_id: UUID, payload: ProjectGroupMemberAdd,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Adds a user, an organisation group or another project's roster to a project group. Open to whoever manages
    the project and to a manager of this group (`services.group_managers`); a manager who does not manage the
    project may add users and organisation groups only, never a project roster (403)."""
    target_count = sum(x is not None for x in (payload.user_id, payload.org_group_id, payload.source_project_id))
    if target_count != 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide exactly one of user_id, org_group_id, source_project_id.")
    group = _get_group_in_project(db, project.id, group_id)
    rights = group_managers.require_member_rights(
        db, current_user, group_managers.load_project_group(db, project, group_id),
    )
    if payload.source_project_id is not None and not rights.administrator:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only whoever manages the project may add a project roster.")
    bypass = actor_bypasses_project_managers(db, current_user, project)
    if payload.user_id is not None:
        # C-U-02: "All Project users, must be an organisation user."
        _require_user_in_org(db, payload.user_id, project.organization_id)
    if payload.org_group_id is not None:
        # Nesting an org group from a *different* organisation would let its
        # members inherit this project's role, crossing the tenant boundary
        # (organisations are the tenant boundary per C-U-02).
        org_group = db.get(OrgGroup, payload.org_group_id)
        if org_group is None or org_group.organization_id != project.organization_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "org_group_id must belong to the project's organisation.")
    if payload.source_project_id is not None:
        # Same cross-tenant boundary as org_group_id above, plus a self-reference guard (a project
        # referencing its own roster is meaningless and would recurse if the non-recursive one-hop guarantee
        # changed); see `models.project.ProjectGroupMember.source_project_id`.
        if payload.source_project_id == project.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "source_project_id must not be this project itself.")
        source_project = db.get(Project, payload.source_project_id)
        if source_project is None or source_project.organization_id != project.organization_id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "source_project_id must belong to the project's organisation."
            )
    if payload.user_id is not None:
        added = Member("user", payload.user_id)
    elif payload.org_group_id is not None:
        added = Member("org_group", payload.org_group_id)
    else:
        assert payload.source_project_id is not None
        added = Member("source_project", payload.source_project_id)
    group_membership.add_member(db, group, added, actor_id=current_user.id, source=GroupSource.MANUAL)
    if payload.user_id is not None:
        added_user = db.get(User, payload.user_id)
        if added_user is not None:
            notify(
                db, added_user, notification_type=NotificationType.PROJECT_JOINED,
                title=f"You were added to {project.name}",
                body=f"You were added to the '{group.name}' group.",
                project_id=project.id, actor_id=current_user.id,
            )
    if bypass:
        notify_managers_of_member_change(
            db, project=project, actor=current_user, verb="Added",
            target=_member_label(
                db, user_id=payload.user_id, org_group_id=payload.org_group_id,
                source_project_id=payload.source_project_id,
            ),
            detail=f"to project group {group.name}",
        )
    db.commit()


@router.delete(
    "/{project_id}/groups/{group_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def remove_project_group_member(
    project_id: UUID, group_id: UUID, member_id: UUID,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Removes a member (user or nested org group) from a project group. Open to whoever manages the project and to
    a manager of this group; a manager who does not manage the project cannot remove a project roster (403).

    Blocks the removal if `group` holds a `PROJECT_MANAGER` grant (checked against `ProjectGroupRole`) and
    `member_id` is the project's only manager (C-U-08), as the guard `revoke_project_role`
    (`routers.projects.roles`) applies to direct role revocation. Same `is_inherited_manager` exception:
    removal is safe if `member_id` would remain a manager via forward inheritance alone. `member_id` may be a
    user id, an org-group id or a source-project id; `is_inherited_manager` applies only to a real user, so
    a group or project-reference removal always falls through to the block.
    """
    group = _get_group_in_project(db, project.id, group_id)
    rights = group_managers.require_member_rights(
        db, current_user, group_managers.load_project_group(db, project, group_id),
    )
    bypass = actor_bypasses_project_managers(db, current_user, project)
    group_is_manager = db.scalar(
        select(ProjectGroupRole).where(
            ProjectGroupRole.project_group_id == group_id, ProjectGroupRole.role == ProjectRole.PROJECT_MANAGER,
        )
    ) is not None
    if group_is_manager:
        lock_project_for_update(db, project.id)
        managers = get_effective_project_managers(db, project.id)
        if managers == {member_id} and not is_inherited_manager(db, member_id, project.id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A project must have at least one project manager.")
    removed_member = db.scalar(
        select(ProjectGroupMember).where(
            ProjectGroupMember.project_group_id == group_id,
            (ProjectGroupMember.user_id == member_id)
            | (ProjectGroupMember.org_group_id == member_id)
            | (ProjectGroupMember.source_project_id == member_id),
        )
    )
    if removed_member is not None and removed_member.source_project_id is not None and not rights.administrator:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only whoever manages the project may remove a project roster.")
    if removed_member is not None:
        removed = (
            Member("user", removed_member.user_id) if removed_member.user_id is not None
            else Member("org_group", removed_member.org_group_id) if removed_member.org_group_id is not None
            else Member("source_project", member_id)
        )
        group_membership.remove_member(db, group, removed, actor_id=current_user.id, source=GroupSource.MANUAL)
    if bypass and removed_member is not None:
        notify_managers_of_member_change(
            db, project=project, actor=current_user, verb="Removed",
            target=_member_label(
                db, user_id=removed_member.user_id, org_group_id=removed_member.org_group_id,
                source_project_id=removed_member.source_project_id,
            ),
            detail=f"from project group {group.name}",
        )
    # Resolve the real user(s) this removal can affect. `member_id` may be a user id, an org-group id or a
    # source-project id (see the docstring), and only a user id can be checked directly against
    # `get_effective_project_roles`; for the other kinds each kind's real member set is resolved first, as
    # `revoke_group_project_role` does for its group-level cleanup, so the former members' subscriptions and
    # favourites are cleaned up.
    if removed_member is None:
        affected_user_ids: set[UUID] = set()
    elif removed_member.user_id is not None:
        affected_user_ids = {removed_member.user_id}
    elif removed_member.org_group_id is not None:
        affected_user_ids = set(
            present(db.scalars(
                select(OrgGroupMember.user_id).where(
                    OrgGroupMember.org_group_id.in_(
                        {removed_member.org_group_id} | _descendant_org_group_ids(db, {removed_member.org_group_id})
                    ),
                    OrgGroupMember.user_id.is_not(None),
                )
            ).all())  # query-order-ok: collected into a set
        )
    else:
        affected_user_ids = (
            _direct_project_member_ids_base(db, removed_member.source_project_id)
            if removed_member.source_project_id is not None else set()
        )
    # A group can grant a role alongside other direct/group roles a user holds on the project, so
    # subscriptions/favourites are cleaned up only for someone this removal left with no remaining access.
    for affected_user_id in affected_user_ids:
        if not get_effective_project_roles(db, affected_user_id, project.id):
            engagement.remove_subscriptions_and_favorites_for_projects(db, affected_user_id, [project.id])
    db.commit()


@router.get("/{project_id}/groups/{group_id}/members", response_model=list[ManagedGroupMemberOut])
def list_project_group_members(
    project_id: UUID, group_id: UUID,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """A project group's direct members (users, nested organisation groups and project rosters) with their names, for
    whoever manages the project or the group.

    Raises:
        HTTPException: 404 if the group isn't in this project; 403 for a caller who may not change its members.
    """
    return members_out(db, group_managers.load_project_group(db, project, group_id), current_user)


@router.get("/{project_id}/groups/{group_id}/managers", response_model=GroupManagersOut)
def list_project_group_managers(
    project_id: UUID, group_id: UUID,
    project: Project = Depends(require_group_reader),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """A project group's managers, what the caller may do to it, and (for whoever manages the project or the group)
    the access it grants."""
    return managers_out(db, group_managers.load_project_group(db, project, group_id), current_user)


@router.post(
    "/{project_id}/groups/{group_id}/managers", response_model=GroupManagerOut, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(refuse_personal_access_token)],
)
def add_project_group_manager(
    project_id: UUID, group_id: UUID, payload: GroupManagerCreate,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Names a user, an organisation group or a group of this project as a manager, or changes an existing entry's
    right to appoint. Needs the right to appoint managers (whoever manages the project, or a manager who holds it).

    Raises:
        HTTPException: 404 if the group isn't in this project; 403 without the right to appoint; 400 for a principal
            of another organisation or project; 409 for a deactivated account.
    """
    managed = group_managers.load_project_group(db, project, group_id)
    entry = group_managers.add_manager(db, managed, current_user, payload.principal, payload.may_appoint)
    db.commit()
    return next(m for m in managers_out(db, managed, current_user).managers if m.id == entry.id)


@router.patch(
    "/{project_id}/groups/{group_id}/managers/{manager_id}", response_model=GroupManagerOut,
    dependencies=[Depends(refuse_personal_access_token)],
)
def update_project_group_manager(
    project_id: UUID, group_id: UUID, manager_id: UUID, payload: GroupManagerUpdate,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sets whether a manager may appoint managers. Needs the right to appoint managers."""
    managed = group_managers.load_project_group(db, project, group_id)
    entry = group_managers.change_manager(db, managed, current_user, manager_id, payload.may_appoint)
    db.commit()
    return next(m for m in managers_out(db, managed, current_user).managers if m.id == entry.id)


@router.delete(
    "/{project_id}/groups/{group_id}/managers/{manager_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def remove_project_group_manager(
    project_id: UUID, group_id: UUID, manager_id: UUID,
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Removes a manager. Needs the right to appoint managers, except that a manager may always remove themselves."""
    managed = group_managers.load_project_group(db, project, group_id)
    group_managers.remove_manager(db, managed, current_user, manager_id)
    db.commit()


@router.get("/{project_id}/groups/{group_id}/history", response_model=GroupHistoryPageOut)
def get_project_group_history(
    project_id: UUID, group_id: UUID,
    since: datetime | None = Query(None, description="Only changes at or after this UTC instant."),
    until: datetime | None = Query(None, description="Only changes at or before this UTC instant."),
    category: list[str] = Query([], description="Only these kinds: `membership`, `managers`, `roles` or `settings`."),
    person: list[UUID] = Query([], description="Only changes made by, or naming, these people (user ids)."),
    order: Literal["asc", "desc"] = Query("desc", description="`desc` (the default, newest first) or `asc`."),
    limit: int = Query(30, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The recorded changes to one project group, filtered and paged. Read by whoever manages the project and by a
    manager of the group.

    Raises:
        HTTPException: 404 if the group isn't in this project; 403 for anyone who neither manages the project nor the
            group; 422 an unknown kind.
    """
    managed = group_managers.load_project_group(db, project, group_id)
    group_managers.require_member_rights(db, current_user, managed)
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    entries, total = group_history.page(
        db, group_history.HistoryScope(project.organization_id, "project_group", group_id), flt, limit=limit,
        offset=offset, descending=order == "desc",
    )
    return GroupHistoryPageOut(entries=entries, total=total)


@router.get("/{project_id}/groups/{group_id}/history/export", responses={200: {"content": {"text/csv": {}}}})
def export_project_group_history(
    project_id: UUID, group_id: UUID,
    since: datetime | None = Query(None, description="Only changes at or after this UTC instant."),
    until: datetime | None = Query(None, description="Only changes at or before this UTC instant."),
    category: list[str] = Query([], description="Only these kinds: `membership`, `managers`, `roles` or `settings`."),
    person: list[UUID] = Query([], description="Only changes made by, or naming, these people (user ids)."),
    order: Literal["asc", "desc"] = Query("desc", description="`desc` (the default, newest first) or `asc`."),
    project: Project = Depends(require_group_member_change),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """One project group's filtered history as CSV, under the same rights as reading it. One audit event records the
    export with counts and filter names.

    Raises:
        HTTPException: as `get_project_group_history`; 413 more entries than one file holds.
    """
    managed = group_managers.load_project_group(db, project, group_id)
    group_managers.require_member_rights(db, current_user, managed)
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    content = group_history.export_csv(
        db, current_user, group_history.HistoryScope(project.organization_id, "project_group", group_id), flt,
        filter_keys=[
            name for name, given in (
                ("since", since), ("until", until), ("category", category or None), ("person", person or None),
            ) if given
        ],
        descending=order == "desc",
    )
    return file_response(content, "group-history", "csv")
