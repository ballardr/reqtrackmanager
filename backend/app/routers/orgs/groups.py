"""
Module: routers.orgs.groups

Organisation groups (C-U-08, C-U-12): create/list/update (IdP-sync target and granted-role configuration),
delete, and member/nested-group add/remove.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token
from app.models.enums import OrgRole, PrincipalType
from app.models.organization import OrgGroup, OrgGroupMember
from app.models.user import User
from app.modules.registry import run_org_group_deletion_hooks, run_org_group_member_removal_hooks
from app.schemas.group_manager import (
    GroupManagerCreate,
    GroupManagerOut,
    GroupManagersOut,
    GroupManagerUpdate,
    ManagedGroupMemberOut,
    ManagedGroupMemberOut,
    ManagedGroupOut,
)
from app.schemas.org import DuplicateGroupNameOut, OrgGroupCreate, OrgGroupMemberAdd, OrgGroupOut, OrgGroupUpdate
from app.schemas.principal import PrincipalRef, PrincipalUsageOut
from app.services import group_audit, group_managers, group_membership, org_group_names
from app.services.group_audit import GroupRef, GroupSource
from app.services.group_manager_views import managed_groups_out, managers_out, members_out
from app.services.group_membership import Member
from app.services.lookups import present
from app.services.managed_grants import requirements_naming_org_group
from app.services.org_membership import assert_account_active
from app.services.principals import compute_usage, prepare_group_deletion
from app.services.rbac import (
    get_effective_org_roles,
    require_org_role,
    would_create_org_group_cycle,
)

router = APIRouter(tags=["organizations-groups"])


@router.post("/{organization_id}/groups", response_model=OrgGroupOut, status_code=status.HTTP_201_CREATED)
def create_org_group(
    organization_id: UUID,
    payload: OrgGroupCreate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Creates an organisation group (C-U-08), optionally marking it as
    IdP-synced from creation (`payload.idp_synced_group_name`) and/or
    granting an org role to anyone synced into it."""
    org_group_names.require_unique_name(db, organization_id, payload.name)
    if payload.idp_synced_group_name:
        _require_idp_synced_name_available(db, organization_id, payload.idp_synced_group_name)
    _require_granted_role_has_sync_target(payload.granted_org_role, payload.idp_synced_group_name)
    group = OrgGroup(
        organization_id=organization_id, name=payload.name, idp_synced_group_name=payload.idp_synced_group_name,
        granted_org_role=payload.granted_org_role,
    )
    db.add(group)
    db.flush()
    group_audit.record(
        db, GroupRef.of(db, group), "created", actor_id=current_user.id, source=GroupSource.MANUAL,
        after={
            "name": group.name, "idp_synced_group_name": group.idp_synced_group_name,
            "granted_org_role": group.granted_org_role.value if group.granted_org_role else None,
        },
    )
    db.commit()
    return OrgGroupOut(
        id=group.id, name=group.name, member_user_ids=[], member_org_group_ids=[],
        idp_synced_group_name=group.idp_synced_group_name, granted_org_role=group.granted_org_role,
    )


