"""
Module: routers.orgs.core

Organisation lifecycle: creation, import/export/merge of an organisation's full bundle, the server-admin
self-join escalation, disable/enable/delete, listing/getting/renaming and the overview-stats/projects-summary
read endpoints. Also holds the shared `_now()` helper (used by `disable_organization`/`enable_organization`
and `routers.orgs.membership.deactivate_org_user`).
"""

from __future__ import annotations

import json
from datetime import UTC
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.enums import OrgRole, ServerRole
from app.models.organization import Organization, UserOrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_org_creation_choices, run_on_org_created_hooks
from app.schemas.names import name_of
from app.schemas.org import (
    MergeConflictOut,
    OrganizationCreate,
    OrganizationDeleteConfirm,
    OrganizationOut,
    OrganizationRename,
    OrgCreationChoiceOut,
    OrgImportResult,
    OrgMergePreviewResult,
    OrgMergeResult,
    OrgOverviewStatsOut,
    OrgProjectSummaryOut,
)
from app.services import export_jobs, heavy_work, imported_people
from app.services.audit import log_event
from app.services.bundle_common import bundle_size, iter_bundle_file
from app.services.custom_role_presets import seed_custom_role_presets
from app.services.definitions import seed_link_types, seed_project_statuses
from app.services.end_reasons import seed_org_reasons
from app.services.org_deletion import delete_organization_cascade
from app.services.org_export import detect_merge_conflicts, import_org_bundle, merge_org_bundle
from app.services.org_overview_stats import org_overview_stats
from app.services.rbac import (
    check_pat_scope,
    get_effective_org_roles,
    get_granted_server_roles,
    require_org_role,
    require_server_admin,
    require_server_role,
    server_role_used,
)
from app.services.report_starters import add_starter_layouts
from app.services.stage_workflows import seed_stage_workflow

router = APIRouter(tags=["organizations-core"])


def _now():
    """Returns the current UTC time."""
    from datetime import datetime

    return datetime.now(UTC)


@router.get("/creation-choices", response_model=list[OrgCreationChoiceOut])
def list_org_creation_choices(
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_MANAGER)),
):
    """Lists every registered module's optional org-creation seeding
    choices (`ModuleDefinition.org_creation_choices`, e.g. Decision
    Management's ADR template packs) for the org-creation form to render
    generically — this core router never imports a specific module's own
    choice list. Platform subscription manager (or server administrator),
    matching `POST /orgs`."""
    return get_org_creation_choices()


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_MANAGER)),
    db: Session = Depends(get_db),
):
    """Creates a new organisation. Platform subscription manager or server
    administrator (I-M-05); the audit event names the role used."""
    org = Organization(name=payload.name)
    db.add(org)
    db.flush()
    seed_project_statuses(db, org.id)
    seed_link_types(db, org.id)
    seed_stage_workflow(db, org.id)
    seed_custom_role_presets(db, org.id)
    seed_org_reasons(db, org.id)
    # Generic module-contributed org-creation seeding (e.g. Compliance's `seed_compliance_action_types`, or a
    # module's opt-in `org_creation_choices` such as Decision Management's ADR template packs); this core
    # router never imports a specific module (see `ModuleDefinition.on_org_created` for why it runs at
    # creation time). `module_choice_keys` of `None` falls back to every module's `default_selected` choice
    # (`run_on_org_created_hooks`).
    selected_keys = None if payload.module_choice_keys is None else frozenset(payload.module_choice_keys)
    run_on_org_created_hooks(db, org.id, selected_keys)
    add_starter_layouts(db, org.id, actor_id=None)
    log_event(
        db, entity_type="organization", entity_id=org.id, action="created", actor_id=current_user.id, organization_id=org.id,
        detail={"role_used": server_role_used(db, current_user, ServerRole.SUBSCRIPTION_MANAGER)},
    )
    db.commit()
    db.refresh(org)
    return org


@router.post("/import", response_model=OrgImportResult, status_code=status.HTTP_201_CREATED)
def import_organization(
    name: Annotated[Annotated[str, name_of(Organization.name)] | None, Form()] = None, file: UploadFile = File(...), skip_files: bool = Form(False),
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_MANAGER)),
    db: Session = Depends(get_db),
):
    """Creates a brand-new organisation from an uploaded organisation export bundle (`GET
    /{organization_id}/export`; see `services.org_export` for the bundle contents and what is excluded:
    secrets are never included and SSO is left disabled after import).

    Platform subscription manager or server administrator, as plain organisation creation (`POST /orgs`).

    The bundle's files are imported whenever they can be stored. While uploads are disabled the call is refused
    (403 `uploads_disabled`, with the file count and size) unless `skip_files` is set, which imports without them.
    """
    zip_bytes = file.file.read()
    org, warnings = import_org_bundle(
        db, name=name, zip_bytes=zip_bytes, current_user=current_user, skip_files=skip_files,
    )
    return OrgImportResult(organization=OrganizationOut.model_validate(org), warnings=warnings)


