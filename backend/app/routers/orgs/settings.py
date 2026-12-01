"""
Module: routers.orgs.settings

Organisation-level settings: advanced settings (SMTP override, security/self-signup flags), module
enablement, frame-token minting, the SMTP-override test-send action, SSO/OIDC configuration and SCIM
token lifecycle.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import CodePolicy
from app.config import get_settings
from app.database import get_db
from app.deps import refuse_personal_access_token, used_personal_access_token
from app.models.enums import OrgRole
from app.models.module import OrganizationModuleEnablement, OrganizationModuleSubComponentDefault
from app.models.organization import Organization
from app.models.user import User
from app.modules.registry import (
    freeze_projects_module_default,
    freeze_projects_subcomponent_default,
    get_frontend_manifest,
    get_module_registry,
    is_module_enabled,
    is_module_entitled,
    is_org_module_subcomponent_enabled,
    resolve_default_project_enabled,
    resolve_org_subcomponent_state,
    unmet_org_subcomponent_requirements,
)
from app.schemas.email import TestEmailRequest
from app.schemas.org import (
    ModuleFrameTokenOut,
    ModuleFrontendManifestOut,
    ModuleSubComponentDefaultUpdate,
    ModuleSubComponentOut,
    ModuleUseOut,
    OrgAdvancedSettingsOut,
    OrgAdvancedSettingsUpdate,
    OrganizationOut,
    OrgCodePolicyUpdate,
    OrgCodeUpdate,
    OrgEnabledModuleOut,
    OrgModuleEnablementUpdate,
    OrgModuleOut,
    OrgSsoConfigOut,
    OrgSsoConfigUpdate,
    ScimTokenCreatedOut,
    ScimTokenStatusOut,
)
from app.security import create_module_frame_token, generate_scim_token
from app.services import managed_grants, module_use
from app.services.audit import log_event
from app.services.codes import change_organization_code, set_policy
from app.services.email import SmtpOverride, send_email
from app.services.email_branding import resolve_email_branding
from app.services.email_templates import render_email
from app.services.net_guard import assert_public_host
from app.services.rbac import require_org_module_enabled_dynamic, require_org_role
from app.services.report_file_names import ORG_FILE_NAME_PLACEHOLDERS, template_problems

router = APIRouter(tags=["organizations-settings"])
settings = get_settings()


@router.get("/{organization_id}/advanced-settings", response_model=OrgAdvancedSettingsOut)
def get_advanced_settings(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Per-organisation SMTP override and security/self-signup settings.

    `smtp_*` remain storage-only (see `Organization` model docstring). The
    stored `smtp_password` is never echoed back (write-only), matching how
    the bootstrap/native-auth password is handled elsewhere. SSO group→role
    mapping used to live here (`sso_group_mappings`) — it's now managed per
    `OrgGroup` instead (`GET .../groups`).
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return OrgAdvancedSettingsOut(
        smtp_host=org.smtp_host, smtp_port=org.smtp_port, smtp_username=org.smtp_username,
        smtp_use_tls=org.smtp_use_tls,
        pat_max_lifetime_days=org.pat_max_lifetime_days, report_output_retention_days=org.report_output_retention_days,
        imported_person_retention_days=org.imported_person_retention_days,
        report_file_name=org.report_file_name, report_footer_text=org.report_footer_text,
        report_include_cover_page=org.report_include_cover_page,
        report_chapters_per_component=org.report_chapters_per_component,
        report_output_default_retention_days=settings.report_output_default_retention_days,
        report_output_max_retention_days=settings.report_output_max_retention_days,
        require_2fa=org.require_2fa,
        allow_self_signup=org.allow_self_signup, auto_accept_email_domain=org.auto_accept_email_domain,
        external_user_policy=org.external_user_policy,
        allow_relaxed_child_project_creation=org.allow_relaxed_child_project_creation,
        force_require_change_request_for_approved_links=org.force_require_change_request_for_approved_links,
        allow_ai_approvals=org.allow_ai_approvals,
        allow_imported_approval_state=org.allow_imported_approval_state,
    )


@router.put(
    "/{organization_id}/advanced-settings", response_model=OrgAdvancedSettingsOut,
    # Sets the token lifetime cap, the mail relay, two-factor and sign-up rules: a token must not widen its own limits.
    dependencies=[Depends(refuse_personal_access_token)],
)
def update_advanced_settings(
    organization_id: UUID, payload: OrgAdvancedSettingsUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    # A partial update: a field the client does not send is left as it is, so a Save in one settings group never
    # resets another group's values (email, security and report configuration are saved separately).
    sent = payload.model_fields_set
    if payload.allow_self_signup and "allow_self_signup" in sent and org.sso_only:
        # Self-signup is anonymous and not admin-gated, unlike other native-account creation (create_org_user,
        # an admin-sent invite): handing a native password credential to an sso_only org would create an
        # account that can never log in (NativeAuthBackend rejects native login when every one of a user's
        # orgs is sso_only). See docs/decisions.md.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Self-signup cannot be enabled for an SSO-only organisation."
        )
    if "smtp_host" in sent:
        org.smtp_host = payload.smtp_host
    if "smtp_port" in sent:
        org.smtp_port = payload.smtp_port
    if "smtp_username" in sent:
        org.smtp_username = payload.smtp_username
    if payload.smtp_password:
        # Blank means "leave unchanged" — the field is never returned by GET,
        # so a client re-submitting the form has no value to send back.
        org.smtp_password = payload.smtp_password
    if "smtp_use_tls" in sent:
        org.smtp_use_tls = payload.smtp_use_tls
    if "pat_max_lifetime_days" in sent:
        org.pat_max_lifetime_days = payload.pat_max_lifetime_days
    # Stored output of background custom reports; capped by the platform ceiling when read
    # (`services.report_run_jobs.effective_retention_days`), so a larger value is accepted but not honoured.
    if "report_output_retention_days" in sent:
        org.report_output_retention_days = payload.report_output_retention_days
    if "imported_person_retention_days" in sent:
        org.imported_person_retention_days = payload.imported_person_retention_days
    if "report_file_name" in sent:
        file_name = (payload.report_file_name or "").strip() or None
        if file_name is not None:
            problems = template_problems(file_name, allowed=ORG_FILE_NAME_PLACEHOLDERS, variables=None)
            if problems:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problems[0])
        org.report_file_name = file_name
    if "report_footer_text" in sent:
        org.report_footer_text = (payload.report_footer_text or "").strip() or None
    if payload.report_include_cover_page is not None:
        org.report_include_cover_page = payload.report_include_cover_page
    if payload.report_chapters_per_component is not None:
        org.report_chapters_per_component = payload.report_chapters_per_component
    if "require_2fa" in sent:
        org.require_2fa = payload.require_2fa
    if "allow_self_signup" in sent:
        org.allow_self_signup = payload.allow_self_signup
    if "auto_accept_email_domain" in sent:
        org.auto_accept_email_domain = payload.auto_accept_email_domain.lower() if payload.auto_accept_email_domain else None
    if "external_user_policy" in sent:
        org.external_user_policy = payload.external_user_policy
    # Hierarchical projects (decision 13 in docs/decisions.md): lets an org admin opt back into requiring
    # ORG_ADMIN/PROJECT_CREATOR for all project creation, including children, which turns off
    # routers.projects.create_project's relaxed parent-manage-only path.
    if "allow_relaxed_child_project_creation" in sent:
        org.allow_relaxed_child_project_creation = payload.allow_relaxed_child_project_creation
    # Org-wide force of the traceability-link change-request requirement; see
    # `services.requirements.requires_change_request_for_links` and
    # `Organization.force_require_change_request_for_approved_links`.
    if "force_require_change_request_for_approved_links" in sent:
        org.force_require_change_request_for_approved_links = payload.force_require_change_request_for_approved_links
    # AI approval via MCP (docs/decisions.md): org half of the two-level opt-in gate. The frontend requires
    # an explicit acknowledgement dialog before sending `allow_ai_approvals=true`; this endpoint trusts that
    # (a form-level guardrail, as for the other advanced-settings checkboxes), since the decision is a human's.
    if "allow_ai_approvals" in sent:
        org.allow_ai_approvals = payload.allow_ai_approvals
    if "allow_imported_approval_state" in sent:
        org.allow_imported_approval_state = payload.allow_imported_approval_state
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="advanced_settings_updated",
        actor_id=current_user.id, organization_id=organization_id,
        detail={"fields": sorted(sent)},  # names only, never values (a secret such as the SMTP password)
    )
    db.commit()
    db.refresh(org)
    return OrgAdvancedSettingsOut(
        smtp_host=org.smtp_host, smtp_port=org.smtp_port, smtp_username=org.smtp_username,
        smtp_use_tls=org.smtp_use_tls,
        pat_max_lifetime_days=org.pat_max_lifetime_days, report_output_retention_days=org.report_output_retention_days,
        imported_person_retention_days=org.imported_person_retention_days,
        report_file_name=org.report_file_name, report_footer_text=org.report_footer_text,
        report_include_cover_page=org.report_include_cover_page,
        report_chapters_per_component=org.report_chapters_per_component,
        report_output_default_retention_days=settings.report_output_default_retention_days,
        report_output_max_retention_days=settings.report_output_max_retention_days,
        require_2fa=org.require_2fa,
        allow_self_signup=org.allow_self_signup, auto_accept_email_domain=org.auto_accept_email_domain,
        external_user_policy=org.external_user_policy,
        allow_relaxed_child_project_creation=org.allow_relaxed_child_project_creation,
        force_require_change_request_for_approved_links=org.force_require_change_request_for_approved_links,
        allow_ai_approvals=org.allow_ai_approvals,
        allow_imported_approval_state=org.allow_imported_approval_state,
    )


@router.put("/{organization_id}/code-policy", response_model=OrganizationOut)
def update_code_policy(
    organization_id: UUID, payload: OrgCodePolicyUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Sets how project codes are formed (kind, length, auto/manual) and whether a record
    code always shows its project code. Applies to codes created from now on; existing
    project codes are never rewritten."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    set_policy(org, CodePolicy(**payload.model_dump(exclude={"enforce_code_everywhere"})))
    org.enforce_code_everywhere = payload.enforce_code_everywhere
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="code_policy_updated",
        actor_id=current_user.id, organization_id=organization_id,
        detail={**org.project_code_policy, "enforce_code_everywhere": org.enforce_code_everywhere},
    )
    db.commit()
    db.refresh(org)
    return org


@router.put("/{organization_id}/code", response_model=OrganizationOut)
def update_organization_code(
    organization_id: UUID, payload: OrgCodeUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Sets the organisation's code, which qualifies the codes of records the organisation
    owns (`ACME-PER-001`). Stored record codes are unchanged, but a qualified code written
    down under the old one stops resolving."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    previous = org.code
    org.code = change_organization_code(db, org, payload.code)
    if org.code != previous:
        log_event(
            db, entity_type="organization", entity_id=organization_id, action="code_updated",
            actor_id=current_user.id, organization_id=organization_id, detail={"previous": previous, "code": org.code},
        )
    db.commit()
    db.refresh(org)
    return org


@router.get("/{organization_id}/modules", response_model=list[OrgModuleOut])
def list_org_modules(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Lists every registered module with this organisation's effective
    entitlement/enablement state.

    Modules the server has not made available to this organisation (not
    entitled) are omitted for everyone but a server administrator, who keeps
    the full view (Decided by: User, reversing the earlier greyed-out
    listing): an organisation admin is not offered a switch they cannot use.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    result: list[OrgModuleOut] = []
    for definition in get_module_registry().values():
        entitled = is_module_entitled(db, organization_id, definition.key)
        if not entitled and not current_user.is_server_admin:
            continue
        enabled = is_module_enabled(db, organization_id, definition.key)
        default_project_enabled = resolve_default_project_enabled(db, organization_id, definition.key)
        manifest = get_frontend_manifest(definition.key)
        result.append(
            OrgModuleOut(
                module_key=definition.key, name=definition.name, description=definition.description,
                version=definition.version, implemented=definition.implemented,
                entitled=entitled, enabled=enabled, default_project_enabled=default_project_enabled,
                default_enabled=definition.default_enabled,
                frontend_manifest=ModuleFrontendManifestOut(**vars(manifest)) if manifest else None,
            )
        )
    return result


@router.get("/{organization_id}/enabled-modules", response_model=list[OrgEnabledModuleOut])
def list_org_enabled_modules(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """Lists the modules this organisation is entitled to and has enabled, with the sub-components that are off.

    Readable by every organisation member, unlike `GET .../modules` (administrators only): organisation-level pages
    that people work in (Org Resources) need to know which module sections to offer, and a section for a module the
    organisation cannot use must not be shown (module availability and visibility). It carries keys only: no module
    description, version or manifest and no entitlement detail for a module the organisation does not have.
    """
    if db.get(Organization, organization_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    result: list[OrgEnabledModuleOut] = []
    for definition in get_module_registry().values():
        if not is_module_enabled(db, organization_id, definition.key):
            continue
        disabled = [
            sub.key for sub in definition.sub_components
            if not is_org_module_subcomponent_enabled(db, organization_id, definition.key, sub.key)
        ]
        result.append(OrgEnabledModuleOut(module_key=definition.key, disabled_sub_components=disabled))
    return result


@router.put("/{organization_id}/modules/{module_key}", response_model=OrgModuleOut)
def update_org_module_enablement(
    organization_id: UUID, module_key: str, payload: OrgModuleEnablementUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Sets this organisation's own explicit choices for one module: the hard floor (`enabled`, the org-tier
    switch among modules the organisation is entitled to) and, independently, the default a project of this
    organisation gets absent its own override (`default_project_enabled`).

    404 on an unregistered `module_key`. 403 if the organisation is not entitled to the module: an org admin
    cannot self-enable a non-entitled module, because entitlement is a server-tier lever
    (`PUT /system/orgs/{organization_id}/module-entitlements/{module_key}`) above this endpoint.

    Changing `default_project_enabled` never alters an existing project: projects without their own row are
    frozen at the current value first (`freeze_projects_module_default`).

    `payload.default_project_enabled` of `None` leaves an existing row's value untouched or, on a new row,
    initialises it to `payload.enabled` (a module just turned on starts on-by-default for its projects).
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    if not is_module_entitled(db, organization_id, module_key):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This module is not entitled for this organisation.")

    row = db.scalar(
        select(OrganizationModuleEnablement).where(
            OrganizationModuleEnablement.organization_id == organization_id,
            OrganizationModuleEnablement.module_key == module_key,
        )
    )
    # Copy-before-change: an org default affects only projects created afterwards, so existing projects
    # still reading it live get today's value written in first.
    new_default = (
        payload.default_project_enabled if payload.default_project_enabled is not None
        else payload.enabled if row is None else row.default_project_enabled
    )
    if new_default != resolve_default_project_enabled(db, organization_id, module_key):
        freeze_projects_module_default(db, organization_id, module_key)
    if row is None:
        row = OrganizationModuleEnablement(organization_id=organization_id, module_key=module_key)
        db.add(row)
    row.enabled = payload.enabled
    row.default_project_enabled = new_default
    row.updated_by = current_user.id
    log_event(
        db, entity_type="organization_module", entity_id=f"{organization_id}:{module_key}",
        action="module.enablement_updated", actor_id=current_user.id, organization_id=organization_id,
        detail={
            "module_key": module_key, "enabled": payload.enabled,
            "default_project_enabled": row.default_project_enabled,
        },
    )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    db.commit()
    db.refresh(row)
    manifest = get_frontend_manifest(definition.key)
    return OrgModuleOut(
        module_key=definition.key, name=definition.name, description=definition.description,
        version=definition.version, implemented=definition.implemented,
        entitled=True, enabled=row.enabled, default_project_enabled=row.default_project_enabled,
        default_enabled=definition.default_enabled,
        frontend_manifest=ModuleFrontendManifestOut(**vars(manifest)) if manifest else None,
    )


@router.get("/{organization_id}/modules/{module_key}/use-summary", response_model=ModuleUseOut)
def get_org_module_use(
    organization_id: UUID,
    module_key: str,
    subcomponent_key: str | None = None,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Who actively uses a module, or one of its sub-components, in this organisation, and what keeps it on in some of
    those projects: what the settings page warns with before it is switched off. It carries a count and the names of
    the holds, not the project list, which the project list's module filter gives.

    404 on an unregistered `module_key`, or a `subcomponent_key` the module does not declare.
    """
    if db.get(Organization, organization_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    if subcomponent_key is not None and not any(s.key == subcomponent_key for s in definition.sub_components):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sub-component not found.")
    using = module_use.projects_using(db, organization_id, module_key, subcomponent_key)
    kept_on_by = module_use.kept_on_by(db, organization_id, module_key, using, subcomponent_key)
    return ModuleUseOut(
        project_count=len(using), kept_on_by=kept_on_by,
        kept_on_label=module_use.kept_on_label(module_key) if kept_on_by else None,
    )


@router.get("/{organization_id}/modules/{module_key}/subcomponents", response_model=list[ModuleSubComponentOut])
def list_org_module_subcomponents(
    organization_id: UUID,
    module_key: str,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Lists every sub-component `module_key` declares, with this organisation's effective default state for
    each: the org-tier view an org admin uses to set per-sub-component defaults, one level below
    `list_org_modules`.

    404 on an unregistered `module_key`; a module with no declared `sub_components` returns an empty list.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")

    rows_by_key = {
        row.subcomponent_key: row
        for row in db.scalars(
            select(OrganizationModuleSubComponentDefault).where(
                OrganizationModuleSubComponentDefault.organization_id == organization_id,
                OrganizationModuleSubComponentDefault.module_key == module_key,
            )
        )
    }
    return [
        ModuleSubComponentOut(
            module_key=module_key,
            subcomponent_key=sub.key,
            name=sub.name,
            default_enabled=sub.default_enabled,
            enabled=rows_by_key[sub.key].enabled if sub.key in rows_by_key else sub.default_enabled,
            default_project_enabled=(
                rows_by_key[sub.key].default_project_enabled if sub.key in rows_by_key else sub.default_enabled
            ),
            has_org_override=sub.key in rows_by_key,
            blocked_by=[
                needed.name for needed in unmet_org_subcomponent_requirements(db, organization_id, module_key, sub.key)
            ],
        )
        for sub in definition.sub_components
    ]


@router.put(
    "/{organization_id}/modules/{module_key}/subcomponents/{subcomponent_key}", response_model=ModuleSubComponentOut,
)
def update_org_module_subcomponent_default(
    organization_id: UUID,
    module_key: str,
    subcomponent_key: str,
    payload: ModuleSubComponentDefaultUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Sets this organisation's own levers for one sub-component of `module_key`, the same two as whole
    modules: `enabled` (hard floor, reaches every project; the effective value for org-scoped artefacts) and
    `default_project_enabled` (copied into projects created afterwards; existing projects are frozen at their
    current value via `freeze_projects_subcomponent_default`).

    404 on an unregistered `module_key` or a `subcomponent_key` the module does not declare.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    subcomponent = next((s for s in definition.sub_components if s.key == subcomponent_key), None)
    if subcomponent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sub-component not found.")

    row = db.scalar(
        select(OrganizationModuleSubComponentDefault).where(
            OrganizationModuleSubComponentDefault.organization_id == organization_id,
            OrganizationModuleSubComponentDefault.module_key == module_key,
            OrganizationModuleSubComponentDefault.subcomponent_key == subcomponent_key,
        )
    )
    new_default = (
        payload.default_project_enabled if payload.default_project_enabled is not None
        else payload.enabled if row is None else row.default_project_enabled
    )
    _, current_default = resolve_org_subcomponent_state(db, organization_id, module_key, subcomponent_key)
    if new_default != current_default:
        freeze_projects_subcomponent_default(db, organization_id, module_key, subcomponent_key)
    if row is None:
        row = OrganizationModuleSubComponentDefault(
            organization_id=organization_id, module_key=module_key, subcomponent_key=subcomponent_key,
        )
        db.add(row)
    row.enabled = payload.enabled
    row.default_project_enabled = new_default
    row.updated_by = current_user.id
    log_event(
        db, entity_type="organization_module_subcomponent",
        # `f"{module_key}:{subcomponent_key}"`, without `organization_id` (its own `AuditEvent` column):
        # `AuditEvent.entity_id` is `String(64)` and a UUID (36 chars) plus two keys can overflow it.
        entity_id=f"{module_key}:{subcomponent_key}",
        action="module.subcomponent_default_updated", actor_id=current_user.id, organization_id=organization_id,
        detail={
            "module_key": module_key, "subcomponent_key": subcomponent_key, "enabled": payload.enabled,
            "default_project_enabled": row.default_project_enabled,
        },
    )
    managed_grants.sync_organization(db, organization_id, actor=current_user, by_token=by_token)
    db.commit()
    db.refresh(row)
    return ModuleSubComponentOut(
        module_key=module_key, subcomponent_key=subcomponent_key, name=subcomponent.name,
        default_enabled=subcomponent.default_enabled, enabled=row.enabled,
        default_project_enabled=row.default_project_enabled, has_org_override=True,
        blocked_by=[
            needed.name for needed in unmet_org_subcomponent_requirements(db, organization_id, module_key, subcomponent_key)
        ],
    )


@router.post("/{organization_id}/modules/{module_key}/frame-token", response_model=ModuleFrameTokenOut)
def create_org_module_frame_token(
    organization_id: UUID,
    module_key: str,
    current_user: User = Depends(require_org_module_enabled_dynamic),
) -> ModuleFrameTokenOut:
    """Mints a short-lived Tier B `<ModuleFrame>` token scoped to `(module_key, organization_id, current_user)`.

    Requires `module_key` to be a currently enabled module for this organisation
    (`require_org_module_enabled_dynamic`; 404 otherwise, as a disabled module is indistinguishable from a
    missing one) and a real session or PAT (never another module-frame token). The frontend's Host UI Bridge
    hands the token to the module's sandboxed iframe in place of the caller's session token; see
    `app.security.create_module_frame_token` for what it can and cannot be used for.
    """
    token = create_module_frame_token(
        module_key=module_key, organization_id=str(organization_id), user_id=str(current_user.id)
    )
    return ModuleFrameTokenOut(token=token, expires_in_minutes=15)


@router.post("/{organization_id}/test-email", status_code=status.HTTP_204_NO_CONTENT)
def send_org_test_email(
    organization_id: UUID, payload: TestEmailRequest,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Sends a test email through this organisation's own SMTP relay (`Organization.smtp_*`, set via
    `update_advanced_settings`) rather than the deployment-wide one, so an org admin can confirm the override
    works. It is the only reader of `Organization.smtp_*`; ordinary notification email does not use it (see
    `services/email.py` and docs/decisions.md's "SMTP/SSO organisation settings are a storage-only seam").

    Raises:
        HTTPException: 404 if the organisation doesn't exist; 400 if it has no SMTP host configured; 502 if
            the send fails (surfaced with the underlying error, since confirming deliverability is the
            purpose of this action).
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if not org.smtp_host:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This organisation has no SMTP host configured.")
    if not settings.org_smtp_allow_private_network_targets:
        # The relay is chosen by this organisation's administrator, not the deployment's operator: it must
        # not be able to aim the server's own connection at the platform's network (`services.net_guard`).
        try:
            assert_public_host(org.smtp_host)
        except ValueError as err:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"SMTP host refused: {err}") from err
    to_email = payload.to_email or current_user.email
    branding = resolve_email_branding(db, organization_id=organization_id)
    html_body, text_body = render_email(
        "test_email", branding=branding, source_description=f"{org.name}'s configured SMTP settings",
        cta_url=settings.frontend_base_url,
    )
    inline_images = {"brand_logo": (branding.logo_bytes, branding.logo_content_type)} if branding.logo_bytes else None
    try:
        send_email(
            to_email, f"Test email from {org.name}", text_body, html_body=html_body, inline_images=inline_images,
            smtp_override=SmtpOverride(
                host=org.smtp_host, port=org.smtp_port, username=org.smtp_username,
                password=org.smtp_password, use_tls=org.smtp_use_tls,
            ),
        )
    except Exception as err:  # noqa: BLE001 - surfacing the underlying SMTP failure is the entire point of a test-email action
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Failed to send test email: {err}") from err
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="test_email_sent",
        actor_id=current_user.id, organization_id=organization_id, detail={"to": to_email},
    )
    db.commit()


@router.get("/{organization_id}/sso-config", response_model=OrgSsoConfigOut)
def get_sso_config(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
):
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return OrgSsoConfigOut(
        slug=org.slug, sso_enabled=org.sso_enabled, sso_only=org.sso_only,
        oidc_issuer_url=org.oidc_issuer_url, oidc_client_id=org.oidc_client_id,
        oidc_required_group=org.oidc_required_group,
        oidc_allow_account_creation=org.oidc_allow_account_creation,
    )


@router.put("/{organization_id}/sso-config", response_model=OrgSsoConfigOut, dependencies=[Depends(refuse_personal_access_token)])
def update_sso_config(
    organization_id: UUID, payload: OrgSsoConfigUpdate,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
):
    """Configures an organisation's OIDC SSO login (E-U-01) and its
    slug-resolved branded login page (E-P-03).

    `oidc_client_secret` is encrypted at rest at the application layer
    (`EncryptedString`, SOC 2 hardening pass) — see `models.organization`
    for details.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if payload.slug is not None:
        existing = db.scalar(select(Organization).where(Organization.slug == payload.slug))
        if existing is not None and existing.id != org.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "This slug is already in use.")
        org.slug = payload.slug
    if payload.sso_enabled and not org.slug:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Set a slug before enabling SSO (needed for the login page URL).")
    if payload.sso_only and not payload.sso_enabled:
        # sso_only blocks native login for a user whose every org is sso_only (NativeAuthBackend), so setting
        # it without sso_enabled would lock everyone out.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enable SSO before making it the only sign-in method.")
    if payload.sso_only and org.allow_self_signup:
        # Same mutual-exclusion as update_advanced_settings, enforced from
        # this side too since either endpoint can flip the two flags.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Disable self-signup before making this organisation SSO-only."
        )
    org.sso_enabled = payload.sso_enabled
    org.sso_only = payload.sso_only
    org.oidc_issuer_url = payload.oidc_issuer_url
    org.oidc_client_id = payload.oidc_client_id
    if payload.oidc_client_secret:
        # Blank means "leave unchanged" — same pattern as smtp_password above.
        org.oidc_client_secret = payload.oidc_client_secret
    org.oidc_required_group = payload.oidc_required_group
    org.oidc_allow_account_creation = payload.oidc_allow_account_creation
    log_event(db, entity_type="organization", entity_id=organization_id, action="sso_config_updated",
              actor_id=current_user.id, organization_id=organization_id)
    db.commit()
    db.refresh(org)
    return OrgSsoConfigOut(
        slug=org.slug, sso_enabled=org.sso_enabled, sso_only=org.sso_only,
        oidc_issuer_url=org.oidc_issuer_url, oidc_client_id=org.oidc_client_id,
        oidc_required_group=org.oidc_required_group,
        oidc_allow_account_creation=org.oidc_allow_account_creation,
    )


@router.get("/{organization_id}/scim-token", response_model=ScimTokenStatusOut)
def get_scim_token_status(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Whether SCIM 2.0 provisioning (`routers/scim.py`) is enabled for
    this org, and its current token's non-secret prefix — never the token
    itself, which is only ever shown once, at (re)generation."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return ScimTokenStatusOut(enabled=org.scim_token_hash is not None, token_prefix=org.scim_token_prefix)


@router.post("/{organization_id}/scim-token", response_model=ScimTokenCreatedOut, dependencies=[Depends(refuse_personal_access_token)])
def regenerate_scim_token(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """(Re)generates this org's SCIM bearer token — immediately invalidates
    any previous one (a single active token per org, same as this codebase's
    Personal Access Tokens are per-user-per-token rather than allowing
    silent parallel validity). The raw secret is returned exactly once."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    raw_token, token_hash, token_prefix = generate_scim_token()
    org.scim_token_hash = token_hash
    org.scim_token_prefix = token_prefix
    log_event(db, entity_type="organization", entity_id=organization_id, action="scim_token_regenerated",
              actor_id=current_user.id, organization_id=organization_id)
    db.commit()
    return ScimTokenCreatedOut(token=raw_token, token_prefix=token_prefix)


@router.delete("/{organization_id}/scim-token", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(refuse_personal_access_token)])
def revoke_scim_token(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Disables SCIM provisioning for this org by clearing its token —
    every subsequent SCIM request against this org 401s immediately."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    org.scim_token_hash = None
    org.scim_token_prefix = None
    log_event(db, entity_type="organization", entity_id=organization_id, action="scim_token_revoked",
              actor_id=current_user.id, organization_id=organization_id)
    db.commit()

