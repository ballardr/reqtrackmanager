"""
Module: services.org_export

Exports a whole organisation as one self-describing zip bundle (settings, members, groups, service users
(configuration only), the report look, org-owned files, every project via `services.project_export`, and
each registered module's org-level content) and imports a bundle back in one of two ways:

- `import_org_bundle`: creates a brand-new organisation (backup, offboarding, cross-instance migration).
- `merge_org_bundle`: adds the bundle's users, groups, projects and layouts to an existing organisation the
  caller administers; the organisation's own profile (branding, report look, SMTP, SSO/OIDC, logo,
  default template) is never touched. A separate path so an existing tenant is never overwritten.

Design decisions:
- A module's org-level content travels through its `ModuleOrgBundleHooks` (`app.modules.registry`); this
  file only calls the hooks and folds their sections, conflicts and summary counts, never a module's types.
- Both import paths share the parse and per-kind import helpers (`_parse_org_bundle`, `_import_members`,
  `_import_org_groups`, `_import_report_look`, `_import_projects`); a new organisation has no conflicts.

Security decisions (`docs/decisions.md`, data-classification policy):
- `smtp_password` and `oidc_client_secret` are Restricted and never exported; non-secret SMTP/OIDC
  configuration is exported for reference and the secrets are re-entered after import.
- `sso_enabled`/`sso_only` are forced to `False` on `import_org_bundle`, since the secret is not carried over
  and `sso_only` would leave the login page unusable.
- Members and org groups grant real access on import. Safe for a new organisation; for a merge the caller
  must be an `org_admin` of the target (never a server-admin bypass) and the merge is additive. An unmatched
  email is invited (acceptance grants base membership only, so a warning notes the original role). A banned
  account is skipped with a warning: a bundle is untrusted data and must not bypass `assign_org_role`'s ban check.
- `is_active`/`disabled_at`/`disabled_by` are never imported, and `slug` is never imported (it is globally unique).
"""

from __future__ import annotations

import json
import re
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from typing import IO, Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import handle_rules
from app.code_rules import DEFAULT_POLICY, CodePolicy, policy_error
from app.models.custom_role import CustomRoleDefinition, CustomRolePermission
from app.models.enums import OrgRole, PrincipalType
from app.models.file import FileAsset
from app.models.group_manager import GroupManager
from app.models.handle import OrganizationHandle
from app.models.organization import Organization, OrgGroup, OrgGroupMember, UserOrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_all_module_org_bundle_hooks, get_all_registered_entity_scopes
from app.schemas.principal import PrincipalRef
from app.services import (
    announcements,
    approval_separation,
    bundle_outcomes,
    bundle_record_links,
    code_prefixes,
    configuration_enforcement,
    group_membership,
    handles,
    lifecycles,
    managed_grants,
    member_role_visibility,
    nav_labels,
    org_dashboards,
    org_group_names,
    org_policies,
    overview_widgets,
    role_links,
    service_users,
    stale_policy_bundle,
)
from app.services.audit import log_event
from app.services.branding import FOOTER_POSITIONS
from app.services.bundle_common import (
    LEGACY_REPORT_CONTENT_KEYS,
    BundleImportWarnings,
    UserResolver,
    import_bundled_file,
    new_bundle_file,
    open_bundle_zip,
    read_bundle_files,
    read_bundle_json,
    write_json_entry,
)
from app.services.custom_role_presets import seed_custom_role_presets
from app.services.definitions import seed_link_types, seed_project_statuses
from app.services.external_references import EXTERNAL_SYSTEMS
from app.services.files import read_file, resolve_bundle_files
from app.services.group_audit import GroupRef, GroupSource, record, record_manager
from app.services.group_membership import Member
from app.services.import_names import fit_name, fitting_names
from app.services.imported_people import people_section
from app.services.invites import create_pending_invite
from app.services.lookups import present
from app.services.markdown_images import importing_images
from app.services.org_membership import external_account_refusal, holds_org_role
from app.services.project_export import (
    PROJECT_BUNDLE_FORMAT_VERSION,
    apply_project_data,
    collect_project_data,
    new_project_from_bundle_data,
)
from app.services.rbac import would_create_org_group_cycle
from app.services.report_colours import palette_problems
from app.services.report_file_names import ORG_FILE_NAME_PLACEHOLDERS, template_problems
from app.services.report_folder_bundle import export_org_folders, import_org_folders
from app.services.report_layout_bundle import export_org_layouts, import_org_layouts
from app.services.report_pack_bundle import export_org_packs, import_org_packs
from app.services.report_placement_bundle import export_org_placements, import_org_placements
from app.services.report_snippet_bundle import export_org_snippets, import_org_snippets
from app.services.requirement_aliases import MODES as ALIAS_MODES
from app.services.requirement_types import REQUIREMENT_TYPES
from app.services.scoring import seed_missing_scoring_levels
from app.services.stage_workflow_bundle import export_org_stage_workflows, import_org_stage_workflows
from app.services.vocabulary_bundle import export_org_list, import_org_list

ORG_BUNDLE_KIND = "org-export"
ORG_BUNDLE_FORMAT_VERSION = 1

# Valid `resolutions` values `merge_org_bundle` accepts for each core conflict kind `detect_merge_conflicts`
# reports. A module's own conflict kinds declare theirs via `ModuleOrgBundleHooks.merge_resolution_choices`.
_PROJECT_RESOLUTIONS = {"skip", "import_as_copy"}


def _export_custom_roles(db: Session, org: Organization) -> list[dict[str, Any]]:
    """The organisation's custom role definitions with their permissions. Grants are not carried: who holds a role is
    set again in the organisation the bundle arrives in."""
    roles = db.scalars(
        select(CustomRoleDefinition).where(CustomRoleDefinition.organization_id == org.id).order_by(CustomRoleDefinition.name)
    ).all()
    permissions: dict[UUID, list[str]] = {role.id: [] for role in roles}
    for role_id, permission in db.execute(
        select(CustomRolePermission.custom_role_id, CustomRolePermission.permission)
        .where(CustomRolePermission.custom_role_id.in_(permissions))
        .order_by(CustomRolePermission.permission)
    ):
        permissions[role_id].append(permission)
    return [
        {"name": r.name, "description": r.description, "scope": r.scope, "permissions": permissions[r.id]} for r in roles
    ]


def _import_custom_roles(db: Session, org: Organization, entries: list[dict[str, Any]], actor_id: UUID, *, replace: bool) -> None:
    """Creates the bundle's custom role definitions, before anything that names one by name.

    Args:
        replace: Whether a role the organisation already has takes the bundle's definition (a new organisation, whose
            only roles are the seeded presets) or is kept as it is (a merge into a live organisation).
    """
    existing = {
        r.name: r for r in db.scalars(select(CustomRoleDefinition).where(CustomRoleDefinition.organization_id == org.id))
    }
    scopes = {"org", "project", *get_all_registered_entity_scopes()}
    for entry in entries:
        name = fit_name(str(entry.get("name") or "").strip(), CustomRoleDefinition.name)
        scope = str(entry.get("scope", ""))
        if scope not in scopes:
            continue
        role = existing.get(name)
        if role is not None and not replace:
            continue
        if role is None:
            role = CustomRoleDefinition(
                organization_id=org.id, name=name, description=str(entry.get("description", "")), scope=scope,
                created_by=actor_id,
            )
            db.add(role)
            db.flush()
            existing[name] = role
        else:
            role.description, role.scope = str(entry.get("description", "")), scope
            db.execute(delete(CustomRolePermission).where(CustomRolePermission.custom_role_id == role.id))
        for permission in sorted({str(p) for p in entry.get("permissions") or [] if len(str(p)) <= 200}):
            db.add(CustomRolePermission(custom_role_id=role.id, permission=permission))
    db.flush()


