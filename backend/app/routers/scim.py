"""
Module: routers.scim

Inbound SCIM 2.0 (RFC 7643/7644) provisioning: lets an IdP push user/group membership changes on its own
schedule with no user login, so it can promptly deprovision someone who stops logging in (unlike
`services/oidc_provisioning.py`'s claims-based sync, which runs only at login). Per-organisation bearer token
auth (`Organization.scim_token_hash`/`scim_token_prefix`, managed via `routers/orgs.py`'s `/scim-token`
endpoints), independent of any user session.

A SCIM Group's `id` is this app's `OrgGroup.id` and a SCIM User's `id` is its `User.id`: the IdP stores the
`id` a `POST` returns and addresses that resource on later calls, so no external-id mapping table is needed.
Group membership sync operates on `OrgGroupMember` rows with `user_id` set, never `member_org_group_id`
(nested-group) edges, which are admin-managed structure an IdP's roster must not rearrange.

A pragmatic subset of the spec (docs/enterprise-integration.md):
- Filters are limited to a single `attr eq "value"` expression, covering the `userName eq`/`emails.value eq`
  queries Okta, Azure AD and Google Workspace send; no AND/OR/complex grammar.
- PATCH supports `active`, `displayName` and `name.givenName`/`name.familyName` replace on Users and `members` add/remove on Groups, the operations
  those IdPs send for deprovisioning and group sync; not arbitrary path expressions.
- No Bulk operations, no ETags/versioning, no schema extensions.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.organization import Organization, OrgGroup, OrgGroupMember, UserOrgRole
from app.models.project import ProjectGroupMember
from app.models.user import User
from app.modules.registry import run_org_group_deletion_hooks
from app.security import hash_pat
from app.services import group_audit, group_membership, org_group_names
from app.services.audit import log_event
from app.services.group_audit import GroupRef, GroupSource
from app.services.group_membership import Member
from app.services.imported_people import assert_not_imported_person
from app.services.lookups import present
from app.services.managed_grants import requirements_naming_org_group
from app.services.org_membership import assert_account_active, assert_may_add_account, belongs_elsewhere, remove_member_from_organization
from app.services.rbac import get_effective_org_roles

router = APIRouter(prefix="/scim/v2", tags=["scim"])

SCIM_USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
SCIM_GROUP_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"
SCIM_LIST_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
SCIM_ERROR_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:Error"

_ATTR_CHARSET = re.compile(r'^[\w.\[\] "=]+$')

_MAX_DISPLAY_NAME = 255


def _bad_request(message: str) -> HTTPException:
    """A SCIM-shaped 400 (`invalidValue`) for a request body the provisioning client got wrong."""
    return HTTPException(status.HTTP_400_BAD_REQUEST, message)


def _parse_active(value: Any) -> bool:
    """Reads a SCIM `active` value strictly: a boolean, or the strings `true` or `false` in any case.

    Some identity providers send the string form. Anything else is rejected rather than coerced, since
    `bool("False")` is true and would leave a person active while reporting success.

    Raises:
        HTTPException: 400 for any other value.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise _bad_request("active must be true or false.")


def _display_name(value: Any, *, required: bool = False) -> str | None:
    """Validates a `displayName`: a string of at most 255 characters (the column's width).

    Raises:
        HTTPException: 400 when not a string, empty while required, or too long.
    """
    if value is None or value == "":
        if required:
            raise _bad_request("displayName is required.")
        return None
    if not isinstance(value, str) or len(value) > _MAX_DISPLAY_NAME:
        raise _bad_request(f"displayName must be text of at most {_MAX_DISPLAY_NAME} characters.")
    return value


def _required_display_name(value: Any) -> str:
    """`_display_name` for a place that cannot leave the name empty.

    Raises:
        HTTPException: 400 as `_display_name`, including when the value is missing or empty.
    """
    name = _display_name(value, required=True)
    assert name is not None  # `required=True` raises instead of returning None
    return name


