"""
Module: services.rbac

Computes a user's effective organisation and project roles and exposes FastAPI dependencies that enforce
them (C-U-01, C-U-03).

Effective project roles combine eight sources:
    1. Direct per-user assignments (UserProjectRole).
    2. Membership in a project group (ProjectGroupMember with user_id), for each role the group holds
       (ProjectGroupRole: zero, one or several roles; one provenance entry per (group, role) pair).
    3. An org group nested inside a project group (ProjectGroupMember with org_group_id), transitively: a
       member of a sub-group counts for every ancestor group via OrgGroupMember.member_org_group_id (see
       `_ancestor_org_group_ids`/`_descendant_org_group_ids` and docs/decisions.md).
    4. ProjectVisibility.ORG_WIDE: baseline MEMBER access for any user with a role in the project's
       organisation. Narrower than the others: never implies a higher role, and not folded into
       `get_project_member_user_ids` (broadcast targeting, C-N-01) or `can_manage_project_settings`.
    5. Forward (parent -> child) inheritance via `Project.role_inheritance_mode`: walks the parent chain,
       applying each hop's mode (MIRROR_ALL/MIRROR_ROLE/MEMBER_ONLY) to that ancestor's direct roles (sources
       1-4 and 7-8, never its inherited roles), stopping at the first NONE. A real grant (it can convey
       PROJECT_MANAGER), so it is folded into `get_project_member_user_ids` (docs/decisions.md,
       "Hierarchical projects").
    6. Member-source inheritance (`ProjectMemberSource`): an explicit list of same-organisation projects a
       project consumes members from, authorised by the receiving project's manage rights
       (`models.project.ProjectMemberSource`). Each row's `mirror_mode`/`mirror_filter_role` selects what is
       mirrored, from the source's direct roles only; a chain walks down through each hop's own list. Folded
       into `get_project_member_user_ids`.
    7. Project-referencing group membership (`ProjectGroupMember.source_project_id`): "this group's members =
       that project's direct members", one hop via `_direct_project_member_ids_base`, so mutual references
       cannot recurse. Same organisation only, authorised by `require_project_manage` on the group's project.
       Treated as direct for provenance (folded into `_direct_effective_project_roles`,
       `_direct_project_member_ids`, `_direct_project_role_holder_ids`).
    8. Direct org-group project role (`OrgGroupProjectRole`): an org group holding a project role as its own
       revocable record, parallel to source 1 and distinct from source 3. Resolved for every org group the
       user belongs to, direct or nested, with the live cross-tenant check
       (`OrgGroup.organization_id == Project.organization_id`). Provenance kind `"direct_org_group_role"`
       (source 3 is `"direct_org_group"`) so a UI can tell the two apart. Being direct, it cascades through
       sources 5 and 6, which read an ancestor's or source's direct roles through the same helpers.

Sources 5, 6 and 7 never read another mechanism's resolved result: 5 reads an ancestor's direct roles, 6 a
source's direct roles (plus that source's own member-source list, a bounded chain), 7 a source's base direct
roles only. This prevents sibling-project leaks and mutual recursion (docs/decisions.md).

A project manager implies project administrator and stakeholder capabilities (C-U-03), and any project role
implies member-level view. The normalisation is applied once over the combined set from all eight sources.

Organisation admins gain no project content access (C-U-01); managing project settings is checked separately
by `can_manage_project_settings`. Neither inheritance mechanism touches org-role resolution.

`get_effective_permissions`/`require_permission`, near the end, are a parallel resolution path over the
permission-atom vocabulary (Fine-Grained Access Control), independent of the role resolution above.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TypeVar
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import event, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase, Session, aliased

from app import lookup_cache
from app.database import get_db
from app.deps import get_current_user, get_current_user_or_module_frame
from app.models.custom_role import (
    CustomRoleDefinition,
    CustomRolePermission,
    GroupCustomRoleGrant,
    ProjectGroupCustomRoleGrant,
    UserCustomRoleGrant,
)
from app.models.enums import (
    OrgRole,
    PermissionLevel,
    ProjectRole,
    ProjectRoleInheritanceMode,
    ProjectVisibility,
    ServerRole,
)
from app.models.module_role import GroupModuleRole, ProjectGroupModuleRole, UserModuleRole
from app.models.organization import Organization, OrgGroup, OrgGroupMember, UserOrgRole
from app.models.project import (
    OrgGroupProjectRole,
    Project,
    ProjectGroup,
    ProjectGroupMember,
    ProjectGroupRole,
    ProjectMemberSource,
    UserProjectRole,
)
from app.models.server_role import UserServerRole
from app.models.user import User
from app.modules.registry import (
    get_all_registered_artefact_types,
    get_module,
    get_module_administrative_permissions,
    is_module_enabled,
    is_module_enabled_for_project,
    is_module_subcomponent_enabled,
    is_org_module_subcomponent_enabled,
    lookup_memo,
    module_role_in_effect,
    module_role_offered,
)
from app.services import reading_terms, role_links
from app.services.lookups import present
from app.services.permissions import ADMINISTRATIVE_PERMISSIONS, ALL_ARTEFACT_TYPES, encode_permission

# Circuit-breaker for the forward-inheritance and member-source walks below
# (same rationale as `_ORG_GROUP_CLOSURE_ITERATION_CAP`): bounds query cost on a pathological tree.
_PROJECT_INHERITANCE_ITERATION_CAP = 1000


def check_pat_scope(request: Request, organization_id: UUID) -> None:
    """Enforces a Personal Access Token's org scope, on top of the caller's
    real RBAC roles (checked separately by each dependency below).

    `request.state.pat_allowed_org_ids` is only ever set by
    `deps._resolve_user_from_pat` — an ordinary session-JWT request never
    has the attribute at all, so this is a no-op (zero extra queries) for
    the overwhelming majority of requests. When it *is* set, a PAT is
    restricted to acting only within the orgs its creator chose for it,
    regardless of what org/project roles the underlying user otherwise
    holds — this is a restriction layered on top of RBAC, never a grant
    beyond it.

    Raises:
        HTTPException: 403 if the request was authenticated via a PAT not
            scoped to `organization_id`.
    """
    allowed = getattr(request.state, "pat_allowed_org_ids", None)
    if allowed is not None and organization_id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This access token is not scoped to this organisation.")


def check_pat_project_scope(request: Request, project_id: UUID) -> None:
    """Enforces a Personal Access Token's optional *project*-level scope,
    on top of `check_pat_scope`'s org-level check — a further restriction
    a token's creator can optionally add (`PersonalAccessToken.
    allowed_project_ids`), never a grant beyond the org scope or the
    user's real RBAC roles.

    `request.state.pat_allowed_project_ids` is `None` for a token with no
    project restriction (the default) or for a non-PAT request — a no-op
    in both cases, same shape as `check_pat_scope`.

    Raises:
        HTTPException: 403 if the request was authenticated via a PAT
            restricted to a set of projects that doesn't include
            `project_id`.
    """
    allowed = getattr(request.state, "pat_allowed_project_ids", None)
    if allowed is not None and project_id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This access token is not scoped to this project.")


def session_may_reach_project(db: Session, project_id: UUID) -> bool:
    """Whether the credential behind this request's session may touch `project_id`: a Personal
    Access Token's org and optional project scope, or a Tier B `<ModuleFrame>` token's single
    project (both stamped on `db.info` by `deps` when the request authenticates).

    Every project endpoint checks its own path project (`check_pat_scope_for_project`,
    `_enforce_module_frame_scope`). Code that reads *another* project on the caller's behalf
    (`services.link_nesting.can_open_project`, so the link graph, link authoring and lists widened
    to related projects) must apply the same limit, or a token scoped to one project would reach
    its parent or child. Always true for an ordinary session request.

    Args:
        db: The request's session.
        project_id: The other project about to be read.
    """
    allowed_projects = db.info.get("pat_allowed_project_ids")
    if allowed_projects is not None and project_id not in allowed_projects:
        return False
    allowed_orgs = db.info.get("pat_allowed_org_ids")
    if allowed_orgs is not None:
        organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
        if organization_id is None or organization_id not in allowed_orgs:
            return False
    if "module_frame_project_id" in db.info and db.info["module_frame_project_id"] != str(project_id):
        return False
    return True


def restrict_to_session_scope(db: Session, project_ids: set[UUID]) -> set[UUID]:
    """The members of `project_ids` that `session_may_reach_project` allows, in one query.

    Ordinary session requests return the set unchanged without a query. A Personal Access Token keeps only
    projects inside its organisations (and its projects, when it names any); a Tier B `<ModuleFrame>` token
    keeps only its single project. This is what makes every list built on `accessible_project_ids` (the project
    list and tree, the overview, reviews due, notifications' project filter) honour the credential's scope.
    """
    allowed_projects = db.info.get("pat_allowed_project_ids")
    allowed_orgs = db.info.get("pat_allowed_org_ids")
    frame_project = db.info.get("module_frame_project_id")
    if allowed_projects is None and allowed_orgs is None and frame_project is None:
        return project_ids
    kept = set(project_ids)
    if allowed_projects is not None:
        kept &= set(allowed_projects)
    if frame_project is not None:
        kept = {p for p in kept if str(p) == str(frame_project)}
    if allowed_orgs is not None and kept:
        in_scope = set(
            db.scalars(select(Project.id).where(Project.id.in_(kept), Project.organization_id.in_(allowed_orgs))).all()
        )
        kept &= in_scope
    return kept


def is_org_active(db: Session, organization_id: UUID) -> bool:
    """Boolean form of the check `_require_org_active` raises on. Exists for
    call sites that can't raise an `HTTPException` and need to translate
    "is this org disabled" into their own failure signal instead — e.g. the
    WebSocket router, which closes the connection with its own code rather
    than propagating an HTTP response."""
    return bool(db.scalar(select(Organization.is_active).where(Organization.id == organization_id)))


def _require_org_active(db: Session, organization_id: UUID) -> None:
    """Blocks every org/project-scoped request against a disabled
    organisation (`Organization.is_active`), regardless of the caller's
    role — a suspended org (e.g. non-payment) locks out even its own
    admins, not just ordinary members. Deliberately checked before the
    role check in every dependency below, so the failure reason is
    specific ("this org is disabled") rather than a generic permissions
    error. Only the disable/enable toggle endpoints themselves
    (`require_server_admin`, not any of these factories) bypass this.

    Every access path that reads org/project-scoped content must be gated
    by this (directly, or via one of the five dependency factories below). Paths that read such content
    without a `require_*` dependency call it themselves: the WebSocket endpoint (`routers/ws.py`), the
    file-download endpoint (`routers/files.py`, which needs `?token=` support the dependencies lack) and the
    cross-project reviews-due listing (`services/reviews.py`, which has no single project or organisation).

    Raises:
        HTTPException: 403 if the organisation is disabled or doesn't exist
            (a nonexistent org is treated the same as a disabled one here —
            the more specific 404s already live on the endpoints that
            create/read organisations directly).
    """
    if not is_org_active(db, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This organisation has been disabled.")


def _require_org_2fa(db: Session, organization_id: UUID, user: User) -> None:
    """Blocks org/project-scoped requests against an organisation with
    `Organization.require_2fa` set, for any caller without
    `User.is_2fa_enabled` — same bluntness as `_require_org_active`
    (applies to the org's own admins too), but with a self-service way out:
    `/auth/2fa/enroll`/`confirm` aren't org-scoped, so a blocked user can
    enroll immediately and regain access without an admin's help. Checked
    everywhere `_require_org_active` is, right after it, so a disabled org
    still produces the more specific "disabled" message rather than this
    one when both are true.

    A service user is exempt: it has no interactive sign-in to hold a second factor on, and its personal access token
    is issued by an organisation administrator and narrowed by scope and expiry instead.

    Raises:
        HTTPException: 403 if the org requires 2FA and the caller doesn't
            have it enabled.
    """
    if user.is_service_account:
        return
    requires_2fa = bool(db.scalar(select(Organization.require_2fa).where(Organization.id == organization_id)))
    if requires_2fa and not user.is_2fa_enabled:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "This organisation requires two-factor authentication. Enable it in Preferences to continue.",
        )


_T = TypeVar("_T")

# Request-scoped memo for lookups a bulk read repeats: the user's org-group ids and org roles
# (identical for every project) and per-(user, project) role results.
# Off by default: `memoize_user_lookups()` enables it only around read-only bulk resolution
# (e.g. `list_projects`), so a mutating endpoint that changes membership and re-checks roles
# never reads a stale value.
_user_lookup_memo: ContextVar[dict | None] = ContextVar("_user_lookup_memo", default=None)


@contextmanager
def memoize_user_lookups() -> Iterator[None]:
    """Caches user-level role-resolution lookups for the duration of the
    block. Use only around read-only code: nothing inside may change org
    roles or org-group membership and then rely on re-reading them. A block
    inside another shares the outer block's cache."""
    if _user_lookup_memo.get() is not None:
        yield
        return
    token = _user_lookup_memo.set({})
    try:
        yield
    finally:
        _user_lookup_memo.reset(token)


def _memoized(db: Session, key: tuple, compute: Callable[[], _T]) -> _T:
    """Returns `compute()`, cached under `key` while `memoize_user_lookups`
    is active; in a write request, reused until the request changes a lookup table (`lookup_cache.memoized`)."""
    memo = _user_lookup_memo.get()
    if memo is None:
        return lookup_cache.memoized(db, ("rbac", *key), compute)
    if key not in memo:
        memo[key] = compute()
    return memo[key]


def get_effective_org_roles(db: Session, user_id: UUID, organization_id: UUID) -> set[OrgRole]:
    """Returns the set of organisation roles a user holds in an organisation
    (memoized inside `memoize_user_lookups`; returns a copy either way)."""
    def compute() -> frozenset[OrgRole]:
        rows = db.scalars(
            select(UserOrgRole.role).where(
                UserOrgRole.user_id == user_id, UserOrgRole.organization_id == organization_id
            )
        ).all()
        return frozenset(OrgRole(r) for r in rows)

    return set(_memoized(db, ("org_roles", user_id, organization_id), compute))


def _all_user_org_group_ids(db: Session, user_id: UUID) -> frozenset[UUID]:
    """The user's direct org-group ids plus every ancestor group of those
    (across all organisations) — memoized inside `memoize_user_lookups`."""
    def compute() -> frozenset[UUID]:
        direct = set(db.scalars(select(OrgGroupMember.org_group_id).where(OrgGroupMember.user_id == user_id)).all())
        return frozenset(direct | _ancestor_org_group_ids(db, direct))

    return _memoized(db, ("org_group_ids", user_id), compute)


def _org_group_ids_by_user(db: Session, user_ids: Collection[UUID]) -> dict[UUID, frozenset[UUID]]:
    """`_all_user_org_group_ids` for several people: their direct groups in one read, and one read per nesting level."""
    if len(user_ids) == 1:
        return {user_id: _all_user_org_group_ids(db, user_id) for user_id in user_ids}
    direct: dict[UUID, set[UUID]] = {user_id: set() for user_id in user_ids}
    for user_id, group_id in db.execute(  # query-order-ok: fills sets keyed by user
        select(OrgGroupMember.user_id, OrgGroupMember.org_group_id).where(OrgGroupMember.user_id.in_(list(direct)))
    ).all():
        if user_id is not None:
            direct[user_id].add(group_id)
    parents: dict[UUID, set[UUID]] = {}
    frontier = set().union(*direct.values())
    while frontier:  # ends: each pass reads only groups not read before
        parents.update({group_id: set() for group_id in frontier})
        for member_id, group_id in db.execute(  # query-order-ok: fills sets keyed by group
            select(OrgGroupMember.member_org_group_id, OrgGroupMember.org_group_id)
            .where(OrgGroupMember.member_org_group_id.in_(frontier))
        ).all():
            if member_id is not None:
                parents[member_id].add(group_id)
        frontier = {group_id for groups in parents.values() for group_id in groups} - parents.keys()

    def closure(groups: set[UUID]) -> frozenset[UUID]:
        reached = set(groups)
        pending = list(groups)
        while pending:
            new = parents[pending.pop()] - reached
            reached |= new
            pending.extend(new)
        return frozenset(reached)

    return {user_id: closure(groups) for user_id, groups in direct.items()}


def effective_org_group_ids_for_user(db: Session, user_id: UUID) -> frozenset[UUID]:
    """Every org group the user belongs to, directly or by nesting (ancestors
    of their direct groups), across organisations — the inverse of
    `effective_org_group_member_ids`. Memoized inside `memoize_user_lookups`.
    """
    return _all_user_org_group_ids(db, user_id)


def is_org_admin(db: Session, user_id: UUID, organization_id: UUID) -> bool:
    """Returns True if the user holds the org_admin role in the organisation."""
    return OrgRole.ORG_ADMIN in get_effective_org_roles(db, user_id, organization_id)


def get_user_org_group_ids(db: Session, user_id: UUID, organization_id: UUID) -> tuple[set[UUID], set[UUID]]:
    """Returns `(direct_group_ids, inherited_group_ids)` — org groups the
    user is a direct member of in `organization_id`, and every additional
    group they're an effective member of transitively via nesting (see
    `_ancestor_org_group_ids`; memoized inside `memoize_user_lookups`). Used by the self-service "my groups" view
    (`routers/auth.py::read_my_memberships`) and the server-admin
    access-review directory.

    `_ancestor_org_group_ids` walks `OrgGroupMember` with no organisation filter, and callers
    place the result under `organization_id` with no further check, so the result is filtered by
    `OrgGroup.organization_id` here (defence in depth): a cross-organisation edge never surfaces
    another organisation's group name.
    """
    def compute() -> tuple[frozenset[UUID], frozenset[UUID]]:
        direct = set(
            db.scalars(
                select(OrgGroupMember.org_group_id)
                .join(OrgGroup, OrgGroup.id == OrgGroupMember.org_group_id)
                .where(OrgGroupMember.user_id == user_id, OrgGroup.organization_id == organization_id)
            ).all()
        )
        ancestors = _ancestor_org_group_ids(db, direct)
        if ancestors:
            ancestors = set(
                db.scalars(
                    select(OrgGroup.id).where(OrgGroup.id.in_(ancestors), OrgGroup.organization_id == organization_id)
                ).all()
            )
        return frozenset(direct), frozenset(ancestors - direct)

    # Memoized inside `memoize_user_lookups` (a search resolves permissions for every project of one
    # organisation); copies are returned so a caller may modify what it gets.
    direct_ids, inherited_ids = _memoized(db, ("org_group_ids_in_org", user_id, organization_id), compute)
    return set(direct_ids), set(inherited_ids)


def can_manage_project_settings(db: Session, user: User, project: Project) -> bool:
    """Whether the user may manage project setup, stages, components, categories.

    True for project administrators/managers, and for organisation admins of
    the project's organisation (C-U-01 clarification).
    """
    if is_org_admin(db, user.id, project.organization_id):
        return True
    roles = get_effective_project_roles(db, user.id, project.id)
    return bool(roles & {ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR})


_ORG_GROUP_CLOSURE_ITERATION_CAP = 1000


def _ancestor_org_group_ids(db: Session, group_ids: set[UUID]) -> set[UUID]:
    """Returns every org group that (transitively) contains any group in
    `group_ids` as a nested member — walks "upward" through
    `OrgGroupMember.member_org_group_id` to find containing groups.

    An iterative BFS closure rather than a recursive SQL CTE, matching this
    module's existing style of explicit, readable Python-side set
    operations (see `get_effective_project_roles`'s own two-query-then-union
    shape) — org-group counts per organisation are small, so the extra
    round-trips are a non-issue. The iteration cap is defense in depth only:
    cycles are rejected at write time (`routers.orgs.add_org_group_member`),
    so this should never actually trip.
    """
    visited: set[UUID] = set()
    frontier = set(group_ids)
    iterations = 0
    while frontier and iterations < _ORG_GROUP_CLOSURE_ITERATION_CAP:
        iterations += 1
        parents = set(
            db.scalars(select(OrgGroupMember.org_group_id).where(OrgGroupMember.member_org_group_id.in_(frontier))).all()
        )
        new = parents - visited
        if not new:
            break
        visited.update(new)
        frontier = new
    return visited


def _descendant_org_group_ids(db: Session, group_ids: set[UUID]) -> set[UUID]:
    """Returns every org group nested (transitively) inside any group in
    `group_ids` — the inverse of `_ancestor_org_group_ids`, walking
    "downward" through `OrgGroupMember.member_org_group_id`."""
    visited: set[UUID] = set()
    frontier = set(group_ids)
    iterations = 0
    while frontier and iterations < _ORG_GROUP_CLOSURE_ITERATION_CAP:
        iterations += 1
        children = set(
            present(
                db.scalars(  # query-order-ok: collected into a set
                    select(OrgGroupMember.member_org_group_id).where(
                        OrgGroupMember.org_group_id.in_(frontier), OrgGroupMember.member_org_group_id.is_not(None)
                    )
                ).all()
            )
        )
        new = children - visited
        if not new:
            break
        visited.update(new)
        frontier = new
    return visited


def effective_org_group_member_ids(db: Session, org_group_id: UUID) -> set[UUID]:
    """Every user who is a direct member of `org_group_id` or of any group
    transitively nested inside it: resolves an org group "downward" to the
    users it reaches (`_descendant_org_group_ids`/`_ancestor_org_group_ids`
    resolve group-to-group only).

    Shared by `_has_module_role_grant`'s group-grant branch and by callers that
    need the same enumeration (e.g. compliance's standards-manager floor check).
    """
    all_group_ids = {org_group_id} | _descendant_org_group_ids(db, {org_group_id})
    return set(
        present(db.scalars(  # query-order-ok: collected into a set
            select(OrgGroupMember.user_id).where(
                OrgGroupMember.org_group_id.in_(all_group_ids), OrgGroupMember.user_id.is_not(None)
            )
        ).all())
    )


def effective_project_group_member_ids(db: Session, project_group_id: UUID) -> set[UUID]:
    """Every user who is a member of `project_group_id`: its direct user
    members, the (transitive) members of each nested org group, and the
    direct members of each referenced source project.

    Membership is independent of whether the group currently holds a role
    (unlike `_direct_project_member_ids_base`, which counts a group only
    while it grants something): a role-less group is still a named team, so
    it can be named as an owner (`services.principals`). The same
    same-organisation re-checks as the role resolution apply to the nested
    org groups and source projects, as defense in depth over the write-time
    checks. Returns an empty set for a group that no longer exists.
    """
    group = db.get(ProjectGroup, project_group_id)
    if group is None:
        return set()
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == group.project_id))
    members = db.scalars(select(ProjectGroupMember).where(ProjectGroupMember.project_group_id == group.id)).all()
    user_ids: set[UUID] = {m.user_id for m in members if m.user_id is not None}

    org_group_ids = {m.org_group_id for m in members if m.org_group_id is not None}
    if org_group_ids:
        same_org = set(
            db.scalars(
                select(OrgGroup.id).where(OrgGroup.id.in_(org_group_ids), OrgGroup.organization_id == organization_id)
            ).all()
        )
        if same_org:
            all_group_ids = same_org | _descendant_org_group_ids(db, same_org)
            user_ids.update(
                present(db.scalars(  # query-order-ok: collected into a set
                    select(OrgGroupMember.user_id).where(
                        OrgGroupMember.org_group_id.in_(all_group_ids), OrgGroupMember.user_id.is_not(None)
                    )
                ).all())
            )

    source_ids = {m.source_project_id for m in members if m.source_project_id is not None}
    if source_ids:
        same_org_sources = set(
            db.scalars(
                select(Project.id).where(Project.id.in_(source_ids), Project.organization_id == organization_id)
            ).all()
        )
        for source_id in same_org_sources:
            user_ids |= _direct_project_member_ids_base(db, source_id)
    return user_ids


def project_group_ids_for_user(db: Session, user_id: UUID, project_id: UUID) -> set[UUID]:
    """Ids of the project groups in `project_id` the user is an effective member of
    (the inverse of `effective_project_group_member_ids`; same membership rules).
    """
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    rows = db.execute(  # query-order-ok: collected into a set
        select(ProjectGroupMember.project_group_id, ProjectGroupMember.user_id, ProjectGroupMember.org_group_id,
               ProjectGroupMember.source_project_id)
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
        .where(ProjectGroup.project_id == project_id)
    ).all()
    user_org_groups = _all_user_org_group_ids(db, user_id)
    org_group_ok: set[UUID] = set()
    candidate_org_groups = {r.org_group_id for r in rows if r.org_group_id in user_org_groups}
    if candidate_org_groups:
        org_group_ok = set(
            db.scalars(
                select(OrgGroup.id).where(OrgGroup.id.in_(candidate_org_groups), OrgGroup.organization_id == organization_id)
            ).all()
        )
    source_ok: dict[UUID, bool] = {}
    found: set[UUID] = set()
    for row in rows:
        if row.user_id == user_id or (row.org_group_id is not None and row.org_group_id in org_group_ok):
            found.add(row.project_group_id)
        elif row.source_project_id is not None:
            if row.source_project_id not in source_ok:
                same_org = db.scalar(
                    select(Project.organization_id).where(Project.id == row.source_project_id)
                ) == organization_id
                source_ok[row.source_project_id] = same_org and user_id in _direct_project_member_ids_base(
                    db, row.source_project_id
                )
            if source_ok[row.source_project_id]:
                found.add(row.project_group_id)
    return found


def would_create_org_group_cycle(db: Session, parent_group_id: UUID, child_group_id: UUID) -> bool:
    """True if nesting `child_group_id` as a member of `parent_group_id`
    would create a cycle — either they're the same group (self-nesting), or
    `parent_group_id` is already reachable as a descendant of
    `child_group_id` (i.e. `child_group_id` already, transitively,
    contains `parent_group_id`, so adding the reverse edge would close a
    loop). Checked at write time in `routers.orgs.add_org_group_member`.
    """
    if parent_group_id == child_group_id:
        return True
    return parent_group_id in _descendant_org_group_ids(db, {child_group_id})


# The six sub-kinds `_direct_effective_project_roles_by_kind` distinguishes (see its docstring),
# shared so callers (the provenance endpoint, tests) iterate one list of direct-source kinds.
DIRECT_ROLE_KINDS: tuple[str, ...] = (
    "direct_role", "direct_group", "direct_org_group", "direct_project_ref", "direct_org_wide",
    "direct_org_group_role",
)


# Direct role kinds to their holders: bare roles, or (role, group_id, group_name) for group-sourced grants.
_ByKind = dict[str, set[ProjectRole | tuple[ProjectRole, UUID, str]]]


def _direct_effective_project_roles_by_kind(
    db: Session, user_id: UUID, project_id: UUID
) -> _ByKind:
    """Same resolution as `_direct_effective_project_roles`, but keeping the
    six underlying sources (1-4 and 8 of the module docstring, plus org-wide
    visibility split out on its own) apart instead of collapsing them into
    one set.

    `"direct_group"`, `"direct_org_group"`, `"direct_org_group_role"` and `"direct_project_ref"`
    hold `(role, group_id, group_name)` tuples rather than bare
    `ProjectRole`s — the group that actually granted the role, so provenance
    can name it. This means two *different* groups granting the same role
    produce two distinct tuple entries (they differ by group id/name even
    though the role matches), which is deliberate:
    `get_effective_project_members_with_provenance` must render one Source
    row per group, not collapse them. The other two kinds
    (`"direct_role"` and `"direct_org_wide"`) are plain `set[ProjectRole]`.

    The kinds let provenance decide whether a role is directly revocable: a
    `UserProjectRole` row (`"direct_role"`) is revocable via
    `DELETE /{project_id}/roles/{user_id}/{role}`, and an `OrgGroupProjectRole` row
    (`"direct_org_group_role"`) via `DELETE /{project_id}/group-roles/{org_group_id}/{role}`.
    A role arriving via a same-project group (`"direct_group"`), a nested org group
    (`"direct_org_group"`), a project-referencing group (`"direct_project_ref"`) or
    `ProjectVisibility.ORG_WIDE` (`"direct_org_wide"`) is not, and a delete there would
    be a silent no-op.

    `_direct_effective_project_roles` is the union of the six sets, for callers that only
    need whether a role exists.

    Returns a dict with all of `DIRECT_ROLE_KINDS` always present as keys
    (value possibly an empty set). The answer is memoized, so a caller never changes it.
    """
    return _memoized(
        db, ("direct_roles_by_kind", user_id, project_id),
        lambda: _direct_roles_by_kind(db, [user_id], [project_id])[(user_id, project_id)],
    )


def _direct_roles_by_kind(
    db: Session, user_ids: Collection[UUID], project_ids: Collection[UUID],
) -> dict[tuple[UUID, UUID], _ByKind]:
    """`_direct_effective_project_roles_by_kind` for several people and several projects at once: one query per source,
    whatever the number of either. The single-pair function delegates here, so every caller resolves through the same code.

    Args:
        db: Database session.
        user_ids: The people whose roles are resolved.
        project_ids: Projects to resolve.

    Returns:
        `{(user_id, project_id): by_kind}` for every pair, each with all of `DIRECT_ROLE_KINDS` present as keys (value
        possibly empty).
    """
    users = set(user_ids)
    ids = set(project_ids)
    result: dict[tuple[UUID, UUID], _ByKind] = {
        (user_id, project_id): {kind: set() for kind in DIRECT_ROLE_KINDS} for user_id in users for project_id in ids
    }
    if not result:
        return result

    for user_id, project_id, role in db.execute(  # query-order-ok: fills sets keyed by person and project
        select(UserProjectRole.user_id, UserProjectRole.project_id, UserProjectRole.role).where(
            UserProjectRole.user_id.in_(users), UserProjectRole.project_id.in_(ids)
        )
    ).all():
        result[(user_id, project_id)]["direct_role"].add(ProjectRole(role))

    # Source 2: same-project group membership, for each role the group holds (`ProjectGroupRole`).
    # Joining through the grant table yields one row per (group, granted role) pair, so a group
    # holding two roles yields two entries.
    for member_id, project_id, role, group_id, group_name in db.execute(  # query-order-ok: fills sets keyed by person and project
        select(ProjectGroupMember.user_id, ProjectGroup.project_id, ProjectGroupRole.role, ProjectGroup.id, ProjectGroup.name)
        .select_from(ProjectGroupRole)
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupRole.project_group_id)
        .join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
        .where(ProjectGroup.project_id.in_(ids), ProjectGroupMember.user_id.in_(users))
    ).all():
        if member_id is not None:
            result[(member_id, project_id)]["direct_group"].add((ProjectRole(role), group_id, group_name))

    people_of_group: dict[UUID, set[UUID]] = {}
    for user_id, group_ids in _org_group_ids_by_user(db, users).items():
        for group_id in group_ids:
            people_of_group.setdefault(group_id, set()).add(user_id)
    if people_of_group:
        # Defence in depth: endpoints reject cross-organisation nesting at write time, and the read
        # side also requires the org group to belong to the project's organisation.
        for project_id, role, group_id, group_name in db.execute(  # query-order-ok: fills sets keyed by person and project
            select(ProjectGroup.project_id, ProjectGroupRole.role, OrgGroup.id, OrgGroup.name)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupRole.project_group_id)
            .join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
            .join(Project, Project.id == ProjectGroup.project_id)
            .join(OrgGroup, OrgGroup.id == ProjectGroupMember.org_group_id)
            .where(
                ProjectGroup.project_id.in_(ids),
                ProjectGroupMember.org_group_id.in_(list(people_of_group)),
                OrgGroup.organization_id == Project.organization_id,
            )
        ).all():
            for user_id in people_of_group[group_id]:
                result[(user_id, project_id)]["direct_org_group"].add((ProjectRole(role), group_id, group_name))

        # Source 8: org groups holding a role on this project directly (`OrgGroupProjectRole`), not
        # nested in a `ProjectGroup`. Same cross-tenant check as above.
        for project_id, role, group_id, group_name in db.execute(  # query-order-ok: fills sets keyed by person and project
            select(OrgGroupProjectRole.project_id, OrgGroupProjectRole.role, OrgGroup.id, OrgGroup.name)
            .join(OrgGroup, OrgGroup.id == OrgGroupProjectRole.org_group_id)
            .join(Project, Project.id == OrgGroupProjectRole.project_id)
            .where(
                OrgGroupProjectRole.project_id.in_(ids),
                OrgGroupProjectRole.org_group_id.in_(list(people_of_group)),
                OrgGroup.organization_id == Project.organization_id,
            )
        ).all():
            for user_id in people_of_group[group_id]:
                result[(user_id, project_id)]["direct_org_group_role"].add((ProjectRole(role), group_id, group_name))

    # Source 7: project-referencing group members ("this group = that other project's direct
    # members"): one hop only, via `_direct_project_member_ids_base`, so it never recurses.
    SourceProject = aliased(Project)
    project_ref_rows = db.execute(  # query-order-ok: fills sets keyed by person and project
        select(
            ProjectGroup.project_id, ProjectGroupRole.role, ProjectGroupMember.source_project_id,
            ProjectGroup.id, ProjectGroup.name,
        )
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupRole.project_group_id)
        .join(ProjectGroupMember, ProjectGroupMember.project_group_id == ProjectGroup.id)
        .join(Project, Project.id == ProjectGroup.project_id)
        .join(SourceProject, SourceProject.id == ProjectGroupMember.source_project_id)
        .where(
            ProjectGroup.project_id.in_(ids),
            ProjectGroupMember.source_project_id.is_not(None),
            SourceProject.organization_id == Project.organization_id,
        )
    ).all()
    member_cache: dict[UUID, set[UUID]] = {}
    for project_id, role, source_id, group_id, group_name in project_ref_rows:
        if source_id not in member_cache:
            member_cache[source_id] = _direct_project_member_ids_base(db, source_id) & users
        for user_id in member_cache[source_id]:
            result[(user_id, project_id)]["direct_project_ref"].add((ProjectRole(role), group_id, group_name))

    open_projects = [
        (project_id, organization_id) for project_id, visibility, organization_id in db.execute(  # query-order-ok: fills sets
            select(Project.id, Project.visibility, Project.organization_id).where(Project.id.in_(ids))
        ).all() if visibility == ProjectVisibility.ORG_WIDE
    ]
    people_of_org = _people_with_org_roles(db, users, {organization_id for _project_id, organization_id in open_projects})
    for project_id, organization_id in open_projects:
        for user_id in people_of_org[organization_id]:
            result[(user_id, project_id)]["direct_org_wide"].add(ProjectRole.MEMBER)

    return result


def _people_with_org_roles(db: Session, user_ids: set[UUID], organization_ids: set[UUID]) -> dict[UUID, set[UUID]]:
    """Those of `user_ids` who hold any role in each of `organization_ids`: `get_effective_org_roles` for several people."""
    if len(user_ids) == 1:
        return {org_id: {u for u in user_ids if get_effective_org_roles(db, u, org_id)} for org_id in organization_ids}
    people: dict[UUID, set[UUID]] = {organization_id: set() for organization_id in organization_ids}
    if organization_ids:
        for organization_id, user_id in db.execute(  # query-order-ok: fills sets keyed by organisation
            select(UserOrgRole.organization_id, UserOrgRole.user_id).where(
                UserOrgRole.organization_id.in_(organization_ids), UserOrgRole.user_id.in_(user_ids)
            )
        ).all():
            people[organization_id].add(user_id)
    return people


def _direct_effective_project_roles(db: Session, user_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Returns the roles a user holds on `project_id` itself — sources 1-4
    and 8 of the module docstring (direct, direct group, nested-org-group,
    org-wide visibility, direct org-group role) — with no cross-project
    inheritance and no PROJECT_MANAGER-implies-ADMINISTRATOR/STAKEHOLDER or
    any-role-implies-MEMBER normalization applied (`_normalize` does that,
    once, over the fully-combined result). This is the building block both
    inheritance mechanisms use to read an *other* project's roles without
    ever reading that project's own already-inherited results — see the
    module docstring's decoupling note. This is also, deliberately, what
    makes source 8 (an org group's direct role grant) cascade through
    forward inheritance automatically: `_forward_inherited_roles` reads an
    ancestor's roles via this exact function, so an ancestor's
    `OrgGroupProjectRole` grants are already included without that walk
    needing its own group-aware branch.

    Just `_direct_effective_project_roles_by_kind`'s six sets unioned
    together — see that function's docstring for the finer-grained,
    kind-preserving version this delegates to. Four of those six kinds
    (`"direct_group"`/`"direct_org_group"`/`"direct_org_group_role"`/`"direct_project_ref"`) hold
    `(role, group_id, group_name)` tuples rather than bare roles, so each
    entry is normalized down to just its role before being folded into the
    flat set this function returns.
    """
    return set(_flatten_by_kind(_direct_effective_project_roles_by_kind(db, user_id, project_id)))


def _flatten_by_kind(by_kind: _ByKind) -> frozenset[ProjectRole]:
    """Collapses a by-kind result to its bare roles (group-sourced entries
    are `(role, group_id, group_name)` tuples)."""
    return frozenset(entry[0] if isinstance(entry, tuple) else entry for kind_roles in by_kind.values() for entry in kind_roles)


def _project_inheritance_row(db: Session, project_id: UUID):
    """`(parent_project_id, role_inheritance_mode, role_inheritance_filter_role)`
    for one project, or None — memoized inside `memoize_user_lookups` and
    preloaded in bulk by `prefetch_project_roles`."""
    return _memoized(db, ("inheritance_row", project_id), lambda: db.execute(  # query-order-ok: unique key (project id)
        select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
        .where(Project.id == project_id)
    ).first())


def _prefetch_direct_roles(db: Session, user_ids: Collection[UUID], project_ids: Collection[UUID]) -> None:
    """Preloads `_direct_effective_project_roles_by_kind` for every pair of a person and a project, in one read per source.
    A no-op outside `memoize_user_lookups`."""
    memo = _user_lookup_memo.get()
    if memo is None:
        return
    for (user_id, project_id), by_kind in _direct_roles_by_kind(db, user_ids, project_ids).items():
        memo.setdefault(("direct_roles_by_kind", user_id, project_id), by_kind)


def prefetch_project_roles(db: Session, user_id: UUID, project_ids: Collection[UUID]) -> None:
    """Preloads, in a handful of bulk queries, the per-project lookups
    `get_effective_project_roles` makes for each of `project_ids`: the
    user's direct roles there, each project's inheritance settings, and its
    member-source rows. A no-op outside `memoize_user_lookups` (the only
    place the preloaded values are read), so it can never feed a stale
    value to a mutating request. Resolution itself is unchanged: the same
    functions run, finding their inputs already cached, which avoids ~8 queries per project.

    Args:
        db: Database session.
        user_id: The user whose roles will be resolved.
        project_ids: The projects about to be resolved.
    """
    memo = _user_lookup_memo.get()
    ids = set(project_ids)
    if memo is None or not ids:
        return
    _prefetch_direct_roles(db, [user_id], ids)
    rows = {
        row.id: row
        for row in db.execute(
            select(Project.id, Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id.in_(ids))
        ).all()
    }
    for project_id in ids:
        row = rows.get(project_id)
        memo.setdefault(
            ("inheritance_row", project_id),
            None if row is None else (row.parent_project_id, row.role_inheritance_mode, row.role_inheritance_filter_role),
        )
    sources: dict[UUID, list] = {project_id: [] for project_id in ids}
    for source_row in _member_source_rows(db, ids):
        sources[source_row[0]].append(source_row)
    for project_id, project_rows in sources.items():
        memo.setdefault(("member_source_rows", project_id), tuple(project_rows))


def _normalize(roles: set[ProjectRole]) -> set[ProjectRole]:
    """Applies the PROJECT_MANAGER-implies-ADMINISTRATOR/STAKEHOLDER and
    any-role-implies-MEMBER rules — see module docstring."""
    if ProjectRole.PROJECT_MANAGER in roles:
        roles.add(ProjectRole.PROJECT_ADMINISTRATOR)
        roles.add(ProjectRole.STAKEHOLDER)
    if roles:
        roles.add(ProjectRole.MEMBER)
    return roles


def _direct_project_member_ids_base(db: Session, project_id: UUID) -> set[UUID]:
    """The user_id/org_group_id `ProjectGroupMember` arms plus direct
    `UserProjectRole` assignments and direct `OrgGroupProjectRole` grants
    (source 8) — i.e. `_direct_project_member_ids` *without* its
    `source_project_id` "members of another project" arm.

    Used as the source-side resolution inside that third arm (see
    `_direct_project_member_ids`) precisely so a project-referencing group
    only ever reads a source project's own non-project-referenced direct
    members. This is what makes two projects referencing each other's
    rosters structurally incapable of unbounded recursion — `_direct_
    project_member_ids` and this function never call each other in a cycle,
    only ever this one, non-recursive direction.

    Including `OrgGroupProjectRole` here (added for the direct org-group
    role grant mechanism) is also what makes an ancestor/source project's
    group-level direct grants cascade through forward inheritance's
    `MIRROR_ALL`/`MEMBER_ONLY` modes and the member-source mechanism's
    equivalent modes the same way a user's own direct role already does —
    both walks read *this* function (via `_direct_project_member_ids`) at
    each ancestor/source hop.

    Both `ProjectGroupMember` arms below require an `EXISTS` on the group's roles: a group with zero
    roles contributes no members. Plain membership would keep such users in project listings, let source 7
    pull them into a receiving project and notify them, while `get_effective_project_roles` (the
    authoritative check) sees no roles. `_accessible_project_ids` applies the same rule.
    """
    user_ids: set[UUID] = set(
        db.scalars(select(UserProjectRole.user_id).where(UserProjectRole.project_id == project_id)).all()
    )
    user_ids.update(
        present(db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.user_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .where(ProjectGroup.project_id == project_id, ProjectGroupMember.user_id.is_not(None))
        ).all())
    )
    nested_org_group_ids = set(present(
        db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.org_group_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .where(ProjectGroup.project_id == project_id, ProjectGroupMember.org_group_id.is_not(None))
        ).all()
    ))
    if nested_org_group_ids:
        all_org_group_ids = nested_org_group_ids | _descendant_org_group_ids(db, nested_org_group_ids)
        user_ids.update(
            present(db.scalars(  # query-order-ok: collected into a set
                select(OrgGroupMember.user_id).where(
                    OrgGroupMember.org_group_id.in_(all_org_group_ids), OrgGroupMember.user_id.is_not(None)
                )
            ).all())
        )
    # Source 8: org groups holding any role on `project_id` directly (`OrgGroupProjectRole`), with the
    # cross-tenant check and descendant expansion (members of a nested subgroup are reached) of the arm above.
    direct_role_group_ids = set(
        db.scalars(
            select(OrgGroupProjectRole.org_group_id)
            .join(OrgGroup, OrgGroup.id == OrgGroupProjectRole.org_group_id)
            .join(Project, Project.id == OrgGroupProjectRole.project_id)
            .where(OrgGroupProjectRole.project_id == project_id, OrgGroup.organization_id == Project.organization_id)
        ).all()
    )
    if direct_role_group_ids:
        all_direct_role_group_ids = direct_role_group_ids | _descendant_org_group_ids(db, direct_role_group_ids)
        user_ids.update(
            present(db.scalars(  # query-order-ok: collected into a set
                select(OrgGroupMember.user_id).where(
                    OrgGroupMember.org_group_id.in_(all_direct_role_group_ids), OrgGroupMember.user_id.is_not(None)
                )
            ).all())
        )
    return user_ids


def _direct_project_member_ids(db: Session, project_id: UUID) -> set[UUID]:
    """Set-returning sibling of `_direct_effective_project_roles`, minus its
    `ProjectVisibility.ORG_WIDE` source: every user with a direct, group,
    nested-org-group, or project-referenced role on `project_id` itself, no
    forward/member-source inheritance.

    Excludes `ORG_WIDE`'s implicit baseline grant, as `get_project_member_user_ids` does
    (see module docstring): an org-wide ancestor would otherwise flow its entire
    organisation's membership through inheritance into every notification and every
    "has a real member" check. `_forward_inherited_roles` (the per-user access path) keeps
    using `_direct_effective_project_roles`, which includes `ORG_WIDE`; this helper serves
    membership resolution only (`get_project_member_user_ids` and both member-source helpers).

    The project-reference arm resolves each referenced source via
    `_direct_project_member_ids_base` (not this function) — see that
    function's docstring for why that's the one non-recursive direction.
    """
    user_ids = _direct_project_member_ids_base(db, project_id)
    SourceProject = aliased(Project)
    source_ids = set(present(
        db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.source_project_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(Project, Project.id == ProjectGroup.project_id)
            .join(SourceProject, SourceProject.id == ProjectGroupMember.source_project_id)
            .where(
                ProjectGroup.project_id == project_id,
                ProjectGroupMember.source_project_id.is_not(None),
                SourceProject.organization_id == Project.organization_id,
            )
        ).all()
    ))
    for source_id in source_ids:
        user_ids |= _direct_project_member_ids_base(db, source_id)
    return user_ids


def _direct_project_role_holder_ids(db: Session, project_id: UUID, role: ProjectRole) -> set[UUID]:
    """Set-returning "who holds exactly `role` directly on `project_id`",
    including nested-org-group-derived holders and direct-org-group-role
    (`OrgGroupProjectRole`, source 8) holders alike, as `get_project_users_by_role` does.
    Used by `_forward_contributed_member_ids`'s `MIRROR_ROLE` case, so a
    `MIRROR_ROLE`-filtered contribution only ever includes users who
    actually hold the filtered role on the ancestor, matching `_forward_
    inherited_roles`'s per-user `role_inheritance_filter_role in
    parent_roles` check exactly — unioning in every member regardless of
    their actual role would notify people who gain no access to the child
    at all.
    """
    user_ids: set[UUID] = set(
        db.scalars(
            select(UserProjectRole.user_id).where(
                UserProjectRole.project_id == project_id, UserProjectRole.role == role
            )
        ).all()
    )
    user_ids.update(
        present(db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.user_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .where(
                ProjectGroup.project_id == project_id, ProjectGroupRole.role == role,
                ProjectGroupMember.user_id.is_not(None),
            )
        ).all())
    )
    nested_org_group_ids = set(present(
        db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.org_group_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .where(
                ProjectGroup.project_id == project_id, ProjectGroupRole.role == role,
                ProjectGroupMember.org_group_id.is_not(None),
            )
        ).all()
    ))
    if nested_org_group_ids:
        all_org_group_ids = nested_org_group_ids | _descendant_org_group_ids(db, nested_org_group_ids)
        user_ids.update(
            present(db.scalars(  # query-order-ok: collected into a set
                select(OrgGroupMember.user_id).where(
                    OrgGroupMember.org_group_id.in_(all_org_group_ids), OrgGroupMember.user_id.is_not(None)
                )
            ).all())
        )

    # Source 8: org groups holding exactly `role` on `project_id` directly
    # (`OrgGroupProjectRole`) — same cross-tenant re-check and
    # descendant-expansion as the nested-group arm above.
    direct_role_group_ids = set(
        db.scalars(
            select(OrgGroupProjectRole.org_group_id)
            .join(OrgGroup, OrgGroup.id == OrgGroupProjectRole.org_group_id)
            .join(Project, Project.id == OrgGroupProjectRole.project_id)
            .where(
                OrgGroupProjectRole.project_id == project_id, OrgGroupProjectRole.role == role,
                OrgGroup.organization_id == Project.organization_id,
            )
        ).all()
    )
    if direct_role_group_ids:
        all_direct_role_group_ids = direct_role_group_ids | _descendant_org_group_ids(db, direct_role_group_ids)
        user_ids.update(
            present(db.scalars(  # query-order-ok: collected into a set
                select(OrgGroupMember.user_id).where(
                    OrgGroupMember.org_group_id.in_(all_direct_role_group_ids), OrgGroupMember.user_id.is_not(None)
                )
            ).all())
        )

    # Source 7: project-referencing group members granted exactly `role` —
    # resolved via `_direct_project_member_ids_base`, same non-recursive
    # direction as `_direct_project_member_ids`'s own third arm.
    SourceProject = aliased(Project)
    project_ref_source_ids = set(
        present(db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.source_project_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .join(Project, Project.id == ProjectGroup.project_id)
            .join(SourceProject, SourceProject.id == ProjectGroupMember.source_project_id)
            .where(
                ProjectGroup.project_id == project_id, ProjectGroupRole.role == role,
                ProjectGroupMember.source_project_id.is_not(None),
                SourceProject.organization_id == Project.organization_id,
            )
        ).all())
    )
    for source_id in project_ref_source_ids:
        user_ids |= _direct_project_member_ids_base(db, source_id)

    return user_ids


def _forward_contributed_member_ids(db: Session, project_id: UUID) -> set[UUID]:
    """Set-returning sibling of `_forward_inherited_roles`, for
    `get_project_member_user_ids`: walks `project_id`'s parent chain
    upward exactly the same way (breaking at the first ancestor whose mode
    is NONE), applying each hop's own mode — `MIRROR_ALL`/`MEMBER_ONLY`
    union in the ancestor's full `_direct_project_member_ids` (not
    `_direct_effective_project_roles`, so `ORG_WIDE` stays excluded — see
    that helper's docstring), `MIRROR_ROLE` unions in only the holders of
    the specific filtered role (`_direct_project_role_holder_ids`) — for
    notification purposes, any forward-inherited grant counts as real
    membership (decision 5 in docs/decisions.md), but only for users who
    actually gain something from it.
    """
    contributed: set[UUID] = set()
    visited: set[UUID] = {project_id}
    current_id = project_id
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = db.execute(  # query-order-ok: unique key (project id)
            select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id == current_id)
        ).first()
        if row is None or row.role_inheritance_mode == ProjectRoleInheritanceMode.NONE or row.parent_project_id is None:
            break
        parent_id = row.parent_project_id
        if parent_id in visited:
            break
        visited.add(parent_id)
        if row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
            if row.role_inheritance_filter_role is not None:
                contributed |= _direct_project_role_holder_ids(db, parent_id, row.role_inheritance_filter_role)
        else:
            contributed |= _direct_project_member_ids(db, parent_id)
        current_id = parent_id
    return contributed


def _forward_inherited_roles(db: Session, user_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Walks `project_id`'s parent chain upward, applying each hop's own
    `role_inheritance_mode` to that ancestor's *direct* roles (never an
    ancestor's own inherited roles) — source 5 of the module docstring.
    Breaks at the first ancestor whose mode is NONE, or that has no parent.
    Iterative, visited-set guarded — never recursive, never unbounded.
    """
    inherited: set[ProjectRole] = set()
    visited: set[UUID] = {project_id}
    current_id = project_id
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = _project_inheritance_row(db, current_id)
        if row is None:
            break
        parent_id, mode, filter_role = row
        if mode == ProjectRoleInheritanceMode.NONE or parent_id is None:
            break
        if parent_id in visited:
            break
        visited.add(parent_id)
        parent_roles = _direct_effective_project_roles(db, user_id, parent_id)
        if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
            inherited |= parent_roles
        elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
            if filter_role is not None and filter_role in parent_roles:
                inherited.add(filter_role)
        elif mode == ProjectRoleInheritanceMode.MEMBER_ONLY:
            if parent_roles:
                inherited.add(ProjectRole.MEMBER)
        current_id = parent_id
    return inherited


def _member_source_rows(
    db: Session, frontier: set[UUID]
) -> list[tuple[UUID, UUID, ProjectRoleInheritanceMode, ProjectRole | None]]:
    """One BFS layer for the member-source (reverse) walk: every
    `(project_id, source_project_id, mirror_mode, mirror_filter_role)` row
    owned by any project in `frontier`, live-revalidated to require
    `source_project.organization_id == project.organization_id` (same
    organisation only — generalized from the original strict-parent/child
    requirement, see `models.project.ProjectMemberSource`'s docstring) and
    `source_project_id != project_id` (no self-reference). Shared by
    `_member_source_derived_roles`/`_member_source_contributed_user_ids`/
    `_member_source_role_holder_ids`/`get_effective_project_members_with_
    provenance` below.
    """
    if not frontier:
        return []
    OwnerProject = aliased(Project)
    return [
        (project_id, source_project_id, mode, filter_role)
        for project_id, source_project_id, mode, filter_role in db.execute(
            select(
                ProjectMemberSource.project_id,
                ProjectMemberSource.source_project_id,
                ProjectMemberSource.mirror_mode,
                ProjectMemberSource.mirror_filter_role,
            )
            .join(Project, Project.id == ProjectMemberSource.source_project_id)
            .join(OwnerProject, OwnerProject.id == ProjectMemberSource.project_id)
            .where(
                ProjectMemberSource.project_id.in_(frontier),
                Project.organization_id == OwnerProject.organization_id,
                ProjectMemberSource.source_project_id != ProjectMemberSource.project_id,
            )
            .order_by(ProjectMemberSource.created_at, ProjectMemberSource.id)
        ).all()
        if source_project_id is not None  # always true: the join above matched it to a project
    ]


def _member_source_rows_cached(
    db: Session, frontier: set[UUID]
) -> list[tuple[UUID, UUID, ProjectRoleInheritanceMode, ProjectRole | None]]:
    """`_member_source_rows`, serving any project already in the request memo (preloaded by `prefetch_project_roles` or
    read earlier in the block) from it and querying only the rest."""
    memo = _user_lookup_memo.get()
    if memo is None:
        return _member_source_rows(db, frontier)
    rows: list = []
    missing: set[UUID] = set()
    for project_id in frontier:
        cached = memo.get(("member_source_rows", project_id))
        if cached is None:
            missing.add(project_id)
        else:
            rows.extend(cached)
    read: dict[UUID, list] = {project_id: [] for project_id in missing}
    for row in _member_source_rows(db, missing):
        read[row[0]].append(row)
        rows.append(row)
    memo.update({("member_source_rows", project_id): tuple(found) for project_id, found in read.items()})
    return rows


def _direct_project_roles_excluding_org_wide(db: Session, user_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """The roles `_member_source_derived_roles`'s `MIRROR_ALL` case mirrors: those of `_direct_effective_project_roles`
    held personally or through a group with people of its own (direct, same-project group, nested org group and direct
    org-group role), so two grants that name no person are left out.

    `ProjectVisibility.ORG_WIDE` is left out for the reason `_direct_project_member_ids` gives: an org-wide source
    project must never flow its entire organisation's implicit membership through the member-source mechanism as if it
    were an explicit grant. A project-referencing group (source 7) is left out because it is one hop only: mirroring it
    would pass a third project's members on.
    """
    by_kind = _direct_effective_project_roles_by_kind(db, user_id, project_id)
    return set(_flatten_by_kind({
        kind: held for kind, held in by_kind.items() if kind not in ("direct_org_wide", "direct_project_ref")
    }))


def _member_source_derived_roles(db: Session, user_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """The roles `user_id` gains on `project_id` via the member-source
    mechanism — source 6 of the module docstring. Walks *down* through
    `project_id`'s own `ProjectMemberSource` list, breadth-first, applying
    each row's own `mirror_mode`/`mirror_filter_role` to that row's source
    project: `MIRROR_ALL` mirrors the user's actual direct roles there
    (`_direct_project_roles_excluding_org_wide`), `MIRROR_ROLE` mirrors
    exactly `mirror_filter_role` if the user directly holds it there, and
    `MEMBER_ONLY` (the default, and the only behavior any row created
    before this generalization can have) grants bare `MEMBER` if the user
    has any direct role there — byte-identical to the original behavior.
    Then continues into that source's own member-source list in turn,
    regardless of which mode granted access at this hop, so a grandchild's
    members reach the grandparent only if both the grandchild and the
    intermediate hop have opted in via their own lists. Never reads a
    source's forward-inherited roles — only its direct ones — per the
    module docstring's decoupling note.

    Iterative (not recursive) and capped at
    `_PROJECT_INHERITANCE_ITERATION_CAP` layers, matching every other
    unlimited-depth tree walk in this module — this runs on essentially
    every RBAC check.
    """
    granted: set[ProjectRole] = set()
    visited: set[UUID] = {project_id}
    frontier: set[UUID] = {project_id}
    iterations = 0
    while frontier and iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        rows = _member_source_rows_cached(db, frontier)
        next_frontier: set[UUID] = set()
        for _owner_id, source_id, mode, filter_role in rows:
            if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
                granted |= _direct_project_roles_excluding_org_wide(db, user_id, source_id)
            elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
                if filter_role is not None and user_id in _memoized(
                    db, ("direct_role_holders", source_id, filter_role),
                    functools.partial(_direct_project_role_holder_ids, db, source_id, filter_role),
                ):
                    granted.add(filter_role)
            else:  # MEMBER_ONLY — also the default/backward-compatible behavior
                if user_id in _memoized(
                    db, ("direct_members", source_id), functools.partial(_direct_project_member_ids, db, source_id),
                ):
                    granted.add(ProjectRole.MEMBER)
            if source_id not in visited:
                next_frontier.add(source_id)
        visited |= next_frontier
        frontier = next_frontier
    return granted


def _group_forward_inherited_roles(db: Session, org_group_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Group-scoped counterpart to `_forward_inherited_roles` — walks
    `project_id`'s parent chain upward the same way (same iteration cap,
    same break conditions), but at each hop reads that ancestor's own
    *direct* `OrgGroupProjectRole` grant for `org_group_id` (source 8 of
    the module docstring) instead of a user's combined direct roles.

    Serves the per-group "convert inherited to direct" action
    (`materialize_inherited_access_for_group` in routers/projects.py), which needs an org group's own
    forward-inherited role on this project independent of any member; `_forward_inherited_roles` is per user.
    Live cross-tenant re-check (`OrgGroup.organization_id == Project.organization_id`) at each hop, matching every other
    `OrgGroupProjectRole` read in this module.
    """
    inherited: set[ProjectRole] = set()
    visited: set[UUID] = {project_id}
    current_id = project_id
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = db.execute(  # query-order-ok: unique key (project id)
            select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id == current_id)
        ).first()
        if row is None or row.role_inheritance_mode == ProjectRoleInheritanceMode.NONE or row.parent_project_id is None:
            break
        parent_id = row.parent_project_id
        if parent_id in visited:
            break
        visited.add(parent_id)
        parent_roles = set(
            db.scalars(
                select(OrgGroupProjectRole.role)
                .join(OrgGroup, OrgGroup.id == OrgGroupProjectRole.org_group_id)
                .join(Project, Project.id == OrgGroupProjectRole.project_id)
                .where(
                    OrgGroupProjectRole.org_group_id == org_group_id,
                    OrgGroupProjectRole.project_id == parent_id,
                    OrgGroup.organization_id == Project.organization_id,
                )
            ).all()
        )
        if row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ALL:
            inherited |= parent_roles
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
            if row.role_inheritance_filter_role is not None and row.role_inheritance_filter_role in parent_roles:
                inherited.add(row.role_inheritance_filter_role)
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MEMBER_ONLY:
            if parent_roles:
                inherited.add(ProjectRole.MEMBER)
        current_id = parent_id
    return inherited


def _group_member_source_inherited_roles(db: Session, org_group_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Group-scoped counterpart to `_member_source_derived_roles` — same
    breadth-first walk down `project_id`'s `ProjectMemberSource` list (same
    iteration cap, same `_member_source_rows` frontier expansion), but at
    each hop reads that source's own direct `OrgGroupProjectRole` grant for
    `org_group_id` instead of a user's direct roles there. See
    `_group_forward_inherited_roles`'s docstring for why this group-scoped
    read exists alongside the user-scoped original."""
    inherited: set[ProjectRole] = set()
    visited: set[UUID] = {project_id}
    frontier: set[UUID] = {project_id}
    iterations = 0
    while frontier and iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        rows = _member_source_rows(db, frontier)
        next_frontier: set[UUID] = set()
        for _owner_id, source_id, mode, filter_role in rows:
            source_roles = set(
                db.scalars(
                    select(OrgGroupProjectRole.role)
                    .join(OrgGroup, OrgGroup.id == OrgGroupProjectRole.org_group_id)
                    .join(Project, Project.id == OrgGroupProjectRole.project_id)
                    .where(
                        OrgGroupProjectRole.org_group_id == org_group_id,
                        OrgGroupProjectRole.project_id == source_id,
                        OrgGroup.organization_id == Project.organization_id,
                    )
                ).all()
            )
            if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
                inherited |= source_roles
            elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
                if filter_role is not None and filter_role in source_roles:
                    inherited.add(filter_role)
            else:  # MEMBER_ONLY
                if source_roles:
                    inherited.add(ProjectRole.MEMBER)
            if source_id not in visited:
                next_frontier.add(source_id)
        visited |= next_frontier
        frontier = next_frontier
    return inherited


def get_group_inherited_project_roles(db: Session, org_group_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Union of an org group's own forward-inherited and member-source-
    inherited roles on `project_id` — the group-level analogue of what
    `get_effective_project_members_with_provenance` computes per user,
    scoped to a single group's own `OrgGroupProjectRole` grants rather than
    any user's combined effective access.

    Powers `POST /{project_id}/materialize-inherited-access/group/
    {org_group_id}`:
    whether this group has anything inherited worth converting to a direct
    `OrgGroupProjectRole` grant, and if so, which role ranks highest. Does
    not include the group's own already-direct grants on `project_id`
    itself — callers compare against those separately (the same
    idempotency shape `materialize_inherited_access`'s own per-user rank
    comparison already uses)."""
    return _group_forward_inherited_roles(db, org_group_id, project_id) | _group_member_source_inherited_roles(
        db, org_group_id, project_id
    )


def _member_source_contributed_user_ids(db: Session, project_id: UUID) -> set[UUID]:
    """Set-returning sibling of `_member_source_derived_roles`, for
    `get_project_member_user_ids` — any user who gains *any* role via the
    member-source mechanism counts as contributed, regardless of which
    specific role each hop's `mirror_mode` grants."""
    contributed: set[UUID] = set()
    visited: set[UUID] = {project_id}
    frontier: set[UUID] = {project_id}
    iterations = 0
    while frontier and iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        rows = _member_source_rows(db, frontier)
        next_frontier: set[UUID] = set()
        for _owner_id, source_id, mode, filter_role in rows:
            if mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
                if filter_role is not None:
                    contributed |= _direct_project_role_holder_ids(db, source_id, filter_role)
            else:
                contributed |= _direct_project_member_ids(db, source_id)
            if source_id not in visited:
                next_frontier.add(source_id)
        visited |= next_frontier
        frontier = next_frontier
    return contributed


def _member_source_role_holder_ids(db: Session, project_id: UUID, role: ProjectRole) -> set[UUID]:
    """Role-scoped sibling of `_member_source_contributed_user_ids`, for
    `get_project_users_by_role` — same BFS, but only accumulates users who
    gain exactly `role` via the mechanism (so e.g. a `MIRROR_ALL` row can
    contribute a `PROJECT_MANAGER` notification target, not just `MEMBER`,
    matching what `_member_source_derived_roles` would actually grant that
    user)."""
    holder_ids: set[UUID] = set()
    visited: set[UUID] = {project_id}
    frontier: set[UUID] = {project_id}
    iterations = 0
    while frontier and iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        rows = _member_source_rows(db, frontier)
        next_frontier: set[UUID] = set()
        for _owner_id, source_id, mode, filter_role in rows:
            if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
                holder_ids |= _direct_project_role_holder_ids(db, source_id, role)
            elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
                if filter_role == role:
                    holder_ids |= _direct_project_role_holder_ids(db, source_id, role)
            elif role == ProjectRole.MEMBER:  # MEMBER_ONLY
                holder_ids |= _direct_project_member_ids(db, source_id)
            if source_id not in visited:
                next_frontier.add(source_id)
        visited |= next_frontier
        frontier = next_frontier
    return holder_ids


def get_effective_project_roles(db: Session, user_id: UUID, project_id: UUID) -> set[ProjectRole]:
    """Returns the set of project roles a user effectively holds.

    See module docstring for the resolution algorithm (eight sources:
    direct, direct group, nested-org-group, project-referencing group,
    org-wide visibility, forward inheritance, member-source inheritance,
    direct org-group role).

    Memoized per (user, project) inside `memoize_user_lookups` — a bulk
    read-only caller such as `list_projects` otherwise resolves the same
    project more than once. Always returns a fresh set.
    """
    def compute() -> frozenset[ProjectRole]:
        roles = _direct_effective_project_roles(db, user_id, project_id)
        roles |= _forward_inherited_roles(db, user_id, project_id)
        roles |= _member_source_derived_roles(db, user_id, project_id)
        return frozenset(_normalize(roles))

    return set(_memoized(db, ("project_roles", user_id, project_id), compute))


def _direct_project_managers(db: Session, project_id: UUID) -> set[UUID]:
    """Returns the user ids who hold (directly or via group) the manager
    role on `project_id` itself — no inheritance. The "concrete,
    individually accountable users" building block
    `get_effective_project_managers` extends with forward-inherited
    managers.

    A `ProjectGroup`'s *direct user* members (`ProjectGroupMember.user_id`)
    DO count towards this — unlike a nested org group or an org group's own
    direct `OrgGroupProjectRole` grant, neither of which this function
    resolves at all (see `revoke_group_project_role`'s own docstring for
    why those two are deliberately excluded from the C-U-08 floor). A group's manager-role status is
    read by joining through `ProjectGroupRole` (a group holds zero, one or several roles).
    """
    manager_ids: set[UUID] = set(
        db.scalars(
            select(UserProjectRole.user_id).where(
                UserProjectRole.project_id == project_id,
                UserProjectRole.role == ProjectRole.PROJECT_MANAGER,
            )
        ).all()
    )
    manager_ids.update(
        present(db.scalars(  # query-order-ok: collected into a set
            select(ProjectGroupMember.user_id)
            .join(ProjectGroup, ProjectGroup.id == ProjectGroupMember.project_group_id)
            .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
            .where(
                ProjectGroup.project_id == project_id,
                ProjectGroupRole.role == ProjectRole.PROJECT_MANAGER,
                ProjectGroupMember.user_id.is_not(None),
            )
        ).all())
    )
    return manager_ids


def get_effective_project_managers(
    db: Session,
    project_id: UUID,
    *,
    mode_override: ProjectRoleInheritanceMode | None = None,
    filter_role_override_set: bool = False,
    filter_role_override: ProjectRole | None = None,
    parent_override_set: bool = False,
    parent_override: UUID | None = None,
) -> set[UUID]:
    """Returns the user ids who hold the manager role on `project_id`,
    directly/via group, plus (per decision 7 in docs/decisions.md) anyone
    who holds it via forward inheritance — only `MIRROR_ALL` and
    `MIRROR_ROLE` filtered to `PROJECT_MANAGER` can ever contribute one;
    `MEMBER_ONLY` and the member-source mechanism never can, since both cap
    at `MEMBER` by construction.

    Used to enforce "a project must have at least one project manager" (C-U-08) and the org-removal
    fallback rule (C-U-09); an inherited manager is a concrete, accountable user for these purposes too.

    The `*_override` parameters let a caller ask "what would the manager
    set be if `project_id`'s own `role_inheritance_mode`/
    `role_inheritance_filter_role`/`parent_project_id` were set to these
    values instead" — used by `routers.projects.update_project` to validate
    a *proposed* change (disabling inheritance, reparenting) before
    committing it, inside the same row lock as the write
    (`lock_project_for_update`) to avoid a TOCTOU window. `parent_override` takes
    effect only when `parent_override_set=True` and `filter_role_override` only when
    `filter_role_override_set=True`, each independently, so a caller can override
    one of mode/filter_role/parent without the others.
    """
    manager_ids = _direct_project_managers(db, project_id)

    visited: set[UUID] = {project_id}
    current_id = project_id
    first_hop = True
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = db.execute(  # query-order-ok: unique key (project id)
            select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id == current_id)
        ).first()
        if row is None:
            break
        # Overrides apply at the first hop only (the project's own hypothetical settings); later hops use stored values.
        if first_hop:
            mode = mode_override if mode_override is not None else row.role_inheritance_mode
            filter_role = filter_role_override if filter_role_override_set else row.role_inheritance_filter_role
            parent_id = parent_override if parent_override_set else row.parent_project_id
            first_hop = False
        else:
            mode, filter_role, parent_id = row.role_inheritance_mode, row.role_inheritance_filter_role, row.parent_project_id

        if mode == ProjectRoleInheritanceMode.NONE or parent_id is None:
            break
        if parent_id in visited:
            break
        visited.add(parent_id)
        if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
            manager_ids |= _direct_project_managers(db, parent_id)
        elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE and filter_role == ProjectRole.PROJECT_MANAGER:
            manager_ids |= _direct_project_managers(db, parent_id)
        # MEMBER_ONLY, or MIRROR_ROLE filtered to a role other than
        # PROJECT_MANAGER, contributes no managers at this hop — but the
        # walk still continues to the next hop up, exactly like
        # `_forward_inherited_roles`: only mode == NONE stops it.
        current_id = parent_id

    return manager_ids


def is_inherited_manager(db: Session, user_id: UUID, project_id: UUID) -> bool:
    """True if `user_id` would hold `PROJECT_MANAGER` on `project_id` via
    forward inheritance alone, independent of any direct/group role they
    also happen to hold on `project_id` itself.

    Used by `routers.projects.revoke_project_role`'s C-U-08 guard: without
    this, `managers == {user_id}` (the "is this the project's only
    effective manager" check) can't distinguish "removing this user's
    direct role would leave zero managers" from "this user is both a
    direct *and* an inherited manager, so removing the direct role is
    safe"; the plain check would over-block the latter.
    """
    return ProjectRole.PROJECT_MANAGER in _forward_inherited_roles(db, user_id, project_id)


def lock_project_for_update(db: Session, project_id: UUID, *, for_counter: bool = False) -> None:
    """Acquires a Postgres row lock on the project for the rest of the
    current transaction.

    Serializes concurrent "is this the project's last manager?" checks
    (`revoke_project_role`, `remove_project_group_member`,
    `leave_organization`, `deactivate_org_user`'s C-U-09 fallback) against
    each other. Without this, two concurrent removals — e.g. an org admin
    revoking manager A's role while manager B simultaneously leaves the org
    — can each independently observe the other as still-present backup and
    both proceed, leaving the project with zero managers even though each
    individual check correctly enforced C-U-08 against the state it saw.

    Also reused by
    `services.sequences._next_sequence` to serialize concurrent per-project
    sequence-number generation the same way — the same "two transactions
    both read the pre-increment value, both increment, one overwrites the
    other's write" race, just for a counter instead of a manager count.

    The lock is `FOR NO KEY UPDATE`, not `FOR UPDATE`: both exclude another such lock (so the guards and the counter
    stay serialised), but only `FOR UPDATE` also blocks the `KEY SHARE` lock every foreign-key check on `projects` takes,
    which stalled every other insert for the project (audit events, comments, versions) behind a creating request.
    Under load that lock took 0.9 s on average and capped a six-worker stack at about 240 requests per second.

    Args:
        db: Active session.
        project_id: The project to lock.
        for_counter: True when the lock serialises only a sequence counter, which the caller re-reads itself; the
            request's kept lookups (`lookup_cache`) then stay. A guard leaves it False, so what it checks next is read
            afresh.
    """
    statement = select(Project.id).where(Project.id == project_id).with_for_update(key_share=True)
    db.execute(statement, execution_options=lookup_cache.KEEPS_LOOKUPS if for_counter else {})


def lock_projects_for_update(db: Session, project_ids: Collection[UUID]) -> None:
    """`lock_project_for_update` for several projects in one statement, taken in id order so two bulk callers cannot
    deadlock each other."""
    db.execute(select(Project.id).where(Project.id.in_(project_ids)).order_by(Project.id).with_for_update(key_share=True))


def projects_where_manager(db: Session, user_id: UUID, project_ids: Collection[UUID]) -> set[UUID]:
    """The projects among `project_ids` on which the user effectively holds `PROJECT_MANAGER`, by any source.

    Resolved from bulk reads, so the statements do not grow with the number of projects. Every manager
    `get_effective_project_managers` counts for a project holds the role here too, so a project outside this set
    cannot lose a manager when the user leaves.

    Args:
        db: Database session.
        user_id: The user.
        project_ids: The projects to resolve.

    Returns:
        The subset of `project_ids` the user manages.
    """
    with memoize_user_lookups():
        prefetch_project_roles(db, user_id, project_ids)
        return {pid for pid in project_ids if ProjectRole.PROJECT_MANAGER in get_effective_project_roles(db, user_id, pid)}


def lock_organization_for_update(db: Session, organization_id: UUID, *, for_counter: bool = False) -> None:
    """Acquires a Postgres row lock on the organisation for the rest of the
    current transaction, serializing concurrent org-membership-count-
    sensitive operations (currently: `leave_organization`'s sole-admin
    check) against each other — see `lock_project_for_update` for the same
    race shape one level up, and for `for_counter`."""
    statement = select(Organization.id).where(Organization.id == organization_id).with_for_update(key_share=True)
    db.execute(statement, execution_options=lookup_cache.KEEPS_LOOKUPS if for_counter else {})


def lock_row_for_update(db: Session, model: type[DeclarativeBase], row_id: UUID) -> None:
    """Acquires a Postgres row lock on one row of `model` (anything with an `id`
    primary key) for the rest of the current transaction.

    Used by every versioned record (Requirement, Strategy, Guiding
    Principle, Persona, Stakeholder, Stakeholder Need, Risk) to serialise
    concurrent edits: each edit closes the current version and inserts the next,
    so two unserialised edits both read version N and the loser dies on the
    `(record, version_number)` unique constraint with a 500. Taking this lock
    on the identity row *before* reading the current version makes the second
    edit wait, then apply on top of the first. Reads of the version must happen
    after the lock is taken.

    `tests/test_versioned_update_locks.py` fails when a path that writes a next
    version does not take it first, so a new versioned type cannot skip it. A row this transaction has already locked
    is not locked again.
    """
    held: set[tuple[type, UUID]] = db.info.setdefault(_HELD_ROW_LOCKS, set())
    if (model, row_id) in held:
        return
    primary_key = sa_inspect(model).primary_key[0]
    db.execute(select(primary_key).where(primary_key == row_id).with_for_update(key_share=True))
    held.add((model, row_id))


#: `Session.info` key of the row locks the open transaction already holds, so a path that locks a row its caller locked
#: does not repeat the statement (a repeat also discards the request's kept lookups).
_HELD_ROW_LOCKS = "held_row_locks"


@event.listens_for(Session, "after_transaction_end")
def _forget_held_row_locks(session: Session, _transaction: object) -> None:
    """Clears the recorded row locks when any transaction or savepoint ends, because a rolled-back savepoint releases the
    locks taken inside it; a lock requested afterwards is taken again."""
    session.info.pop(_HELD_ROW_LOCKS, None)


def get_project_users_by_role(db: Session, project_id: UUID, role: ProjectRole) -> set[UUID]:
    """Returns the user ids who effectively hold `role` on `project_id` —
    direct, group, or nested-org-group (`_direct_project_role_holder_ids`),
    plus forward-inherited holders of that same role (decision 5 in
    docs/decisions.md: an inherited role is real access, so it counts for
    notification targeting the same as `get_project_member_user_ids`
    already does — a user who is only a `PROJECT_MANAGER` of a project via
    `role_inheritance_mode=MIRROR_ALL`/`MIRROR_ROLE` has real approval
    authority and must not silently miss change-request notifications
    (`routers.change_requests.py`) just because their role came from a
    parent). Member-source contribution is included too, for the same
    reason, scoped to whatever `role` each `ProjectMemberSource`
    row's own `mirror_mode` grants (`_member_source_role_holder_ids`).

    Nested-org-group holders are included, as in `get_effective_project_roles`; `_direct_project_managers`
    excludes them because C-U-08's manager floor counts only concrete, accountable users.
    """
    user_ids = _direct_project_role_holder_ids(db, project_id, role)

    visited: set[UUID] = {project_id}
    current_id = project_id
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = db.execute(  # query-order-ok: unique key (project id)
            select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id == current_id)
        ).first()
        if row is None or row.role_inheritance_mode == ProjectRoleInheritanceMode.NONE or row.parent_project_id is None:
            break
        parent_id = row.parent_project_id
        if parent_id in visited:
            break
        visited.add(parent_id)
        if row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ALL:
            user_ids |= _direct_project_role_holder_ids(db, parent_id, role)
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ROLE:
            if row.role_inheritance_filter_role == role:
                user_ids |= _direct_project_role_holder_ids(db, parent_id, role)
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MEMBER_ONLY and role == ProjectRole.MEMBER:
            user_ids |= _direct_project_member_ids(db, parent_id)
        current_id = parent_id

    user_ids |= _member_source_role_holder_ids(db, project_id, role)

    return user_ids


def get_project_member_user_ids(db: Session, project_id: UUID) -> set[UUID]:
    """Returns every user id with any access to a project, for broadcast-style
    notifications (C-N-01) — direct roles, direct group membership, members
    of org groups nested into a project group, plus (decision 5 in
    docs/decisions.md) forward-inherited and member-source-inherited users.
    `ProjectVisibility.ORG_WIDE`'s baseline grant stays excluded throughout,
    same as before hierarchical projects existed — see
    `_direct_project_member_ids`'s docstring.
    """
    user_ids = _direct_project_member_ids(db, project_id)
    user_ids |= _forward_contributed_member_ids(db, project_id)
    user_ids |= _member_source_contributed_user_ids(db, project_id)
    return user_ids


def get_effective_project_members_with_provenance(db: Session, project_id: UUID) -> dict[UUID, list[dict]]:
    """Returns, for every user with any effective role on `project_id`, a
    list of provenance entries — `{kind, role, via_project_id, via_mode,
    via_group_id, via_group_name}` — powering `GET /{id}/effective-members`
    (decision 10 in
    docs/decisions.md: project admin views must show whether a user's
    access is direct or inherited, and how) and
    `POST /{id}/materialize-inherited-access` (decision 9: converting
    currently-inherited access to direct roles before disabling
    inheritance). A user can appear multiple times if they have more than
    one source (e.g. a direct `STAKEHOLDER` grant plus a forward-inherited
    `PROJECT_MANAGER`) — both entries are returned, not collapsed.

    `kind` is one of:
      - `"direct_role"`: a genuine, individually-revocable `UserProjectRole`
        row on `project_id` itself.
      - `"direct_group"`: same-project `ProjectGroup` membership —
        `via_group_id`/`via_group_name` name that `ProjectGroup`.
      - `"direct_org_group"`: an org group nested into a same-project
        `ProjectGroup` — `via_group_id`/`via_group_name` name that
        `OrgGroup` (not the wrapping `ProjectGroup`).
      - `"direct_project_ref"`: a `ProjectGroup` whose members are defined
        as "another project's direct members" (`ProjectGroupMember.
        source_project_id`) — `via_group_id`/`via_group_name` name that
        `ProjectGroup`.
      - `"direct_org_wide"`: `ProjectVisibility.ORG_WIDE`'s baseline MEMBER
        grant.
      - `"direct_org_group_role"`: an org group holding a role on
        `project_id` *directly* (`OrgGroupProjectRole`) — distinct from
        `"direct_org_group"` above, which means "nested inside a
        `ProjectGroup`" — `via_group_id`/`via_group_name` name that
        `OrgGroup`. Also a genuine, individually-revocable row (via
        `DELETE /{project_id}/group-roles/{org_group_id}/{role}`), just not
        one scoped to a single user the way `"direct_role"` is.
        (`"direct_role"`/`"direct_group"`/`"direct_org_group"`/
        `"direct_project_ref"`/`"direct_org_wide"` were split from a single
        collapsed `"direct"` kind — see `_direct_effective_project_roles_
        by_kind`'s docstring for why: only `"direct_role"` (and
        `"direct_org_group_role"` for a group-scoped equivalent) is safe to
        offer as freely toggle-off-able in a UI, since `DELETE /
        {project_id}/roles/{user_id}/{role}` only ever deletes
        `UserProjectRole` rows — treating any of the other three
        group/org-wide kinds as equally revocable would silently no-op.)
      - `"forward_inherited"`: via `role_inheritance_mode`, with
        `via_project_id` naming the ancestor hop that contributed it and
        `via_mode` naming that hop's mode.
      - `"member_source_inherited"`: via the `ProjectMemberSource`
        mechanism — `role`/`via_mode` reflect the contributing hop's own
        `mirror_mode` (`mirror_all`/`mirror_role`/`member_only`) and `via_project_id` names that hop's source
        project.

    It considers every user in the organisation, reading each source once for all of them. A caller that also needs
    `get_effective_project_roles` for the people returned opens `memoize_user_lookups` around both, and the roles are
    then answered from what this read.
    """
    with memoize_user_lookups():
        return _effective_project_members_with_provenance(db, project_id)


def _effective_project_members_with_provenance(db: Session, project_id: UUID) -> dict[UUID, list[dict]]:
    """The body of `get_effective_project_members_with_provenance`, inside its `memoize_user_lookups` block."""
    project = db.get(Project, project_id)
    if project is None:
        return {}
    result: dict[UUID, list[dict]] = {}
    candidate_user_ids = set(
        db.scalars(select(UserOrgRole.user_id).where(UserOrgRole.organization_id == project.organization_id)).all()
    )

    _prefetch_direct_roles(db, candidate_user_ids, [project_id])
    for user_id in candidate_user_ids:
        by_kind = _direct_effective_project_roles_by_kind(db, user_id, project_id)
        for kind, roles in by_kind.items():
            for entry in roles:
                via_group_id: UUID | None = None
                via_group_name: str | None = None
                if isinstance(entry, tuple):
                    entry_role, via_group_id, via_group_name = entry
                else:
                    entry_role = entry
                result.setdefault(user_id, []).append(
                    {
                        "kind": kind, "role": entry_role, "via_project_id": None, "via_mode": None,
                        "via_group_id": via_group_id, "via_group_name": via_group_name,
                    }
                )

    visited: set[UUID] = {project_id}
    current_id = project_id
    iterations = 0
    while iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        iterations += 1
        row = db.execute(  # query-order-ok: unique key (project id)
            select(Project.parent_project_id, Project.role_inheritance_mode, Project.role_inheritance_filter_role)
            .where(Project.id == current_id)
        ).first()
        if row is None or row.role_inheritance_mode == ProjectRoleInheritanceMode.NONE or row.parent_project_id is None:
            break
        parent_id = row.parent_project_id
        if parent_id in visited:
            break
        visited.add(parent_id)
        _prefetch_direct_roles(db, candidate_user_ids, [parent_id])
        if row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ALL:
            for user_id in candidate_user_ids:
                for role in _direct_effective_project_roles(db, user_id, parent_id):
                    result.setdefault(user_id, []).append(
                        {
                            "kind": "forward_inherited", "role": role, "via_project_id": parent_id,
                            "via_mode": "mirror_all", "via_group_id": None, "via_group_name": None,
                        }
                    )
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ROLE and row.role_inheritance_filter_role is not None:
            for user_id in _direct_project_role_holder_ids(db, parent_id, row.role_inheritance_filter_role):
                result.setdefault(user_id, []).append(
                    {
                        "kind": "forward_inherited", "role": row.role_inheritance_filter_role,
                        "via_project_id": parent_id, "via_mode": "mirror_role",
                        "via_group_id": None, "via_group_name": None,
                    }
                )
        elif row.role_inheritance_mode == ProjectRoleInheritanceMode.MEMBER_ONLY:
            for user_id in _direct_project_member_ids(db, parent_id):
                result.setdefault(user_id, []).append(
                    {
                        "kind": "forward_inherited", "role": ProjectRole.MEMBER,
                        "via_project_id": parent_id, "via_mode": "member_only",
                        "via_group_id": None, "via_group_name": None,
                    }
                )
        current_id = parent_id

    ms_visited: set[UUID] = {project_id}
    ms_frontier: set[UUID] = {project_id}
    ms_iterations = 0
    while ms_frontier and ms_iterations < _PROJECT_INHERITANCE_ITERATION_CAP:
        ms_iterations += 1
        rows = _member_source_rows(db, ms_frontier)
        next_frontier: set[UUID] = set()
        for _owner_id, source_id, mode, filter_role in rows:
            if mode == ProjectRoleInheritanceMode.MIRROR_ALL:
                _prefetch_direct_roles(db, candidate_user_ids, [source_id])
                for user_id in candidate_user_ids:
                    for role in _direct_project_roles_excluding_org_wide(db, user_id, source_id):
                        result.setdefault(user_id, []).append(
                            {
                                "kind": "member_source_inherited", "role": role,
                                "via_project_id": source_id, "via_mode": "mirror_all",
                                "via_group_id": None, "via_group_name": None,
                            }
                        )
            elif mode == ProjectRoleInheritanceMode.MIRROR_ROLE and filter_role is not None:
                for user_id in _direct_project_role_holder_ids(db, source_id, filter_role):
                    result.setdefault(user_id, []).append(
                        {
                            "kind": "member_source_inherited", "role": filter_role,
                            "via_project_id": source_id, "via_mode": "mirror_role",
                            "via_group_id": None, "via_group_name": None,
                        }
                    )
            else:  # MEMBER_ONLY
                for user_id in _direct_project_member_ids(db, source_id):
                    result.setdefault(user_id, []).append(
                        {
                            "kind": "member_source_inherited", "role": ProjectRole.MEMBER,
                            "via_project_id": source_id, "via_mode": "member_only",
                            "via_group_id": None, "via_group_name": None,
                        }
                    )
            if source_id not in ms_visited:
                next_frontier.add(source_id)
        ms_visited |= next_frontier
        ms_frontier = next_frontier

    return result


def require_server_admin(request: Request, current_user: User = Depends(get_current_user)) -> User:
    """FastAPI dependency requiring the cross-tenant server admin role (I-M-05).

    Personal Access Tokens can never satisfy this, even for a genuine
    server admin's own token: a PAT's whole design is "which orgs can it
    access," which is meaningless for a deployment-wide action — I-M-05's
    "server admin does not give access to data within organisations"
    extends naturally to treating a PAT as an inherently org-scoped
    credential, full stop.
    """
    if getattr(request.state, "pat_allowed_org_ids", None) is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Personal access tokens cannot be used for server administration.")
    if not current_user.is_server_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Server admin permission required.")
    return current_user


def require_server_role(*allowed: ServerRole):
    """FastAPI dependency factory requiring one of the given server-tier
    roles, granted via `UserServerRole`.

    Composes with `User.is_server_admin` by design, not left for later
    discovery: a genuine server admin always passes, regardless of
    which specific `allowed` roles were requested — the same "a higher tier
    already retains full access without needing every narrower role
    explicitly granted too" principle `require_org_role`'s own callers rely
    on for `ORG_ADMIN`, and the one `require_module_role`
    extends to module-contributed roles. `ServerRole.SERVER_ADMIN` itself is
    never checked against a `UserServerRole` row — see that enum member's
    docstring for why `is_server_admin` remains its sole source of truth.

    Like `require_server_admin`, PATs can never satisfy this: a PAT is an
    inherently org-scoped credential (see `require_server_admin`'s
    docstring), which is meaningless for the deployment-wide/cross-org
    actions server-tier roles such as `MODULE_ADMINISTRATOR` gate — e.g.
    `backend/app/routers/system.py`'s module-entitlement admin endpoints.
    """

    def _dependency(
        request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
    ) -> User:
        """See the enclosing `require_server_role` factory's docstring."""
        if getattr(request.state, "pat_allowed_org_ids", None) is not None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Personal access tokens cannot be used for server administration.")
        if current_user.is_server_admin:
            return current_user
        granted = set(
            db.scalars(
                select(UserServerRole.role).where(UserServerRole.user_id == current_user.id)
            ).all()
        )
        if not granted & set(allowed):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient server permissions.")
        return current_user

    return _dependency


def get_granted_server_roles(db: Session, user: User) -> set[ServerRole]:
    """Returns the server-tier roles `user` holds through `UserServerRole`.

    `SERVER_ADMIN` is never a row (it lives on `User.is_server_admin`), so a
    server administrator is reported separately by callers. Read per
    request, so a revoked role loses effect on the next call.

    Args:
        db: Database session.
        user: The user to look up.

    Returns:
        The granted roles (empty when none).
    """
    return set(db.scalars(select(UserServerRole.role).where(UserServerRole.user_id == user.id)).all())


def server_role_used(db: Session, user: User, *allowed: ServerRole) -> str:
    """Names the server role under which `user` acts on a route that accepts
    any of `allowed`, for the audit trail.

    A server administrator is reported as `server_admin` even when also
    holding a narrower role, since that is the power that would pass alone.

    Args:
        db: Database session.
        user: The acting user (already authorised by `require_server_role`).
        *allowed: The roles the route accepts.

    Returns:
        The role value used.
    """
    if user.is_server_admin:
        return ServerRole.SERVER_ADMIN.value
    held = get_granted_server_roles(db, user) & set(allowed)
    return sorted(role.value for role in held)[0] if held else ServerRole.SERVER_ADMIN.value


def require_org_role(*allowed: OrgRole):
    """FastAPI dependency factory requiring one of the given org roles.

    Expects an `organization_id` path parameter.

    Server admins do NOT bypass this check. I-M-05 is explicit that the
    server admin role "does not give access to data within organisations" —
    the only documented carve-out is creating the *initial* user in a new
    organisation, which uses `require_org_admin_or_server_admin` below
    instead of this factory.
    """

    def _dependency(
        organization_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_org_role` factory's docstring."""
        check_pat_scope(request, organization_id)
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        roles = get_effective_org_roles(db, current_user.id, organization_id)
        if not roles & set(allowed):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organisation permissions.")
        return current_user

    return _dependency