def build_org_bundle(db: Session, org: Organization, exported_by: User) -> IO[bytes]:
    """Builds an organisation export bundle: `manifest.json`, `org.json`
    (settings/members/groups/custom role definitions/report look), `projects/<ref>/project.json`
    per project (same shape `services.project_export` produces standalone),
    and one shared `files/` directory (org resources + every project's
    attachments).

    Args:
        db: An active database session.
        org: The organisation to export.
        exported_by: The user performing the export (recorded in the manifest).

    Returns:
        The finished zip as a spooled file (`bundle_common.iter_bundle_file` sends and closes it); the caller owns it.
        Each project is written into it as soon as it is collected and then dropped, so the export holds one
        project's data at a time, not every project's.
    """
    bundle = new_bundle_file()
    try:
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as zf:
            _write_org_bundle(db, org, exported_by, zf)
    except BaseException:
        bundle.close()
        raise
    return bundle


def _write_org_bundle(db: Session, org: Organization, exported_by: User, zf: zipfile.ZipFile) -> None:
    """Writes every entry of the organisation bundle into the open zip `zf` (see `build_org_bundle`)."""
    file_assets_by_id: dict[UUID, FileAsset] = {}

    projects = list(db.scalars(select(Project).where(Project.organization_id == org.id).order_by(Project.created_at)))
    project_ref_by_id = {p.id: f"P-{i + 1}" for i, p in enumerate(projects)}
    for p in projects:
        project_json, project_files = collect_project_data(db, p)
        write_json_entry(zf, f"projects/{project_ref_by_id[p.id]}/project.json", project_json)
        del project_json
        file_assets_by_id.update(project_files)

    report_look = {
        "accent_color_hex": org.report_accent_color_hex, "include_cover_page": org.report_include_cover_page,
        "include_logo": org.report_include_logo, "footer_text": org.report_footer_text,
        "chapters_per_component": org.report_chapters_per_component, "colour_scheme": org.report_colour_scheme or [],
    }

    module_bundle_json: dict[str, Any] = {
        **export_org_layouts(db, org.id, file_assets_by_id), **export_org_packs(db, org.id), **export_org_placements(db, org.id),
        **export_org_snippets(db, org.id, file_assets_by_id),
        **export_org_folders(db, org.id),
        **export_org_stage_workflows(db, org.id),
        **nav_labels.export_names(org.nav_label_overrides),
        **overview_widgets.export_layout(org.overview_widgets),
        **announcements.export_org(db, org.id),
        **org_dashboards.export_org(db, org.id),
        **org_policies.export_org(db, org.id),
        "code_prefixes": code_prefixes.export_overrides(db, org),
        **lifecycles.export_org(db, org, project_ref_by_id),
        **stale_policy_bundle.export_org(db, org.id),
        **approval_separation.export_org(db, org, project_ref_by_id),
        # Configuration only: never a token, a hash or an address (`services.service_users.export_org`).
        "service_users": service_users.export_org(db, org),
        "external_systems": export_org_list(db, org, EXTERNAL_SYSTEMS),
        "requirement_types": export_org_list(db, org, REQUIREMENT_TYPES),
        "custom_roles": _export_custom_roles(db, org),
    }
    with bundle_record_links.collecting() as collected:
        for _module_key, hooks in get_all_module_org_bundle_hooks():
            module_bundle_json.update(hooks.export(db, org))
            if hooks.export_files is not None:
                module_bundle_json.update(hooks.export_files(db, org, file_assets_by_id))
            if hooks.export_with_projects is not None:
                module_bundle_json.update(hooks.export_with_projects(db, org, project_ref_by_id))
    # Links among the organisation's own records; each project's bundle holds its own.
    module_bundle_json[bundle_record_links.ORG_SECTION] = bundle_record_links.export_record_links(
        db, collected, project=None,
    )
    module_bundle_json[bundle_outcomes.ORG_SECTION] = bundle_outcomes.export_record_outcomes(db, collected)

    member_rows = list(
        db.execute(
            select(UserOrgRole.role, User).join(User, User.id == UserOrgRole.user_id)
            .where(UserOrgRole.organization_id == org.id, User.is_service_account.is_(False))
            .order_by(User.email, User.id)
        )
        .all()
    )
    member_handles = {
        row.user_id: row for row in db.scalars(select(OrganizationHandle).where(
            OrganizationHandle.organization_id == org.id, OrganizationHandle.released_at.is_(None)
        )) if row.user_id is not None
    }
    members_json = [
        {
            "email": user.email, "display_name": user.display_name, "org_role": role.value,
            "given_name": user.given_name, "family_name": user.family_name,
            "handle": member_handles[user.id].handle if user.id in member_handles else None,
            "handle_source": member_handles[user.id].source if user.id in member_handles else None,
        }
        for role, user in member_rows
    ]

    org_groups = list(db.scalars(select(OrgGroup).where(OrgGroup.organization_id == org.id).order_by(OrgGroup.name, OrgGroup.id)))
    org_groups_json = []
    for g in org_groups:
        members = list(
            db.execute(
                select(User.email).join(OrgGroupMember, OrgGroupMember.user_id == User.id).where(
                    OrgGroupMember.org_group_id == g.id, OrgGroupMember.user_id.is_not(None),
                    User.is_service_account.is_(False),
                ).order_by(User.email, User.id)
            ).scalars()
        )
        # Groups directly nested inside this one, by name (re-linked on import in a second pass,
        # since a group can reference one later in the list; see `_import_org_groups`).
        nested_group_names = list(
            db.execute(
                select(OrgGroup.name)
                .join(OrgGroupMember, OrgGroupMember.member_org_group_id == OrgGroup.id)
                .where(OrgGroupMember.org_group_id == g.id)
                .order_by(OrgGroup.name, OrgGroup.id)
            ).scalars()
        )
        org_groups_json.append({
            "name": g.name, "member_emails": members, "nested_group_names": nested_group_names,
            "idp_synced_group_name": g.idp_synced_group_name,
            "granted_org_role": g.granted_org_role.value if g.granted_org_role else None,
            "managers": _export_group_managers(db, g.id),
        })

    logo_asset = db.get(FileAsset, org.logo_file_id) if org.logo_file_id else None
    if logo_asset:
        file_assets_by_id[logo_asset.id] = logo_asset
    background_asset = db.get(FileAsset, org.login_background_file_id) if org.login_background_file_id else None
    if background_asset:
        file_assets_by_id[background_asset.id] = background_asset

    org_json = {
        "name": org.name, "accent_color_hex": org.accent_color_hex, "logo_band_color_hex": org.logo_band_color_hex,
        "logo_band_text_color_hex": org.logo_band_text_color_hex, "footer_position": org.footer_position,
        "header_title": org.header_title,
        "require_2fa": org.require_2fa, "allow_self_signup": org.allow_self_signup,
        "auto_accept_email_domain": org.auto_accept_email_domain, "external_user_policy": org.external_user_policy.value,
        "smtp_host": org.smtp_host, "smtp_port": org.smtp_port, "smtp_username": org.smtp_username,
        "smtp_use_tls": org.smtp_use_tls,
        "allow_imported_approval_state": org.allow_imported_approval_state,
        # How project codes are formed and shown; the codes themselves are numbered afresh on import.
        "project_code_policy": org.project_code_policy, "enforce_code_everywhere": org.enforce_code_everywhere,
        "requirement_aliases": org.requirement_aliases,
        **member_role_visibility.export_organization(org),
        **role_links.export_organization(db, org.id),
        "handles_enabled": org.handles_enabled, "handles_self_service": org.handles_self_service, "handle_rule": org.handle_rule,
        # Reference only — never re-applied on import (see module docstring).
        "source_sso_enabled": org.sso_enabled, "source_sso_only": org.sso_only,
        "oidc_issuer_url": org.oidc_issuer_url, "oidc_client_id": org.oidc_client_id,
        "oidc_required_group": org.oidc_required_group, "oidc_allow_account_creation": org.oidc_allow_account_creation,
        "pat_max_lifetime_days": org.pat_max_lifetime_days,
        "report_output_retention_days": org.report_output_retention_days,
        "imported_person_retention_days": org.imported_person_retention_days,
        "report_file_name": org.report_file_name,
        "logo_file_ref": f"{logo_asset.id}_{logo_asset.filename}" if logo_asset else None,
        "logo_content_type": logo_asset.content_type if logo_asset else None,
        "login_background_file_ref": f"{background_asset.id}_{background_asset.filename}" if background_asset else None,
        "login_background_content_type": background_asset.content_type if background_asset else None,
        "default_template_project_ref": (project_ref_by_id.get(org.default_template_project_id) if org.default_template_project_id else None),
        "report_look": report_look, "members": members_json, "org_groups": org_groups_json,
        **module_bundle_json,
    }
    org_json["people"] = people_section(db, org_json)

    manifest = {
        "kind": ORG_BUNDLE_KIND, "format_version": ORG_BUNDLE_FORMAT_VERSION,
        "exported_at": datetime.now(UTC).isoformat(), "exported_by_email": exported_by.email, "org_name": org.name,
        "project_bundle_format_version": PROJECT_BUNDLE_FORMAT_VERSION,
    }

    zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    write_json_entry(zf, "org.json", org_json)
    for asset in file_assets_by_id.values():
        zf.writestr(f"files/{asset.id}_{asset.filename}", read_file(asset))