@router.get("/{organization_id}/export")
def export_organization(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
):
    """Exports this organisation's settings, membership, report templates and every project's
    structure/history as a self-describing zip bundle (see `services.org_export`), re-importable via
    `POST /orgs/import` for backup, offboarding or migration to another deployment.

    `require_org_role(ORG_ADMIN)` with no server-admin bypass (I-M-05: org-scoped content is not accessible
    just by being server admin); an operator backing up an organisation they do not belong to first uses
    `POST /{organization_id}/join-as-admin`.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")
    heavy_work.begin(organization_id, "export")
    bundle = export_jobs.build_organization(db, org, current_user)
    export_jobs.audit_download(db, current_user, org.id, None, bundle_size(bundle))
    return StreamingResponse(
        iter_bundle_file(bundle), media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{export_jobs.file_stem(org.name, "organization")}.zip"',
            "Content-Length": str(bundle_size(bundle)),
        },
    )


@router.post("/{organization_id}/import/preview", response_model=OrgMergePreviewResult)
def preview_organization_merge(
    organization_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
):
    """Previews merging an uploaded organisation export bundle into this existing organisation, the first
    step of `POST .../import/merge` (`services.org_export.merge_org_bundle` describes how it differs from
    `POST /orgs/import`, which creates a new organisation). Reports every project and report template in
    the bundle that collides by name with one this organisation has, writing nothing; an empty list means the
    bundle can be merged with no resolutions.

    `require_org_role(ORG_ADMIN)` as `export_organization`, with no server-admin bypass (I-M-05): merging into
    live organisation data is org-scoped content access the carve-out does not extend to.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    heavy_work.begin(organization_id, "import")
    zip_bytes = file.file.read()
    conflicts = detect_merge_conflicts(db, org, zip_bytes)
    return OrgMergePreviewResult(conflicts=[MergeConflictOut(**c) for c in conflicts])


@router.post("/{organization_id}/import/merge", response_model=OrgMergeResult)
def merge_organization_bundle(
    organization_id: UUID, file: UploadFile = File(...), resolutions: str = Form("{}"), skip_files: bool = Form(False),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
):
    """Merges an uploaded organisation export bundle's users, groups, projects and report templates into this
    existing organisation (see `services.org_export.merge_org_bundle` for what is and is not touched).
    `resolutions` is a JSON object mapping each conflict `POST .../import/preview` reported to how it is
    handled (see `detect_merge_conflicts` and `merge_org_bundle` for the id/value shapes).

    Same `ORG_ADMIN`-only, no-server-admin-bypass authorisation as `preview_organization_merge`. Files follow
    the rule of `POST /import` (`skip_files`).
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    try:
        parsed_resolutions = json.loads(resolutions)
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "resolutions must be a JSON object.") from None
    if not isinstance(parsed_resolutions, dict) or not all(isinstance(v, str) for v in parsed_resolutions.values()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "resolutions must be a JSON object mapping conflict ids to string values.")
    heavy_work.begin(organization_id, "import")
    zip_bytes = file.file.read()
    warnings, summary = merge_org_bundle(
        db, target_org=org, zip_bytes=zip_bytes, resolutions=parsed_resolutions, current_user=current_user,
        skip_files=skip_files,
    )
    return OrgMergeResult(warnings=warnings, **summary)


@router.post("/{organization_id}/join-as-admin", status_code=status.HTTP_204_NO_CONTENT)
def join_organization_as_admin(
    organization_id: UUID,
    current_user: User = Depends(require_server_admin),
    db: Session = Depends(get_db),
):
    """Lets a server admin grant themselves `org_admin` in an organisation they do not belong to (I-M-05's
    carve-out, a repeatable in-app action; see `server_admin_create_org` and `services/bootstrap.py`).

    Needed for self-hosting where the server admin is the only operator and uses their own organisation;
    `assign_org_role` cannot help because it requires the caller to already be an org admin of the target.

    Deliberately narrow: self-targeting only and always the `ORG_ADMIN` role, not a general "server admin
    can grant any role to any user in any organisation" capability, which would broaden I-M-05's carve-out.

    Raises:
        HTTPException: 404 if the organisation doesn't exist; 400 if the caller is already an admin of it.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    existing = db.scalar(
        select(UserOrgRole).where(
            UserOrgRole.user_id == current_user.id,
            UserOrgRole.organization_id == organization_id,
            UserOrgRole.role == OrgRole.ORG_ADMIN,
        )
    )
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You are already an admin of this organisation.")
    db.add(UserOrgRole(user_id=current_user.id, organization_id=organization_id, role=OrgRole.ORG_ADMIN))
    log_event(
        db,
        entity_type="user_org_role",
        entity_id=current_user.id,
        action="granted",
        actor_id=current_user.id,
        organization_id=organization_id,
        detail={"role": OrgRole.ORG_ADMIN.value, "self_granted_by_server_admin": True},
    )
    db.commit()