def _operations(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The PATCH `Operations` list, each entry an object.

    Raises:
        HTTPException: 400 when `Operations` is not a list of objects.
    """
    operations = payload.get("Operations", [])
    if not isinstance(operations, list) or not all(isinstance(op, dict) for op in operations):
        raise _bad_request("Operations must be a list of objects.")
    return operations


def require_scim_org(request: Request, db: Session = Depends(get_db)) -> Organization:
    """Resolves the calling organisation from a SCIM bearer token.

    Distinct from the other auth dependencies (`deps.get_current_user*`): a SCIM request authenticates as an
    organisation, via a token an org admin generated, never as an individual `User` or session.

    Raises:
        HTTPException: 401 if the token is missing/invalid, 403 if the resolved organisation is disabled.
    """
    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token.")
    raw_token = auth_header[7:].strip()
    if not raw_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token.")
    org = db.scalar(select(Organization).where(Organization.scim_token_hash == hash_pat(raw_token)))
    if org is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid SCIM token.")
    if not org.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This organisation has been disabled.")
    return org


def _parse_simple_eq_filter(filter_param: str | None) -> tuple[str, str] | None:
    """Parses the single `attr eq "value"` filter shape SCIM clients send for user/group lookups (see the
    module docstring for the scope limit).

    Not a `(attr)\\s+eq\\s+"(value)"`-shaped regex over `filter_param`, nor a `search()` for the trailing
    `eq "value"`: `attr` can contain its own `eq "..."` (the accepted bracket-filter shape
    `emails[type eq "work"].value`), and `filter_param` is attacker-controlled (any bearer-token holder). A
    combined pattern backtracks over every candidate split, and even a `search()` for `\\s+eq\\s+"..."` is
    polynomial-time on a long whitespace run with no "eq" (CodeQL py/polynomial-redos). Finding the split
    with plain string operations (`rfind`/slicing) is linear time.
    """
    if not filter_param:
        return None
    s = filter_param.strip()
    if s.endswith("]"):
        s = s[:-1].rstrip()
    # The value is whatever's between the last two quotes — the grammar
    # (`"([^"]*)"`, no escaping) never lets the value itself contain a `"`.
    if len(s) < 2 or s[-1] != '"':
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsupported filter expression.")
    end_quote = len(s) - 1
    start_quote = s.rfind('"', 0, end_quote)
    # At least one whitespace character must separate "eq" from the opening quote: `before =
    # s[:start_quote].rstrip()` alone would accept a zero-whitespace gap (`eq"active"`), which SCIM's grammar
    # does not allow, since rstrip() has nothing to strip. Checked before rstripping so a missing gap is
    # rejected however much whitespace precedes "eq".
    before_raw = s[:start_quote] if start_quote != -1 else ""
    if start_quote == -1 or not before_raw or not before_raw[-1].isspace():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsupported filter expression.")
    before = before_raw.rstrip()
    # "eq" must be its own token: at least one char of attr, then
    # whitespace, then "eq", immediately before the opening quote.
    if len(before) < 3 or before[-2:].lower() != "eq" or not before[-3].isspace():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsupported filter expression.")
    value = s[start_quote + 1 : end_quote]
    attr = before[:-3].rstrip()
    if not attr or not _ATTR_CHARSET.match(attr):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsupported filter expression.")
    return attr.lower(), value


def _name_resource(user: User) -> dict[str, str]:
    """The SCIM `name` complex attribute: the formatted name, plus the given and family parts when stored."""
    name = {"formatted": user.display_name}
    if user.given_name:
        name["givenName"] = user.given_name
    if user.family_name:
        name["familyName"] = user.family_name
    return name


def _name_part(value: Any) -> str | None:
    """Validates a `givenName` or `familyName`: text of at most 255 characters; blank clears it.

    Raises:
        HTTPException: 400 when the value is not text or is too long.
    """
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > _MAX_DISPLAY_NAME:
        raise _bad_request(f"A name part must be text of at most {_MAX_DISPLAY_NAME} characters.")
    return value.strip() or None


def _apply_name_parts(user: User, name: Any, *, only_blank: bool = False) -> None:
    """Sets the given and family names from a SCIM `name` object.

    Args:
        user: The account.
        name: The `name` attribute (ignored unless it is an object).
        only_blank: Fill a missing part only (an account found rather than created keeps its own names).
    """
    if not isinstance(name, dict):
        return
    for key, field in (("givenName", "given_name"), ("familyName", "family_name")):
        if key in name and not (only_blank and getattr(user, field)):
            setattr(user, field, _name_part(name[key]))


def _user_to_scim(user: User) -> dict[str, Any]:
    return {
        "schemas": [SCIM_USER_SCHEMA],
        "id": str(user.id),
        "userName": user.email,
        "displayName": user.display_name,
        "name": _name_resource(user),
        "emails": [{"value": user.email, "primary": True}],
        "active": user.is_active and not user.is_archived,
        "meta": {"resourceType": "User"},
    }


def _group_to_scim(db: Session, group: OrgGroup) -> dict[str, Any]:
    member_ids = db.scalars(
        select(OrgGroupMember.user_id).where(
            OrgGroupMember.org_group_id == group.id, OrgGroupMember.user_id.is_not(None)
        ).order_by(OrgGroupMember.created_at, OrgGroupMember.id)
    ).all()
    return {
        "schemas": [SCIM_GROUP_SCHEMA],
        "id": str(group.id),
        "displayName": group.name,
        "members": [{"value": str(uid)} for uid in member_ids],
        "meta": {"resourceType": "Group"},
    }


def _list_response(resources: list[dict[str, Any]], *, start_index: int, total: int) -> dict[str, Any]:
    return {
        "schemas": [SCIM_LIST_SCHEMA],
        "totalResults": total,
        "startIndex": start_index,
        "itemsPerPage": len(resources),
        "Resources": resources,
    }


def _get_org_user(db: Session, org: Organization, user_id: UUID) -> User:
    """Loads a User and 404s unless they actually belong to `org` — without
    this, a SCIM token for org A could read/modify any user in the entire
    deployment by guessing/enumerating ids. A server administrator is the platform's own account, never an
    organisation's to manage, so it reads as absent here too. A service user is an administrator-managed integration
    identity with no place in an identity provider's directory, so it reads as absent as well."""
    user = db.get(User, user_id)
    if user is None or user.is_server_admin or user.is_service_account or not get_effective_org_roles(db, user.id, org.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return user


def _set_active(db: Session, org: Organization, user: User, active: bool) -> bool:
    """Applies a SCIM `active` change, within what one organisation's token may do to a global account.

    Deactivating an account only this organisation holds ends the account. For one another organisation also
    holds (a deactivation would end it in every organisation) it deprovisions the account *from this
    organisation*: its roles, project access and group membership here are removed
    (`org_membership.remove_member_from_organization`, committed) and the account stays active elsewhere.
    Reactivating never lifts a ban a server administrator set.

    Args:
        db: Active session.
        org: The organisation whose token made the call.
        user: The account (already confirmed to belong to `org`).
        active: The requested state.

    Returns:
        True when the account was removed from the organisation instead of deactivated (the caller reports
        it as inactive here; it is no longer visible to this token).

    Raises:
        HTTPException: 409 when the removal is blocked because the person is the sole manager of a project;
            403 when reactivating a banned account.
    """
    if active == user.is_active:
        return False
    if not active:
        if belongs_elsewhere(db, user.id, org.id):
            remove_member_from_organization(db, org.id, user.id, actor_id=None, action="scim_deactivated_in_organization")
            return True
        user.is_active = False
        return False
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been banned and cannot be reactivated.")
    assert_not_imported_person(user)
    user.is_active = True
    return False


def _scim_user_out(user: User, removed: bool) -> dict[str, Any]:
    """The SCIM representation of `user`, reported inactive when it was just removed from the organisation."""
    return _user_to_scim(user) | ({"active": False} if removed else {})


def _get_org_group(db: Session, org: Organization, group_id: UUID) -> OrgGroup:
    group = db.get(OrgGroup, group_id)
    if group is None or group.organization_id != org.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found.")
    return group


def _parse_uuid(value: Any) -> UUID | None:
    """Parses a SCIM member `value` into a UUID, or `None` if it isn't one.

    A real IdP echoes back only an id this app issued, so a non-UUID should not occur; but the request body is
    untyped (`dict[str, Any]`), so a malformed value is rejected cleanly instead of failing in `UUID(...)`.
    Callers skip a bad entry rather than fail the whole request, as `_add_group_member` silently skips a
    member id that is not a real org member.
    """
    if not value:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


@router.get("/ServiceProviderConfig")
def service_provider_config() -> dict[str, Any]:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": 200},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [
            {
                "type": "oauthbearertoken",
                "name": "Bearer Token",
                "description": "Per-organisation SCIM bearer token, generated in Organisation Admin.",
            }
        ],
    }