def _parse_org_bundle(zip_bytes: bytes) -> tuple[dict[str, Any], dict[str, Any], dict[str, bytes], dict[str, dict[str, Any]]]:
    """Validates and parses an uploaded org bundle's raw bytes, shared by
    `import_org_bundle` and `merge_org_bundle`.

    Returns:
        `(manifest, org_data, file_bytes_by_ref, project_data_by_ref)`.

    Raises:
        HTTPException: 400/413 for a malformed, wrong-kind, too-large, or
            too-new bundle.
    """
    zf = open_bundle_zip(zip_bytes)
    manifest = read_bundle_json(zf, "manifest.json")
    data = read_bundle_json(zf, "org.json")
    if not isinstance(manifest, dict) or not isinstance(data, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a valid export bundle.")
    if manifest.get("kind") != ORG_BUNDLE_KIND:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Expected an {ORG_BUNDLE_KIND!r} bundle, got {manifest.get('kind')!r}.")
    if manifest.get("format_version", 0) > ORG_BUNDLE_FORMAT_VERSION:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This bundle was exported by a newer version of the application and can't be imported here.",
        )
    # Each project is its own `projects/<ref>/project.json` zip entry (see
    # `build_org_bundle`), not nested inside org.json — this discovers them
    # by path rather than assuming a `data["projects"]` key that doesn't exist.
    file_bytes_by_ref = read_bundle_files(zf)
    project_data_by_ref: dict[str, dict[str, Any]] = {}
    for entry in zf.namelist():
        if entry.startswith("projects/") and entry.endswith("/project.json"):
            ref = entry.removeprefix("projects/").removesuffix("/project.json")
            project_data_by_ref[ref] = read_bundle_json(zf, entry)
    return manifest, data, file_bytes_by_ref, project_data_by_ref


def _imported_handle_rule(value: Any) -> str:
    """The bundle's handle rule when it is valid, else the default."""
    return value if isinstance(value, str) and handle_rules.rule_problem(value) is None else handle_rules.DEFAULT_RULE


def _import_members(
    db: Session, org: Organization, data: dict[str, Any], current_user: User, warnings: BundleImportWarnings,
    *, reassign_acting_user: bool,
) -> tuple[User, Callable[[str], User | None]]:
    """Grants org membership for every bundle member matched by email
    (`import_org_bundle`) or adds it alongside whatever roles the target
    org's existing members already hold (`merge_org_bundle`) — the
    already-a-member check below is a no-op for a freshly created org (it
    can never already have the row) and the additive guard `merge_org_bundle`
    needs to avoid a duplicate-role unique-constraint violation.

    Args:
        reassign_acting_user: Whether a bundle member matched to an
            existing `org_admin` account should become `acting_user`
            instead of `current_user` — see the inline comment above
            `acting_user`'s assignment. `True` for `import_org_bundle`;
            `False` for `merge_org_bundle`, where `current_user` (the
            target organisation's own admin, performing the merge) is
            already the legitimate acting user for a project fallback —
            reassigning to some *other* org's admin who merely happens to
            also be a member of the bundle being imported would be wrong
            here, unlike in a brand-new org with no established admin yet.

    Returns:
        `(acting_user, find_user)` — see the inline comment above
        `acting_user`'s assignment for what it's for; `find_user` is reused
        by `_import_org_groups` for the same email-to-account resolution.
    """
    email_cache: dict[str, User | None] = {}

    def find_user(email: str) -> User | None:
        normalized = email.strip().lower()
        if normalized not in email_cache:
            email_cache[normalized] = db.scalar(select(User).where(User.email == normalized))
        return email_cache[normalized]

    # Project-level fallbacks attribute to the org's first matched org_admin, not the importing operator:
    # project group membership is never recreated (see services.project_export), so every project's
    # "at least one manager" fallback fires, and attributing it to the operator would leave them managing
    # every project of an organisation they have no relationship to. `current_user` is used only when no
    # org_admin could be matched (e.g. every member needed an invite), and always for a merge
    # (see `reassign_acting_user` above).
    acting_user = current_user
    for m in data.get("members", []):
        existing = find_user(m["email"])
        if existing is not None:
            if not reassign_acting_user:
                # A merge runs as the target organisation's own administrator, and a bundle is data they
                # supplied: it may add an existing account only on the terms any administrator-initiated
                # grant has (`services.org_membership`), and says so in the warnings when it may not.
                refusal = external_account_refusal(db, org, existing)
                if refusal is not None:
                    warnings.add(f"Member '{m['email']}' was not added: {refusal}")
                    continue
            if existing.is_banned:
                # Same invariant as `assign_org_role`/`assign_project_role_by_email` (see `User.is_banned`):
                # a bundle is untrusted data and must not grant a banned account a role.
                warnings.add(
                    f"Member '{m['email']}' has been banned by a server admin and was not granted the "
                    f"'{m['org_role']}' role."
                )
                continue
            already_has_role = db.scalar(
                select(UserOrgRole).where(
                    UserOrgRole.user_id == existing.id,
                    UserOrgRole.organization_id == org.id,
                    UserOrgRole.role == OrgRole(m["org_role"]),
                )
            )
            was_member = db.scalar(select(UserOrgRole.id).where(
                UserOrgRole.user_id == existing.id, UserOrgRole.organization_id == org.id
            ).limit(1)) is not None
            if already_has_role is None:
                db.add(UserOrgRole(user_id=existing.id, organization_id=org.id, role=OrgRole(m["org_role"])))
            if not was_member:
                # A new member takes the bundle's name parts where the account has none, and its handle (a number
                # added on a clash); an existing member keeps what they have.
                if not existing.given_name and isinstance(m.get("given_name"), str):
                    existing.given_name = m["given_name"].strip()[:255] or None
                if not existing.family_name and isinstance(m.get("family_name"), str):
                    existing.family_name = m["family_name"].strip()[:255] or None
                db.flush()
                handles.adopt_handle(db, org.id, existing.id, m.get("handle"), m.get("handle_source"))
            if reassign_acting_user and acting_user is current_user and m["org_role"] == OrgRole.ORG_ADMIN.value:
                acting_user = existing
        else:
            create_pending_invite(db, email=m["email"].strip().lower(), organization=org, project=None, project_role=None, invited_by=current_user.id)
            warnings.add(
                f"Member '{m['email']}' has no existing account — invited instead; their original role "
                f"({m['org_role']}) must be granted manually once they sign up (invites only grant base membership)."
            )
    return acting_user, find_user


