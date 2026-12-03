"""
Module: services.oidc_provisioning

Provisioning logic shared by the OIDC login flow (routers/auth_oidc.py) and,
per the enterprise-integration blueprint (docs/enterprise-integration.md), a
future SCIM implementation: turning verified IdP claims into a local `User`
account and organisation role, for Massif (v3)'s E-U-01.

Design decision: an organisation's identity provider is configured by that
organisation's own administrator, so its claims prove who someone is *to that
organisation*, never who they are to the platform. A `User` is global (one account may
belong to several organisations), so linking an existing account to an IdP is
only allowed when the organisation already has a claim on that account
(`_assert_may_link`); otherwise any organisation administrator could point their organisation at an
IdP they control and sign in as any account on the platform.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.organization import Organization, OrgGroup, OrgGroupMember, PendingInvite, UserOrgRole
from app.models.user import User
from app.services import group_membership
from app.services.group_audit import GroupSource
from app.services.group_membership import Member


def _assert_may_link(db: Session, existing: User, org: Organization) -> None:
    """Raises unless `org` may bind `existing` to its identity provider.

    An organisation may link an account only when it already has a claim on it (the account holds a role
    in the organisation, or an unexpired invite to the account's address names the organisation) and no
    other organisation has a stronger one: every other organisation the account belongs to must sign in
    through the same issuer. A server administrator account is never linkable, because it is the platform's
    own credential rather than any tenant's.

    Args:
        db: Active database session.
        existing: The account matched by email.
        org: The organisation whose identity provider asserted the email.

    Raises:
        ValueError: If the link would let one organisation's identity provider take over an account that
            also belongs to something outside it.
    """
    if existing.is_server_admin:
        raise ValueError("A server administrator account cannot be linked to an organisation's identity provider.")
    org_ids = set(db.scalars(select(UserOrgRole.organization_id).where(UserOrgRole.user_id == existing.id)).all())
    has_claim = org.id in org_ids or db.scalar(
        select(PendingInvite.id).where(
            PendingInvite.email == existing.email.lower(), PendingInvite.organization_id == org.id,
            PendingInvite.accepted_at.is_(None), PendingInvite.expires_at > datetime.now(UTC),
        ).limit(1)
    ) is not None
    if not has_claim:
        raise ValueError(f"{existing.email} is already registered and is not a member of {org.name}; refusing to link it.")
    others = org_ids - {org.id}
    if others:
        other_issuers = set(
            db.scalars(
                select(Organization.oidc_issuer_url).where(
                    Organization.id.in_(others), Organization.sso_enabled.is_(True)
                )
            ).all()
        )
        same_issuer_orgs = len(other_issuers) == len(others) and other_issuers <= {org.oidc_issuer_url}
        if not same_issuer_orgs:
            raise ValueError(
                f"{existing.email} also belongs to other organisations that do not use this identity provider; "
                "refusing to link it."
            )


def find_or_provision_user(db: Session, claims: dict, *, issuer: str, org: Organization) -> User:
    """Resolves a `User` from verified OIDC claims, provisioning one if needed.

    Resolution order:
        1. By `(external_subject, oidc_issuer)` together — the reliable
           match once a user has ever logged in before. Scoped to the
           issuer, not `external_subject` alone: per the OIDC spec, `sub` is
           only guaranteed unique *within a single issuer*, and since every
           organisation independently configures its own issuer (a routine,
           per-tenant admin action, not a deployment-trusted one), matching
           on `external_subject` alone would let two different, unrelated
           IdPs collide on the same subject value and resolve to the same
           account.
        2. By email, but ONLY when the IdP asserts `email_verified: true` —
           an IdP that doesn't verify email must never be allowed to
           silently take over an existing native account just by claiming
           its address; that would let anyone who can create an account at
           an unverified-email IdP hijack any existing local account. Even
           then, only an account `org` already has a claim on may be linked
           (`_assert_may_link`), and an account bound to another identity is refused.
        3. Otherwise, auto-provisions a new native-less account
           (`auth_backend="oidc"`, `password_hash=None`), unless the organisation has switched that off
           (`Organization.oidc_allow_account_creation`).

    Args:
        db: Active database session.
        claims: Verified ID token claims (already signature/issuer/audience
            checked by the caller before this function is trusted).
        issuer: The verified issuer URL the claims were checked against
            (`org.oidc_issuer_url`, not a value taken from the claims
            themselves — the caller already confirmed `claims["iss"]`
            matches this before calling).
        org: The organisation whose identity provider produced `claims`; it bounds which existing
            accounts may be linked (`_assert_may_link`).

    Returns:
        The resolved or newly created User (added to the session, not yet committed).

    Raises:
        ValueError: If the claims carry no email, the email is unverified for an existing account, the
            existing account is not one `org` may link (see `_assert_may_link`), or a new account would be needed
            and the organisation does not allow its identity provider to create one.
    """
    subject = claims["sub"]
    email = claims.get("email")
    email_verified = bool(claims.get("email_verified", False))

    user = db.scalar(
        select(User).where(User.auth_backend == "oidc", User.external_subject == subject, User.oidc_issuer == issuer)
    )
    if user is not None:
        _fill_name_parts(user, claims)
        return user

    if not email:
        raise ValueError("OIDC claims did not include an email address; cannot provision a new user.")

    existing_by_email = db.scalar(select(User).where(User.email == email))
    if existing_by_email is not None and existing_by_email.is_service_account:
        # A service user's address receives notifications only. Matching it by a verified email would hand its roles
        # to whoever signs in with that address, so it is never adopted and never linked.
        raise ValueError(f"{email} is already registered; refusing to link it.")
    if existing_by_email is not None:
        if not email_verified:
            # Refuse outright: linking to the existing account without a verified-email assertion is account takeover.
            raise ValueError(
                f"{email} is already registered and this identity provider did not assert a verified email; "
                "refusing to link automatically."
            )
        if existing_by_email.auth_backend == "oidc" and existing_by_email.external_subject:
            # Already bound to one identity (a different subject or issuer, or step 1 would have matched):
            # never hand the account to another identity provider.
            raise ValueError(f"{email} is already linked to a different single sign-on identity; refusing to link it.")
        _assert_may_link(db, existing_by_email, org)
        existing_by_email.auth_backend = "oidc"
        existing_by_email.external_subject = subject
        existing_by_email.oidc_issuer = issuer
        _fill_name_parts(existing_by_email, claims)
        return existing_by_email

    if org.oidc_allow_account_creation is False:  # None is an organisation not yet saved: the column defaults to allowed
        # Same message for every address, so the refusal says nothing about whether the address is registered elsewhere.
        raise ValueError(
            "This organisation does not let its identity provider create accounts. Ask an administrator to add you first."
        )
    user = User(
        id=uuid.uuid4(), email=email, display_name=claims.get("name") or email.split("@")[0],
        given_name=_claim_name_part(claims.get("given_name")), family_name=_claim_name_part(claims.get("family_name")),
        auth_backend="oidc", external_subject=subject, oidc_issuer=issuer, password_hash=None,
    )
    db.add(user)
    db.flush()
    return user


def _claim_name_part(value: object) -> str | None:
    """A `given_name` or `family_name` claim as stored: text of at most 255 characters, else nothing."""
    if not isinstance(value, str):
        return None
    return value.strip()[:255] or None


def _fill_name_parts(user: User, claims: dict) -> None:
    """Stores the identity provider's given and family names on an account that has none; a stored name is kept."""
    if not user.given_name:
        user.given_name = _claim_name_part(claims.get("given_name"))
    if not user.family_name:
        user.family_name = _claim_name_part(claims.get("family_name"))


def meets_required_group(org: Organization, claims: dict) -> bool:
    """Whether `claims` satisfy `org.oidc_required_group`, the access gate
    checked before a token is ever issued (distinct from the role-granting
    `OrgGroup`s `sync_org_roles_from_claims` reads, which decide *which*
    org role a user gets, not *whether* they're let in at all).

    When `org.oidc_required_group` is unset, every successfully-authenticated
    user is admitted (today's default behaviour) — the gate is opt-in per
    organisation. When set, the IdP's `groups` or `roles` claim (whichever
    the provider uses — both are checked, same as role-mapping) must contain
    that exact group name, or the login is refused before a session is
    created, regardless of what a role-granting group would otherwise grant.
    """
    if not org.oidc_required_group:
        return True
    idp_groups = set(claims.get("groups") or []) | set(claims.get("roles") or [])
    return org.oidc_required_group in idp_groups


def sync_org_roles_from_claims(db: Session, user: User, org: Organization, claims: dict) -> None:
    """Grants/updates `user`'s role in `org` based on every `OrgGroup` in
    this org that both is IdP-synced (`idp_synced_group_name` set) and
    grants a role (`granted_org_role` set) — matched against the IdP's
    group/role claim (C-U-07, E-U-01). Replaces the previous flat
    `Organization.sso_group_mappings` list.

    This is the concrete answer to "how does a user provisioned via SSO gain
    their application permissions": the IdP asserts group membership (in the
    `groups` or `roles` claim, whichever the provider uses — both are
    checked), each role-granting synced group whose `idp_synced_group_name`
    appears in either claim grants its `granted_org_role`. A user with no
    matching group still gets a `User` account (provisioned above) but no
    org role — they can log in but see no organisation content until an
    admin either adds a role-granting group or grants them a role directly,
    same as any other user with no role.

    Also syncs *down*: on a login where the IdP does assert a groups/roles
    claim (even an empty one), any role the user currently holds that came
    from this org's role-granting groups but whose matching group is no
    longer present is revoked — closing the timely-deprovisioning gap that
    existed when this function only ever granted. This never touches a
    role outside that vocabulary (e.g. one granted manually), and is
    skipped entirely — neither granting nor revoking anything — when the
    IdP asserts no groups/roles claim at all, since that's ambiguous with
    "this provider doesn't send this claim" rather than "this person is in
    zero groups."
    """
    idp_groups = set(claims.get("groups") or []) | set(claims.get("roles") or [])

    role_granting_groups = db.scalars(
        select(OrgGroup).where(
            OrgGroup.organization_id == org.id,
            OrgGroup.idp_synced_group_name.is_not(None),
            OrgGroup.granted_org_role.is_not(None),
        )
    ).all()
    if not role_granting_groups:
        return

    # Every OrgRole this org's role-granting groups could grant: the only roles this function adds or removes.
    # A role outside this vocabulary (e.g. granted manually by an admin) is never touched.
    sso_managed_roles = {g.granted_org_role for g in role_granting_groups}

    existing_roles = set(
        db.scalars(
            select(UserOrgRole.role).where(UserOrgRole.user_id == user.id, UserOrgRole.organization_id == org.id)
        ).all()
    )

    if not idp_groups:
        # No groups claim at all means "unknown", not "empty": a provider that omits the claim (a
        # configuration gap) must not cause every SSO-managed role to be revoked at the next sign-in.
        # Existing roles are left untouched and nothing is granted.
        return

    mapped_roles = {g.granted_org_role for g in role_granting_groups if g.idp_synced_group_name in idp_groups}
    for role in mapped_roles - existing_roles:
        db.add(UserOrgRole(user_id=user.id, organization_id=org.id, role=role))

    # Revoke any SSO-managed role whose IdP group claim is no longer present, so deprovisioning is timely
    # (access-control policy, CC6.2/CC6.3). Scoped to `sso_managed_roles`, so only mapped roles are revoked.
    roles_to_revoke = (existing_roles & sso_managed_roles) - mapped_roles
    if roles_to_revoke:
        db.execute(
            delete(UserOrgRole).where(
                UserOrgRole.user_id == user.id,
                UserOrgRole.organization_id == org.id,
                UserOrgRole.role.in_(roles_to_revoke),
            )
        )


def sync_org_groups_from_claims(db: Session, user: User, org: Organization, claims: dict) -> None:
    """Grants/revokes `user`'s membership in this org's IdP-synced
    `OrgGroup`s (`OrgGroup.idp_synced_group_name`) based on the IdP's
    groups/roles claim — the group-membership analogue of
    `sync_org_roles_from_claims`, same vocabulary-scoping and "no claim at
    all is unknown, not empty" rules, applied one level down (groups
    instead of roles).

    Only ever touches `OrgGroupMember` rows with `user_id` set — a synced
    group's *nested-group* edges (`member_org_group_id`) are structural,
    admin-managed relationships, not per-user membership, and are never
    added or removed by this sync.
    """
    idp_groups = set(claims.get("groups") or []) | set(claims.get("roles") or [])

    synced_groups = db.scalars(
        select(OrgGroup).where(OrgGroup.organization_id == org.id, OrgGroup.idp_synced_group_name.is_not(None))
    ).all()
    if not synced_groups:
        return

    if not idp_groups:
        # Same "unknown, not empty" rule as sync_org_roles_from_claims:
        # a provider that simply doesn't send this claim must not mass-
        # revoke every synced group's membership on the next login.
        return

    name_to_group_id = {g.idp_synced_group_name: g.id for g in synced_groups}
    synced_group_ids = set(name_to_group_id.values())

    existing_member_of = set(
        db.scalars(
            select(OrgGroupMember.org_group_id).where(
                OrgGroupMember.user_id == user.id, OrgGroupMember.org_group_id.in_(synced_group_ids)
            )
        ).all()
    )
    should_be_member_of = {group_id for name, group_id in name_to_group_id.items() if name in idp_groups}
    groups_by_id = {g.id: g for g in synced_groups}

    for group_id in sorted(should_be_member_of - existing_member_of, key=str):
        group_membership.add_member(
            db, groups_by_id[group_id], Member("user", user.id), actor_id=None, source=GroupSource.SSO,
        )

    for group_id in sorted(existing_member_of - should_be_member_of, key=str):
        group_membership.remove_member(
            db, groups_by_id[group_id], Member("user", user.id), actor_id=None, source=GroupSource.SSO,
        )