@router.get("/ResourceTypes")
def resource_types() -> list[dict[str, Any]]:
    return [
        {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"],
            "id": "User", "name": "User", "endpoint": "/Users", "schema": SCIM_USER_SCHEMA,
        },
        {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"],
            "id": "Group", "name": "Group", "endpoint": "/Groups", "schema": SCIM_GROUP_SCHEMA,
        },
    ]


# --- Users -------------------------------------------------------------


@router.get("/Users")
def list_users(
    filter: str | None = Query(None),
    startIndex: int = Query(1, ge=1),
    count: int = Query(100, ge=1, le=200),
    org: Organization = Depends(require_scim_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org_user_ids = select(UserOrgRole.user_id).where(UserOrgRole.organization_id == org.id)
    query = select(User).where(
        User.id.in_(org_user_ids), User.is_server_admin.is_(False), User.is_service_account.is_(False),
    )
    parsed = _parse_simple_eq_filter(filter)
    if parsed:
        attr, value = parsed
        if attr in ("username", "emails.value", 'emails[type eq "work"].value'):
            query = query.where(User.email == value.strip().lower())
        else:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unsupported filter attribute: {attr}")
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = db.scalars(query.order_by(User.email).offset(startIndex - 1).limit(count)).all()
    return _list_response([_user_to_scim(u) for u in page], start_index=startIndex, total=total)


@router.post("/Users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: dict[str, Any] = Body(...), org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Provisions a user into this organisation: find-or-create by email, without an email-verification gate,
    because the SCIM channel is privileged (reachable only with a token an org admin generated), unlike OIDC's
    public login flow where any caller could claim an arbitrary email. The privilege is to this organisation:
    an account another organisation holds is added only if this one allows external users
    (`services.org_membership.assert_may_add_account`).

    Grants baseline `OrgRole.MEMBER` if the resolved user holds no role in this org: a SCIM `Users` resource is
    org-scoped, so provisioning implies membership; further role elevation comes from
    `sync_org_group_mappings`-managed OIDC claims or group sync, not here.
    """
    emails = payload.get("emails", [])
    email = payload.get("userName") or next(
        (e.get("value") for e in emails if isinstance(e, dict) and e.get("value")) if isinstance(emails, list) else iter(()), None
    )
    if not email or not isinstance(email, str):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "userName or an email is required.")
    email = email.strip().lower()
    name = payload.get("name")
    formatted = name.get("formatted") if isinstance(name, dict) else None
    display_name = _display_name(payload.get("displayName")) or _display_name(formatted) or email.split("@")[0][:_MAX_DISPLAY_NAME]

    user = db.scalar(select(User).where(User.email == email))
    if user is not None and user.is_service_account:
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this userName already exists.")
    if user is not None:
        # An existing account is pulled in only under the same rule as every other grant by an administrator
        # (`services.org_membership`): not banned, not a platform administrator, and not held by another
        # organisation unless this one allows external users.
        assert_may_add_account(db, org, user)
        if user.is_server_admin:
            raise HTTPException(status.HTTP_409_CONFLICT, "A platform administrator account cannot be provisioned by an organisation.")
        assert_account_active(db, user.id)
    if user is None:
        user = User(email=email, display_name=display_name, auth_backend="scim", password_hash=None)
        _apply_name_parts(user, name)
        db.add(user)
        db.flush()
    else:
        _apply_name_parts(user, name, only_blank=True)
    if not get_effective_org_roles(db, user.id, org.id):
        db.add(UserOrgRole(user_id=user.id, organization_id=org.id, role=OrgRole.MEMBER))
    log_event(
        db, entity_type="user", entity_id=user.id, action="scim_provisioned", actor_id=None,
        organization_id=org.id, detail={"email": email},
    )
    db.commit()
    return _user_to_scim(user)


@router.get("/Users/{user_id}")
def get_user(user_id: UUID, org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _user_to_scim(_get_org_user(db, org, user_id))


@router.put("/Users/{user_id}")
def replace_user(
    user_id: UUID, payload: dict[str, Any] = Body(...),
    org: Organization = Depends(require_scim_org), db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = _get_org_user(db, org, user_id)
    removed = False
    if name := _display_name(payload.get("displayName")):
        user.display_name = name
    _apply_name_parts(user, payload.get("name"))
    if "active" in payload:
        removed = _set_active(db, org, user, _parse_active(payload["active"]))
    log_event(db, entity_type="user", entity_id=user.id, action="scim_replaced", actor_id=None, organization_id=org.id)
    db.commit()
    return _scim_user_out(user, removed)


@router.patch("/Users/{user_id}")
def patch_user(
    user_id: UUID, payload: dict[str, Any] = Body(...),
    org: Organization = Depends(require_scim_org), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Applies the subset of SCIM PATCH operations real IdPs send for a
    user: `active` (deactivation, C-U-04 — never a hard delete) and
    `displayName`. See module docstring for the scope limitation."""
    user = _get_org_user(db, org, user_id)
    removed = False
    for op in _operations(payload):
        value = op.get("value")
        raw_path = op.get("path")
        path = raw_path.strip() if isinstance(raw_path, str) else ""
        if path == "active" or (not path and isinstance(value, dict) and "active" in value):
            removed = _set_active(db, org, user, _parse_active(value if not isinstance(value, dict) else value.get("active"))) or removed
        elif path == "displayName" and isinstance(value, str):
            user.display_name = _required_display_name(value)
        elif path in ("name.givenName", "name.familyName"):
            _apply_name_parts(user, {path.split(".", 1)[1]: value})
        elif path == "name":
            _apply_name_parts(user, value)
        elif not path and isinstance(value, dict):
            if "displayName" in value:
                user.display_name = _required_display_name(value["displayName"])
            _apply_name_parts(user, value.get("name"))
            _apply_name_parts(user, {k.split(".", 1)[1]: v for k, v in value.items() if k in ("name.givenName", "name.familyName")})
    log_event(db, entity_type="user", entity_id=user.id, action="scim_patched", actor_id=None, organization_id=org.id)
    db.commit()
    return _scim_user_out(user, removed)


@router.delete("/Users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: UUID, org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)):
    """Deactivates rather than hard-deletes (C-U-04/C-U-05) — consistent
    with every other user-removal path in this app."""
    user = _get_org_user(db, org, user_id)
    _set_active(db, org, user, False)
    log_event(db, entity_type="user", entity_id=user.id, action="scim_deactivated", actor_id=None, organization_id=org.id)
    db.commit()


# --- Groups --------------------------------------------------------------


@router.get("/Groups")
def list_groups(
    filter: str | None = Query(None),
    startIndex: int = Query(1, ge=1),
    count: int = Query(100, ge=1, le=200),
    org: Organization = Depends(require_scim_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = select(OrgGroup).where(OrgGroup.organization_id == org.id)
    parsed = _parse_simple_eq_filter(filter)
    if parsed:
        attr, value = parsed
        if attr == "displayname":
            query = query.where(OrgGroup.name == value)
        else:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unsupported filter attribute: {attr}")
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    page = db.scalars(query.order_by(OrgGroup.name).offset(startIndex - 1).limit(count)).all()
    return _list_response([_group_to_scim(db, g) for g in page], start_index=startIndex, total=total)


@router.post("/Groups", status_code=status.HTTP_201_CREATED)
def create_group(
    payload: dict[str, Any] = Body(...), org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)
) -> dict[str, Any]:
    display_name = _required_display_name(payload.get("displayName"))
    org_group_names.require_unique_name(db, org.id, display_name)
    group = OrgGroup(organization_id=org.id, name=display_name)
    db.add(group)
    db.flush()
    members = payload.get("members", []) or []
    if not isinstance(members, list):
        raise _bad_request("members must be a list.")
    group_audit.record(
        db, GroupRef.of(db, group), "scim_created", actor_id=None, source=GroupSource.DIRECTORY,
        after={"name": display_name}, name=display_name,
    )
    for member in members:
        member_id = _parse_uuid(member.get("value")) if isinstance(member, dict) else None
        if member_id and get_effective_org_roles(db, member_id, org.id):
            group_membership.add_member(
                db, group, Member("user", member_id), actor_id=None, source=GroupSource.DIRECTORY,
            )
    db.commit()
    return _group_to_scim(db, group)


@router.get("/Groups/{group_id}")
def get_group(group_id: UUID, org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _group_to_scim(db, _get_org_group(db, org, group_id))


def _add_group_member(db: Session, org: Organization, group: OrgGroup, user_id: UUID) -> None:
    if not get_effective_org_roles(db, user_id, org.id):
        return  # silently skip a member id that isn't (or is no longer) a real org member
    group_membership.add_member(db, group, Member("user", user_id), actor_id=None, source=GroupSource.DIRECTORY)


def _remove_group_member(db: Session, group: OrgGroup, user_id: UUID) -> None:
    group_membership.remove_member(db, group, Member("user", user_id), actor_id=None, source=GroupSource.DIRECTORY)


def _rename_group(db: Session, group: OrgGroup, name: str) -> None:
    """Renames a group and records the old and new name."""
    if name == group.name:
        return
    before = group.name
    group.name = name
    group_audit.record(
        db, GroupRef.of(db, group), "renamed", actor_id=None, source=GroupSource.DIRECTORY,
        before={"name": before}, after={"name": name},
    )


@router.put("/Groups/{group_id}")
def replace_group(
    group_id: UUID, payload: dict[str, Any] = Body(...),
    org: Organization = Depends(require_scim_org), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Full replace: renames the group (if `displayName` given) and sets
    membership to exactly the given `members` list — added/removed as
    needed, same as a PATCH `members` replace would net out to."""
    group = _get_org_group(db, org, group_id)
    if name := _display_name(payload.get("displayName")):
        if name != group.name:
            org_group_names.require_unique_name(db, org.id, name, exclude_id=group.id)
        _rename_group(db, group, name)
    if "members" in payload:
        if payload["members"] is not None and not isinstance(payload["members"], list):
            raise _bad_request("members must be a list.")
        desired = {
            parsed
            for m in (payload.get("members") or [])
            if isinstance(m, dict) and (parsed := _parse_uuid(m.get("value"))) is not None
        }
        current = set(
            present(
                db.scalars(
                    select(OrgGroupMember.user_id).where(
                        OrgGroupMember.org_group_id == group.id, OrgGroupMember.user_id.is_not(None)
                    )
                ).all()  # query-order-ok: collected into a set
            )
        )
        for user_id in desired - current:
            _add_group_member(db, org, group, user_id)
        for user_id in current - desired:
            _remove_group_member(db, group, user_id)
    log_event(db, entity_type="org_group", entity_id=group.id, action="scim_replaced", actor_id=None, organization_id=org.id)
    db.commit()
    return _group_to_scim(db, group)


_MEMBER_VALUE_EQ = re.compile(r'value\s+eq\s+"([^"]+)"', re.IGNORECASE)


@router.patch("/Groups/{group_id}")
def patch_group(
    group_id: UUID, payload: dict[str, Any] = Body(...),
    org: Organization = Depends(require_scim_org), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Applies the SCIM PATCH shapes real IdPs send for group-membership
    sync: `add`/`remove` with `path: "members"` and a `value` list of
    `{"value": "<user-id>"}` entries, or `remove` with a single-member
    filter path (`members[value eq "<user-id>"]`) — see module docstring
    for the scope limitation. Only ever touches `user_id`-keyed rows;
    nested-group edges (`member_org_group_id`) are never affected."""
    group = _get_org_group(db, org, group_id)
    for op in _operations(payload):
        op_name = op["op"].lower() if isinstance(op.get("op"), str) else ""
        path = op["path"].strip() if isinstance(op.get("path"), str) else ""
        if path == "displayName" and isinstance(op.get("value"), str):
            new_name = _required_display_name(op["value"])
            if new_name != group.name:
                org_group_names.require_unique_name(db, org.id, new_name, exclude_id=group.id)
            _rename_group(db, group, new_name)
            continue
        if not path.startswith("members"):
            continue
        single_match = _MEMBER_VALUE_EQ.search(path)
        if single_match:
            target_ids = [parsed] if (parsed := _parse_uuid(single_match.group(1))) is not None else []
        else:
            raw_members = op.get("value")
            target_ids = [
                parsed
                for m in (raw_members if isinstance(raw_members, list) else [])
                if isinstance(m, dict) and (parsed := _parse_uuid(m.get("value"))) is not None
            ]
        for user_id in target_ids:
            if op_name == "add":
                _add_group_member(db, org, group, user_id)
            elif op_name == "remove":
                _remove_group_member(db, group, user_id)
    log_event(db, entity_type="org_group", entity_id=group.id, action="scim_patched", actor_id=None, organization_id=org.id)
    db.commit()
    return _group_to_scim(db, group)


@router.delete("/Groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(group_id: UUID, org: Organization = Depends(require_scim_org), db: Session = Depends(get_db)):
    """Deletes an org group, unless a requirement names it or a module blocks it (as the administration route: 409 with
    the reason). `OrgGroupMember`/`ProjectGroupMember` rows referencing it cascade at the
    database level (`ondelete="CASCADE"` on each FK to `org_groups.id`), so an IdP deleting or recreating a
    group can revoke project access the group granted through nesting into a `ProjectGroup`, or drop it as
    another group's nested member.

    The log event therefore records what the removal cascaded into, not only the group's id and name ("record
    what changed, not just that something happened", as `merge_org_bundle`'s audit provenance; see
    docs/decisions.md): the affected `ProjectGroup`/parent-`OrgGroup` ids are captured before the cascade runs
    and recorded in the event detail, so a change in a project's access is answerable from the audit log alone.
    """
    group = _get_org_group(db, org, group_id)
    required_by = requirements_naming_org_group(db, group.id)
    block_message = (
        f"This group is required by {', '.join(required_by)}." if required_by else run_org_group_deletion_hooks(db, group.id)
    )
    if block_message is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, block_message)
    affected_project_group_ids = list(
        db.scalars(
            select(ProjectGroupMember.project_group_id)
            .where(ProjectGroupMember.org_group_id == group.id)
            .order_by(ProjectGroupMember.project_group_id)
        ).all()
    )
    was_nested_inside_org_group_ids = list(
        db.scalars(
            select(OrgGroupMember.org_group_id)
            .where(OrgGroupMember.member_org_group_id == group.id)
            .order_by(OrgGroupMember.org_group_id)
        ).all()
    )
    group_membership.delete_group(
        db, group, actor_id=None, source=GroupSource.DIRECTORY, action="scim_deleted", name=group.name,
        affected_project_group_ids=[str(i) for i in affected_project_group_ids],
        was_nested_inside_org_group_ids=[str(i) for i in was_nested_inside_org_group_ids],
    )
    db.commit()