def _export_group_managers(db: Session, group_id: UUID) -> list[dict[str, Any]]:
    """An organisation group's manager entries by portable key: a user by email, a group by name."""
    out: list[dict[str, Any]] = []
    for entry in db.scalars(
        select(GroupManager).where(GroupManager.org_group_id == group_id).order_by(GroupManager.created_at, GroupManager.id)
    ):
        if entry.manager_user_id is not None:
            email = db.scalar(select(User.email).where(User.id == entry.manager_user_id))
            if email is not None:
                out.append({"type": "user", "email": email, "may_appoint": entry.may_appoint})
        elif entry.manager_org_group_id is not None:
            name = db.scalar(select(OrgGroup.name).where(OrgGroup.id == entry.manager_org_group_id))
            if name is not None:
                out.append({"type": "org_group", "name": name, "may_appoint": entry.may_appoint})
    return out


def _import_group_managers(
    db: Session, org: Organization, group: OrgGroup, entries: list[dict[str, Any]],
    groups_by_bundle_name: dict[str, OrgGroup], find_user: Callable[[str], User | None], warnings: BundleImportWarnings,
    actor_id: UUID | None,
) -> None:
    """Names an imported group's managers: a person who is a member of the organisation and not banned, and a group of
    the bundle. An entry that cannot be resolved is reported and skipped; one the group already has is left as it is."""
    for item in entries:
        existing_filter = None
        manager_user: User | None = None
        manager_group: OrgGroup | None = None
        if item.get("type") == "user":
            manager_user = find_user(item.get("email", ""))
            if (
                manager_user is None or manager_user.is_banned or not manager_user.is_active
                or not holds_org_role(db, manager_user.id, org.id)
            ):
                warnings.add(
                    f"The manager '{item.get('email', '')}' of group '{group.name}' was not imported: "
                    "they are not an active member of this organisation."
                )
                continue
            existing_filter = GroupManager.manager_user_id == manager_user.id
        elif item.get("type") == "org_group":
            manager_group = groups_by_bundle_name.get(str(item.get("name", "")).strip().lower())
            if manager_group is None:
                warnings.add(
                    f"The manager group '{item.get('name', '')}' of group '{group.name}' was not imported: "
                    "the group does not exist here."
                )
                continue
            existing_filter = GroupManager.manager_org_group_id == manager_group.id
        else:
            continue
        if db.scalar(select(GroupManager.id).where(GroupManager.org_group_id == group.id, existing_filter)) is not None:
            continue
        db.add(GroupManager(
            org_group_id=group.id, manager_user_id=manager_user.id if manager_user else None,
            manager_org_group_id=manager_group.id if manager_group else None, may_appoint=bool(item.get("may_appoint")),
        ))
        named = (
            PrincipalRef(type=PrincipalType.USER, id=manager_user.id) if manager_user
            else PrincipalRef(type=PrincipalType.ORG_GROUP, id=manager_group.id) if manager_group else None
        )
        if named is not None:
            record_manager(
                db, GroupRef.of(db, group), "manager_added", named, may_appoint=bool(item.get("may_appoint")),
                actor_id=actor_id, source=GroupSource.IMPORT,
            )


def _import_org_groups(
    db: Session, org: Organization, data: dict[str, Any], find_user: Callable[[str], User | None],
    warnings: BundleImportWarnings, *, merge_by_name: bool, actor_id: UUID | None = None,
) -> None:
    """Creates org groups from a bundle. `merge_by_name=False`
    (`import_org_bundle`): always creates a fresh `OrgGroup` — a brand-new
    organisation can't already have one with the same name. `merge_by_name
    =True` (`merge_org_bundle`): reuses an existing group with the same
    name if the target org already has one, adding the bundle's members
    into it (a union — never removes an existing member), rather than
    creating a duplicate; purely additive either way, so unlike projects
    this never needs a conflict resolution.

    A banned member is skipped, same as `_import_members` — org group
    membership isn't just a label here: `rbac.get_effective_project_roles`
    grants a project role to any member of an org group nested into that
    project's `ProjectGroup`, with no separate `UserOrgRole` check at all,
    so this is an independent way a bundle could otherwise hand a banned
    account real access.

    Nested-group edges (`nested_group_names`) are wired up in a second pass,
    after every group in the bundle has been created/resolved, since a
    group can reference another group appearing later in the same bundle.
    An edge that would create a cycle (a malformed or adversarial bundle —
    real exports can never produce one, since `add_org_group_member`
    already rejects cycles at write time) is skipped with a warning, the
    same as a banned member above."""
    existing_by_name: dict[str, OrgGroup] = {}
    existing_idp_synced_names: set[str] = set()
    if merge_by_name:
        existing_groups = db.scalars(select(OrgGroup).where(OrgGroup.organization_id == org.id)).all()
        existing_by_name = {g.name.strip().lower(): g for g in existing_groups}
        existing_idp_synced_names = {g.idp_synced_group_name for g in existing_groups if g.idp_synced_group_name}
    groups_by_bundle_name: dict[str, OrgGroup] = {}
    chosen_names: set[str] = set()
    db.flush()  # the memberships `_import_members` just added must be visible to the role check below
    for g in data.get("org_groups", []):
        group_name = fit_name(g["name"], OrgGroup.name)
        group = existing_by_name.get(group_name.strip().lower()) if merge_by_name else None
        existing_member_ids: set[UUID] = set()
        if group is None:
            # `idp_synced_group_name` is unique per org (partial index): on a merge, a name another group
            # already owns is skipped with a warning instead of failing the INSERT. A fresh-organisation
            # import cannot conflict.
            idp_synced_group_name = g.get("idp_synced_group_name")
            if idp_synced_group_name and idp_synced_group_name in existing_idp_synced_names:
                warnings.add(
                    f"Group '{g['name']}' was imported without its IdP-sync target — "
                    f"'{idp_synced_group_name}' is already used by another group in this organisation."
                )
                idp_synced_group_name = None
            granted_org_role_raw = g.get("granted_org_role")
            granted_org_role = None
            if granted_org_role_raw and idp_synced_group_name:
                try:
                    granted_org_role = OrgRole(granted_org_role_raw)
                except ValueError:
                    # A malformed or hand-crafted bundle: warn and skip instead of failing the whole import.
                    warnings.add(
                        f"Group '{g['name']}' was imported without its granted role — "
                        f"'{granted_org_role_raw}' isn't a recognised organisation role."
                    )
            unique_name = org_group_names.unique_name_for(db, org.id, group_name, chosen_names)
            if unique_name != group_name:
                warnings.add(f"Group '{group_name}' was imported as '{unique_name}' because the name is already used by another group.")
            group = OrgGroup(
                organization_id=org.id, name=unique_name, idp_synced_group_name=idp_synced_group_name,
                # Meaningless (and, on merge, unenforced) without a synced
                # name — dropped alongside it rather than left dangling.
                granted_org_role=granted_org_role,
            )
            db.add(group)
            db.flush()
            record(
                db, GroupRef.of(db, group), "created", actor_id=actor_id, source=GroupSource.IMPORT,
                after={
                    "name": group.name, "idp_synced_group_name": idp_synced_group_name,
                    "granted_org_role": granted_org_role.value if granted_org_role else None,
                },
                name=group.name,
            )
            if idp_synced_group_name:
                existing_idp_synced_names.add(idp_synced_group_name)
        elif merge_by_name:
            existing_member_ids = set(
                present(db.scalars(  # query-order-ok: collected into a set
                    select(OrgGroupMember.user_id).where(
                        OrgGroupMember.org_group_id == group.id, OrgGroupMember.user_id.is_not(None)
                    )
                ).all())
            )
        for email in g.get("member_emails", []):
            existing = find_user(email)
            if existing is not None and existing.is_banned:
                warnings.add(f"Member '{email}' has been banned by a server admin and was not added to group '{g['name']}'.")
            elif existing is not None and not holds_org_role(db, existing.id, org.id):
                # Group membership grants project access with no role check of its own, so a group list is
                # not a back door into an organisation the account was never admitted to above.
                warnings.add(f"Member '{email}' is not a member of this organisation and was not added to group '{g['name']}'.")
            elif existing is not None and existing.id not in existing_member_ids:
                group_membership.add_member(
                    db, group, Member("user", existing.id), actor_id=actor_id, source=GroupSource.IMPORT,
                )
        groups_by_bundle_name[g["name"].strip().lower()] = group
    db.flush()

    for g in data.get("org_groups", []):
        group = groups_by_bundle_name[g["name"].strip().lower()]
        existing_nested_ids: set[UUID] = set(
            present(db.scalars(  # query-order-ok: collected into a set
                select(OrgGroupMember.member_org_group_id).where(
                    OrgGroupMember.org_group_id == group.id, OrgGroupMember.member_org_group_id.is_not(None)
                )
            ).all())
        )
        for nested_name in g.get("nested_group_names", []):
            child = groups_by_bundle_name.get(nested_name.strip().lower())
            if child is None or child.id in existing_nested_ids:
                continue
            if would_create_org_group_cycle(db, group.id, child.id):
                warnings.add(f"Nesting '{child.name}' inside '{group.name}' would create a cycle — skipped.")
                continue
            group_membership.add_member(
                db, group, Member("org_group", child.id), actor_id=actor_id, source=GroupSource.IMPORT,
            )
    db.flush()

    for g in data.get("org_groups", []):
        _import_group_managers(
            db, org, groups_by_bundle_name[g["name"].strip().lower()], g.get("managers", []), groups_by_bundle_name,
            find_user, warnings, actor_id,
        )


