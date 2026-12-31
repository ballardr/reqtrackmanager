"""
Module: routers.system.users

Server-tier user administration (I-M-06): adding a user (by invite or with a password), granting or revoking
the server admin role itself, server-tier role grants/revokes (`UserServerRole`), the system-wide user
access-review directory (C-A-13), the deactivate/reactivate/ban/unban action for orphaned (org-less)
accounts and platform-wide PAT bulk revocation. Every endpoint is `require_server_admin` only.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import exists, func, select, true
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.deps import refuse_personal_access_token
from app.models.enums import OrgRole, ServerRole
from app.models.organization import Organization, OrgGroup, UserOrgRole
from app.models.server_role import UserServerRole
from app.models.user import User
from app.schemas.names import name_of
from app.schemas.pat import BulkRevokeResult
from app.services import credential_reset
from app.services.audit import log_event
from app.services.imported_people import assert_not_imported_person
from app.services.list_sort import natural_key, order_records
from app.services.pats import revoke_matching
from app.services.rate_limit import RateLimiter
from app.services.rbac import get_user_org_group_ids, require_server_admin
from app.services.user_provisioning import create_native_user, invite_user

router = APIRouter(tags=["system-users"])
settings = get_settings()


class ServerAdminUpdate(BaseModel):
    """Payload for granting/revoking the server admin role.

    Attributes:
        is_server_admin: The desired server-admin state for the target user.
    """

    is_server_admin: bool


class SystemUserOut(BaseModel):
    """Account-level fields, plus organisation-membership visibility for the access review (C-A-13).
    `organization_count` is always a plain number (no more revealing than `has_org_membership`), but
    `organization_names` is an explicit exception to I-M-05's "server admin does not give access to data
    within organisations": naming orgs leaks cross-tenant membership to an otherwise content-blind role. It
    is gated by `settings.access_review_show_org_names` (default on, as a server admin already has database
    access); when off, `organization_names` is `[]` and the UI falls back to `organization_count`.
    `group_names` (every org group the user effectively belongs to across every org, direct or inherited via
    nesting, see `services.rbac.get_user_org_group_ids`) is gated by the same setting, because naming a team
    is at least as revealing of org-internal structure as an org name."""

    user_id: UUID
    email: str
    display_name: str
    is_active: bool
    is_banned: bool
    last_login_at: datetime | None = None
    is_2fa_enabled: bool
    created_at: datetime
    is_server_admin: bool
    #: A service user (`services.service_users`): never a person, never able to sign in.
    is_service_account: bool = False
    #: Server-tier roles granted by row (never `server_admin`, which is `is_server_admin`).
    server_roles: list[ServerRole]
    has_org_membership: bool
    organization_count: int
    organization_names: list[str]
    group_names: list[str]


class ServerRoleAssign(BaseModel):
    """Payload for granting/revoking a server-tier role via `POST /users/{user_id}/server-roles`.

    Attributes:
        role: The server role to grant. `ServerRole.SERVER_ADMIN` is
            rejected here (400) — that tier is granted exclusively via
            `PUT /users/{user_id}/server-admin`'s `is_server_admin` boolean,
            never as a `UserServerRole` row (see `ServerRole`'s docstring).
    """

    role: ServerRole


class OrphanedUserStatusUpdate(BaseModel):
    """Payload for `POST /users/{user_id}/status`: the `deactivate`/`reactivate`/`ban`/`unban` orphaned-user
    transitions in one endpoint, using the "action discriminates the transition" shape of
    `ChangeRequestDecision`. `deactivate_reactivate_ban_or_unban_orphaned_user` dispatches on `action`; see
    its docstring for each branch's guards (self-targeting, the banned/reactivate interaction, which fields
    `ban`/`unban` touch).

    Attributes:
        action: Which status transition to apply to the target orphaned account.
    """

    action: Literal["deactivate", "reactivate", "ban", "unban"]


class SystemUserCreate(BaseModel):
    """Payload for `POST /users` — a server administrator adding a person.

    Attributes:
        email: The new person's email.
        display_name: Shown name; required for `password` mode (an invitee chooses their own).
        mode: `password` creates the account now with `password`; `invite` emails a sign-up link so the
            person sets their own (and joins `organization_id` as a member, if given).
        password: Required for `password` mode; never echoed back.
        organization_id: Organisation to join, or `None` for an account with no membership
            (`password` mode only).
        role: Organisation role for `password` mode; ignored without an organisation.
    """

    email: EmailStr
    display_name: Annotated[str, name_of(User.display_name)] | None = None
    mode: Literal["password", "invite"]
    password: str | None = None
    organization_id: UUID | None = None
    role: OrgRole = OrgRole.MEMBER


class SystemUserCreated(BaseModel):
    """Result of `POST /users`: the account (password mode) or the pending invite (invite mode)."""

    mode: Literal["password", "invite"]
    email: str
    display_name: str | None = None
    user_id: UUID | None = None
    invite_id: UUID | None = None


class ForceResetRequest(BaseModel):
    """Payload for `POST /credentials/force-reset`.

    Attributes:
        scope: `all` accounts, one `organization` (members), one `user`, or the `server_admins`.
        organization_id: For `organization`.
        user_id: For `user`.
        reset_2fa: Also clear two-factor enrolment, so people enrol again.
        send_links: Email each account that can use one a fresh reset link.
    """

    scope: Literal["all", "organization", "user", "server_admins"]
    organization_id: UUID | None = None
    user_id: UUID | None = None
    reset_2fa: bool = False
    send_links: bool = True


class ForceResetOut(BaseModel):
    """What a forced reset did (counts only; no emails, secrets or links)."""

    accounts: int
    marked: int
    sessions_ended: int
    tokens_revoked: int
    two_factor_cleared: int
    without_local_credential: int
    emailed: int
    email_failed: int


_create_limiters: dict[tuple[int, int], RateLimiter] = {}


def _enforce_create_rate_limit(user: User) -> None:
    """Spends one of the calling administrator's account-creation tokens (per user, per worker process).

    Raises:
        HTTPException: 429 with `Retry-After` when accounts are being created too fast.
    """
    cfg = get_settings()
    key = (cfg.user_create_rate_limit_burst, cfg.user_create_rate_limit_per_minute)
    limiter = _create_limiters.setdefault(key, RateLimiter(key[0], key[1] / 60))
    wait = limiter.acquire(user.id)
    if wait is not None:
        seconds = max(1, math.ceil(wait))
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"You are adding users too fast. Wait {seconds} second{'s' if seconds != 1 else ''} and try again.",
            headers={"Retry-After": str(seconds)},
        )


@router.post("/users/{user_id}/password-reset", status_code=status.HTTP_204_NO_CONTENT)
def send_user_password_reset(
    user_id: UUID,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Emails any account a password-reset link, for a server administrator helping someone locked out.

    The link goes to the account's own address; the administrator never sees it. Nothing changes until the
    person uses it.

    Raises:
        HTTPException: 404 if the account does not exist; 400/409/429/502 as
            `credential_reset.send_link_for_administrator`.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    credential_reset.send_link_for_administrator(db, user, admin=current_user, organization_id=None)


@router.post("/credentials/force-reset", response_model=ForceResetOut)
def force_credential_reset(
    payload: ForceResetRequest,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Forces a credential reset for a group of accounts, after an incident or a restore of suspect data.

    Ends every session in scope, revokes their personal access tokens, and blocks native sign-in until each
    person has chosen a new password (optionally also clearing two-factor enrolment). The calling
    administrator is part of the scope when it covers everyone, and is signed out too. The same operation is
    available from the command line when no administrator can sign in
    (`python -m app.cli.credentials`).

    Raises:
        HTTPException: 400 when the scope is missing its target; 404 when the organisation or account does
            not exist.
    """
    if payload.scope == "organization" and payload.organization_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an organisation.")
    if payload.scope == "user" and payload.user_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a person.")
    email = None
    if payload.scope == "user":
        target = db.get(User, payload.user_id)
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
        email = target.email
    scope = credential_reset.ResetScope(payload.scope, organization_id=payload.organization_id, email=email)
    try:
        users = credential_reset.resolve_scope(db, scope)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc).capitalize() + ".") from None
    result = credential_reset.force_reset(
        db, users, scope=scope, reset_2fa=payload.reset_2fa, actor_id=current_user.id,
        actor_label=f"user:{current_user.id}", send_links=payload.send_links,
    )
    db.commit()
    return ForceResetOut(
        accounts=result.accounts, marked=result.marked, sessions_ended=result.sessions_ended,
        tokens_revoked=result.tokens_revoked, two_factor_cleared=result.two_factor_cleared,
        without_local_credential=len(result.sso_only), emailed=result.emailed, email_failed=result.email_failed,
    )