@router.post("/{organization_id}/disable", response_model=OrganizationOut)
def disable_organization(
    organization_id: UUID,
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_MANAGER)),
    db: Session = Depends(get_db),
):
    """Suspends an organisation (e.g. non-payment): every org/project-scoped
    request against it is rejected (`services.rbac._require_org_active`),
    for every user including this org's own admins, until re-enabled. No
    data is touched or removed — the reversible alternative to
    `delete_organization` below. Platform subscription manager or server
    administrator; this is tenancy management, not organisation content
    access (I-M-05).
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if not org.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This organisation is already disabled.")
    org.is_active = False
    org.disabled_at = _now()
    org.disabled_by = current_user.id
    log_event(
        db, entity_type="organization", entity_id=org.id, action="disabled", actor_id=current_user.id, organization_id=org.id,
        detail={"role_used": server_role_used(db, current_user, ServerRole.SUBSCRIPTION_MANAGER)},
    )
    db.commit()
    db.refresh(org)
    return org


@router.post("/{organization_id}/enable", response_model=OrganizationOut)
def enable_organization(
    organization_id: UUID,
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_MANAGER)),
    db: Session = Depends(get_db),
):
    """Reverses `disable_organization`, restoring normal access immediately."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if org.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This organisation is not disabled.")
    org.is_active = True
    org.disabled_at = None
    org.disabled_by = None
    log_event(
        db, entity_type="organization", entity_id=org.id, action="enabled", actor_id=current_user.id, organization_id=org.id,
        detail={"role_used": server_role_used(db, current_user, ServerRole.SUBSCRIPTION_MANAGER)},
    )
    db.commit()
    db.refresh(org)
    return org


@router.delete("/{organization_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_organization(
    organization_id: UUID,
    payload: OrganizationDeleteConfirm,
    current_user: User = Depends(require_server_role(ServerRole.SUBSCRIPTION_REMOVAL_AUTHORITY)),
    db: Session = Depends(get_db),
):
    """Permanently deletes an organisation and everything it owns: every project, requirement (with version
    history), change request, group, report template, custom field definition, uploaded file (removed from
    storage, not just its database row) and any Personal access token's reach into this org. Irreversible,
    unlike `disable_organization`. Subscription removal authority or server administrator (I-M-05: tenancy
    management, not organisation content access); a Platform subscription manager is refused.

    Requires `payload.confirm_name` to exactly match the organisation's name (type-the-name confirmation),
    so a stray click is never enough.

    The organisation's imported people are deleted, or renamed "Former person" where a retained record still names one.

    Members lose their role in this org (and become orphaned if it was their only one) but are never deleted:
    only what the organisation owns is removed. The audit trail survives: matching `AuditEvent` rows lose
    their `organization_id` link (`ondelete="SET NULL"`) but are kept, including this deletion's own entry.

    Raises:
        HTTPException: 404 if the organisation doesn't exist; 400 if `confirm_name` doesn't match.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    if payload.confirm_name != org.name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Confirmation name does not match this organisation's name.")

    name = org.name
    stand_ins = delete_organization_cascade(db, organization_id)
    db.delete(org)
    db.flush()
    removed, anonymised = imported_people.dispose_of_released(db, stand_ins)
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="deleted",
        actor_id=current_user.id,
        detail={
            "name": name,
            "role_used": server_role_used(db, current_user, ServerRole.SUBSCRIPTION_REMOVAL_AUTHORITY),
            **({"imported_people_removed": removed, "imported_people_anonymised": anonymised} if stand_ins else {}),
        },
    )
    db.commit()


# Server-tier roles that read the organisation directory (names, state, logo
# only). Both subscription roles need it to find the target of their action.
_DIRECTORY_ROLES = frozenset({ServerRole.SUBSCRIPTION_MANAGER, ServerRole.SUBSCRIPTION_REMOVAL_AUTHORITY})


def _sees_every_organization(db: Session, user: User) -> bool:
    """Whether `user` may read every organisation's thin directory record.

    True for a server administrator and for a holder of either subscription
    role; the record carries no tenant content (see `list_organizations`).

    Args:
        db: Database session.
        user: The caller.

    Returns:
        True when the whole directory is visible to the caller.
    """
    return user.is_server_admin or bool(get_granted_server_roles(db, user) & _DIRECTORY_ROLES)


@router.get("", response_model=list[OrganizationOut])
def list_organizations(
    mine: bool = False, current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Lists organisations. Server admins see all; other users see only orgs they belong to.

    This server-admin bypass is deliberate (unlike other org-scoped endpoints, see I-M-05 in rbac.py):
    `OrganizationOut` is thin directory metadata (id/name/logo/created_at), not data within the
    organisation, and the server admin must see an organisation exists to create its initial user.

    `mine=true` opts out of the bypass and returns only the caller's own memberships, for callers needing
    "organisations I can act within" (the project list's org filter and "new project" picker), where the
    server-wide directory would let a server admin pick an organisation they hold no role in.
    """
    allowed_orgs = db.info.get("pat_allowed_org_ids")  # a Personal access token lists only its own organisations
    if not mine and _sees_every_organization(db, current_user):
        everything = select(Organization).order_by(Organization.name)
        if allowed_orgs is not None:
            everything = everything.where(Organization.id.in_(allowed_orgs))
        return db.scalars(everything).all()
    org_ids = db.scalars(
        select(UserOrgRole.organization_id).where(UserOrgRole.user_id == current_user.id)  # query-order-ok: only filters the list below
    ).all()
    if allowed_orgs is not None:
        org_ids = [o for o in org_ids if o in allowed_orgs]
    if not org_ids:
        return []
    return db.scalars(
        select(Organization).where(Organization.id.in_(org_ids)).order_by(Organization.name)
    ).all()