def _warn_legacy_report_content(data: dict[str, Any], warnings: BundleImportWarnings) -> None:
    """Warns once when an older bundle carries report introductions, chapters or appendices (including a
    template's), which are no longer imported."""
    legacy = any(data.get(key) for key in LEGACY_REPORT_CONTENT_KEYS) or any(
        isinstance(t, dict) and t.get("content") for t in data.get("report_templates", [])
    )
    if legacy:
        warnings.add("Report introductions, chapters and appendices in this bundle were not imported: report content has been removed.")


def _imported_code_policy(stored: Any, warnings: BundleImportWarnings) -> dict[str, str | int | bool]:
    """The bundle's project code policy, or the default (with a warning) when it is missing or not a usable policy."""
    if not isinstance(stored, dict):
        return DEFAULT_POLICY.as_dict()
    try:
        policy = CodePolicy.from_mapping(stored)
    except (TypeError, ValueError):
        policy = None
    if policy is None or policy_error(policy) is not None:
        warnings.add("The project code policy in this bundle is not valid, so the default policy was used.")
        return DEFAULT_POLICY.as_dict()
    return policy.as_dict()


def _hex_or_none(value: Any) -> str | None:
    """`value` when it is a `#rrggbb` colour, otherwise `None` (a bundle is unverified and a colour reaches style attributes)."""
    return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else None


def _bundled_file_name(value: Any, warnings: BundleImportWarnings) -> str | None:
    """The organisation's default report file name from a bundle, or `None` (with a warning) when it is not acceptable here."""
    if not value:
        return None
    if template_problems(value, allowed=ORG_FILE_NAME_PLACEHOLDERS, variables=None):
        warnings.add("The bundle's default report file name was not imported: it is not a valid file name template.")
        return None
    return str(value)