@router.get("/{organization_id}/groups/duplicate-names", response_model=list[DuplicateGroupNameOut])
def list_duplicate_group_names(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Groups that share a name (created before names had to be unique): listed for the administrator, never renamed."""
    return [DuplicateGroupNameOut(name=name, group_ids=ids) for name, ids in org_group_names.duplicate_names(db, organization_id)]


@router.get("/{organization_id}/groups", response_model=list[OrgGroupOut])
def list_org_groups(
    organization_id: UUID,
    response: Response,
    search: str | None = None,
    sort: str = Query("name", pattern="^(name|members)$"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Lists an organisation's groups, each with its resolved member and nested-group id lists.

    `search` (case-insensitive name substring) and `limit`/`offset` are optional, as in `list_org_users`:
    omitting `limit` returns every group unpaginated (Project Admin's org-group nesting picker relies on
    this); when given, the pre-slice total is returned via `X-Total-Count`.

    `sort` is `name` (default) or `members` (the number of user members the Members column shows); `order`
    (`asc` default, or `desc`) sets the direction. Equal values are ordered by name, then id, so pages never
    repeat or skip a group. They are server parameters because sorting only the loaded page would misrepresent
    the full-list order.

    `granted_org_role` is masked to `None` for a non-admin caller: the endpoint is open to any org member
    (a `MEMBER`/`PROJECT_CREATOR` needs group names and ids for the nesting picker), but which group
    auto-grants which `OrgRole` via SSO sync is privilege configuration that stays behind the
    `ORG_ADMIN`-only `GET .../advanced-settings` and must not become member-readable.
    """
    is_admin = OrgRole.ORG_ADMIN in get_effective_org_roles(db, current_user.id, organization_id)
    query = select(OrgGroup).where(OrgGroup.organization_id == organization_id)
    if search:
        query = query.where(OrgGroup.name.ilike(f"%{search}%"))
    descending = order == "desc"
    name_order = OrgGroup.name.desc() if descending else OrgGroup.name.asc()
    if sort == "members":
        member_count = (
            select(func.count()).select_from(OrgGroupMember)
            .where(OrgGroupMember.org_group_id == OrgGroup.id, OrgGroupMember.user_id.is_not(None))
            .correlate(OrgGroup).scalar_subquery()
        )
        ordering = [member_count.desc() if descending else member_count.asc(), OrgGroup.name.asc(), OrgGroup.id.asc()]
    else:
        ordering = [name_order, OrgGroup.id.asc()]
    groups = db.scalars(query.order_by(*ordering)).all()

    response.headers["X-Total-Count"] = str(len(groups))
    if limit is not None:
        groups = groups[offset:offset + limit]

    out = []
    manager_counts = group_managers.manager_counts(db, "org_group", [g.id for g in groups])
    for g in groups:
        member_ids = present(db.scalars(
            select(OrgGroupMember.user_id)
            .where(OrgGroupMember.org_group_id == g.id, OrgGroupMember.user_id.is_not(None))
            .order_by(OrgGroupMember.created_at, OrgGroupMember.id)
        ).all())
        nested_group_ids = present(db.scalars(
            select(OrgGroupMember.member_org_group_id)
            .where(OrgGroupMember.org_group_id == g.id, OrgGroupMember.member_org_group_id.is_not(None))
            .order_by(OrgGroupMember.created_at, OrgGroupMember.id)
        ).all())
        out.append(
            OrgGroupOut(
                id=g.id, name=g.name, member_user_ids=list(member_ids), member_org_group_ids=list(nested_group_ids),
                idp_synced_group_name=g.idp_synced_group_name,
                granted_org_role=g.granted_org_role if is_admin else None,
                manager_count=manager_counts.get(g.id, 0),
            )
        )
    return out


def _require_granted_role_has_sync_target(granted_org_role, idp_synced_group_name: str | None) -> None:
    """Rejects with 400 if `granted_org_role` is set without a resolved
    `idp_synced_group_name` — granting a role via SSO group membership is
    meaningless without an IdP claim to trigger it on (`OrgGroup.
    granted_org_role`'s model docstring). `idp_synced_group_name` is passed
    already resolved (payload value if provided, otherwise the group's
    existing one) so this same check works for both create and update."""
    if granted_org_role is not None and not idp_synced_group_name:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "granted_org_role requires idp_synced_group_name to also be set — a role can only be granted via a "
            "matching IdP group claim.",
        )


def _require_idp_synced_name_available(db: Session, organization_id: UUID, name: str, *, exclude_group_id: UUID | None = None) -> None:
    """Rejects with 400 if another `OrgGroup` in this org already claims
    `name` as its IdP-sync target — enforced here (in addition to the
    partial unique index, the real guarantee under concurrent writes) so a
    routine admin mistake gets a clear error instead of a raw
    `IntegrityError`."""
    conflict_query = select(OrgGroup).where(
        OrgGroup.organization_id == organization_id, OrgGroup.idp_synced_group_name == name
    )
    if exclude_group_id is not None:
        conflict_query = conflict_query.where(OrgGroup.id != exclude_group_id)
    if db.scalar(conflict_query) is not None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Another group is already synced from IdP group '{name}'."
        )