@router.post("/users", response_model=SystemUserCreated, status_code=status.HTTP_201_CREATED, dependencies=[Depends(refuse_personal_access_token)])
def create_system_user(
    payload: SystemUserCreate,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Adds a person from Server Management, by invite or with an admin-set password.

    Uses the same service as Org Admin's "New user" and "Invite user", so email uniqueness, the
    `sso_only` guard, the password rule and the audit row are shared. This cannot grant server-admin or
    a server role: those stay on their own audited endpoints.

    Args:
        payload: The person to add and how they get a credential.
        current_user: The calling server administrator.
        db: Active database session.

    Returns:
        The created account (`user_id`) or invite (`invite_id`); never a password, hash or token.

    Raises:
        HTTPException: 400 missing password, an invite into an organisation with a role other than
            member, weak password, or an `sso_only` organisation; 404 organisation not found; 409 email in
            use; 429 too many creations.
    """
    _enforce_create_rate_limit(current_user)
    if payload.mode == "password":
        if not payload.password or not (payload.display_name or "").strip():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A name and a password are required to create the account.")
        user = create_native_user(
            db, email=payload.email, display_name=(payload.display_name or "").strip(), password=payload.password,
            organization_id=payload.organization_id, role=payload.role, actor_id=current_user.id,
        )
        db.commit()
        return SystemUserCreated(mode="password", email=user.email, display_name=user.display_name, user_id=user.id)
    if payload.organization_id is not None and payload.role != OrgRole.MEMBER:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "An invited person joins as a member; change their role once they have signed up.",
        )
    invite = invite_user(
        db, email=payload.email, organization_id=payload.organization_id, actor_id=current_user.id
    )
    db.commit()
    return SystemUserCreated(
        mode="invite", email=invite.email, display_name=payload.display_name, invite_id=invite.id
    )


@router.put("/users/{user_id}/server-admin", status_code=status.HTTP_204_NO_CONTENT)
def set_server_admin(
    user_id: UUID,
    payload: ServerAdminUpdate,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Grants or revokes the server admin role on another user (I-M-06).

    Only an existing server admin may call this endpoint, per the
    requirement's own wording: "This user can assign any user on the system,
    the server admin permission role."

    Args:
        user_id: The user whose server-admin flag is being changed.
        payload: The desired `is_server_admin` state.
        current_user: The calling server admin (enforced by the dependency).
        db: Active database session.

    Raises:
        HTTPException: 404 if `user_id` doesn't exist; 400 if this would
            revoke the deployment's last active server admin.
    """
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    if not payload.is_server_admin and target.is_server_admin:
        # Revoking (not granting or a no-op): the deployment must keep at least one active server admin, or
        # nobody could grant the role back short of direct database access. Only active admins count, as a
        # deactivated one cannot act.
        active_admin_count = db.scalar(
            select(func.count()).select_from(User).where(User.is_server_admin.is_(True), User.is_active.is_(True))
        ) or 0
        if target.is_active and active_admin_count <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot revoke the deployment's last active server admin.")
    if payload.is_server_admin and target.is_service_account:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A service user cannot be a server administrator.")
    target.is_server_admin = payload.is_server_admin
    log_event(
        db,
        entity_type="user",
        entity_id=user_id,
        action="server_admin_granted" if payload.is_server_admin else "server_admin_revoked",
        actor_id=current_user.id,
    )
    db.commit()


@router.post("/users/{user_id}/server-roles", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(refuse_personal_access_token)])
def grant_server_role(
    user_id: UUID,
    payload: ServerRoleAssign,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Grants a server-tier role to a user.

    Server-admin only (`require_server_admin`, no `MODULE_ADMINISTRATOR`
    fallback) — a narrower role can never grant itself or others a role,
    the same privilege-escalation-safe pattern `assign_org_role` follows
    for `ORG_ADMIN`.

    Raises:
        HTTPException: 404 if `user_id` doesn't exist; 400 if `payload.role`
            is `SERVER_ADMIN` (granted exclusively via the `is_server_admin`
            boolean and its own endpoint above, never as a row here).
    """
    if payload.role == ServerRole.SERVER_ADMIN:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Server admin is granted via PUT /users/{user_id}/server-admin, not this endpoint.",
        )
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    existing = db.scalar(
        select(UserServerRole).where(UserServerRole.user_id == user_id, UserServerRole.role == payload.role)
    )
    if existing is None:
        db.add(UserServerRole(user_id=user_id, role=payload.role, granted_by=current_user.id))
        log_event(
            db, entity_type="user_server_role", entity_id=user_id, action="granted",
            actor_id=current_user.id, detail={"role": payload.role.value},
        )
        db.commit()


@router.delete("/users/{user_id}/server-roles/{role}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(refuse_personal_access_token)])
def revoke_server_role(
    user_id: UUID,
    role: ServerRole,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Revokes a server-tier role from a user.
    No-op if the user doesn't currently hold `role`. Server-admin only —
    see `grant_server_role`."""
    existing = db.scalar(
        select(UserServerRole).where(UserServerRole.user_id == user_id, UserServerRole.role == role)
    )
    if existing is not None:
        db.delete(existing)
        log_event(
            db, entity_type="user_server_role", entity_id=user_id, action="revoked",
            actor_id=current_user.id, detail={"role": role.value},
        )
        db.commit()


@router.get("/users", response_model=list[SystemUserOut])
def list_system_users(
    response: Response,
    no_org_membership: bool | None = None,
    stale_since_days: int | None = Query(None, ge=0),
    is_active: bool | None = None,
    has_2fa: bool | None = None,
    is_server_admin: bool | None = None,
    search: str | None = None,
    sort: str | None = Query(None, pattern="^(display_name|email|last_login_at|created_at|organizations|groups|status)$"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """System-wide user directory for the server-admin access review (C-A-13).

    `limit`/`offset` (U-P-06) are optional, as `list_requirements`: omitting both returns every matching user;
    when `limit` is given the total match count (before slicing) is returned in `X-Total-Count`. Slicing
    follows the filtered query and precedes the per-user organisation/group name lookups, so a deployment
    with thousands of users does not resolve names for rows outside the page.

    `no_org_membership` is the "orphaned account" filter: an enabled user who belongs to no organisation and so
    has no project access (C-U-02). A server admin is by design (I-M-05) never a member of any organisation, so
    `no_org_membership=true` always excludes server admins, or every deployment's server admin would be
    flagged as orphaned. The independent `is_server_admin` filter reviews the server-admin roster itself (not
    restricted to org-less accounts, as I-M-08 lets a bootstrap server admin hold an organisation).

    `search` is a case-insensitive name/email substring, matched in Python as `list_org_users`
    (`routers/orgs.py`) does rather than as a SQL `ilike`.

    `sort`/`order` follow `list_org_users`: `display_name` (default), `email`, `last_login_at` or
    `created_at`, ascending unless `order=desc`. They re-sort the full filtered result across pages for
    `DirectoryTable`'s sortable columns, not only the loaded rows. `last_login_at` is nullable: never-logged-in
    rows sort last regardless of `order`, so descending surfaces the most recently active users first.
    `organizations` and `groups` order by the joined names the columns show, `status` by Active, Banned or
    Deactivated; a user with no value sorts last ascending and first descending, equal values by name. While
    `access_review_show_org_names` is off the names are not read, so `organizations` orders by the number of
    organisations and `groups` has no value for any user.

    Server-admin only (`require_server_admin`, no org-admin fallback): this spans every organisation's users.
    """
    query = select(User).where(User.is_archived.is_(False))
    has_org_role = exists().where(UserOrgRole.user_id == User.id)
    if no_org_membership:
        query = query.where(~has_org_role, User.is_server_admin.is_(False))
    if is_active is not None:
        query = query.where(User.is_active == is_active)
    if has_2fa is not None:
        query = query.where(User.is_2fa_enabled == has_2fa)
    if is_server_admin is not None:
        query = query.where(User.is_server_admin == is_server_admin)
    if stale_since_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=stale_since_days)
        query = query.where((User.last_login_at.is_(None)) | (User.last_login_at < cutoff))

    users = list(db.scalars(query.order_by(User.email)).all())
    if search:
        needle = search.lower()
        users = [u for u in users if needle in u.display_name.lower() or needle in u.email.lower()]

    # The organisation and group names are read for every filtered user when they are the sort key, otherwise only for the page.
    lookups = _directory_lookups(db, [u.id for u in users]) if sort in ("organizations", "groups") else None
    if lookups is not None and sort is not None:
        org_ids, org_names, group_names = lookups
        sort_key: str = sort
        users = order_records(
            users, lambda u: _names_sort_value(u.id, sort_key, org_ids, org_names, group_names), descending=(order == "desc"),
            id_of=lambda u: str(u.id), tie_of=lambda u: natural_key(u.display_name),
        )
    elif sort == "status":
        users = order_records(
            users, lambda u: "Banned" if u.is_banned else "Deactivated" if not u.is_active else "Active",
            descending=(order == "desc"), id_of=lambda u: str(u.id), tie_of=lambda u: natural_key(u.display_name),
        )
    elif sort and sort != "display_name":
        def _sort_value(u: User):
            value = getattr(u, sort)
            if sort == "last_login_at":
                # Nulls (never logged in) always sort last, in either
                # direction — see docstring.
                return (value is None, value)
            if sort == "email":
                return value.lower()
            return value
        users.sort(key=_sort_value, reverse=(order == "desc"))
    else:
        users.sort(key=lambda u: u.display_name.lower(), reverse=(sort == "display_name" and order == "desc"))

    response.headers["X-Total-Count"] = str(len(users))
    if limit is not None:
        users = users[offset:offset + limit]
    user_ids = [u.id for u in users]
    server_roles_by_user: dict[UUID, list[ServerRole]] = {}
    if user_ids:
        for user_id, role in db.execute(
            select(UserServerRole.user_id, UserServerRole.role)
            .where(UserServerRole.user_id.in_(user_ids))
            .order_by(UserServerRole.user_id, UserServerRole.role)
        ).all():
            server_roles_by_user.setdefault(user_id, []).append(role)
    org_ids_by_user, org_names_by_id, group_names_by_user = lookups if lookups is not None else _directory_lookups(db, user_ids)
    return [
        SystemUserOut(
            user_id=u.id, email=u.email, display_name=u.display_name, is_active=u.is_active,
            is_banned=u.is_banned,
            last_login_at=u.last_login_at, is_2fa_enabled=u.is_2fa_enabled, created_at=u.created_at,
            is_server_admin=u.is_server_admin, is_service_account=u.is_service_account,
            server_roles=sorted(server_roles_by_user.get(u.id, []), key=lambda r: r.value),
            has_org_membership=u.id in org_ids_by_user,
            organization_count=len(org_ids_by_user.get(u.id, ())),
            organization_names=sorted(org_names_by_id[oid] for oid in org_ids_by_user.get(u.id, ()) if oid in org_names_by_id),
            group_names=group_names_by_user.get(u.id, []),
        )
        for u in users
    ]


def _directory_lookups(
    db: Session, user_ids: list[UUID]
) -> tuple[dict[UUID, set[UUID]], dict[UUID, str], dict[UUID, list[str]]]:
    """Reads the organisations and groups of `user_ids` for the access review's Organisations and Groups columns.

    Names are gated by `access_review_show_org_names` (see `SystemUserOut`): with the gate off the name maps stay
    empty and no per-user group lookup runs.

    Args:
        db: The database session.
        user_ids: The users to read, the page or (for an organisations or groups sort) every filtered user.

    Returns:
        The organisation ids of each user, the name of each organisation id, and each user's sorted group names.
    """
    org_ids_by_user: dict[UUID, set[UUID]] = {}
    if user_ids:
        for user_id, organization_id in db.execute(  # query-order-ok: collects organisation ids into a set per user
            select(UserOrgRole.user_id, UserOrgRole.organization_id)
            .where(UserOrgRole.user_id.in_(user_ids))
            .distinct()
        ).all():
            org_ids_by_user.setdefault(user_id, set()).add(organization_id)
    all_org_ids = {oid for oids in org_ids_by_user.values() for oid in oids}
    org_names_by_id = (
        dict(db.execute(select(Organization.id, Organization.name).where(Organization.id.in_(all_org_ids))).tuples().all())
        if all_org_ids and settings.access_review_show_org_names
        else {}
    )
    group_names_by_user: dict[UUID, list[str]] = {}
    if settings.access_review_show_org_names:
        for user_id, org_ids in org_ids_by_user.items():
            group_ids: set[UUID] = set()
            for organization_id in org_ids:
                direct, inherited = get_user_org_group_ids(db, user_id, organization_id)
                group_ids |= direct | inherited
            if group_ids:
                group_names_by_user[user_id] = sorted(
                    db.scalars(select(OrgGroup.name).where(OrgGroup.id.in_(group_ids))).all()
                )
    return org_ids_by_user, org_names_by_id, group_names_by_user


def _names_sort_value(
    user_id: UUID, key: str, org_ids_by_user: dict[UUID, set[UUID]], org_names_by_id: dict[UUID, str],
    group_names_by_user: dict[UUID, list[str]],
) -> str | int | None:
    """The sort value of one user for the Organisations or Groups column, matching the text the column shows.

    Args:
        user_id: The user.
        key: `organizations` or `groups`.
        org_ids_by_user: Each user's organisation ids.
        org_names_by_id: The organisation names (empty while names are hidden).
        group_names_by_user: Each user's sorted group names (empty while names are hidden).

    Returns:
        The joined names, the organisation count when only the count is shown, or `None` when there is nothing to show.
    """
    if key == "groups":
        return ", ".join(group_names_by_user.get(user_id, ())) or None
    names = sorted(org_names_by_id[oid] for oid in org_ids_by_user.get(user_id, ()) if oid in org_names_by_id)
    if names:
        return ", ".join(names)
    return len(org_ids_by_user.get(user_id, ())) or None


def _require_orphaned_user(db: Session, user_id: UUID) -> User:
    """Resolves `user_id` for the orphaned-user status endpoint, which is scoped to accounts with no
    organisation membership at all (as `no_org_membership`).

    A server admin's authority is tenancy-wide but content-free (I-M-05): acting on an org member's account is
    the organisation's own admin's call (`deactivate_org_user`/`archive_org_user`), so this refuses any user
    with an org role anywhere and directs the caller to the right place.

    Raises:
        HTTPException: 404 if `user_id` doesn't exist; 400 if they belong to any organisation.
    """
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    assert_not_imported_person(user)
    has_org_role = db.scalar(select(exists().where(UserOrgRole.user_id == user_id)))
    if has_org_role:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This user belongs to an organisation — use that organisation's own admin console to manage them.",
        )
    return user


@router.post("/users/{user_id}/status", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_reactivate_ban_or_unban_orphaned_user(
    user_id: UUID,
    payload: OrphanedUserStatusUpdate,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Applies a status transition to an orphaned account, dispatching on `payload.action`:

    - `deactivate` (C-U-04; C-A-13's "should be deactivated" clarification): the one category of user no
      organisation admin can reach, since `deactivate_org_user` requires the target to belong to that org.
      Refuses to deactivate the caller's own account (400).
    - `reactivate`: reverses a deactivation, so a mistaken deactivation has a way back short of direct database
      access. Refuses (400) if the account is banned: `unban` must be applied first, or a banned account would
      return without that step, contradicting `User.is_banned`'s invariant that a ban "survives even if
      something else were to flip `is_active` back on". Does not forbid self-targeting (harmless).
    - `ban`: deactivates the account and flags it so `assign_org_role` refuses to let any org admin grant it a
      role again, closing the gap where a deactivated account could be re-admitted through another
      organisation without a server admin being asked. Refuses to ban the caller's own account (400).
    - `unban`: reverses a ban. It does not reactivate the account (`is_active` stays False): "may be granted
      org roles again" and "may log in again" are separate decisions, the latter an explicit `reactivate`.
      Does not forbid self-targeting.

    All four actions are scoped to orphaned/system-level accounts (see `_require_orphaned_user`) and log the
    audit action `"deactivated"`/`"reactivated"`/`"banned"`/`"unbanned"` (computed from the payload as
    `change_requests.decide_change_request` does).

    Raises:
        HTTPException: 404 if `user_id` doesn't exist; 400 if they belong to any organisation
            (`_require_orphaned_user`) or for the self-targeting/still-banned guards above, per action.
    """
    if payload.action in ("deactivate", "ban") and user_id == current_user.id:
        verb = "deactivate" if payload.action == "deactivate" else "ban"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You cannot {verb} your own account.")
    user = _require_orphaned_user(db, user_id)

    if payload.action == "deactivate":
        user.is_active = False
        user.deactivated_at = datetime.now(UTC)
    elif payload.action == "reactivate":
        if user.is_banned:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This account is banned. Unban it before reactivating.")
        user.is_active = True
        user.deactivated_at = None
    elif payload.action == "ban":
        user.is_active = False
        user.deactivated_at = datetime.now(UTC)
        user.is_banned = True
        user.banned_at = datetime.now(UTC)
        user.banned_by = current_user.id
    else:  # "unban"
        user.is_banned = False
        user.banned_at = None
        user.banned_by = None

    action_past_tense = {"deactivate": "deactivated", "reactivate": "reactivated", "ban": "banned", "unban": "unbanned"}
    log_event(db, entity_type="user", entity_id=user_id, action=action_past_tense[payload.action], actor_id=current_user.id)
    db.commit()


@router.post("/pats/revoke-all", response_model=BulkRevokeResult)
def revoke_all_pats_platform_wide(
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Revokes every non-revoked Personal Access Token in the deployment,
    regardless of scope — an incident-response action, the PAT-level
    equivalent of the per-user `User.token_version` "kill all my sessions"
    mechanism, at platform scope. Never reads or exposes any organisation's
    content or any token secret (hashes aren't reversible), so this is pure
    security/tenancy administration and doesn't conflict with I-M-05."""
    count = revoke_matching(db, true())
    log_event(db, entity_type="system", entity_id="platform", action="system_pats_bulk_revoked",
              actor_id=current_user.id, detail={"count": count})
    db.commit()
    return BulkRevokeResult(revoked_count=count)