def _import_report_look(db: Session, org: Organization, data: dict[str, Any], warnings: BundleImportWarnings) -> None:
    """Sets a brand-new organisation's report look from a bundle.

    A current bundle carries `report_look`. An older one carried named `report_templates`: the default one (else the
    only one, else none) becomes the look, and each further template is dropped with one notice, because the
    organisation has a single report look.
    """
    look = data.get("report_look")
    legacy = [t for t in data.get("report_templates", []) if isinstance(t, dict)]
    if not isinstance(look, dict) and legacy:
        look = next((t for t in legacy if t.get("is_default")), legacy[0] if len(legacy) == 1 else None)
        dropped = len(legacy) - (1 if look is not None else 0)
        if dropped:
            warnings.add(f"{dropped} report template(s) in this bundle were not imported: an organisation has one report look.")
    if not isinstance(look, dict):
        return
    accent = look.get("accent_color_hex")
    org.report_accent_color_hex = accent if isinstance(accent, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else None
    org.report_include_cover_page = bool(look.get("include_cover_page", False))
    org.report_include_logo = bool(look.get("include_logo", True))
    footer = look.get("footer_text")
    org.report_footer_text = footer if isinstance(footer, str) and footer.strip() else None
    org.report_chapters_per_component = bool(look.get("chapters_per_component", True))
    scheme = look.get("colour_scheme")
    if isinstance(scheme, list) and scheme and not palette_problems(scheme):
        org.report_colour_scheme = [{"name": e["name"], "colour": e["colour"]} for e in scheme]
    elif scheme:
        warnings.add("The report colour scheme in this bundle was not valid and was not imported.")
    db.flush()


def _import_projects(
    db: Session, org: Organization, project_data_by_ref: dict[str, dict[str, Any]], file_bytes_by_ref: dict[str, bytes],
    acting_user: User, users: UserResolver, warnings: BundleImportWarnings, *, resolutions: dict[str, str] | None,
) -> dict[str, UUID]:
    """Creates projects from a bundle's `projects/<ref>/project.json`
    entries. `resolutions=None` (`import_org_bundle`): every project is new
    — a brand-new organisation can't already have a same-named one.
    Otherwise (`merge_org_bundle`): a bundle project whose `source_name`
    matches an existing project in `org` is skipped (`"skip"`) or imported
    as a distinct copy renamed `"<name> (imported)"` (`"import_as_copy"`)
    per `resolutions[f"project:{ref}"]` — never overwritten in place, unlike
    anything else: a project carries real
    requirement/change-request history that an in-place replace would
    destroy, which is a materially bigger and more destructive operation
    than this merge feature covers.

    Returns:
        Bundle project ref -> the new `Project.id`, for callers that also
        need to resolve `default_template_project_ref` (only relevant to
        `import_org_bundle` — a merge never touches the target org's
        default template).
    """
    existing_by_name: dict[str, Project] = {}
    if resolutions is not None:
        existing_by_name = {
            p.name.strip().lower(): p for p in db.scalars(select(Project).where(Project.organization_id == org.id))
        }
    project_id_by_ref: dict[str, UUID] = {}
    for ref, project_data in project_data_by_ref.items():
        source_name = project_data.get("source_name", "Imported Project")
        name = source_name
        if resolutions is not None and source_name.strip().lower() in existing_by_name:
            if resolutions[f"project:{ref}"] == "skip":
                continue
            name = f"{source_name} (imported)"
        name = fit_name(name, Project.name)
        project = new_project_from_bundle_data(db, org.id, name, None, project_data)
        db.add(project)
        db.flush()
        project_id_by_ref[ref] = project.id
        apply_project_data(db, project, project_data, file_bytes_by_ref, acting_user, users, warnings)
    return project_id_by_ref


def import_org_bundle(
    db: Session, *, name: str | None, zip_bytes: bytes, current_user: User, skip_files: bool = False,
) -> tuple[Organization, list[str]]:
    """Creates a brand-new organisation from an exported org bundle,
    including every project it contains. Never merges into an existing
    organisation — see the module docstring for why (mirrors
    `import_project_bundle`'s same "always fresh" design; the merge
    equivalent is `merge_org_bundle`).

    Args:
        db: An active database session.
        name: Overrides the bundle's own org name if given.
        zip_bytes: The uploaded bundle's raw bytes.
        current_user: The server admin performing the import.
        skip_files: Import without the bundle's files; honoured only while files cannot be stored.

    Returns:
        The new Organization and a list of human-readable import warnings.

    Raises:
        HTTPException: 403 (`uploads_disabled`) when the bundle has files, they cannot be stored and `skip_files`
            is not set; nothing is written.
    """
    _manifest, data, file_bytes_by_ref, project_data_by_ref = _parse_org_bundle(zip_bytes)
    warnings = BundleImportWarnings()
    with fitting_names(warnings):
        org = _create_from_bundle(
            db, name, data, file_bytes_by_ref, project_data_by_ref, current_user, warnings, skip_files=skip_files,
        )
    return org, warnings.messages


def _create_from_bundle(
    db: Session, name: str | None, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes],
    project_data_by_ref: dict[str, dict[str, Any]], current_user: User, warnings: BundleImportWarnings, *, skip_files: bool,
) -> Organization:
    """`import_org_bundle` for a parsed bundle: creates and commits the organisation and everything in it."""
    file_bytes_by_ref = resolve_bundle_files(db, None, file_bytes_by_ref, skip_files=skip_files, warn=warnings.add)

    imported_visibility = member_role_visibility.import_organization_values(data)
    org = Organization(
        name=name if name else fit_name(data.get("name", "Imported Organisation"), Organization.name),
        accent_color_hex=_hex_or_none(data.get("accent_color_hex")), header_title=data.get("header_title"),
        logo_band_color_hex=_hex_or_none(data.get("logo_band_color_hex")),
        logo_band_text_color_hex=_hex_or_none(data.get("logo_band_text_color_hex")),
        footer_position=data.get("footer_position") if data.get("footer_position") in FOOTER_POSITIONS else None,
        require_2fa=data.get("require_2fa", False), allow_self_signup=data.get("allow_self_signup", False),
        auto_accept_email_domain=data.get("auto_accept_email_domain"),
        external_user_policy=data.get("external_user_policy", "disabled"),
        smtp_host=data.get("smtp_host"), smtp_port=data.get("smtp_port"), smtp_username=data.get("smtp_username"),
        smtp_use_tls=data.get("smtp_use_tls", True),
        allow_imported_approval_state=data.get("allow_imported_approval_state", True),
        project_code_policy=_imported_code_policy(data.get("project_code_policy"), warnings),
        enforce_code_everywhere=bool(data.get("enforce_code_everywhere", False)),
        requirement_aliases=data.get("requirement_aliases") if data.get("requirement_aliases") in ALIAS_MODES else "allowed",
        member_role_visibility=imported_visibility[0], member_role_visibility_enforced=imported_visibility[1],
        handles_enabled=bool(data.get("handles_enabled", True)),
        handles_self_service=bool(data.get("handles_self_service", True)),
        handle_rule=_imported_handle_rule(data.get("handle_rule")),
        # Deliberately not carried over from the bundle — see module docstring.
        sso_enabled=False, sso_only=False,
        oidc_issuer_url=data.get("oidc_issuer_url"), oidc_client_id=data.get("oidc_client_id"),
        oidc_required_group=data.get("oidc_required_group"),
        oidc_allow_account_creation=data.get("oidc_allow_account_creation", True), pat_max_lifetime_days=data.get("pat_max_lifetime_days"),
        report_output_retention_days=data.get("report_output_retention_days"),
        imported_person_retention_days=data.get("imported_person_retention_days"),
        report_file_name=_bundled_file_name(data.get("report_file_name"), warnings),
    )
    db.add(org)
    db.flush()
    _import_report_look(db, org, data, warnings)
    import_org_layouts(db, org.id, data, current_user, warnings, merge=False, file_bytes_by_ref=file_bytes_by_ref)
    import_org_packs(db, org.id, data, current_user, warnings, merge=False)
    import_org_snippets(db, org.id, data, current_user, warnings, merge=False, file_bytes_by_ref=file_bytes_by_ref)
    import_org_placements(db, org.id, data, current_user, warnings)
    import_org_folders(db, org.id, data, current_user, warnings)
    role_links.import_organization(db, org.id, data, actor_id=current_user.id)
    org.nav_label_overrides = nav_labels.import_names(data, warnings)
    org.overview_widgets = overview_widgets.import_layout(data, warnings)
    announcements.import_org(db, org.id, data, current_user, warnings)
    _warn_legacy_report_content(data, warnings)
    # Default project statuses and link types, as for any new organisation; the bundle carries no
    # customisations of them. `_import_projects` needs a default status before it creates the first project.
    seed_project_statuses(db, org.id)
    seed_link_types(db, org.id)
    # The bundle's workflows (a customised Standard included); the default only when it carried none.
    import_org_stage_workflows(db, org.id, data, warnings, seed_if_empty=True)
    seed_custom_role_presets(db, org.id)
    db.flush()
    _import_custom_roles(db, org, data.get("custom_roles") or [], current_user.id, replace=True)
    # Scoring levels likewise start at registry defaults.
    seed_missing_scoring_levels(db, org.id)
    if data.get("source_sso_only"):
        warnings.add(
            "The source organisation had sso_only enabled; this was not carried over (no working OIDC secret is "
            "included in the export) — reconfigure SSO manually if needed."
        )

    if data.get("logo_file_ref") and data["logo_file_ref"] in file_bytes_by_ref:
        asset = import_bundled_file(
            db, organization_id=org.id, uploaded_by=current_user.id,
            filename=data["logo_file_ref"].split("_", 1)[1], content_type=data.get("logo_content_type") or "application/octet-stream",
            data=file_bytes_by_ref[data["logo_file_ref"]],
        )
        org.logo_file_id = asset.id
    if data.get("login_background_file_ref") and data["login_background_file_ref"] in file_bytes_by_ref:
        asset = import_bundled_file(
            db, organization_id=org.id, uploaded_by=current_user.id,
            filename=data["login_background_file_ref"].split("_", 1)[1],
            content_type=data.get("login_background_content_type") or "application/octet-stream",
            data=file_bytes_by_ref[data["login_background_file_ref"]],
        )
        org.login_background_file_id = asset.id

    acting_user, find_user = _import_members(db, org, data, current_user, warnings, reassign_acting_user=True)
    users = UserResolver(db, acting_user, warnings, organization_id=org.id, data=data)
    _import_org_groups(db, org, data, find_user, warnings, merge_by_name=False, actor_id=current_user.id)
    service_users.import_org(db, org, data.get("service_users") or [], current_user.id, warnings.add)
    org_dashboards.import_org(db, org.id, data, acting_user, warnings)
    org_policies.import_org(db, org.id, data, acting_user, warnings)
    code_prefixes.import_overrides(db, org, data.get("code_prefixes"), acting_user.id, warnings.add)
    import_org_list(db, org, EXTERNAL_SYSTEMS, data.get("external_systems") or [])
    import_org_list(db, org, REQUIREMENT_TYPES, data.get("requirement_types") or [])
    # One map of the records restored here, so a project's links to the organisation's records resolve.
    with bundle_record_links.restoring() as restored:
        _import_module_content(db, org, data, file_bytes_by_ref, acting_user, users, warnings, None)
        project_id_by_ref = _import_projects(db, org, project_data_by_ref, file_bytes_by_ref, acting_user, users, warnings, resolutions=None)
        lifecycles.import_org(db, org, data, project_id_by_ref, acting_user.id, warnings.add)
        stale_policy_bundle.import_org(db, org.id, data, acting_user.id, warnings)
        approval_separation.import_org(db, org, data, project_id_by_ref, acting_user.id, warnings.add)
        for _module_key, hooks in get_all_module_org_bundle_hooks():
            if hooks.import_with_projects is not None:
                hooks.import_with_projects(db, org, data, project_id_by_ref, users, warnings, None)
        bundle_record_links.import_record_links(
            db, restored, data.get(bundle_record_links.ORG_SECTION), organization_id=org.id, project=None,
            current_user=acting_user, users=users, warnings=warnings,
        )
        bundle_outcomes.import_record_outcomes(
            db, restored, data.get(bundle_outcomes.ORG_SECTION), project=None, organization_id=org.id,
            current_user=acting_user, warnings=warnings,
        )

    template_ref = data.get("default_template_project_ref")
    if template_ref and template_ref in project_id_by_ref:
        org.default_template_project_id = project_id_by_ref[template_ref]

    log_event(
        db, entity_type="organization", entity_id=org.id, action="imported_from_bundle", actor_id=current_user.id,
        organization_id=org.id, detail={"warning_count": len(warnings.messages), "project_count": len(project_id_by_ref)},
    )
    managed_grants.reconcile_organization(db, org.id, actor=current_user)
    configuration_enforcement.reconcile_organization(db, org.id, actor=current_user)
    db.commit()
    db.refresh(org)
    return org