@router.patch("/{organization_id}/groups/{group_id}", response_model=OrgGroupOut)
def update_org_group(
    organization_id: UUID,
    group_id: UUID,
    payload: OrgGroupUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Sets or clears an org group's IdP-sync target
    (`OrgGroup.idp_synced_group_name`) and the org role it grants
 — the
    only mutable fields an org group has today (no rename endpoint exists
    for this or `ProjectGroup`). Both are always set wholesale from the
    payload (not merged), matching this endpoint's existing "set or clear"
    semantics for `idp_synced_group_name` from before `granted_org_role`
    existed.
    """
    group = _get_org_group_in_org(db, organization_id, group_id)
    if payload.idp_synced_group_name:
        _require_idp_synced_name_available(db, organization_id, payload.idp_synced_group_name, exclude_group_id=group_id)
    _require_granted_role_has_sync_target(payload.granted_org_role, payload.idp_synced_group_name)
    before = {
        "idp_synced_group_name": group.idp_synced_group_name,
        "granted_org_role": group.granted_org_role.value if group.granted_org_role else None,
    }
    group.idp_synced_group_name = payload.idp_synced_group_name
    group.granted_org_role = payload.granted_org_role
    after = {
        "idp_synced_group_name": payload.idp_synced_group_name,
        "granted_org_role": payload.granted_org_role.value if payload.granted_org_role else None,
    }
    if before != after:
        group_audit.record(
            db, GroupRef.of(db, group), "idp_sync_updated", actor_id=current_user.id, source=GroupSource.MANUAL,
            before=before, after=after, **after,
        )
    db.commit()
    db.refresh(group)
    member_ids = present(db.scalars(
        select(OrgGroupMember.user_id)
        .where(OrgGroupMember.org_group_id == group.id, OrgGroupMember.user_id.is_not(None))
        .order_by(OrgGroupMember.created_at, OrgGroupMember.id)
    ).all())
    nested_group_ids = present(db.scalars(
        select(OrgGroupMember.member_org_group_id)
        .where(OrgGroupMember.org_group_id == group.id, OrgGroupMember.member_org_group_id.is_not(None))
        .order_by(OrgGroupMember.created_at, OrgGroupMember.id)
    ).all())
    return OrgGroupOut(
        id=group.id, name=group.name, member_user_ids=list(member_ids), member_org_group_ids=list(nested_group_ids),
        idp_synced_group_name=group.idp_synced_group_name, granted_org_role=group.granted_org_role,
        manager_count=group_managers.manager_counts(db, "org_group", [group.id]).get(group.id, 0),
    )


@router.get("/{organization_id}/groups/{group_id}/usage", response_model=PrincipalUsageOut)
def read_org_group_usage(
    organization_id: UUID,
    group_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """What still names this group as an owner/assignee (`services.principals.compute_usage`) — the
    facts the delete dialog shows before offering a replacement.

    Raises:
        HTTPException: 404 if the group isn't in this organisation.
    """
    _get_org_group_in_org(db, organization_id, group_id)
    return compute_usage(db, PrincipalRef(type=PrincipalType.ORG_GROUP, id=group_id))


@router.delete("/{organization_id}/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_org_group(
    organization_id: UUID,
    group_id: UUID,
    replacement_type: PrincipalType | None = Query(None),
    replacement_id: UUID | None = Query(None),
    clear_optional: bool = Query(False),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Deletes an org group. Its memberships, nested-group links and every role it held (org-group project
    roles, project-group memberships, module and custom role grants) go with it via `ondelete="CASCADE"`;
    members keep any access they hold another way.

    Guard: 409 while a requirement names the group (`services.managed_grants`), and every registered module may block
    it (`run_org_group_deletion_hooks`, e.g. Compliance's fallback
    compliance-managers group). No project-manager (C-U-08) or last-org-admin check is needed: both floors
    count only direct grants and a project group's direct user members, never anything an org group carries
    (`rbac._direct_project_managers`).

    Records that name the group as an owner/assignee (`services.principals`) block the delete (409) unless
    `replacement_type`/`replacement_id` names a user or org group to take over every one, or `clear_optional`
    empties the optional fields (a mandatory field always needs a replacement).

    Raises:
        HTTPException: 404 if the group isn't in this organisation; 400 if a module blocks it or the
            replacement is invalid; 409 if a requirement or records still name it.
    """
    group = _get_org_group_in_org(db, organization_id, group_id)
    required_by = requirements_naming_org_group(db, group_id)
    if required_by:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This group is required by {', '.join(required_by)}. Remove the requirement there first.",
        )
    block_message = run_org_group_deletion_hooks(db, group_id)
    if block_message is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, block_message)
    if (replacement_type is None) != (replacement_id is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "replacement_type and replacement_id go together.")
    handed_over = prepare_group_deletion(
        db, PrincipalRef(type=PrincipalType.ORG_GROUP, id=group_id), organization_id=organization_id,
        project_id=None, actor_id=current_user.id, clear_optional=clear_optional,
        replacement=PrincipalRef(type=replacement_type, id=replacement_id) if replacement_type and replacement_id else None,
    )

    group_membership.delete_group(
        db, group, actor_id=current_user.id, source=GroupSource.MANUAL, name=group.name,
        records_reassigned=handed_over.reassigned, records_cleared=handed_over.cleared,
        granted_org_role=group.granted_org_role.value if group.granted_org_role else None,
    )
    db.commit()