@router.get("/{organization_id}", response_model=OrganizationOut)
def get_organization(
    organization_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_pat_scope(request, organization_id)
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")
    if not _sees_every_organization(db, current_user) and not get_effective_org_roles(
        db, current_user.id, organization_id
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this organisation.")
    return org


@router.put("/{organization_id}/name", response_model=OrganizationOut)
def rename_organization(
    organization_id: UUID, payload: OrganizationRename,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Renames an organisation (C-U-01: "Organisational Admins can manage
    properties of the organisation"). Org-admin only, no server-admin
    bypass — same I-M-05 scoping as every other org-property endpoint
    (`update_org_branding`, `update_advanced_settings`, ...); a server admin
    who needs to rename an org they don't belong to uses the existing
    `POST /{organization_id}/join-as-admin` self-service escalation first.
    """
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    old_name = org.name
    org.name = payload.name
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="renamed",
        actor_id=current_user.id, organization_id=organization_id,
        detail={"old_name": old_name, "new_name": org.name},
    )
    db.commit()
    db.refresh(org)
    return org


@router.get("/{organization_id}/overview-stats", response_model=OrgOverviewStatsOut)
def get_org_overview_stats(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
):
    """The "Organisation Overview" page's stats header: project count, requirement count, org member count
    and total uploaded file size.

    Gated as `list_org_users` is (`ORG_ADMIN`/`PROJECT_CREATOR`/`MEMBER`, any real role in this org) rather
    than `require_org_admin_or_server_admin`: I-M-05 says the server admin role does not give access to data
    within organisations, so a server admin with no genuine role here gets 403. `is_full_org_total` applies
    only after that gate.

    An org admin, or a server admin who holds some role in this org, sees the real unfiltered totals (see
    docs/decisions.md's "Compliance module, human review follow-ups" entry); everyone else sees counts
    scoped to `_accessible_project_ids` (the visibility `GET /projects` uses). Member count is never scoped:
    `list_org_users` already lets any caller who reaches this endpoint see the full member directory.

    Project and requirement counts cover active items only (archived projects and requirements are excluded),
    matching the lists these figures summarise, which hide archived items by default. Total file size still
    includes archived projects' files, which still occupy storage.
    """
    return org_overview_stats(db, current_user, organization_id)


@router.get("/{organization_id}/projects", response_model=list[OrgProjectSummaryOut])
def list_org_projects(
    organization_id: UUID,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
):
    """Lists every project in this organisation, regardless of whether the
    calling org admin holds a role in it (unlike `GET /projects`, which
    only ever returns projects the caller has a genuine role in). Exists so
    an org admin can find and manage the users/roles on a project they
    otherwise can't open — see `require_project_view_or_manage` — without
    granting general content access as a side effect of just being able to
    see that the project exists.
    """
    return db.scalars(select(Project).where(Project.organization_id == organization_id).order_by(Project.name, Project.id)).all()