def _import_module_content(
    db: Session, org: Organization, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], acting_user: User,
    users: UserResolver, warnings: BundleImportWarnings, resolutions: dict[str, str] | None,
) -> None:
    """Runs every module's organisation import: its files, its content, then its records that carry files, with the
    pictures in their Markdown text rewritten to the new files once all of them exist."""
    with importing_images(file_bytes_by_ref) as pictures:
        for _module_key, hooks in get_all_module_org_bundle_hooks():
            if hooks.import_files is not None:
                hooks.import_files(db, org, data, file_bytes_by_ref, acting_user, warnings)
            hooks.import_(db, org, data, users, warnings, resolutions)
            if hooks.import_records is not None:
                hooks.import_records(db, org, data, file_bytes_by_ref, acting_user, users, warnings, resolutions)
        pictures.finish(db)


def _compute_merge_conflicts(
    db: Session, target_org: Organization, data: dict[str, Any], project_data_by_ref: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Shared by `detect_merge_conflicts` (which parses the bundle first)
    and `merge_org_bundle` (which has already parsed it) so the bundle's
    zip is only ever read once per request."""
    existing_projects_by_name = {
        p.name.strip().lower(): p for p in db.scalars(select(Project).where(Project.organization_id == target_org.id))
    }

    conflicts: list[dict[str, Any]] = []
    for ref, project_data in project_data_by_ref.items():
        name = project_data.get("source_name", "Imported Project")
        existing = existing_projects_by_name.get(name.strip().lower())
        if existing is not None:
            conflicts.append({"id": f"project:{ref}", "kind": "project", "name": name, "existing_id": str(existing.id)})
    for _module_key, hooks in get_all_module_org_bundle_hooks():
        if hooks.compute_merge_conflicts is not None:
            conflicts.extend(hooks.compute_merge_conflicts(db, target_org, data))
    return conflicts


def detect_merge_conflicts(db: Session, target_org: Organization, zip_bytes: bytes) -> list[dict[str, Any]]:
    """Parses an org bundle and reports which of its projects
    and any registered module's own org-level entities (e.g.
    Compliance's standards, via its `ModuleOrgBundleHooks.compute_merge_
    conflicts`) collide (by name/reference) with something `target_org`
    already has, without writing anything — the preview step before
    `merge_org_bundle`.

    Users, org groups, and a module's own purely-additive-by-name content
    (see `_import_members`/`_import_org_groups`'s docstrings, and
    Compliance's own `export._import_compliance_vocab`) are never a
    conflict, so they never appear here.

    Returns:
        A list of `{"id", "kind", "name", "existing_id"}` dicts. `id` is
        the exact key `merge_org_bundle`'s `resolutions` argument must
        supply a resolution for; `kind` is `"project"`,
        or a registered module's own declared conflict kind (e.g.
        Compliance's `"compliance_standard"`).
    """
    _, data, _, project_data_by_ref = _parse_org_bundle(zip_bytes)
    return _compute_merge_conflicts(db, target_org, data, project_data_by_ref)


def merge_org_bundle(
    db: Session, *, target_org: Organization, zip_bytes: bytes, resolutions: dict[str, str], current_user: User,
    skip_files: bool = False,
) -> tuple[list[str], dict[str, int]]:
    """Imports an org bundle's users, groups and projects
    into `target_org` — an organisation that already exists,
    unlike `import_org_bundle` which always creates a brand-new one.

    Deliberately narrower than `import_org_bundle` in what it touches:
    `target_org`'s own profile — branding, SMTP, SSO/OIDC config, logo,
    login background, default template project, `slug`, `is_active`,
    `pat_max_lifetime_days` — is never read from the bundle or modified.
    Those fields carry security and tenancy meaning for a configured organisation in
    use; overwriting a live SSO/SMTP configuration or branding as a side effect of importing projects
    would be a security-relevant surprise. This is also why this path requires the
    caller to be an `org_admin` of `target_org` itself (see
    `routers/orgs.py`'s endpoint), never a server-admin bypass — an
    existing tenant boundary is being crossed here, unlike
    `import_org_bundle`'s brand-new organisation (see module docstring).

    `resolutions` must have exactly one entry per conflict
    `detect_merge_conflicts` would report for this same bundle/`target_org`
    pair — a project that collides by name and has no
    supplied resolution is refused outright (400) rather than silently
    defaulted either way, so an import can never partially apply an
    unreviewed conflict.

    Args:
        db: An active database session.
        target_org: The organisation being imported into.
        zip_bytes: The uploaded bundle's raw bytes.
        resolutions: Conflict id (`detect_merge_conflicts`'s `"id"` field)
            -> `"skip"`/`"import_as_copy"` for a `"project"` or
            `"compliance_standard"` conflict, or `"keep_existing"`/
        current_user: The org admin performing the import.
        skip_files: Import without the bundle's files; honoured only while files cannot be stored.

    Returns:
        Human-readable warnings (same shape as `import_org_bundle`'s), and
        a summary of what happened: `projects_imported`,
        `projects_skipped`, plus whatever each registered
        module's own `ModuleOrgBundleHooks.summarize_merge` contributes
        (e.g. Compliance's `compliance_standards_imported`/`compliance_
        standards_skipped`).

    Raises:
        HTTPException: 400 if the bundle is invalid or newer than this
            deployment supports, if `resolutions` is missing an entry for
            a conflict this bundle/org pair actually has, or if a supplied
            resolution's value isn't valid for its conflict's kind.
    """
    manifest, data, file_bytes_by_ref, project_data_by_ref = _parse_org_bundle(zip_bytes)
    conflicts = _compute_merge_conflicts(db, target_org, data, project_data_by_ref)

    missing = [c["id"] for c in conflicts if c["id"] not in resolutions]
    if missing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Missing a resolution for: {', '.join(missing)}.")
    _resolution_choices_by_kind: dict[str, set[str] | frozenset[str]] = {
        "project": _PROJECT_RESOLUTIONS,
    }
    for _module_key, hooks in get_all_module_org_bundle_hooks():
        _resolution_choices_by_kind.update(hooks.merge_resolution_choices)
    invalid = [c["id"] for c in conflicts if resolutions[c["id"]] not in _resolution_choices_by_kind[c["kind"]]]
    if invalid:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid resolution value for: {', '.join(invalid)}.")

    warnings = BundleImportWarnings()
    with fitting_names(warnings):
        summary = _merge_into(
            db, target_org, manifest, data, file_bytes_by_ref, project_data_by_ref, conflicts, resolutions, current_user,
            warnings, skip_files=skip_files,
        )
    return warnings.messages, summary


def _merge_into(
    db: Session, target_org: Organization, manifest: dict[str, Any], data: dict[str, Any], file_bytes_by_ref: dict[str, bytes],
    project_data_by_ref: dict[str, dict[str, Any]], conflicts: list[dict[str, Any]], resolutions: dict[str, str],
    current_user: User, warnings: BundleImportWarnings, *, skip_files: bool,
) -> dict[str, int]:
    """`merge_org_bundle` for a parsed bundle whose conflicts are all resolved: writes, audits and commits the merge.

    Returns:
        The summary counts.
    """
    file_bytes_by_ref = resolve_bundle_files(
        db, target_org.id, file_bytes_by_ref, skip_files=skip_files, warn=warnings.add,
    )
    acting_user, find_user = _import_members(db, target_org, data, current_user, warnings, reassign_acting_user=False)
    users = UserResolver(db, acting_user, warnings, organization_id=target_org.id, data=data)
    _import_org_groups(db, target_org, data, find_user, warnings, merge_by_name=True, actor_id=current_user.id)
    service_users.import_org(db, target_org, data.get("service_users") or [], current_user.id, warnings.add)
    import_org_layouts(db, target_org.id, data, current_user, warnings, merge=True, file_bytes_by_ref=file_bytes_by_ref)
    import_org_packs(db, target_org.id, data, current_user, warnings, merge=True)
    import_org_snippets(db, target_org.id, data, current_user, warnings, merge=True, file_bytes_by_ref=file_bytes_by_ref)
    import_org_placements(db, target_org.id, data, current_user, warnings)
    import_org_stage_workflows(db, target_org.id, data, warnings, seed_if_empty=False)
    import_org_folders(db, target_org.id, data, current_user, warnings)
    # A merge keeps the organisation's own names and adds only those it has not set.
    target_org.nav_label_overrides = {**nav_labels.import_names(data, warnings), **(target_org.nav_label_overrides or {})}
    if target_org.overview_widgets is None:
        target_org.overview_widgets = overview_widgets.import_layout(data, warnings)
    announcements.import_org(db, target_org.id, data, current_user, warnings)
    org_dashboards.import_org(db, target_org.id, data, current_user, warnings)
    org_policies.import_org(db, target_org.id, data, current_user, warnings)
    # A merge keeps the organisation's own prefixes and adds only the types it has not set.
    own_prefixes = {entry["artefact_type"] for entry in code_prefixes.export_overrides(db, target_org)}
    code_prefixes.import_overrides(
        db, target_org, [e for e in data.get("code_prefixes") or [] if e.get("artefact_type") not in own_prefixes],
        current_user.id, warnings.add,
    )
    _warn_legacy_report_content(data, warnings)
    _import_custom_roles(db, target_org, data.get("custom_roles") or [], current_user.id, replace=False)
    import_org_list(db, target_org, EXTERNAL_SYSTEMS, data.get("external_systems") or [])
    import_org_list(db, target_org, REQUIREMENT_TYPES, data.get("requirement_types") or [])
    with bundle_record_links.restoring() as restored:
        _import_module_content(db, target_org, data, file_bytes_by_ref, acting_user, users, warnings, resolutions)
        project_id_by_ref = _import_projects(
            db, target_org, project_data_by_ref, file_bytes_by_ref, acting_user, users, warnings, resolutions=resolutions,
        )
        lifecycles.import_org(db, target_org, data, project_id_by_ref, acting_user.id, warnings.add, keep_existing=True)
        stale_policy_bundle.import_org(db, target_org.id, data, acting_user.id, warnings, keep_existing=True)
        approval_separation.import_org(db, target_org, data, project_id_by_ref, acting_user.id, warnings.add)
        for _module_key, hooks in get_all_module_org_bundle_hooks():
            if hooks.import_with_projects is not None:
                hooks.import_with_projects(db, target_org, data, project_id_by_ref, users, warnings, resolutions)
        bundle_record_links.import_record_links(
            db, restored, data.get(bundle_record_links.ORG_SECTION), organization_id=target_org.id, project=None,
            current_user=acting_user, users=users, warnings=warnings,
        )
        bundle_outcomes.import_record_outcomes(
            db, restored, data.get(bundle_outcomes.ORG_SECTION), project=None, organization_id=target_org.id,
            current_user=acting_user, warnings=warnings,
        )

    project_conflicts = [c for c in conflicts if c["kind"] == "project"]
    summary = {
        "projects_imported": len(project_id_by_ref),
        "projects_skipped": sum(1 for c in project_conflicts if resolutions[c["id"]] == "skip"),
    }
    for _module_key, hooks in get_all_module_org_bundle_hooks():
        if hooks.summarize_merge is not None:
            summary.update(hooks.summarize_merge(data, conflicts, resolutions))
    log_event(
        db, entity_type="organization", entity_id=target_org.id, action="merged_from_bundle", actor_id=current_user.id,
        organization_id=target_org.id,
        detail={
            "warning_count": len(warnings.messages), **summary,
            # Provenance of the merged-in data: a merge writes into a live organisation, so an incident
            # review needs where the data came from. The manifest fields are self-reported by the bundle
            # and not verified.
            "source_org_name": manifest.get("org_name"),
            "source_exported_by_email": manifest.get("exported_by_email"),
            "source_exported_at": manifest.get("exported_at"),
        },
    )
    managed_grants.reconcile_organization(db, target_org.id, actor=current_user)
    configuration_enforcement.reconcile_organization(db, target_org.id, actor=current_user)
    db.commit()
    db.refresh(target_org)
    return summary