def require_org_admin_or_server_admin(
    organization_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency for the one documented server-admin carve-out (I-M-05
    clarification): "This permission needs to be able to create users in
    organisations, such that they can create the initial organisation user."
    Used only by the create-org-user endpoint — every other org-scoped
    endpoint requires a genuine org role via `require_org_role`.
    """
    check_pat_scope(request, organization_id)
    _require_org_active(db, organization_id)
    _require_org_2fa(db, organization_id, current_user)
    if current_user.is_server_admin:
        return current_user
    roles = get_effective_org_roles(db, current_user.id, organization_id)
    if OrgRole.ORG_ADMIN not in roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organisation permissions.")
    return current_user


@lookup_memo
def _project_organization_id(db: Session, project_id: UUID) -> UUID | None:
    """Resolves a project's owning organisation id, or None if the project
    doesn't exist — used to gate project-scoped dependencies on the org's
    active state without masking a bogus `project_id` behind a misleading
    "organisation disabled" message (a nonexistent project should still
    fall through to the normal "not a member"/"insufficient permissions"
    response below, not this check)."""
    return db.scalar(select(Project.organization_id).where(Project.id == project_id))


def require_project_role(*allowed: ProjectRole):
    """FastAPI dependency factory requiring one of the given project roles.

    Expects a `project_id` path parameter. Server admins do NOT bypass this
    check (I-M-05) — project content is "data within organisations".
    """

    def _dependency(
        project_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_project_role` factory's docstring."""
        check_pat_scope_for_project(request, db, project_id)
        organization_id = _project_organization_id(db, project_id)
        if organization_id is not None:
            _require_org_active(db, organization_id)
            _require_org_2fa(db, organization_id, current_user)
        roles = get_effective_project_roles(db, current_user.id, project_id)
        if not roles & set(allowed):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")
        reading_terms.access_granted(db, project_id)
        return current_user

    return _dependency


def check_pat_scope_for_project(request: Request, db: Session, project_id: UUID) -> None:
    """Like `check_pat_scope`, but for a `project_id` path parameter — one
    extra `Project.organization_id` lookup, only paid when the request is
    actually PAT-authenticated (a no-op read for ordinary session-JWT
    requests, which are the overwhelming majority)."""
    check_pat_project_scope(request, project_id)
    if getattr(request.state, "pat_allowed_org_ids", None) is None:
        return
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    if organization_id is not None:
        check_pat_scope(request, organization_id)


def require_project_view(
    project_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency requiring any project role (member-level content access).

    Org admins are not automatically included here: per C-U-01 clarification,
    org admin only guarantees the ability to manage project settings, not
    general content access (see `require_project_manage`). Server admins do
    not bypass this either (I-M-05).
    """
    check_pat_scope_for_project(request, db, project_id)
    organization_id = _project_organization_id(db, project_id)
    if organization_id is not None:
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
    if not get_effective_project_roles(db, current_user.id, project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this project.")
    reading_terms.access_granted(db, project_id)
    return current_user


def require_project_view_or_manage(
    project_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency requiring either a genuine project role (`require_project_
    view`) or project-settings-management capability (`require_project_
    manage`'s `can_manage_project_settings` — org admins of the project's
    organisation, without needing a role of their own).

    For endpoints that expose role/group *structure* rather than
    requirement/change-request *content* — e.g. `list_project_groups` — so
    an org admin can see who's in which group well enough to manage a
    project's users (C-U-01 clarification) on a project they otherwise
    can't open, without this becoming a general content-access grant.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    check_pat_scope(request, project.organization_id)
    check_pat_project_scope(request, project_id)
    _require_org_active(db, project.organization_id)
    _require_org_2fa(db, project.organization_id, current_user)
    if get_effective_project_roles(db, current_user.id, project_id) or can_manage_project_settings(db, current_user, project):
        reading_terms.access_granted(db, project_id)
        return current_user
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this project.")


def _manageable_project(
    project_id: UUID, request: Request, current_user: User, db: Session,
    also_admits: Callable[[Session, User, Project], bool] | None,
) -> Project:
    """The project when the caller may manage it, or `also_admits` answers true for them (see `require_project_manage`
    and `require_project_manage_or`).

    Raises:
        HTTPException: 404 for an unknown project; 403 when neither holds.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    check_pat_scope(request, project.organization_id)
    check_pat_project_scope(request, project.id)
    _require_org_active(db, project.organization_id)
    _require_org_2fa(db, project.organization_id, current_user)
    if not can_manage_project_settings(db, current_user, project) and not (
        also_admits is not None and also_admits(db, current_user, project)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")
    reading_terms.access_granted(db, project.id)
    return project


def require_project_manage(
    project_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """Dependency requiring project-settings-management capability.

    Grants access to project managers, project administrators, and
    organisation admins of the project's organisation (C-U-01 clarification,
    C-U-03 clarification). Server admins do not bypass this (I-M-05).
    Returns the Project so callers avoid a second lookup.
    """
    return _manageable_project(project_id, request, current_user, db, None)


def require_project_manage_or(also_admits: Callable[[Session, User, Project], bool]):
    """FastAPI dependency factory like `require_project_manage` that also admits a caller for whom `also_admits(db, user,
    project)` is true, for a route that is open to those who manage the project and to a role-based group of people the
    route's own rule names (the route then limits what the second group may do).

    Args:
        also_admits: Reads only; called after the project checks (organisation active, two-factor, token scope) have passed.

    Returns:
        A dependency returning the `Project`.
    """

    def _dependency(
        project_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Project:
        """See the enclosing `require_project_manage_or` factory's docstring."""
        return _manageable_project(project_id, request, current_user, db, also_admits)

    return _dependency


def require_ai_approvals_enabled(db: Session, project: Project) -> None:
    """Gate for an approval-type action (approve/decide/complete) reached
    through the MCP server — see `app.deps.get_request_channel` and
    docs/decisions.md's "AI approval via MCP" entry.

    Both the project's own `allow_ai_approvals` AND its organisation's must
    be true; neither alone is sufficient (`Organization.allow_ai_approvals`/
    `Project.allow_ai_approvals` docstrings). Callers must only invoke this
    when `get_request_channel(request) == "mcp"` — a plain UI/API call is
    never subject to this check, regardless of either flag's value, since
    the calling account's own RBAC role (already checked separately) is
    sufficient for a human acting directly.

    Args:
        db: Active database session.
        project: The project the action targets (already loaded by the
            caller's own RBAC dependency, e.g. `require_project_manage`).

    Raises:
        HTTPException: 403, naming which side of the gate is off, if either
            the project or its organisation has not enabled AI approval.
    """
    organization = db.get(Organization, project.organization_id)
    if not (organization is not None and organization.allow_ai_approvals and project.allow_ai_approvals):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "AI approval is not enabled for this project and its organisation. An org admin and this "
            "project's manager/administrator must both explicitly enable it before an AI assistant can "
            "approve, decide, or complete anything here — use the ReqTrackManager UI otherwise.",
        )


def _enforce_module_frame_scope(
    request: Request, *, organization_id: UUID | None = None, project_id: UUID | None = None
) -> None:
    """Enforces that a Tier B `<ModuleFrame>` token's own scope matches the
    resource this specific request is naming.

    A no-op for a normal session/PAT request — `request.state.module_frame_
    scope` is only ever set by `app.deps.get_current_user_or_module_frame`,
    which only runs for the three module-gating dependencies below, and
    only actually stamps it when the presented token was a module-frame
    token (not a normal access token). This is what makes a module-frame
    token minted for `(module_key=X, organization_id=A)` unusable against
    `organization_id=B`, or against a project-scoped endpoint at all (an
    org-minted token carries `project_id: None`, which never matches a
    real `project_id` path parameter) — enforced here, on every request,
    rather than trusted from the token's own claims alone.

    Deliberately called *before* any admin-override bypass
    (`OrgRole.ORG_ADMIN`, `ProjectRole.PROJECT_MANAGER`)
    in every caller below: a module-frame token is scoped narrower than the
    real user it names on purpose (the whole point of not handing the
    remote module the user's actual session token), so the fact that the
    underlying user happens to hold a higher-tier role must never let a
    mis-scoped module-frame token reach a resource it wasn't minted for.

    Args:
        request: The incoming request.
        organization_id: This request's own `organization_id`, if it names
            one — checked against the token's `organization_id` claim.
        project_id: This request's own `project_id`, if it names one —
            checked against the token's `project_id` claim.

    Raises:
        HTTPException: 403 if a module-frame scope is present and doesn't
            match the given `organization_id`/`project_id`.
    """
    scope = getattr(request.state, "module_frame_scope", None)
    if scope is None:
        return
    if organization_id is not None and scope.get("organization_id") != str(organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")
    if project_id is not None and scope.get("project_id") != str(project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")


def require_org_module_enabled(module_key: str):
    """FastAPI dependency factory requiring `module_key` to be effectively
    enabled (entitled AND enabled — `app.modules.registry.is_module_enabled`)
    for the org named by the `organization_id` path parameter, for a caller
    who is otherwise a member of that organisation.

    Expects an `organization_id` path parameter, same as `require_org_role`.

    Deliberately returns **404, not 403**, when the module is disabled or
    not entitled — is explicit that
    disabled/non-entitled functionality "should not be presented," which
    this codebase treats the same way it already treats a project a caller
    has no role on (`require_project_view`'s sibling 403) or a genuinely
    nonexistent resource: here, specifically 404, so a disabled module's
    endpoints are indistinguishable from endpoints that don't exist at all,
    rather than leaking their existence via a 403.

    No first-party module router is wired behind this yet (none exists
    yet) — this is infrastructure a module's own router uses
    internally once it has one, not something applied at the `app.main`
    mount-loop level (see `app.modules.registry`'s module docstring).

    Also accepts a Tier B `<ModuleFrame>` token scoped to this exact
    `module_key` and this exact `organization_id` (`app.deps.get_current_user_or_module_frame` +
    `_enforce_module_frame_scope`) — a remote module's own backend calls,
    authenticated with the narrower token the Host UI Bridge handed it
    rather than the user's real session token, are checked by this exact
    dependency the same as any other request to this module's endpoints.
    """

    def _dependency(
        organization_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user_or_module_frame(module_key)),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_org_module_enabled` factory's docstring."""
        _enforce_module_frame_scope(request, organization_id=organization_id)
        check_pat_scope(request, organization_id)
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        if not get_effective_org_roles(db, current_user.id, organization_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        if not is_module_enabled(db, organization_id, module_key):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        return current_user

    return _dependency


def require_org_subcomponent_enabled(module_key: str, subcomponent_key: str):
    """FastAPI dependency factory requiring one org-scoped sub-component of
    `module_key` to be effectively enabled (`app.modules.registry.
    is_org_module_subcomponent_enabled`) for the org named by the
    `organization_id` path parameter, for a caller who is otherwise a
    member of that organisation (Platform Foundations).
    Org-scoped sibling of `require_project_subcomponent_enabled` below
    — see that factory's docstring for why an org-scoped artefact (no
    project in the picture at all, e.g. an org-scoped Context & Strategy
    Strategy record) resolves through the organisation's own default
    directly rather than a project override.

    Expects an `organization_id` path parameter, same as `require_org_
    module_enabled`. Same 404-not-403 rationale, and the same Tier B
    `<ModuleFrame>` token acceptance, as that factory.
    """

    def _dependency(
        organization_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user_or_module_frame(module_key)),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_org_subcomponent_enabled` factory's docstring."""
        _enforce_module_frame_scope(request, organization_id=organization_id)
        check_pat_scope(request, organization_id)
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        if not get_effective_org_roles(db, current_user.id, organization_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        if not is_org_module_subcomponent_enabled(db, organization_id, module_key, subcomponent_key):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        return current_user

    return _dependency


def require_org_module_enabled_dynamic(
    organization_id: UUID,
    module_key: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Like `require_org_module_enabled`, but `module_key` is itself a path
    parameter rather than fixed at router-definition time.

    Used only by the generic Tier B module-frame-token minting endpoint
    (`POST /orgs/{organization_id}/modules/{module_key}/frame-token`),
    which must work for *any* currently-enabled module without a dedicated
    per-module router — every other module-gated endpoint in the app
    belongs to one specific module's own router and uses the `require_org_
    module_enabled(module_key)` factory instead, with `module_key` fixed at
    definition time.

    Deliberately depends on plain `get_current_user`, not `get_current_
    user_or_module_frame` — minting a new scoped token must only ever be
    reachable with a real session/PAT, never with an existing module-frame
    token (which `get_current_user` already rejects outright, same as any
    other non-`"access"`-purpose token), so a Tier B iframe can never use
    its own already-scoped token to mint itself a different one.
    """
    check_pat_scope(request, organization_id)
    _require_org_active(db, organization_id)
    _require_org_2fa(db, organization_id, current_user)
    if not get_effective_org_roles(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    if not is_module_enabled(db, organization_id, module_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return current_user


def require_org_access_and_module_enabled(
    db: Session, current_user: User, organization_id: UUID, module_key: str, request: Request | None = None,
) -> None:
    """Non-dependency-factory sibling of `require_org_module_enabled`, for a
    module endpoint that resolves its owning `organization_id` from some
    *other* identifier in the path rather than from `organization_id`
    itself — e.g. `GET /api/v1/
    compliance/standards/{standard_id}`, mounted on a module's `get_global_
    router()` (`app.modules.registry`) with no `organization_id` path
    parameter at all, which resolves org membership only *after* looking
    the standard up by id.

    Runs the exact same checks `require_org_module_enabled`'s inner
    dependency does, in the same order — PAT scope, org active, org 2FA,
    caller membership, then effective module enablement — with the same
    404-not-403 posture (a caller with no role in `organization_id` gets
    the same "Not found" a caller in a disabled/non-entitled module would,
    rather than a 403 that would confirm the standard exists in an org they
    can't see into). The one behavioural difference from `require_org_
    module_enabled` is unavoidable, not a relaxation: Tier B `<ModuleFrame>`
    scope enforcement (`_enforce_module_frame_scope`) isn't applied here,
    because a global-router route has no single `organization_id`/
    `project_id` path parameter for a module-frame token to be scoped
    against in the first place — a route calling this should depend on
    plain `get_current_user`, not `get_current_user_or_module_frame`, for
    exactly that reason.

    Args:
        db: An active database session.
        current_user: The already-authenticated caller.
        organization_id: The organisation owning the resource the caller's
            request named (resolved by the caller of this function, e.g.
            from a standard's own `organization_id` column).
        module_key: The module's registry key to check enablement for.
        request: The current request, for PAT-scope enforcement — `None`
            skips that check (a route with no PAT-authenticatable use case
            may omit it, though every real caller here has one available).

    Raises:
        HTTPException: 403 if a PAT is scoped to a different org. 404 if
            the caller has no role in `organization_id`, or the module
            isn't effectively enabled there for that org.
    """
    if request is not None:
        check_pat_scope(request, organization_id)
    _require_org_active(db, organization_id)
    _require_org_2fa(db, organization_id, current_user)
    if not get_effective_org_roles(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    if not is_module_enabled(db, organization_id, module_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")


def require_project_module_enabled(module_key: str):
    """FastAPI dependency factory requiring `module_key` to be effectively
    enabled for the project named by the `project_id` path parameter, for
    a caller who is otherwise a member of that project (module system, with a
    project-level override). Project-scoped sibling of `require_org_module_
    enabled` — see that factory's docstring for the 404-not-403 rationale,
    which applies identically here.

    Resolves effective enablement via `app.modules.registry.is_module_
    enabled_for_project` (entitlement -> project override -> org default
    -> registry default), not the org-only `is_module_enabled` directly —
    a project admin's own `ProjectModuleEnablement` override, when one
    exists, wins symmetrically over the organisation's own default in
    either direction.

    Expects a `project_id` path parameter, same as `require_project_view`.

    Also accepts a Tier B `<ModuleFrame>` token scoped to this exact
    `module_key` and this exact `project_id`, exactly as documented on
    `require_org_module_enabled` — see that factory's docstring.
    """

    def _dependency(
        project_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user_or_module_frame(module_key)),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_project_module_enabled` factory's docstring."""
        _enforce_module_frame_scope(request, project_id=project_id)
        check_pat_scope_for_project(request, db, project_id)
        organization_id = _project_organization_id(db, project_id)
        if organization_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        if not get_effective_project_roles(db, current_user.id, project_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        if not is_module_enabled_for_project(db, project_id, module_key):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        reading_terms.access_granted(db, project_id)
        return current_user

    return _dependency


def require_project_any_subcomponent_enabled(module_key: str, subcomponent_keys: tuple[str, ...]):
    """FastAPI dependency factory requiring at least one of the project-scoped
    sub-components `subcomponent_keys` of `module_key` to be effectively enabled (`app.modules.
    registry.is_module_subcomponent_enabled`) for the organisation owning
    the project named by the `project_id` path parameter, for a caller who
    is otherwise a member of that project (Platform
    Foundations). Project-scoped sibling of `require_project_
    module_enabled` — see that factory's docstring for the 404-not-403
    rationale, which applies identically here: a disabled sub-component
    (or a disabled whole module, checked first, with no sub-component
    lookup at all if so) is indistinguishable from an endpoint that
    doesn't exist.

    Expects a `project_id` path parameter, same as `require_project_
    module_enabled`. Also accepts a Tier B `<ModuleFrame>` token scoped to
    this exact `module_key` and this exact `project_id`, exactly as
    documented on `require_project_module_enabled`.
    """

    def _dependency(
        project_id: UUID,
        request: Request,
        current_user: User = Depends(get_current_user_or_module_frame(module_key)),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_project_any_subcomponent_enabled` factory's docstring."""
        _enforce_module_frame_scope(request, project_id=project_id)
        check_pat_scope_for_project(request, db, project_id)
        organization_id = _project_organization_id(db, project_id)
        if organization_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        if not get_effective_project_roles(db, current_user.id, project_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        if not any(is_module_subcomponent_enabled(db, project_id, module_key, key) for key in subcomponent_keys):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        reading_terms.access_granted(db, project_id)
        return current_user

    return _dependency


def require_project_subcomponent_enabled(module_key: str, subcomponent_key: str):
    """FastAPI dependency factory requiring one project-scoped sub-component of `module_key` to be effectively
    enabled: `require_project_any_subcomponent_enabled` with a single key (see it for the 404-not-403 rationale)."""
    return require_project_any_subcomponent_enabled(module_key, (subcomponent_key,))


def require_project_module_enabled_dynamic(
    project_id: UUID,
    module_key: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Project-scoped sibling of `require_org_module_enabled_dynamic` —
    used only by `POST /projects/{project_id}/modules/{module_key}/frame-
    token`. See that function's
    docstring for why `module_key` is a path parameter here and why this
    depends on plain `get_current_user`, not a module-frame-accepting one.

    Resolves effective enablement via `is_module_enabled_for_project`
    (Platform Foundations), the same project-level-
    override-aware resolution `require_project_module_enabled` uses.
    """
    check_pat_scope_for_project(request, db, project_id)
    organization_id = _project_organization_id(db, project_id)
    if organization_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    _require_org_active(db, organization_id)
    _require_org_2fa(db, organization_id, current_user)
    if not get_effective_project_roles(db, current_user.id, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    if not is_module_enabled_for_project(db, project_id, module_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    reading_terms.access_granted(db, project_id)
    return current_user


def _project_group_module_roles(db: Session, user_id: UUID, project_id: UUID) -> set[tuple[str, str]]:
    """Every `(module_key, role_key)` a person holds through the project's groups (`ProjectGroupModuleRole`).

    Membership is worked out only when some group of the project holds a module role, so a project without one costs a
    single read.
    """
    rows = db.execute(
        select(ProjectGroupModuleRole.project_group_id, ProjectGroupModuleRole.module_key, ProjectGroupModuleRole.role_key)
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupModuleRole.project_group_id)
        .where(ProjectGroup.project_id == project_id)
    ).all()
    if not rows:
        return set()
    mine = project_group_ids_for_user(db, user_id, project_id)
    return {(module_key, role_key) for group_id, module_key, role_key in rows if group_id in mine}


def _project_group_custom_role_ids(db: Session, user_id: UUID, project_id: UUID) -> set[UUID]:
    """The custom roles a person holds through the project's groups (`ProjectGroupCustomRoleGrant`), restricted to
    project-scoped roles of the project's own organisation."""
    rows = db.execute(
        select(ProjectGroupCustomRoleGrant.project_group_id, ProjectGroupCustomRoleGrant.custom_role_id)
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupCustomRoleGrant.project_group_id)
        .join(Project, Project.id == ProjectGroup.project_id)
        .join(CustomRoleDefinition, CustomRoleDefinition.id == ProjectGroupCustomRoleGrant.custom_role_id)
        .where(
            ProjectGroup.project_id == project_id, CustomRoleDefinition.scope == "project",
            CustomRoleDefinition.organization_id == Project.organization_id,
        )
    ).all()
    if not rows:
        return set()
    mine = project_group_ids_for_user(db, user_id, project_id)
    return {role_id for group_id, role_id in rows if group_id in mine}


def module_role_holder_ids(db: Session, project_id: UUID, module_key: str, role_key: str) -> set[UUID]:
    """Every user who holds the project-scoped module role in the project: directly, through an organisation group or a
    project group, or by holding a role that also carries it there (`services.role_links`).

    Args:
        db: Active session (read only).
        project_id: The project.
        module_key: The module that contributes the role.
        role_key: The role.

    Returns:
        The user ids.
    """
    organization_id = _project_organization_id(db, project_id)
    holders = _granted_module_role_holder_ids(db, project_id, module_key, role_key)
    if organization_id is not None:
        for source_module_key, source_role_key in role_links.sources_of(
            db, module_key, role_key, organization_id=organization_id, project_id=project_id,
        ):
            holders |= _granted_module_role_holder_ids(db, project_id, source_module_key, source_role_key)
    return holders


def _granted_module_role_holder_ids(db: Session, project_id: UUID, module_key: str, role_key: str) -> set[UUID]:
    """The users who were given the role itself in the project, directly or through a group."""
    holders = set(db.scalars(select(UserModuleRole.user_id).where(
        UserModuleRole.module_key == module_key, UserModuleRole.role_key == role_key,
        UserModuleRole.project_id == project_id,
    )))
    for org_group_id in db.scalars(select(GroupModuleRole.org_group_id).where(  # query-order-ok: unions members into a set
        GroupModuleRole.module_key == module_key, GroupModuleRole.role_key == role_key,
        GroupModuleRole.project_id == project_id,
    )):
        holders |= effective_org_group_member_ids(db, org_group_id)
    for group_id in db.scalars(  # query-order-ok: unions members into a set
        select(ProjectGroupModuleRole.project_group_id)
        .join(ProjectGroup, ProjectGroup.id == ProjectGroupModuleRole.project_group_id)
        .where(
            ProjectGroup.project_id == project_id, ProjectGroupModuleRole.module_key == module_key,
            ProjectGroupModuleRole.role_key == role_key,
        )
    ):
        holders |= effective_project_group_member_ids(db, group_id)
    return holders


def _has_module_role_grant(
    db: Session,
    user_id: UUID,
    module_key: str,
    role_key: str,
    *,
    organization_id: UUID | None = None,
    project_id: UUID | None = None,
    scope_entity_id: UUID | None = None,
) -> bool:
    """Returns whether `user_id` holds `(module_key, role_key)` — either a
    direct `UserModuleRole` grant, membership in a project group of `project_id` holding it, or membership
    in an org group holding a matching `GroupModuleRole` grant — optionally
    scoped to a specific `organization_id`/`project_id`/`scope_entity_id`
    (module system; `scope_entity_id` is for a
    module-owned entity scope).

    Checks the direct `UserModuleRole` table first (the common case, one
    indexed lookup); only queries `GroupModuleRole`/expands group
    membership when no direct grant matches. Each of `organization_id`/
    `project_id`/`scope_entity_id` is applied as an equality filter only
    when given, identically to both tables; `require_module_role`'s own
    callers always supply the combination matching the role's declared
    scope (`organization_id` alone for `"org"`, `organization_id` +
    `project_id` for `"project"`, `organization_id` + `scope_entity_id` for
    a module-owned entity scope).

    Group expansion mirrors `_direct_project_member_ids_base`'s own
    `OrgGroupProjectRole` resolution exactly: a `GroupModuleRole`'s grant
    extends to every user who is a member (directly, or transitively via a
    nested org group) of the granted group — `_descendant_org_group_ids`
    finds the nested groups, then a single `OrgGroupMember` query checks
    `user_id` against the granted group plus all of them.
    """
    query = select(UserModuleRole.id).where(
        UserModuleRole.user_id == user_id,
        UserModuleRole.module_key == module_key,
        UserModuleRole.role_key == role_key,
    )
    if organization_id is not None:
        query = query.where(UserModuleRole.organization_id == organization_id)
    if project_id is not None:
        query = query.where(UserModuleRole.project_id == project_id)
    if scope_entity_id is not None:
        query = query.where(UserModuleRole.scope_entity_id == scope_entity_id)
    if db.scalar(query) is not None:
        return True

    if project_id is not None and scope_entity_id is None:
        if (module_key, role_key) in _project_group_module_roles(db, user_id, project_id):
            return True

    group_query = select(GroupModuleRole.org_group_id).where(
        GroupModuleRole.module_key == module_key,
        GroupModuleRole.role_key == role_key,
    )
    if organization_id is not None:
        group_query = group_query.where(GroupModuleRole.organization_id == organization_id)
    if project_id is not None:
        group_query = group_query.where(GroupModuleRole.project_id == project_id)
    if scope_entity_id is not None:
        group_query = group_query.where(GroupModuleRole.scope_entity_id == scope_entity_id)
    granted_group_ids = set(db.scalars(group_query).all())
    if not granted_group_ids:
        return False
    all_group_ids = granted_group_ids | _descendant_org_group_ids(db, granted_group_ids)
    return (
        db.scalar(
            select(OrgGroupMember.id).where(
                OrgGroupMember.org_group_id.in_(all_group_ids), OrgGroupMember.user_id == user_id
            )
        )
        is not None
    )


def _holds_module_role_through_link(
    db: Session, user_id: UUID, module_key: str, role_key: str, *, organization_id: UUID, project_id: UUID,
) -> bool:
    """Whether the person was given, directly or through a group, a role that also carries `(module_key, role_key)` in
    the project (`services.role_links`). One step: a source role that is itself only carried does not count."""
    return any(
        _has_module_role_grant(
            db, user_id, source_module_key, source_role_key, organization_id=organization_id, project_id=project_id,
        )
        for source_module_key, source_role_key in role_links.sources_of(
            db, module_key, role_key, organization_id=organization_id, project_id=project_id,
        )
    )


def user_satisfies_module_role(
    db: Session,
    current_user: User,
    module_key: str,
    role_key: str,
    *,
    organization_id: UUID,
    project_id: UUID | None = None,
    scope_entity_id: UUID | None = None,
) -> bool:
    """Returns whether `current_user` satisfies module-contributed role
    `(module_key, role_key)` — the composed predicate `require_module_
    role`'s own three scope branches each apply, factored out here so a module's own router can compose **two or more**
    of its own roles into a single check (e.g. compliance's "standards_
    manager OR standards_contributor may edit a draft" gate,
    `modules.compliance.router._require_standard_edit`) without duplicating
    this composition logic or re-deriving it by hand.

    Does **not** perform module-enablement/2FA/frame-scope/PAT-scope
    checks — those are the caller's responsibility, performed exactly once
    by whichever `require_module_role`-family dependency (or module-owned
    equivalent) established `organization_id` in the first place, not
    repeated per role-key here.

    A caller is satisfied if **any** of the following hold, mirroring
    `require_module_role`'s own composition exactly:
      - `OrgRole.ORG_ADMIN` on `organization_id`, for a `"org"`-scoped role
        and for any other (module-owned entity) scope alike — an org's own
        admin already outranks every role scoped inside that org, the same
        "a higher tier already retains full access" principle applied one
        tier further down than `"org"` itself.
      - `ProjectRole.PROJECT_MANAGER` on `project_id`, for a `"project"`-
        scoped role only.
      - The specific `(module_key, role_key)` grant itself — direct
        (`UserModuleRole`) or via group membership (`GroupModuleRole`) — scoped to whichever of `organization_id`/
        `project_id`/`scope_entity_id` matches the role's declared scope
        (`_has_module_role_grant`).
      - Any role named in this role's own `overridden_by` — checked at
        that override role's own natural scope: `"org"` uses
        `organization_id` alone, `"project"` uses `project_id`.
      - For a `"project"`-scoped role, a role that also carries it in the
        project (`services.role_links`).

    Raises:
        ValueError: If `module_key`/`role_key` doesn't name a real,
            currently-registered role — same construction-time-style
            failure `require_module_role` raises, just realised at call
            time here since this helper has no separate construction step.
    """
    definition = get_module(module_key)
    if definition is None:
        raise ValueError(f"user_satisfies_module_role: no module registered with key {module_key!r}.")
    role = next((r for r in definition.roles if r.role_key == role_key), None)
    if role is None:
        raise ValueError(
            f"user_satisfies_module_role: module {module_key!r} declares no role with key {role_key!r}."
        )

    if role.scope == "project":
        if project_id is not None and ProjectRole.PROJECT_MANAGER in get_effective_project_roles(
            db, current_user.id, project_id
        ):
            return True
    elif OrgRole.ORG_ADMIN in get_effective_org_roles(db, current_user.id, organization_id):
        # "org"-scoped roles, and every module-owned entity scope, both
        # sit inside exactly one organisation — an org admin there already
        # outranks either kind, mirroring `"project"`'s own PROJECT_MANAGER
        # override one tier further down.
        return True

    if _has_module_role_grant(
        db, current_user.id, module_key, role_key,
        organization_id=organization_id, project_id=project_id, scope_entity_id=scope_entity_id,
    ):
        return True

    for override_scope, override_role_key in role.overridden_by:
        if override_scope == "org" and _has_module_role_grant(
            db, current_user.id, module_key, override_role_key, organization_id=organization_id
        ):
            return True
        if override_scope == "project" and project_id is not None and _has_module_role_grant(
            db, current_user.id, module_key, override_role_key, project_id=project_id
        ):
            return True

    return role.scope == "project" and project_id is not None and _holds_module_role_through_link(
        db, current_user.id, module_key, role_key, organization_id=organization_id, project_id=project_id,
    )


def user_holds_module_role(
    db: Session, user_id: UUID, module_key: str, role_key: str, *, organization_id: UUID, project_id: UUID | None,
) -> bool:
    """Whether a person holds module role `(module_key, role_key)` itself: a direct grant or one through an organisation
    group, at the scope the role declares, a grant of a role named in the role's `overridden_by`, or a grant of a role
    that also carries it in the project (`services.role_links`).

    Unlike `user_satisfies_module_role`, no administrator or manager composes into the answer (not a server
    administrator, an organisation administrator or a project manager): the caller asks who was given the role, as a
    policy that names a role as one more approver needs, and an unregistered role or an entity-scoped role is held by
    nobody.

    Args:
        db: Active session (read only).
        user_id: The person.
        module_key: The module that contributes the role.
        role_key: The role.
        organization_id: The organisation.
        project_id: The project, for a project-scoped role.

    Returns:
        `True` when the person holds the role at the role's scope.
    """
    definition = get_module(module_key)
    role = None if definition is None else next((r for r in definition.roles if r.role_key == role_key), None)
    if role is None or role.scope not in ("org", "project") or (role.scope == "project" and project_id is None):
        return False
    scope_project = project_id if role.scope == "project" else None
    if _has_module_role_grant(
        db, user_id, module_key, role_key, organization_id=organization_id, project_id=scope_project,
    ):
        return True
    for override_scope, override_role_key in role.overridden_by:
        if override_scope == "org" and _has_module_role_grant(
            db, user_id, module_key, override_role_key, organization_id=organization_id
        ):
            return True
        if override_scope == "project" and project_id is not None and _has_module_role_grant(
            db, user_id, module_key, override_role_key, project_id=project_id
        ):
            return True
    return scope_project is not None and _holds_module_role_through_link(
        db, user_id, module_key, role_key, organization_id=organization_id, project_id=scope_project,
    )


def require_module_role(module_key: str, role_key: str, *, role_grant: bool = False):
    """FastAPI dependency factory requiring a specific module-contributed
    role, granted via `UserModuleRole`.

    Resolves the role's declared `scope` (`"org"` or `"project"`) once, at
    construction time — i.e. when a module's own router calls this factory
    at import time, the same "factory called at router-definition time, not
    at request time" convention `require_server_role`/`require_org_role`/
    `require_org_module_enabled` etc. all already follow. If `module_key`
    isn't registered, or is registered but declares no role with this
    `role_key`, this raises `ValueError` **immediately, at construction
    time** — a router wiring a nonexistent module/role is a code-time
    contract violation to catch during development/import, not something
    that should silently 500 on a live request.

    Depending on the resolved `scope`, the returned dependency is shaped
    exactly like `require_org_module_enabled`'s (`"org"`) or `require_
    project_module_enabled`'s (`"project"`) own inner dependency — same
    path parameter (`organization_id`/`project_id`), same `check_pat_scope`/
    `_require_org_active`/`_require_org_2fa` calls, and the same
    **404-not-403** response when the module is disabled/non-entitled for
    that org (see `require_org_module_enabled`'s own docstring for the
    full "disabled/non-entitled functionality should not be presented,
    indistinguishable from not existing" rationale — it applies identically
    here).

    Once the module-enabled check passes, the caller is authorized if
    **any** of the following hold — composed by design, not left for
    later discovery, mirroring the same "a higher-tier admin
    already retains full access without needing every narrower role
    explicitly granted too" principle `require_server_role`/`require_org_
    role` already rely on for `ORG_ADMIN`. The server administrator role is not one of them (I-M-05):
      - For `scope == "org"`: `OrgRole.ORG_ADMIN` among the caller's
        effective roles on `organization_id`.
      - For `scope == "project"`: `ProjectRole.PROJECT_MANAGER` among the
        caller's effective roles on `project_id`.
      - The caller holds the specific `(module_key, role_key)` grant
        itself, directly (`UserModuleRole`) or via membership in an org
        group holding it (`GroupModuleRole`) —
        `_has_module_role_grant`, scoped to `organization_id`/`project_id`
        as appropriate.
    Otherwise, 403.

    Args:
        module_key: The module.
        role_key: The role it declares.
        role_grant: `True` only for a route that grants or revokes roles: a server administrator may then pass, since
            giving roles is one of the few server administrator abilities inside an organisation. It never opens a route
            that reads or writes content.

    This is generic module-system infrastructure with **no real caller
    yet** — the same position `require_org_module_enabled`/`require_
    project_module_enabled` were left in before
    the first module (Compliance) that actually declares roles registered
    and wired its own router's endpoints behind this. It is not dead code;
    it is the mechanism every future module's own RBAC gating will use,
    proven here against `tests/test_module_contributed_roles.py`'s fixture
    module in the absence of a real one yet.

    This is generalised beyond the two core-recognised
    scopes: a `scope` value other than `"org"`/`"project"` is a
    **module-owned entity scope** (compliance's own `"standard"` scope is
    the first example — one role per `ComplianceStandard` row) — see the
    third branch below and `ModuleRoleDefinition.scope`'s own docstring for
    the full design. The actual authorization predicate for all three
    branches is `user_satisfies_module_role`, factored out there so a
    module's own router can compose more than one of its own roles into a
    single check (e.g. "standards_manager OR standards_contributor") — this
    function's three branches differ only in *how each resolves
    `organization_id`/`project_id`/`scope_entity_id` from the request*
    before calling that shared predicate.
    """
    definition = get_module(module_key)
    if definition is None:
        raise ValueError(f"require_module_role: no module registered with key {module_key!r}.")
    role = next((r for r in definition.roles if r.role_key == role_key), None)
    if role is None:
        raise ValueError(
            f"require_module_role: module {module_key!r} declares no role with key {role_key!r}."
        )
    scope = role.scope

    if scope == "org":

        def _org_dependency(
            organization_id: UUID,
            request: Request,
            current_user: User = Depends(get_current_user_or_module_frame(module_key)),
            db: Session = Depends(get_db),
        ) -> User:
            """See the enclosing `require_module_role` factory's docstring
            (org-scoped branch). Also accepts a Tier B `<ModuleFrame>` token
            scoped to this exact `module_key`/`organization_id`, checked by
            `_enforce_module_frame_scope` before any admin-override bypass
            below — see `require_org_module_enabled`'s docstring for the
            full rationale, which applies identically here."""
            _enforce_module_frame_scope(request, organization_id=organization_id)
            check_pat_scope(request, organization_id)
            _require_org_active(db, organization_id)
            _require_org_2fa(db, organization_id, current_user)
            if not is_module_enabled(db, organization_id, module_key):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
            if (role_grant and current_user.is_server_admin) or user_satisfies_module_role(
                db, current_user, module_key, role_key, organization_id=organization_id
            ):
                return current_user
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")

        return _org_dependency

    if scope == "project":

        def _project_dependency(
            project_id: UUID,
            request: Request,
            current_user: User = Depends(get_current_user_or_module_frame(module_key)),
            db: Session = Depends(get_db),
        ) -> User:
            """See the enclosing `require_module_role` factory's docstring
            (project-scoped branch). Also accepts a Tier B `<ModuleFrame>`
            token scoped to this exact `module_key`/`project_id`, checked by
            `_enforce_module_frame_scope` before any admin-override bypass
            below — see `require_org_module_enabled`'s docstring for the full
            rationale, which applies identically here."""
            _enforce_module_frame_scope(request, project_id=project_id)
            check_pat_scope_for_project(request, db, project_id)
            organization_id = _project_organization_id(db, project_id)
            if organization_id is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
            _require_org_active(db, organization_id)
            _require_org_2fa(db, organization_id, current_user)
            # The project-level override applies too: a project that disabled this module via its own
            # override must 404 a project-scoped module role check, as `require_project_module_enabled` does.
            if not is_module_enabled_for_project(db, project_id, module_key):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
            if (role_grant and current_user.is_server_admin) or user_satisfies_module_role(
                db, current_user, module_key, role_key, organization_id=organization_id, project_id=project_id
            ):
                return current_user
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")

        return _project_dependency

    # A module-owned entity scope: any `scope` other than the two core-recognised ones (e.g. compliance's
    # `"standard"`). The entity id is read from the request's path parameters at `f"{scope}_id"` and resolved
    # to an owning organisation via the role's `resolve_entity_organization_id`, which this branch requires.
    resolve_entity_organization_id = role.resolve_entity_organization_id
    if resolve_entity_organization_id is None:
        raise ValueError(
            f"require_module_role: module {module_key!r} role {role_key!r} declares scope {scope!r} "
            "but no resolve_entity_organization_id — required for any scope other than 'org'/'project'."
        )
    path_param_name = f"{scope}_id"

    def _entity_dependency(
        request: Request,
        current_user: User = Depends(get_current_user_or_module_frame(module_key)),
        db: Session = Depends(get_db),
    ) -> User:
        """See the enclosing `require_module_role` factory's docstring
        (module-owned entity-scope branch)."""
        raw_entity_id = request.path_params.get(path_param_name)
        if raw_entity_id is None:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Not found.")
        entity_id = raw_entity_id if isinstance(raw_entity_id, UUID) else UUID(str(raw_entity_id))
        organization_id = resolve_entity_organization_id(db, entity_id)
        if organization_id is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        _enforce_module_frame_scope(request, organization_id=organization_id)
        check_pat_scope(request, organization_id)
        _require_org_active(db, organization_id)
        _require_org_2fa(db, organization_id, current_user)
        if not is_module_enabled(db, organization_id, module_key):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
        if (role_grant and current_user.is_server_admin) or user_satisfies_module_role(
            db, current_user, module_key, role_key, organization_id=organization_id, scope_entity_id=entity_id
        ):
            return current_user
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")

    return _entity_dependency


# ---------------------------------------------------------------------------
# Fine-Grained Access Control: effective-permission resolution and `require_permission`.
#
# A parallel resolution path: `get_effective_org_roles`/`get_effective_project_roles` above resolve the
# fixed `OrgRole`/`ProjectRole` vocabulary. `get_effective_permissions` below additionally unions in what
# those roles (plus module-contributed and custom-role grants) imply under the permission-atom vocabulary
# (`app.services.permissions`), reusing the group-membership/tenant-isolation helpers
# (`get_user_org_group_ids`, `_project_organization_id`).
# ---------------------------------------------------------------------------

_PROJECT_ROLE_LEVELS: dict[ProjectRole, tuple[PermissionLevel, ...]] = {
    # Every artefact-type permission at every level (C-U-03: Project Managers perform "all project
    # administrator and stakeholder tasks" plus approvals): the ceiling of this taxonomy.
    ProjectRole.PROJECT_MANAGER: (
        PermissionLevel.VIEW,
        PermissionLevel.PROPOSE_CREATE,
        PermissionLevel.MANAGE,
        PermissionLevel.LINK,
        PermissionLevel.APPROVE_BASELINE,
    ),
    # This role's tasks (project setup, versions/stages, components/categories, reports) are configuration
    # actions gated by `can_manage_project_settings`; its only artefact-facing capability is generating
    # reports, so it maps to VIEW alone (**Decided by: Agent**: C-U-03 does not give Administrator
    # Stakeholder's create capability).
    ProjectRole.PROJECT_ADMINISTRATOR: (PermissionLevel.VIEW,),
    # View plus propose/create (C-U-03), short of MANAGE/APPROVE_BASELINE, applied across every registered
    # artefact type so a module's type needs no edit here (**Decided by: Agent**: a ceiling, wider than
    # C-U-03's two named artefact types).
    ProjectRole.STAKEHOLDER: (PermissionLevel.VIEW, PermissionLevel.PROPOSE_CREATE),
    # "view requirements and generate reports only".
    ProjectRole.MEMBER: (PermissionLevel.VIEW,),
}
"""The static, hand-authored mapping from a fixed
`ProjectRole` to the artefact-type permissions it implies — built once, so
an organisation that never touches custom roles sees no behavioural change
in `get_effective_permissions`'s output at all. Deliberately excludes any
sub-type-scoped entry: every mapped permission is the `subtype=None`
wildcard, which the composition rule in `permission_satisfied` already
extends to every specific sub-type a check might ask for.
"""

_ORG_ROLE_PERMISSIONS: dict[OrgRole, tuple[str, ...]] = {
    # Composition of grants an org admin already holds through separately gated endpoints. No
    # artefact-type permission is implied: C-U-01 guarantees no project access beyond managing project
    # settings (`can_manage_project_settings`).
    OrgRole.ORG_ADMIN: ADMINISTRATIVE_PERMISSIONS,
    # `OrgRole.PROJECT_CREATOR`/`OrgRole.MEMBER` imply no atoms; project creation is a separate check.
}
"""The static mapping from a fixed `OrgRole` to the
administrative permissions it implies. See `_PROJECT_ROLE_LEVELS`'s own
docstring for the same "built once, zero behavioural change until an
admin opts in" rationale, applied here to `OrgRole` instead.
"""


EXPORT_PERSONAL_DATA = "export_personal_data"
"""The administrative permission that lets a person include or import personal-data record columns."""

MANAGE_ORG_REPORT_LAYOUTS = "manage_org_report_layouts"
"""The administrative permission that lets a person manage the organisation's custom report layouts."""

MANAGE_ORG_RESOURCES = "manage_org_resources"
"""The administrative permission that lets a person upload and delete the organisation's shared resources."""

VIEW_ORG_AUDIT_LOG = "view_org_audit_log"
"""The administrative permission that lets a person read and export the organisation audit log."""

MANAGE_PROJECT_REPORT_LAYOUTS = "manage_project_report_layouts"
"""The administrative permission that lets a person manage a project's custom report layouts."""

MANAGE_ORG_LIFECYCLES = "manage_org_lifecycles"
"""The administrative permission that lets a person set the organisation's required lifecycle states and exemptions."""

MANAGE_PROJECT_LIFECYCLES = "manage_project_lifecycles"
"""The administrative permission that lets a person choose which optional lifecycle states a project uses."""

_PROJECT_LIFECYCLE_ROLES = frozenset({ProjectRole.PROJECT_ADMINISTRATOR})
"""Project roles that hold `MANAGE_PROJECT_LIFECYCLES` in their project (organisation admins hold it through
`_ORG_ROLE_PERMISSIONS`; anyone else needs a custom or module role that lists it)."""

_PROJECT_REPORT_LAYOUT_ROLES = frozenset({ProjectRole.PROJECT_ADMINISTRATOR})
"""Project roles that hold `MANAGE_PROJECT_REPORT_LAYOUTS` in their project (organisation admins hold it
through `_ORG_ROLE_PERMISSIONS`; anyone else needs a custom or module role that lists it)."""

_PERSONAL_DATA_EXPORT_PROJECT_ROLES = frozenset({ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.PROJECT_MANAGER})
"""Project roles that hold `EXPORT_PERSONAL_DATA` in their project (organisation admins hold it through
`_ORG_ROLE_PERMISSIONS`; anyone else needs a custom or module role that lists it)."""


def _artefact_permissions_for_levels(levels: tuple[PermissionLevel, ...]) -> set[str]:
    """Every unscoped (`subtype=None`) artefact-type permission at each of
    `levels`, across every currently-registered artefact type
    (`get_all_registered_artefact_types`) — the building block behind
    `_PROJECT_ROLE_LEVELS`'s static mapping. Read live at call time, not
    cached, the same "derived, not hand-maintained" treatment
    `app.services.permissions.get_all_permissions` already gives this
    registry: a module registering a new artefact type is picked up
    automatically here too, no mapping-table edit required.
    """
    return {
        encode_permission(artefact_type, level.value)
        for artefact_type in get_all_registered_artefact_types()
        for level in levels
    }


def _module_role_pairs_for_scope(
    db: Session,
    model: type[UserModuleRole] | type[GroupModuleRole],
    identifying_filter,
    *,
    organization_id: UUID,
    project_id: UUID | None,
) -> set[tuple[str, str]]:
    """Every `(module_key, role_key)` pair `model` (`UserModuleRole` or
    `GroupModuleRole`) grants `identifying_filter` (a `user_id ==`/
    `org_group_id.in_(...)` clause) at this org/project scope — the shared
    query shape behind `_module_role_permission_grants`'s direct-then-group
    resolution, factored out so that function reads as two calls rather
    than four near-identical inline queries.

    Always includes the org-scoped grants (`project_id IS NULL`); when
    `project_id` is given, also includes the grants scoped to that exact
    project. `scope_entity_id IS NULL` on every branch — a module-owned
    entity scope (e.g. compliance's own
    `"standard"` scope) is deliberately excluded here: it has no
    `organization_id`/`project_id`-only meaning for this function's two
    callers to resolve against (`get_effective_permissions` takes no
    generic entity id), the same restriction already applied to
    `CustomRoleDefinition.scope` for the identical reason.
    """
    query = select(model.module_key, model.role_key).where(
        identifying_filter, model.organization_id == organization_id, model.scope_entity_id.is_(None)
    )
    pairs = {(module_key, role_key) for module_key, role_key in db.execute(query.where(model.project_id.is_(None)))}
    if project_id is not None:
        pairs |= {(module_key, role_key) for module_key, role_key in db.execute(query.where(model.project_id == project_id))}
    return pairs


def _module_role_pairs_for_entity(
    db: Session,
    model: type[UserModuleRole] | type[GroupModuleRole],
    identifying_filter,
    *,
    organization_id: UUID,
    entity_id: UUID,
) -> set[tuple[str, str]]:
    """Every `(module_key, role_key)` pair `model` grants `identifying_filter`
    scoped to this exact `entity_id` — the entity-scoped counterpart to `_module_role_pairs_
    for_scope` above, which deliberately excludes these rows
    (`scope_entity_id IS NULL`). Callers (`_module_role_permission_grants`)
    additionally filter each returned role by `role.scope == entity_scope`
    before unioning its `permissions`, as defense in depth against a
    same-valued `entity_id` coincidentally matching a different module's
    unrelated entity scope (practically negligible with UUIDs, but free to
    guard against).
    """
    query = select(model.module_key, model.role_key).where(
        identifying_filter, model.organization_id == organization_id, model.scope_entity_id == entity_id
    )
    return {(module_key, role_key) for module_key, role_key in db.execute(query)}


def _module_role_permission_grants(
    db: Session,
    user_id: UUID,
    *,
    organization_id: UUID,
    project_id: UUID | None,
    entity_scope: str | None = None,
    entity_id: UUID | None = None,
) -> set[str]:
    """Every permission implied by module-contributed roles `user_id`
    holds at this org/project scope (the optional
    `ModuleRoleDefinition.permissions` field) — direct (`UserModuleRole`)
    via org-group membership (`GroupModuleRole`) or through a project group (`ProjectGroupModuleRole`), mirroring
    `_has_module_role_grant`'s own direct-then-group resolution shape but
    inverted: rather than checking one specific `(module_key, role_key)`,
    this collects every role the caller holds at this scope, then unions
    each one's own declared `permissions`. A role with no declared
    `permissions` (the default, `()`) contributes nothing — no existing
    module needs to change to keep working, per that field's own
    docstring. A role belonging to a module currently disabled/non-
    entitled for this organisation contributes nothing either, mirroring
    `require_module_role`'s own 404-on-disabled posture.

    Unlike `_PROJECT_ROLE_LEVELS`/`_ORG_ROLE_PERMISSIONS` (the fixed-role
    mapping `get_effective_permissions` also unions in), this is not a
    static table: it reads whichever module roles are actually granted, so
    it naturally covers every current and future module without a
    core-file edit per module (`CLAUDE.md`'s Modular Feature System
    Boundary).
    """
    role_pairs = _module_role_pairs_for_scope(
        db, UserModuleRole, UserModuleRole.user_id == user_id, organization_id=organization_id, project_id=project_id
    )
    direct_group_ids, inherited_group_ids = get_user_org_group_ids(db, user_id, organization_id)
    all_group_ids = direct_group_ids | inherited_group_ids
    if all_group_ids:
        role_pairs |= _module_role_pairs_for_scope(
            db,
            GroupModuleRole,
            GroupModuleRole.org_group_id.in_(all_group_ids),
            organization_id=organization_id,
            project_id=project_id,
        )
    if project_id is not None:
        role_pairs |= _project_group_module_roles(db, user_id, project_id)
        role_pairs |= set(role_links.carried_by(db, role_pairs, organization_id=organization_id, project_id=project_id))

    entity_role_pairs: set[tuple[str, str]] = set()
    if entity_id is not None:
        entity_role_pairs = _module_role_pairs_for_entity(
            db, UserModuleRole, UserModuleRole.user_id == user_id, organization_id=organization_id, entity_id=entity_id
        )
        if all_group_ids:
            entity_role_pairs |= _module_role_pairs_for_entity(
                db,
                GroupModuleRole,
                GroupModuleRole.org_group_id.in_(all_group_ids),
                organization_id=organization_id,
                entity_id=entity_id,
            )

    permissions: set[str] = set()
    for module_key, role_key in role_pairs | entity_role_pairs:
        definition = get_module(module_key)
        if definition is None:
            continue
        role = next((r for r in definition.roles if r.role_key == role_key), None)
        if role is None:
            continue
        # A disabled or non-entitled module, or a role whose sub-component is off, grants nothing (as
        # `require_module_role` 404s), so a stale `UserModuleRole` row contributes no permissions. At project scope the
        # project's own switches apply, not only the organisation's.
        if project_id is not None:
            if not module_role_in_effect(db, project_id, module_key, role_key):
                continue
        elif not module_role_offered(db, organization_id, module_key, role_key):
            continue
        if (module_key, role_key) in entity_role_pairs and role.scope != entity_scope:
            # Defense in depth (see `_module_role_pairs_for_entity`'s own
            # docstring) — a same-valued `entity_id` matching a role of a
            # different scope contributes nothing.
            continue
        permissions.update(role.permissions)
    return permissions


def _custom_role_ids_for_scope(
    db: Session,
    model: type[UserCustomRoleGrant] | type[GroupCustomRoleGrant],
    identifying_filter,
    *,
    organization_id: UUID,
    project_id: UUID | None,
) -> set[UUID]:
    """Every `custom_role_id` `model` (`UserCustomRoleGrant` or
    `GroupCustomRoleGrant`) grants `identifying_filter` at this org/project
    scope — the shared query shape behind
    `_custom_role_permission_grants`'s direct-then-group resolution,
    mirroring `_module_role_pairs_for_scope`'s identical shape one tier
    down.

    Always includes the org-scoped grants (`project_id IS NULL` —
    `CustomRoleDefinition.scope == "org"`); when `project_id` is given,
    also includes the grants scoped to that exact project
    (`scope == "project"`). An org-scoped custom role's grant is therefore
    visible throughout every project in the organisation that defined it —
    a deliberate consequence of reusing `ModuleRoleDefinition.
    scope`'s own two values as-is with no further restriction on which
    permission atoms an org-scoped role may hold (**Decided by: Agent**):
    an org admin who wants a role scoped to one specific project instead
    simply defines it with `scope == "project"` and grants it there.

    `scope_entity_id IS NULL` on every branch — an entity-scoped
    grant also has `project_id IS NULL` (the two are mutually exclusive,
    never both set), so without this exclusion it would be misidentified as
    an org-scoped grant here and its permissions applied org-wide instead
    of only against its one specific entity — resolved instead by
    `_custom_role_ids_for_entity_scope`, mirroring `_module_role_pairs_for_
    scope`'s identical `scope_entity_id.is_(None)` guard one tier up.
    """
    query = select(model.custom_role_id).where(
        identifying_filter, model.organization_id == organization_id, model.scope_entity_id.is_(None)
    )
    role_ids = set(db.scalars(query.where(model.project_id.is_(None))).all())
    if project_id is not None:
        role_ids |= set(db.scalars(query.where(model.project_id == project_id)).all())
    return role_ids


def _custom_role_ids_for_entity_scope(
    db: Session,
    model: type[UserCustomRoleGrant] | type[GroupCustomRoleGrant],
    identifying_filter,
    *,
    organization_id: UUID,
    entity_scope: str,
    entity_id: UUID,
) -> set[UUID]:
    """Every `custom_role_id` `model` grants `identifying_filter` scoped to
    this exact `(entity_scope, entity_id)` pair — the entity-scoped counterpart to `_custom_role_
    ids_for_scope` above. Joins to `CustomRoleDefinition` to additionally
    require `scope == entity_scope`, unlike `_module_role_pairs_for_entity`'s
    own after-the-fact filter, since a custom role's `scope` is available
    directly on the grant's own definition row rather than requiring a
    second in-process registry lookup.
    """
    query = (
        select(model.custom_role_id)
        .join(CustomRoleDefinition, CustomRoleDefinition.id == model.custom_role_id)
        .where(
            identifying_filter,
            model.organization_id == organization_id,
            model.scope_entity_id == entity_id,
            CustomRoleDefinition.scope == entity_scope,
        )
    )
    return set(db.scalars(query).all())


def _all_org_group_ids(db: Session, user_id: UUID, organization_id: UUID) -> set[UUID]:
    """The organisation groups a person belongs to, directly or through a nested group."""
    direct_group_ids, inherited_group_ids = get_user_org_group_ids(db, user_id, organization_id)
    return direct_group_ids | inherited_group_ids


def held_custom_role_ids(db: Session, user_id: UUID, *, organization_id: UUID, project_id: UUID | None) -> set[UUID]:
    """The ids of the custom roles a person holds in the organisation, at organisation scope and, with `project_id`, at
    that project's scope: a direct grant, one given to an organisation group the person belongs to (nested groups
    included) or one given to a project group of the project. Entity-scoped grants are not included.

    Args:
        db: Active session (read only).
        user_id: The person.
        organization_id: The organisation; a grant of another organisation is never returned.
        project_id: The project whose project-scoped grants also count, or `None`.

    Returns:
        The held `CustomRoleDefinition` ids.
    """
    role_ids = _custom_role_ids_for_scope(
        db, UserCustomRoleGrant, UserCustomRoleGrant.user_id == user_id,
        organization_id=organization_id, project_id=project_id,
    )
    all_group_ids = _all_org_group_ids(db, user_id, organization_id)
    if all_group_ids:
        role_ids |= _custom_role_ids_for_scope(
            db, GroupCustomRoleGrant, GroupCustomRoleGrant.org_group_id.in_(all_group_ids),
            organization_id=organization_id, project_id=project_id,
        )
    if project_id is not None and _project_organization_id(db, project_id) == organization_id:
        role_ids |= _project_group_custom_role_ids(db, user_id, project_id)
    return role_ids


def _custom_role_permission_grants(
    db: Session,
    user_id: UUID,
    *,
    organization_id: UUID,
    project_id: UUID | None,
    entity_scope: str | None = None,
    entity_id: UUID | None = None,
) -> set[str]:
    """Every permission implied by `CustomRoleDefinition` grants `user_id`
    holds at this org/project scope — direct (`UserCustomRoleGrant`) or via
    org-group membership (`GroupCustomRoleGrant`).

    Re-checks `CustomRoleDefinition.organization_id == organization_id` as
    defense in depth when resolving the actual permission atoms, even
    though every grant row reaching this point is already filtered to
    `organization_id` at the grant-table level — mirroring `get_user_org_
    group_ids`'s own identical "re-join on the owning organisation even
    though the same write-time check already applies" precedent (Design
    Principle 2: a custom role must never be resolvable outside the
    organisation that defined it).
    """
    role_ids = held_custom_role_ids(db, user_id, organization_id=organization_id, project_id=project_id)
    if entity_id is not None and entity_scope is not None:
        all_group_ids = _all_org_group_ids(db, user_id, organization_id)
        role_ids |= _custom_role_ids_for_entity_scope(
            db, UserCustomRoleGrant, UserCustomRoleGrant.user_id == user_id,
            organization_id=organization_id, entity_scope=entity_scope, entity_id=entity_id,
        )
        if all_group_ids:
            role_ids |= _custom_role_ids_for_entity_scope(
                db, GroupCustomRoleGrant, GroupCustomRoleGrant.org_group_id.in_(all_group_ids),
                organization_id=organization_id, entity_scope=entity_scope, entity_id=entity_id,
            )
    if not role_ids:
        return set()
    return set(
        db.scalars(
            select(CustomRolePermission.permission)
            .join(CustomRoleDefinition, CustomRoleDefinition.id == CustomRolePermission.custom_role_id)
            .where(
                CustomRolePermission.custom_role_id.in_(role_ids),
                CustomRoleDefinition.organization_id == organization_id,
            )
        ).all()
    )


def get_effective_permissions(
    db: Session,
    user_id: UUID,
    *,
    organization_id: UUID | None = None,
    project_id: UUID | None = None,
    entity_scope: str | None = None,
    entity_id: UUID | None = None,
) -> set[str]:
    """Resolves the full set of permission-atom keys (`app.services.
    permissions.encode_permission`/`ADMINISTRATIVE_PERMISSIONS`) `user_id`
    currently holds at the given org/project scope — the Fine-Grained
    Access Control counterpart to `get_effective_org_roles`/`get_effective_
    project_roles` above, but standalone: unions,
    rather than replaces, whatever those two already resolve.

    `organization_id` is derived from `project_id` when only the latter is
    given, mirroring `require_project_role`'s own lookup. If neither
    resolves to a real organisation, returns the empty set (never raises)
    — callers that need a 403/404 distinction (`require_permission` below)
    make that decision themselves from the empty result.

    Unions four independent sources, none of which needs the caller to
    have touched custom roles at all for an organisation that hasn't
    (zero behavioural change until an admin opts in):

    1. The caller's *existing* effective `OrgRole`s — always resolved, even
       when only `project_id` is given. `grant_roles` and the other
       administrative atoms are inherently organisation-scoped and must
       stay visible to a permission check made from a project-scoped
       endpoint too (`require_permission("grant_roles")` is wired onto
       *project*-role-assignment endpoints as well as org ones). When `project_id` is given, the caller's
       effective `ProjectRole`s are additionally resolved. Each set is
       mapped through the static tables above (`_ORG_ROLE_PERMISSIONS`/
       `_PROJECT_ROLE_LEVELS`).
    2. Module-contributed roles' own optional `permissions` field, for whichever roles the caller actually holds at this scope,
       direct or via group membership (`_module_role_permission_grants`).
    3. Direct `UserCustomRoleGrant`s.
    4. `GroupCustomRoleGrant`s, via the caller's transitive org-group
       membership (`get_user_org_group_ids`, already exists, reused not
       reinvented). Sources 3 and 4 are both
       resolved by `_custom_role_permission_grants`.

    The server administrator role is not a source: it gives no access to data within an organisation (I-M-05).

    Args:
        entity_scope: A
            registered module-owned entity scope key (`app.modules.registry.
            get_all_registered_entity_scopes()`, e.g. compliance's
            `"standard"`). When given (with `entity_id`), sources 2 and 3/4
            additionally include any module-role or custom-role grant scoped
            to this exact `(entity_scope, entity_id)` pair. **Omitted —
            every existing call site — behaviour is completely unchanged**:
            entity-scoped grants stay excluded exactly as before
            (additive-only). Every broader-tier grant that already
            composes (the static org/project role mapping, an
            org-scoped custom role's permissions applying org-wide) continues
            to satisfy an entity-scoped check too, without new code, since
            this parameter only ever adds sources, never removes one.
        entity_id: The specific entity's id, required alongside
            `entity_scope` (and ignored if `entity_scope` is `None`).

    Inside `memoize_user_lookups()` an answer is kept for the rest of the read: a view over several projects asks
    about each of them once per record type, matrix column and related project.
    """
    return set(_memoized(
        db, ("effective_permissions", user_id, organization_id, project_id, entity_scope, entity_id),
        lambda: _effective_permissions(
            db, user_id, organization_id=organization_id, project_id=project_id,
            entity_scope=entity_scope, entity_id=entity_id,
        ),
    ))


def _effective_permissions(
    db: Session,
    user_id: UUID,
    *,
    organization_id: UUID | None,
    project_id: UUID | None,
    entity_scope: str | None,
    entity_id: UUID | None,
) -> set[str]:
    """The resolution behind `get_effective_permissions`."""
    if organization_id is None and project_id is not None:
        organization_id = _project_organization_id(db, project_id)
    if organization_id is None:
        return set()

    permissions: set[str] = set()

    module_atoms = [atom for _, atom in get_module_administrative_permissions()]
    org_roles = get_effective_org_roles(db, user_id, organization_id)
    for role in org_roles:
        permissions |= set(_ORG_ROLE_PERMISSIONS.get(role, ()))
        permissions |= {atom.key for atom in module_atoms if role in atom.org_roles}

    if project_id is not None:
        project_roles = get_effective_project_roles(db, user_id, project_id)
        for project_role in project_roles:
            permissions |= _artefact_permissions_for_levels(_PROJECT_ROLE_LEVELS.get(project_role, ()))
        if project_roles & _PERSONAL_DATA_EXPORT_PROJECT_ROLES:
            permissions.add(EXPORT_PERSONAL_DATA)
        if project_roles & _PROJECT_REPORT_LAYOUT_ROLES:
            permissions.add(MANAGE_PROJECT_REPORT_LAYOUTS)
        if project_roles & _PROJECT_LIFECYCLE_ROLES:
            permissions.add(MANAGE_PROJECT_LIFECYCLES)
        permissions |= {atom.key for atom in module_atoms if project_roles & set(atom.project_roles)}

    permissions |= _module_role_permission_grants(
        db, user_id, organization_id=organization_id, project_id=project_id,
        entity_scope=entity_scope, entity_id=entity_id,
    )
    permissions |= _custom_role_permission_grants(
        db, user_id, organization_id=organization_id, project_id=project_id,
        entity_scope=entity_scope, entity_id=entity_id,
    )

    return permissions


def permission_satisfied(held: set[str], required: str) -> bool:
    """True if `held` (a `get_effective_permissions` result) satisfies a
    check for `required` — exact membership, or (the sub-type
    wildcard composition rule) a broader, unscoped grant of the same
    `(artefact_type, level)` pair: a held `(decision, approve_baseline,
    subtype=None)` satisfies a check for `(decision, approve_baseline,
    subtype="Architecture")`. The reverse never holds — a sub-type-specific
    grant never satisfies a check for a *different* sub-type, or for the
    unscoped permission itself. A held "every record type" atom
    (`*:<level>:`, `ALL_ARTEFACT_TYPES`) satisfies the same level on any
    artefact type and sub-type, including types registered later.

    `required` with no `:` (an administrative permission, e.g.
    `"grant_roles"`) has no wildcard concept — only exact membership can
    satisfy it.

    This is the function Decision Management's own per-decision-type
    approval check calls directly, alongside `get_effective_
    permissions`, for a sub-type known only from a loaded row rather than
    a path parameter — see `require_permission`'s own docstring for why
    that case can't go through the FastAPI dependency below.
    """
    if required in held:
        return True
    if ":" not in required:
        return False
    artefact_type, level, subtype = required.split(":", 2)
    if subtype and encode_permission(artefact_type, level) in held:
        return True
    # The "every record type" atom for this level (`ALL_ARTEFACT_TYPES`) covers any type and sub-type.
    return encode_permission(ALL_ARTEFACT_TYPES, level) in held


def require_permission(*allowed: str, entity_scope: str | None = None):
    """FastAPI dependency factory requiring at least one of the given
    Fine-Grained Access Control permission atoms, resolved via
    `get_effective_permissions`/`permission_satisfied` — coexisting with,
    never replacing, `require_org_role`/`require_project_role`/`require_
    module_role`. An endpoint migrating to a permission-based check
    swaps its dependency for this one; every endpoint that doesn't
    migrate keeps working exactly as today, indefinitely (Design
    Principle 1).

    Expects an `organization_id` and/or `project_id` path parameter (or,
    when `entity_scope` is given, an `f"{entity_scope}_id"` path parameter
    instead — see below), read directly off `request.path_params` (never a
    query parameter — unlike a normal FastAPI-bound argument, reading only
    the resolved path template values here means a caller can never inject
    an arbitrary `organization_id`/`project_id`/entity id via the query
    string to redirect which scope gets checked, the same safety property
    `require_module_role`'s own module-owned-entity-scope branch already
    relies on for its `f"{scope}_id"` lookup). Unlike `require_org_role`/
    `require_project_role`, which each expect exactly one, this tolerates
    either: when `project_id` is present it takes priority and
    `organization_id` is derived from it (mirroring `require_project_role`'s
    own lookup, ignoring any independently-present `organization_id` path
    segment, since the project's own organisation is authoritative);
    otherwise `organization_id` alone is used. A route declaring neither is
    a construction-time contract violation, raised as a 500 rather than
    silently checking nothing.

    The server administrator role grants nothing here: it gives no access to data within an organisation (I-M-05), so a
    server administrator is resolved like any other caller. `_enforce_module_frame_scope` runs for the resolved scope
    before the permission check (see the inner `_dependency`'s docstring).

    This factory only covers the *static*, path-parameter-derived case. A
    sub-type-scoped check where the sub-type is only known from a loaded
    row rather than a path parameter (Decision Management's own
    per-decision-type approval) calls `get_effective_permissions`
    and `permission_satisfied` directly from inside the service function
    instead of through this dependency.

    Args:
        entity_scope: When given, this specific check is against a registered
            module-owned entity scope (`app.modules.registry.
            get_all_registered_entity_scopes()`, e.g. `"standard"`) rather
            than the plain org/project axis: the entity's id is read from
            the `f"{entity_scope}_id"` path parameter (mirroring `require_
            module_role`'s identical `f"{scope}_id"` convention), its owning
            organisation resolved via that scope's own registered
            `resolve_organization_id`, and `organization_id`/`project_id`
            path parameters are not consulted at all — **the route's
            intended scope must be stated explicitly here, never inferred
            by trying multiple path params** when a route's path happens to
            carry more than one candidate (e.g. both `project_id` and
            `standard_id`). A 404 (not 403/500) if the scope key is
            unregistered or the entity doesn't exist, matching every other
            module-gated dependency's "module disabled or entity absent ->
            404" posture. `None` (the default) is every existing call
            site's shape — completely unaffected.
    """

    def _dependency(
        request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
    ) -> User:
        """See the enclosing `require_permission` factory's docstring.

        Resolves scope and enforces `_enforce_module_frame_scope` **before** the permission check, matching every other
        `require_*` dependency's ordering: this dependency's own `Depends(get_current_user)` default rejects a
        module-frame token outright, but two Compliance
        call sites (`_require_evidence_manage`/`_require_standard_content_
        manage`) invoke this closure directly as a plain function with an
        already-resolved `current_user` from `get_current_user_or_module_
        frame`, bypassing that default. Without this check, a module-frame
        token minted for one project/organisation could reach a different
        one through this fallback path, provided the underlying real user
        happened to hold the required permission there too — exactly the
        "mis-scoped token rescued by the real user's broader access"
        scenario `_enforce_module_frame_scope`'s own docstring says must
        never happen. A no-op for a normal session/PAT request, since
        `request.state.module_frame_scope` is only ever set for an actual
        module-frame token.
        """
        entity_id: UUID | None = None
        if entity_scope is not None:
            from app.modules.registry import get_all_registered_entity_scopes

            scope_definition = get_all_registered_entity_scopes().get(entity_scope)
            if scope_definition is None:
                raise HTTPException(
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    f"require_permission: entity_scope {entity_scope!r} is not registered.",
                )
            raw_entity_id = request.path_params.get(f"{entity_scope}_id")
            if raw_entity_id is None:
                raise HTTPException(
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    f"require_permission: route declares no {entity_scope}_id path parameter.",
                )
            entity_id = raw_entity_id if isinstance(raw_entity_id, UUID) else UUID(str(raw_entity_id))
            organization_id = scope_definition.resolve_organization_id(db, entity_id)
            if organization_id is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
            project_id = None
            _enforce_module_frame_scope(request, organization_id=organization_id)
            check_pat_scope(request, organization_id)
        else:
            raw_project_id = request.path_params.get("project_id")
            if raw_project_id is not None:
                project_id = raw_project_id if isinstance(raw_project_id, UUID) else UUID(str(raw_project_id))
                _enforce_module_frame_scope(request, project_id=project_id)
                check_pat_scope_for_project(request, db, project_id)
                organization_id = _project_organization_id(db, project_id)
            else:
                project_id = None
                raw_org_id = request.path_params.get("organization_id")
                if raw_org_id is None:
                    raise HTTPException(
                        status.HTTP_500_INTERNAL_SERVER_ERROR,
                        "require_permission: route declares neither organization_id nor project_id.",
                    )
                organization_id = raw_org_id if isinstance(raw_org_id, UUID) else UUID(str(raw_org_id))
                _enforce_module_frame_scope(request, organization_id=organization_id)
                check_pat_scope(request, organization_id)

        if organization_id is not None:
            _require_org_active(db, organization_id)
            _require_org_2fa(db, organization_id, current_user)

        held = get_effective_permissions(
            db, current_user.id, organization_id=organization_id, project_id=project_id,
            entity_scope=entity_scope, entity_id=entity_id,
        )
        if not any(permission_satisfied(held, permission) for permission in allowed):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions.")
        if project_id is not None:
            reading_terms.access_granted(db, project_id)
        return current_user

    return _dependency


def require_org_admin_or_grant_roles(
    organization_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Dependency for an org-scoped action that is `ORG_ADMIN`-gated by
    default but additionally delegable to a `grant_roles` holder — used by the custom-role
    grant/revoke endpoints (`routers.orgs.custom_roles`) and by the
    existing org/module-role-assignment endpoints (`routers.orgs.
    membership.assign_org_role`/`assign_org_module_role` and their revoke
    counterparts) being widened to accept `grant_roles` as an alternative
    to their previous `require_org_role(OrgRole.ORG_ADMIN)` gate.

    A plain function performing the OR check directly, not two composed
    `Depends(...)` factories — mirrors `require_project_view_or_manage`'s
    own style (see that dependency's docstring for why: FastAPI dependency
    factories aren't designed to be combined via try/except, and a plain
    function reading its own path parameters is simpler and more explicit
    than any wrapper that would try to do so).

    Authorized if **any** of the following hold:
      - `current_user.is_server_admin`.
      - `OrgRole.ORG_ADMIN` among the caller's effective org roles.
      - `require_permission`'s own resolution (`get_effective_permissions`/
        `permission_satisfied`) grants `"grant_roles"` at this
        organisation's scope.

    `assign_org_role`/`revoke_org_role` layer their own additional check on
    top of this dependency for the one value (`OrgRole.ORG_ADMIN` itself)
    that is carved out as staying admin-only even for a
    `grant_roles` holder — that carve-out lives in those endpoints' own
    bodies, not here, since it depends on the specific role value being
    granted/revoked, which this dependency has no visibility into.

    Same PAT-scope/org-active/org-2FA checks, in the same order, as every
    sibling `require_*` dependency in this module.
    """
    check_pat_scope(request, organization_id)
    _require_org_active(db, organization_id)
    _require_org_2fa(db, organization_id, current_user)
    if may_grant_organization_roles(db, current_user, organization_id):
        return current_user
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient organisation permissions.")


def may_grant_organization_roles(db: Session, user: User, organization_id: UUID) -> bool:
    """Whether a person may grant the organisation's roles: a server administrator, an organisation administrator or a
    `grant_roles` holder. Granting roles is one of the few server administrator abilities inside an organisation (a
    tenancy action that opens no content). The predicate of `require_org_admin_or_grant_roles`, for a route whose path names no
    organisation (a project's custom role grant); the token, organisation and second factor checks stay with the
    route's own gate.

    Args:
        db: Active session (read only).
        user: The person.
        organization_id: The organisation.

    Returns:
        `True` when the person may grant roles there.
    """
    if user.is_server_admin:
        return True
    if OrgRole.ORG_ADMIN in get_effective_org_roles(db, user.id, organization_id):
        return True
    return permission_satisfied(get_effective_permissions(db, user.id, organization_id=organization_id), "grant_roles")


def require_project_manage_or_grant_roles(
    project_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """Project-scoped sibling of `require_org_admin_or_grant_roles` — used
    by the project/project-module-role-assignment endpoints
    (`routers.projects.roles.assign_project_role`/`assign_group_project_
    role` and `routers.projects.module_roles.assign_project_module_role`,
    and their revoke counterparts) being widened to accept `grant_roles` as
    an alternative to their previous `require_project_manage` gate.

    Unlike `require_org_admin_or_grant_roles`, no special-value carve-out
    is layered on top by any caller: the only two non-delegable
    values are `OrgRole.ORG_ADMIN` and `ServerRole.MODULE_ADMINISTRATOR`,
    neither of which is a `ProjectRole` — there is no project-role
    equivalent tier this dependency needs to protect, so a plain OR is the
    whole check.

    Authorized if **any** of the following hold:
      - `can_manage_project_settings` — `require_project_manage`'s own
        predicate (project manager/administrator, or an org admin of the
        project's own organisation), reused rather than re-derived.
      - `require_permission`'s own resolution grants `"grant_roles"` at
        this project's scope (its organisation, or the project itself).

    Returns the `Project`, matching `require_project_manage`'s own return
    shape so call sites don't need a second lookup. Same PAT-scope/org-
    active/org-2FA checks, in the same order, as `require_project_manage`.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    check_pat_scope(request, project.organization_id)
    check_pat_project_scope(request, project.id)
    _require_org_active(db, project.organization_id)
    _require_org_2fa(db, project.organization_id, current_user)
    if may_grant_project_role(db, current_user, project):
        return project
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")


def may_grant_project_role(db: Session, user: User, project: Project, *, custom_role: bool = False) -> bool:
    """Whether a person may give a role in a project: who can manage the project's settings or holds `grant_roles`
    there; a custom role also needs the right to grant the organisation's roles (`may_grant_organization_roles`). The
    one role-granting rule: the project role routes and every change that grants roles through a requirement ask it.
    Token, organisation and second factor checks stay with the route's own gate.

    Args:
        db: Active session (read only).
        user: The person.
        project: The project the role is held in.
        custom_role: Whether the role is a custom role of the organisation.

    Returns:
        `True` when the person may grant it.
    """
    may = can_manage_project_settings(db, user, project) or permission_satisfied(
        get_effective_permissions(db, user.id, project_id=project.id), "grant_roles",
    )
    return may and (not custom_role or may_grant_organization_roles(db, user, project.organization_id))