def _get_org_group_in_org(db: Session, organization_id: UUID, group_id: UUID) -> OrgGroup:
    """Loads an org group and 404s unless it belongs to `organization_id`.

    Without this check, an org_admin of organization A — validated only
    against the `organization_id` path param — could add/remove members of
    an org group belonging to a *different* organisation by supplying its
    id, a cross-tenant IDOR.
    """
    group = db.get(OrgGroup, group_id)
    if group is None or group.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation group not found.")
    return group


@router.post(
    "/{organization_id}/groups/{group_id}/members", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def add_org_group_member(
    organization_id: UUID,
    group_id: UUID,
    payload: OrgGroupMemberAdd,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Adds a member to an organisation group: a user or another org group nested inside it (exactly one of
    `payload.user_id`/`payload.member_org_group_id`, as `add_project_group_member`). Open to an organisation
    administrator and to a manager of the group (`services.group_managers`); a group whose people come from a
    directory refuses a manual user member (409).

    A user member must hold a role in this organisation (C-U-02, as `add_project_group_member` enforces via
    `_require_user_in_org`). `get_effective_project_roles` resolves project access through org groups nested in
    project groups from `OrgGroupMember` rows alone (it checks the group's org, never the member's), so an
    arbitrary user id added here would gain full project access when the group is nested into any project
    group: a cross-tenant privilege escalation.
    """
    if not payload.user_id and not payload.member_org_group_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide user_id or member_org_group_id.")
    managed = group_managers.load_org_group(db, organization_id, group_id)
    group_managers.require_member_rights(db, current_user, managed)

    if payload.user_id is not None:
        group_managers.refuse_synced_user_change(managed)
        if not get_effective_org_roles(db, payload.user_id, organization_id):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "The user must be a member of this organisation first."
            )
        assert_account_active(db, payload.user_id)
        group_membership.add_member(
            db, managed.group, Member("user", payload.user_id), actor_id=current_user.id, source=GroupSource.MANUAL,
        )
        db.commit()
    else:
        # Nesting a group of a different organisation would let its members inherit membership here across
        # the tenant boundary (as `add_project_group_member`'s org_group_id branch, one level up).
        if payload.member_org_group_id is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide user_id or member_org_group_id.")
        child_group = _get_org_group_in_org(db, organization_id, payload.member_org_group_id)
        if child_group.id == group_id or would_create_org_group_cycle(db, group_id, child_group.id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This would create a cycle of nested groups.")
        group_membership.add_member(
            db, managed.group, Member("org_group", child_group.id), actor_id=current_user.id, source=GroupSource.MANUAL,
        )
        db.commit()


@router.delete(
    "/{organization_id}/groups/{group_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def remove_org_group_member(
    organization_id: UUID,
    group_id: UUID,
    member_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Removes a member from an organisation group; `member_id` is matched against a user member or a
    nested-group member (the generic-id convention of `remove_project_group_member`). Open to an organisation
    administrator and to a manager of the group; a user member of a directory-synced group is refused (409).

    For a genuine user member (never a nested-group member: a module-owned floor concerns real people, not
    group structure), every registered module may block the removal via `run_org_group_member_removal_hooks`
    (e.g. Compliance's check that the group is a standard's last fallback compliance-manager coverage), so
    core asks without importing any module's models."""
    managed = group_managers.load_org_group(db, organization_id, group_id)
    group_managers.require_member_rights(db, current_user, managed)
    is_user_member = db.scalar(
        select(OrgGroupMember.id).where(OrgGroupMember.org_group_id == group_id, OrgGroupMember.user_id == member_id)
    ) is not None
    if is_user_member:
        group_managers.refuse_synced_user_change(managed)
        block_message = run_org_group_member_removal_hooks(db, group_id, member_id)
        if block_message is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, block_message)
    group_membership.remove_member(
        db, managed.group, Member("user" if is_user_member else "org_group", member_id), actor_id=current_user.id,
        source=GroupSource.MANUAL,
    )
    db.commit()


@router.get("/{organization_id}/groups/{group_id}/members", response_model=list[ManagedGroupMemberOut])
def list_org_group_members(
    organization_id: UUID,
    group_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """A group's direct members (users and nested groups) with their names, for an administrator or a manager of
    the group. Members are resolved by id, so a group page names every member however many people the organisation has.

    Raises:
        HTTPException: 404 if the group isn't in this organisation; 403 for a caller who may not change its members.
    """
    return members_out(db, group_managers.load_org_group(db, organization_id, group_id), current_user)


@router.get("/{organization_id}/groups/{group_id}/managers", response_model=GroupManagersOut)
def list_org_group_managers(
    organization_id: UUID,
    group_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """A group's managers, what the caller may do to it, and (for an administrator or manager) the access it grants.

    Raises:
        HTTPException: 404 if the group isn't in this organisation.
    """
    return managers_out(db, group_managers.load_org_group(db, organization_id, group_id), current_user)


@router.post(
    "/{organization_id}/groups/{group_id}/managers", response_model=GroupManagerOut,
    status_code=status.HTTP_201_CREATED, dependencies=[Depends(refuse_personal_access_token)],
)
def add_org_group_manager(
    organization_id: UUID,
    group_id: UUID,
    payload: GroupManagerCreate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Names a user or an organisation group of this organisation (the group itself included) as a manager, or
    changes the right to appoint of an existing entry. Needs the right to appoint managers (an organisation
    administrator, or a manager who holds it).

    Raises:
        HTTPException: 404 if the group isn't in this organisation; 403 without the right to appoint; 400 for a
            principal that is not of this organisation; 409 for a deactivated account.
    """
    managed = group_managers.load_org_group(db, organization_id, group_id)
    entry = group_managers.add_manager(db, managed, current_user, payload.principal, payload.may_appoint)
    db.commit()
    return next(m for m in managers_out(db, managed, current_user).managers if m.id == entry.id)


@router.patch(
    "/{organization_id}/groups/{group_id}/managers/{manager_id}", response_model=GroupManagerOut,
    dependencies=[Depends(refuse_personal_access_token)],
)
def update_org_group_manager(
    organization_id: UUID,
    group_id: UUID,
    manager_id: UUID,
    payload: GroupManagerUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Sets whether a manager may appoint managers. Needs the right to appoint managers."""
    managed = group_managers.load_org_group(db, organization_id, group_id)
    entry = group_managers.change_manager(db, managed, current_user, manager_id, payload.may_appoint)
    db.commit()
    return next(m for m in managers_out(db, managed, current_user).managers if m.id == entry.id)


@router.delete(
    "/{organization_id}/groups/{group_id}/managers/{manager_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(refuse_personal_access_token)],
)
def remove_org_group_manager(
    organization_id: UUID,
    group_id: UUID,
    manager_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Removes a manager. Needs the right to appoint managers, except that a manager may always remove themselves."""
    managed = group_managers.load_org_group(db, organization_id, group_id)
    group_managers.remove_manager(db, managed, current_user, manager_id)
    db.commit()


@router.get("/{organization_id}/managed-groups", response_model=list[ManagedGroupOut])
def list_managed_groups(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """The groups of this organisation (organisation groups and project groups) the caller is named a manager of,
    directly or through a group, with their members: the "Groups I manage" screen. An administrator who is not
    also named a manager sees none here; administrators use the administration screens."""
    return managed_groups_out(db, current_user, organization_id)
