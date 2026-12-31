"""
Module: routers.projects.core

Core project CRUD (create/import/list/tree/get/patch), favouriting, project-scoped file listing, export,
terminology, the changes-over-time timeline and overview metrics (U-P-05), plus `_accessible_project_ids`,
the shared project-visibility computation every other `routers.projects` module (and `routers.orgs`'s
overview-stats endpoint) builds on.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, used_personal_access_token
from app.models.enums import (
    OrgRole,
    ProjectRole,
    ProjectRoleInheritanceMode,
    ProjectVisibility,
    StagePhaseKind,
)
from app.models.organization import Organization
from app.models.project import (
    FavoriteProject,
    Project,
    ProjectGroup,
    ProjectGroupRole,
    ProjectStage,
    UserProjectRole,
)
from app.models.project_status import ProjectStatusDefinition
from app.models.requirement import Requirement
from app.models.user import User
from app.modules.registry import (
    get_module_registry,
    is_module_enabled,
    is_org_module_subcomponent_enabled,
    memoize_module_state,
    prefetch_project_module_state,
    run_on_project_created_hooks,
    snapshot_project_module_state,
)
from app.schemas.changes import ChangeEntryOut
from app.schemas.file import FileSortKey, ProjectFileOut, ProjectFileSearchIn, ProjectFileUploaderOut
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut
from app.schemas.project import (
    ImportedPersonOut,
    ModuleFilterOptionOut,
    ProjectAncestorOut,
    ProjectCreate,
    ProjectCreationModulesOut,
    ProjectCreationModulesRequest,
    ProjectImportPreview,
    ProjectImportResult,
    ProjectListItemOut,
    ProjectMetricsOut,
    ProjectMyRolesOut,
    ProjectOut,
    ProjectTreeNodeOut,
    ProjectUpdate,
    RecordTypeCountOut,
    StageProgressOut,
    TerminologyUpdate,
    UnjoinedProjectListItemOut,
)
from app.services import configuration_enforcement, export_jobs, group_membership, heavy_work, managed_grants, module_switches, module_use
from app.services import tags as tag_service
from app.services import terminology as terminology_service
from app.services.activity_kinds import entity_groups
from app.services.audit import log_event
from app.services.bundle_common import bundle_size, iter_bundle_file
from app.services.changes import ChangeFilter, build_filter, get_project_changes_page, history_entity_types, named_actors
from app.services.changes_export import MAX_DOCUMENT_ROWS, MAX_EXPORT_ROWS, audit_history_export, build_history_result, history_csv
from app.services.codes import assign_project_code, change_project_code, project_code_locked_for
from app.services.definitions import get_default_project_status_id, seed_action_types
from app.services.downloads import file_response, filename_safe
from app.services.group_audit import GroupSource
from app.services.group_membership import Member
from app.services.imported_people import PeopleChoices
from app.services.lookups import project_or_404
from app.services.org_membership import assert_account_active
from app.services.project_access import accessible_project_ids as _accessible_project_ids
from app.services.project_access import administered_org_ids
from app.services.project_counts import project_counts, project_stage_progress
from app.services.project_export import import_project_bundle, preview_project_people
from app.services.project_files import FileFilters, project_file_rows, project_uploaders, row_identity, sorted_file_rows
from app.services.project_hierarchy import build_project_tree, would_create_project_cycle
from app.services.project_module_listing import creation_modules
from app.services.project_scope import ProjectScope
from app.services.rbac import (
    can_manage_project_settings,
    check_pat_scope,
    get_effective_org_roles,
    get_effective_project_managers,
    get_effective_project_roles,
    is_org_admin,
    lock_project_for_update,
    memoize_user_lookups,
    prefetch_project_roles,
    require_project_manage,
    require_project_view,
    require_project_view_or_manage,
)
from app.services.record_counts import count_records_by_type
from app.services.report_document import resolve_branding
from app.services.report_framework import DOCUMENT_FORMATS, ReportFormat, render_result
from app.services.requirement_state import live_requirement
from app.services.stage_workflows import new_stage, phase_index
from app.services.template_guard import ensure_may_publish_template
from app.services.templates import clone_project

router = APIRouter(tags=["projects-core"])

def _project_out_with_redacted_parent(db: Session, current_user: User, project: Project) -> ProjectOut:
    """Builds a `ProjectOut` with `parent_project_id`/`parent_project_name` redacted unless the caller has
    effective view access to the parent or manages `project` itself: the visibility-boundary rule
    `list_projects` applies to `ProjectListItemOut`, extended to every endpoint returning a single `Project`
    (`GET/PATCH/POST .../archive/.../unarchive/.../terminology`). Without it, `GET /{project_id}` (gated by
    `require_project_view`) would reveal a hidden parent's identity to any viewer.

    The manager exemption exists because `ProjectAdminPage.tsx`'s settings form assumes a project's manager
    sees the true parent (docs/decisions.md's "Hierarchical projects" entry). A manager with no view access
    to the parent would otherwise see `parent_project_id: null` and, as `saveSettings()` resends
    `parent_project_id` on every save, silently detach the project on the next unrelated save. A manager can
    already detach or reparent via this endpoint, so showing them the true value is not a new disclosure.
    """
    out = ProjectOut.model_validate(project)
    out.code_change_locked = project_code_locked_for(db, project, current_user.id)
    if project.parent_project_id is None:
        return out
    if can_manage_project_settings(db, current_user, project) or project.parent_project_id in _accessible_project_ids(
        db, current_user.id
    ):
        parent = db.get(Project, project.parent_project_id)
        out.parent_project_name = parent.name if parent is not None else None
        return out
    out.parent_project_id = None
    return out


def _ensure_project_has_a_manager(db: Session, project: Project, fallback_user_id: UUID) -> None:
    """C-U-08 fallback: guarantees `project` has at least one effective manager, granting `fallback_user_id`
    one if it doesn't.

    Shared by both of `create_project`'s branches. Prefers adding `fallback_user_id` to an existing
    manager-role `ProjectGroup` on `project` (possible only after a template clone copied a user-created
    manager-role group; a from-scratch project has no groups, so it falls through to the direct grant);
    otherwise grants a direct `PROJECT_MANAGER` `UserProjectRole`, as `import_project_bundle`
    (`services.project_export`) guarantees for its importer.
    """
    if get_effective_project_managers(db, project.id):
        return
    fallback_group = db.scalar(
        select(ProjectGroup)
        .join(ProjectGroupRole, ProjectGroupRole.project_group_id == ProjectGroup.id)
        .where(ProjectGroup.project_id == project.id, ProjectGroupRole.role == ProjectRole.PROJECT_MANAGER)
    )
    if fallback_group is not None:
        group_membership.add_member(
            db, fallback_group, Member("user", fallback_user_id), actor_id=fallback_user_id, source=GroupSource.SYSTEM,
        )
    else:
        db.add(UserProjectRole(user_id=fallback_user_id, project_id=project.id, role=ProjectRole.PROJECT_MANAGER))


def _require_user_in_org(db: Session, user_id: UUID, organization_id: UUID) -> None:
    """C-U-02: "All Project users, must be an organisation user." Raises 400
    if `user_id` holds no role at all in `organization_id`, so a project
    manager can't grant project-level access to someone outside the
    organisation. Shared by `routers.projects.groups` and `.roles`.
    """
    if not get_effective_org_roles(db, user_id, organization_id):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "The user must be a member of this project's organisation first."
        )
    assert_account_active(db, user_id)


def _creation_template(
    db: Session, current_user: User, org: Organization, template_project_id: UUID | None, use_template: bool,
) -> Project | None:
    """The template project a new project is copied from, or `None` for a blank one.

    An explicit `template_project_id` wins; with none, `use_template` falls back to the organisation's default template
    (C-E-04) and `False` creates a blank project even when a default exists.

    Args:
        db: An active database session.
        current_user: The creator.
        org: The organisation the project is created in.
        template_project_id: The template the caller chose, if any.
        use_template: Whether the organisation's default applies when none was chosen.

    Raises:
        HTTPException: 400 when the chosen project is not a template of this organisation; 403 when the caller cannot view
            it (the organisation's default template is exempt: an administrator chose it for every creator).
    """
    if template_project_id is None and use_template:
        template_project_id = org.default_template_project_id
    if template_project_id is None:
        return None
    template = db.get(Project, template_project_id)
    if template is None or template.organization_id != org.id or not template.is_template:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "template_project_id must be a template project in this organisation.")
    # A template is used by reading it, so the caller must be able to: a hidden template is not usable by
    # guessing its id. The organisation's default template is the exception: an organisation administrator
    # chose it to be the starting point for every new project, so its creators may use it without access.
    is_org_default = template.id == org.default_template_project_id  # an administrator's deliberate offer to creators
    if not is_org_default and not get_effective_project_roles(db, current_user.id, template.id) and not can_manage_project_settings(
        db, current_user, template,
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You cannot view that template project. Choose another template, or choose none to create a blank project.",
        )
    return template


@router.post("/creation-modules", response_model=ProjectCreationModulesOut)
def preview_creation_modules(
    payload: ProjectCreationModulesRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectCreationModulesOut:
    """The Modules step of New project: every module the organisation has on, as the new project would start (the template's
    switches, else the organisation's defaults), with what keeps a module on, what asks for it and whether the creator may
    choose. Writes nothing. Same authorisation as `POST /projects`; registered before `GET /{project_id}`.
    """
    check_pat_scope(request, payload.organization_id)
    org = db.get(Organization, payload.organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    has_org_level_create_rights = bool(get_effective_org_roles(db, current_user.id, org.id) & {OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR})
    parent: Project | None = None
    if payload.parent_project_id is not None:
        parent = db.get(Project, payload.parent_project_id)
        if parent is None or parent.organization_id != org.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "parent_project_id must be a project in this organisation.")
        if not can_manage_project_settings(db, current_user, parent):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You must manage the parent project to create a child under it.")
    if not has_org_level_create_rights and (parent is None or not org.allow_relaxed_child_project_creation):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only org admins or project creators may create projects.")
    template = _creation_template(db, current_user, org, payload.template_project_id, payload.use_template)
    with memoize_module_state():
        return creation_modules(db, current_user, org, template, payload.parent_project_id)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Creates a project within an organisation.

    Two authorisation paths (decision 11 in docs/decisions.md's hierarchical-projects entry):
      1. Org-level (C-U-01: project_creator/org_admin), with or without `parent_project_id`.
      2. Relaxed, parent-scoped: the caller lacks an org-level role but `parent_project_id` is set, they
         manage that exact parent (`can_manage_project_settings`) and the organisation has not turned this
         path off (`Organization.allow_relaxed_child_project_creation`, default on). It lets an ordinary
         project manager use "Add sub-project"; the project is marked `parent_required=True` (see
         `Project.parent_required` and `update_project`).
    Either path: if `parent_project_id` is set, the caller must also manage the target parent, so attaching
    is authorised by both sides, unlike detaching (decision 12).

    On creation the creator is granted a direct `PROJECT_MANAGER` `UserProjectRole` (C-U-10), unless a
    template project is used (C-E-05): groups, members and direct role grants are then copied from the
    template via `clone_project`. If that leaves no manager, the creator is added as a fallback (the
    `get_effective_project_managers`-then-`UserProjectRole` path both branches share), so C-U-08 (every
    project has a manager) holds. This is unconditional regardless of `parent_project_id` or
    `role_inheritance_mode`: a new project always has its own direct, accountable manager.

    `organization_id` is in the request body (the project does not exist yet to have a path segment), so
    `require_org_role`'s and `require_project_*`'s PAT-scope check does not cover it and is enforced
    explicitly here.
    """
    check_pat_scope(request, payload.organization_id)
    org = db.get(Organization, payload.organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")

    org_roles = get_effective_org_roles(db, current_user.id, payload.organization_id)
    has_org_level_create_rights = bool(org_roles & {OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR})

    parent_project: Project | None = None
    if payload.parent_project_id is not None:
        parent_project = db.get(Project, payload.parent_project_id)
        if parent_project is None or parent_project.organization_id != payload.organization_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "parent_project_id must be a project in this organisation.")
        if not can_manage_project_settings(db, current_user, parent_project):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You must manage the parent project to create a child under it.")
        if not parent_project.can_be_parent:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This project has not been made eligible to be a parent — enable "
                "\"Allow this project to be a parent\" on it first.",
            )

    parent_required = False
    if not has_org_level_create_rights:
        if parent_project is None or not org.allow_relaxed_child_project_creation:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only org admins or project creators may create projects.")
        parent_required = True

    template = _creation_template(db, current_user, org, payload.template_project_id, payload.use_template)
    template_project_id = template.id if template is not None else None

    project_code = assign_project_code(db, payload.organization_id, payload.name, payload.code)

    if template is not None:
        project = clone_project(
            db, template, name=payload.name, summary=payload.summary, creator=current_user,
            parent_project_id=payload.parent_project_id, code=project_code, report_name=payload.report_name,
            skip_files=payload.skip_files,
        )
        db.flush()
        _ensure_project_has_a_manager(db, project, current_user.id)
    else:
        project = Project(
            organization_id=payload.organization_id, name=payload.name, summary=payload.summary, code=project_code,
            report_name=payload.report_name, status_id=get_default_project_status_id(db, payload.organization_id),
            parent_project_id=payload.parent_project_id,
        )
        db.add(project)
        db.flush()

        new_stage(db, project, "Scoping", 0, is_current=True)

        # C-U-10: the creator becomes the initial manager via a direct grant (no group is auto-created,
        # docs/decisions.md). The project has no groups yet, so `_ensure_project_has_a_manager`'s
        # "existing manager-role group" branch is unreachable and it takes the direct-grant path, the same
        # fallback the template-clone branch uses.
        _ensure_project_has_a_manager(db, project, current_user.id)

        # Default action types (Review, Test) are seeded for a manually created project. A template-cloned
        # project copies the template's action types (`clone_project`), as its custom field definitions, so an
        # admin's customisations carry over. A project created with a parent is skipped: it starts with none
        # of its own and falls back to the nearest ancestor's
        # (`services.project_hierarchy.resolve_effective_action_types`), independent of the RBAC inheritance settings.
        if payload.parent_project_id is None:
            seed_action_types(db, project.id)

    # Copy the org's current module/sub-component defaults into the new project (blank or template-cloned),
    # so a later change to an org default never flips this project.
    snapshot_project_module_state(db, project.id, project.organization_id)
    if payload.modules:
        db.flush()
        if not can_manage_project_settings(db, current_user, project):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot change the modules of this project.")
        module_switches.apply_creation_choices(db, project, payload.modules, actor_id=current_user.id)

    ensure_may_publish_template(
        db, current_user, payload.organization_id, is_template=payload.is_template, visibility=payload.visibility,
        already_published=False,
    )
    if payload.terminology:
        project.terminology = payload.terminology
    if payload.is_template:
        project.is_template = True
    # Always explicit, never inherited from a cloned template — see
    # ProjectCreate.visibility's docstring.
    project.visibility = payload.visibility
    project.role_inheritance_mode = payload.role_inheritance_mode
    project.role_inheritance_filter_role = payload.role_inheritance_filter_role
    project.parent_required = parent_required
    project.can_be_parent = payload.can_be_parent

    log_event(
        db, entity_type="project", entity_id=project.id, action="created", actor_id=current_user.id,
        organization_id=payload.organization_id, project_id=project.id,
        detail={"template_project_id": str(template_project_id)} if template_project_id else None,
    )
    # Generic module-contributed project-creation reaction (e.g. Compliance's reconciliation of
    # `applies_to_all_projects` standards); this core router never imports a specific module (see
    # `ModuleDefinition.on_project_created` for why it runs at creation time).
    run_on_project_created_hooks(db, project, current_user.id)

    if payload.parent_project_id is not None:
        log_event(
            db, entity_type="project", entity_id=project.id, action="parented", actor_id=current_user.id,
            organization_id=payload.organization_id, project_id=project.id,
            detail={
                "parent_project_id": str(payload.parent_project_id),
                "parent_required": parent_required,
                "role_inheritance_mode": payload.role_inheritance_mode.value,
            },
        )
    # What governance and other modules require the new project to hold (`services.managed_grants`).
    managed_grants.reconcile_project(db, project, actor=current_user)
    configuration_enforcement.sync_project(db, project, actor=current_user)
    db.commit()
    db.refresh(project)
    return _project_out_with_redacted_parent(db, current_user, project)


def _people_choices(raw: str | None) -> PeopleChoices:
    """Parses the `people` form field; malformed JSON is a 422, never a silent default."""
    if not raw:
        return PeopleChoices()
    try:
        return PeopleChoices.from_json(json.loads(raw))
    except json.JSONDecodeError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The people choices are not valid JSON.") from None


@router.post("/import/preview", response_model=ProjectImportPreview)
def preview_project_import(
    request: Request, organization_id: UUID = Form(...), file: UploadFile = File(...), people: str | None = Form(None),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The People step of a project import: each person the uploaded bundle names and how they would be resolved
    in `organization_id` (a member, a reassigned member, the importer, or an imported person). Writes nothing.

    Same authorisation as `POST /import`. Registered before `GET /{project_id}` like it.
    """
    check_pat_scope(request, organization_id)
    org_roles = get_effective_org_roles(db, current_user.id, organization_id)
    if not org_roles & {OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only org admins or project creators may create projects.")
    heavy_work.begin(organization_id, "import")
    found = preview_project_people(
        db, organization_id=organization_id, zip_bytes=file.file.read(), choices=_people_choices(people),
    )
    return ProjectImportPreview(people=[ImportedPersonOut(**vars(p)) for p in found])


@router.post("/import", response_model=ProjectImportResult, status_code=status.HTTP_201_CREATED)
def import_project(
    request: Request,
    name: Annotated[str, name_of(Project.name), Form()], organization_id: UUID = Form(...), summary: str | None = Form(None),
    file: UploadFile = File(...), skip_files: bool = Form(False), people: str | None = Form(None),
    current_user: User = Depends(get_current_user), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Creates a brand-new project in `organization_id` from an uploaded project export bundle
    (`GET /{project_id}/export`; see `services.project_export` for the contents: structure, custom field
    definitions and full history).

    Authorisation mirrors plain project creation (`POST /projects`): org admins or project creators of the
    target organisation. That makes cross-organisation import safe: the bundle carries no ids or org
    references, only names/prefixes/emails resolved against the org the caller may create in.

    The bundle's files are imported whenever they can be stored. While uploads are disabled the call is refused
    (403 `uploads_disabled`, with the file count and size) unless `skip_files` is set, which imports without them.

    `people` is the JSON the People step of `POST /import/preview` builds (`{"mapping": {email: "me" | "stand_in" |
    member id}, "keep_original_email": bool}`); omitted, each person is matched by email and otherwise becomes an
    imported person.

    Registered before `GET /{project_id}` so the static "/import" path is not swallowed by that dynamic route.
    """
    check_pat_scope(request, organization_id)
    org_roles = get_effective_org_roles(db, current_user.id, organization_id)
    if not org_roles & {OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only org admins or project creators may create projects.")

    heavy_work.begin(organization_id, "import")
    zip_bytes = file.file.read()
    # The import tags and names thousands of records in one organisation and project: each organisation role and
    # each scope's tag list is read once, not once per record.
    with memoize_user_lookups(), tag_service.reuse_offered_tags():
        project, warnings = import_project_bundle(
            db, organization_id=organization_id, name=name, summary=summary, zip_bytes=zip_bytes,
            current_user=current_user, skip_files=skip_files, choices=_people_choices(people), by_token=by_token,
        )
    return ProjectImportResult(project=ProjectOut.model_validate(project), warnings=warnings)


@router.get("/tree", response_model=list[ProjectTreeNodeOut])
def get_project_tree(
    organization_id: UUID, current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Returns the full project hierarchy for one organisation, restricted
    to the caller's accessible set — a node whose real parent isn't
    accessible is rendered as a root, never omitted or hinting at a hidden
    parent (visibility-boundary rule, see docs/decisions.md). Registered
    before `GET /{project_id}` so the static "/tree" path isn't swallowed
    by that dynamic route (same reasoning as `POST /import`'s ordering).
    """
    accessible_ids = _accessible_project_ids(db, current_user.id)
    # Defence in depth: same-org is enforced when parent_project_id is set, and build_project_tree also
    # re-filters by organization_id, re-checking a write-time invariant on the read side.
    return build_project_tree(db, organization_id, accessible_ids)


@router.get("/module-filter-options", response_model=list[ModuleFilterOptionOut])
def list_module_filter_options(
    request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[ModuleFilterOptionOut]:
    """The modules, and their parts, the project list can be filtered by: those enabled in at least one organisation
    whose projects the caller can see (as a member, or as its administrator), so a module nobody there can use is not
    offered. Registered before `GET /{project_id}` so the static path is not taken for a project id.
    """
    accessible_ids = _accessible_project_ids(db, current_user.id)
    organization_ids = set(administered_org_ids(db, current_user, getattr(request.state, "pat_allowed_org_ids", None)))
    if accessible_ids:
        organization_ids |= set(
            db.scalars(select(Project.organization_id).where(Project.id.in_(accessible_ids)).distinct())
        )
    options: list[ModuleFilterOptionOut] = []
    with memoize_module_state():
        for definition in sorted(get_module_registry().values(), key=lambda d: d.name.casefold()):
            if not definition.implemented or not any(is_module_enabled(db, org, definition.key) for org in organization_ids):
                continue
            options.append(ModuleFilterOptionOut(value=definition.key, label=definition.name))
            options.extend(
                ModuleFilterOptionOut(value=f"{definition.key}:{sub.key}", label=f"{definition.name}: {sub.name}")
                for sub in definition.sub_components
                if not sub.organization_only
                and any(is_org_module_subcomponent_enabled(db, org, definition.key, sub.key) for org in organization_ids)
            )
    return options


@router.get("", response_model=list[ProjectListItemOut | UnjoinedProjectListItemOut])
def list_projects(
    request: Request,
    response: Response,
    archived: bool = False,
    search: str | None = None,
    role: ProjectRole | None = None,
    stage_phase_kind: StagePhaseKind | None = None,
    organization_id: UUID | None = None,
    favorite_only: bool = False,
    include_templates: bool = False,
    templates_only: bool = False,
    include_unjoined: bool = False,
    module: str | None = Query(None, max_length=200),
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Project list view (U-E-03, U-E-04): active/archived projects the user can access.

    Template projects (`is_template`) are left out unless `include_templates` is set; `templates_only` returns
    only templates (the "New project" template picker and the organisation default-template setting) and
    overrides `include_templates`.

    `favorite_only` powers `FavouritesPage` as a filter, since a favourites listing is otherwise this list.
    Optional filters: `role` (the caller holds that effective project role), `stage_phase_kind` (the current
    stage is in a status of that kind, U-E-05) and `organization_id`. Results sort favourited projects
    (U-U-03) first, then by name. `limit`/`offset` (U-P-06) paginate, as `list_requirements`.

    `include_unjoined` adds the projects of every organisation the caller administers that the caller holds no
    role in, as identity-only rows (`UnjoinedProjectListItemOut`: no summary, counts, stage or status). It is
    honoured only for those organisations, never widened; `X-Can-Include-Unjoined` tells the page whether the
    caller administers any organisation, so the filter is offered only to them. The extra rows follow the same
    archived, template, organisation, search and module filters; the `role`, `stage_phase_kind` and `favorite_only`
    filters describe membership and so exclude them. Opening such a project is still refused
    (`require_project_view`); the only action on a row is managing its users.

    `module` (a module key, or `module:part`) keeps the projects in which that module, or part, is in effect.

    `X-Total-Unfiltered-Count` is the count within only the mandatory accessible-projects and default
    archived-visibility scope, before `organization_id`/`search`/`role`/`stage_phase_kind`/`favorite_only`
    narrow it; unlike `X-Total-Count` it does not change with those filters.
    """
    # Role resolution runs once per accessible project; the caller's user-level lookups (org groups, org
    # roles) are cached for this read-only request (`rbac.memoize_user_lookups`).
    with memoize_user_lookups():
        # No server-admin bypass here (I-M-05): project listings are "data within
        # organisations", so even server admins only see projects they hold a
        # genuine role in, same as anyone else.
        accessible_ids = _accessible_project_ids(db, current_user.id)
        administered_ids = administered_org_ids(db, current_user, getattr(request.state, "pat_allowed_org_ids", None))
        response.headers["X-Can-Include-Unjoined"] = "true" if administered_ids else "false"
        unjoined_scope = [
            Project.organization_id.in_(administered_ids),
            Project.id.not_in(accessible_ids) if accessible_ids else true(),
            Project.is_archived == archived,
        ]
        # A token that names projects reaches only those, including in the administrator's view of other projects.
        token_projects = db.info.get("pat_allowed_project_ids")
        if token_projects is not None:
            unjoined_scope.append(Project.id.in_(token_projects))
        unjoined_projects: list[Project] = []
        projects: list[Project]
        if not accessible_ids:
            projects = []
            response.headers["X-Total-Unfiltered-Count"] = "0"
        else:
            # Joins to Organization to exclude projects of a disabled org (`Organization.is_active`): a
            # disabled org locks out its content everywhere (`rbac._require_org_active`), and this cross-org
            # listing filters by accessible ids rather than a per-org `require_org_role` dependency.
            #
            # `base_conditions` (no `organization_id`) is the mandatory scope for the unfiltered count above;
            # `organization_id` is a FilterPanel filter, so it is added only to `conditions` below, after the
            # count is taken.
            base_conditions = [
                Project.id.in_(accessible_ids),
                Project.is_archived == archived,
                Organization.is_active.is_(True),
            ]
            response.headers["X-Total-Unfiltered-Count"] = str(
                db.scalar(
                    select(func.count()).select_from(
                        select(Project.id)
                        .join(Organization, Organization.id == Project.organization_id)
                        .where(*base_conditions)
                        .subquery()
                    )
                )
            )
            conditions = list(base_conditions)
            if organization_id is not None:
                conditions.append(Project.organization_id == organization_id)
            projects = list(db.scalars(
                select(Project)
                .join(Organization, Organization.id == Project.organization_id)
                .where(*conditions)
                .order_by(Project.name, Project.id)
            ).all())

        if include_unjoined and administered_ids:
            # One extra read of the administered organisations' projects the caller holds no role in. Which of them
            # count towards the unfiltered total follows the same mandatory scope as the member projects above.
            unjoined_projects = list(db.scalars(select(Project).where(*unjoined_scope).order_by(Project.name, Project.id)).all())
            response.headers["X-Total-Unfiltered-Count"] = str(
                int(response.headers["X-Total-Unfiltered-Count"]) + len(unjoined_projects)
            )
            if organization_id is not None:
                unjoined_projects = [p for p in unjoined_projects if p.organization_id == organization_id]

        if templates_only:
            projects = [p for p in projects if p.is_template]
            unjoined_projects = [p for p in unjoined_projects if p.is_template]
        elif not include_templates:
            projects = [p for p in projects if not p.is_template]
            unjoined_projects = [p for p in unjoined_projects if not p.is_template]

        if search:
            needle = search.lower()
            projects = [p for p in projects if needle in p.name.lower() or needle in p.summary.lower()]
            unjoined_projects = [p for p in unjoined_projects if needle in p.name.lower()]
        if module:
            module_key, _, part = module.partition(":")
            with memoize_module_state():
                prefetch_project_module_state(db, [p.id for p in (*projects, *unjoined_projects)])
                projects = [p for p in projects if module_use.in_effect(db, p.id, module_key, part or None)]
                unjoined_projects = [p for p in unjoined_projects if module_use.in_effect(db, p.id, module_key, part or None)]
        # Membership-only filters have nothing to say about a project the caller holds no role in.
        if role is not None or stage_phase_kind is not None or favorite_only:
            unjoined_projects = []

        favorite_ids = set(
            db.scalars(select(FavoriteProject.project_id).where(FavoriteProject.user_id == current_user.id)).all()
        )
        org_names = dict(
            db.execute(
                select(Organization.id, Organization.name).where(
                    Organization.id.in_({p.organization_id for p in (*projects, *unjoined_projects)})
                )
            ).tuples().all()
        )
        requirement_counts = dict(
            db.execute(
                select(Requirement.project_id, func.count(Requirement.id))
                .where(Requirement.project_id.in_({p.id for p in projects}), live_requirement())
                .group_by(Requirement.project_id)
            ).tuples().all()
        )

        # parent_project_name/children are populated only from projects in `accessible_ids` (the caller's own
        # accessible set, computed above), so a hidden parent/child never surfaces even from a visible project
        # (visibility-boundary rule, docs/decisions.md), or from a project in an organisation the caller is
        # `org_admin` of: a narrow explicit OR-condition, not a change to `_accessible_project_ids`, so an org
        # admin sees the true hierarchy of any project in their organisation (docs/decisions.md's "Project
        # hierarchy on Project Overview" entry). Keying off each row's own `organization_id` for parent and
        # children is safe because `parent_project_id` is validated same-organisation at write time. `admin_org_ids`
        # is computed once per distinct organisation present in `projects`, not per row.
        admin_org_ids = {
            oid for oid in {p.organization_id for p in projects} if is_org_admin(db, current_user.id, oid)
        } | {p.organization_id for p in unjoined_projects}
        visible_parent_ids = {p.parent_project_id for p in projects if p.parent_project_id is not None} & accessible_ids
        visible_parent_ids |= {
            p.parent_project_id
            for p in (*projects, *unjoined_projects)
            if p.parent_project_id is not None and p.organization_id in admin_org_ids
        }
        parent_names = (
            dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(visible_parent_ids))).tuples().all())
            if visible_parent_ids
            else {}
        )
        children_by_parent: dict[UUID, list[ProjectAncestorOut]] = {}
        project_ids = {p.id for p in projects}
        if project_ids:
            for child_id, child_parent_id, child_name in db.execute(
                select(Project.id, Project.parent_project_id, Project.name).where(
                    Project.parent_project_id.in_(project_ids),
                    or_(Project.id.in_(accessible_ids), Project.organization_id.in_(admin_org_ids)),
                ).order_by(Project.name, Project.id)
            ).all():
                children_by_parent.setdefault(child_parent_id, []).append(
                    ProjectAncestorOut(id=child_id, name=child_name)
                )

        # One query for every listed project's current stage, not one per row.
        current_stages = {
            stage.project_id: stage
            for stage in db.scalars(
                select(ProjectStage).where(ProjectStage.project_id.in_(project_ids), ProjectStage.is_current.is_(True))
            ).all()
        } if project_ids else {}
        phases = phase_index(db, {s.phase_id for s in current_stages.values()})

        # Bulk-loads each listed project's role inputs into the request memo,
        # so the per-row `get_effective_project_roles` below doesn't query.
        prefetch_project_roles(db, current_user.id, project_ids)

        out: list[ProjectListItemOut] = []
        for p in projects:
            stage = current_stages.get(p.id)
            phase = phases.get(stage.phase_id) if stage else None
            if stage_phase_kind is not None and (phase is None or phase.kind != stage_phase_kind):
                continue
            roles = sorted(get_effective_project_roles(db, current_user.id, p.id), key=lambda r: r.value)
            if role is not None and role not in roles:
                continue
            parent_visible = p.parent_project_id is not None and p.parent_project_id in parent_names
            out.append(
                ProjectListItemOut(
                    id=p.id, organization_id=p.organization_id, name=p.name, code=p.code, summary=p.summary,
                    report_name=p.report_name, created_at=p.created_at, updated_at=p.updated_at,
                    is_archived=p.is_archived, is_template=p.is_template,
                    allow_member_change_requests=p.allow_member_change_requests,
                    require_change_request_for_approved_links=p.require_change_request_for_approved_links,
                    exempt_from_org_link_lock=p.exempt_from_org_link_lock, allow_ai_approvals=p.allow_ai_approvals,
                    visibility=p.visibility,
                    terminology=p.terminology, status_id=p.status_id,
                    current_stage_name=stage.name if stage else None,
                    current_stage_phase_name=phase.name if phase else None,
                    current_stage_phase_kind=phase.kind if phase else None,
                    my_roles=list(roles),
                    is_favorite=p.id in favorite_ids,
                    organization_name=org_names.get(p.organization_id, ""),
                    requirement_count=requirement_counts.get(p.id, 0),
                    parent_project_id=p.parent_project_id if parent_visible else None,
                    parent_project_name=(
                        parent_names.get(p.parent_project_id) if parent_visible and p.parent_project_id else None
                    ),
                    role_inheritance_mode=p.role_inheritance_mode,
                    role_inheritance_filter_role=p.role_inheritance_filter_role,
                    can_be_parent=p.can_be_parent,
                    children=children_by_parent.get(p.id, []),
                )
            )
        if favorite_only:
            out = [item for item in out if item.is_favorite]
        rows: list[ProjectListItemOut | UnjoinedProjectListItemOut] = [*out]
        rows.extend(
            UnjoinedProjectListItemOut(
                id=p.id, organization_id=p.organization_id, organization_name=org_names.get(p.organization_id, ""),
                name=p.name, code=p.code, is_archived=p.is_archived, is_template=p.is_template,
                parent_project_id=p.parent_project_id if p.parent_project_id in parent_names else None,
                parent_project_name=parent_names.get(p.parent_project_id) if p.parent_project_id else None,
            )
            for p in unjoined_projects
        )
        rows.sort(key=lambda item: (not getattr(item, "is_favorite", False), item.name.lower()))

        response.headers["X-Total-Count"] = str(len(rows))
        if limit is not None:
            rows = rows[offset:offset + limit]
        return rows


@router.put("/{project_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def set_favorite_project(
    project_id: UUID,
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """Marks a project as a favourite for the current user (U-U-03)."""
    existing = db.scalar(
        select(FavoriteProject).where(FavoriteProject.user_id == current_user.id, FavoriteProject.project_id == project_id)
    )
    if existing is None:
        db.add(FavoriteProject(user_id=current_user.id, project_id=project_id))
        db.commit()


@router.delete("/{project_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def unset_favorite_project(
    project_id: UUID,
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """Removes a project from the current user's favourites (U-U-03)."""
    existing = db.scalar(
        select(FavoriteProject).where(FavoriteProject.user_id == current_user.id, FavoriteProject.project_id == project_id)
    )
    if existing is not None:
        db.delete(existing)
        db.commit()


@router.get("/{project_id}/my-roles", response_model=ProjectMyRolesOut)
def get_my_project_roles(
    project_id: UUID, current_user: User = Depends(require_project_view_or_manage), db: Session = Depends(get_db),
):
    """Returns the caller's effective roles on this one project, sorted, for pages that hide actions the
    viewer cannot take. Avoids resolving roles for every accessible project as `GET /projects` does, and
    includes archived projects. Same gate as `get_project`: an org admin with no project role gets `[]`.
    """
    roles = sorted(get_effective_project_roles(db, current_user.id, project_id), key=lambda r: r.value)
    return ProjectMyRolesOut(roles=roles)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: UUID, current_user: User = Depends(require_project_view_or_manage), db: Session = Depends(get_db)
):
    """Returns a single project.

    Gated by `require_project_view_or_manage`, not `require_project_view`: an org admin of the project's
    organisation can already change every field this returns via `PATCH` (`require_project_manage` has the
    same `can_manage_project_settings`/`is_org_admin` bypass), so blocking them from reading it would force a
    "manage settings you cannot see" experience and make `_project_out_with_redacted_parent`'s manager/org-admin
    exemption unreachable for an org admin with no role on `project_id`. `list_project_groups` uses the same
    gate for the same "structure, not content" reason (docs/decisions.md's "Project hierarchy on Project
    Overview" entry).
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return _project_out_with_redacted_parent(db, current_user, project)


def _existing_project(db: Session, project_id: UUID) -> Project:
    """The project, or 404 (the view gate has already shown it exists; this narrows the type for the scope helpers)."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def _files_page(
    db: Session, response: Response, project_id: UUID, project_scope: ProjectScope, user: User,
    filters: FileFilters, limit: int | None, offset: int, sort: FileSortKey | None = None, order: Literal["asc", "desc"] = "asc",
) -> list[ProjectFileOut]:
    """One page of the project's files (plus the related projects' in scope), with `X-Total-Count` set.

    Same-target-scoped resolution, not "has access somewhere": each project's rows come from joins that filter
    directly on that project's own id (`services.project_files`), so a file belonging to a different project, even
    one the caller can also view, can never appear. `project_scope` adds the related projects the caller can open
    (each row labelled `from_project_*`, see `services.project_scope`).
    """
    out = project_scope.collect(
        db, _existing_project(db, project_id), user.id, "requirement", lambda pid: project_file_rows(db, pid, filters),
        # A file may hang from several records, so a row is identified by its origin as well.
        id_of=row_identity,
    )
    out = sorted_file_rows(out, sort, order)
    response.headers["X-Total-Count"] = str(len(out))
    if limit is not None:
        out = out[offset:offset + limit]
    return out


@router.get("/{project_id}/files", response_model=list[ProjectFileOut])
def list_project_files(
    project_id: UUID,
    response: Response,
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """Lists every file reachable from this project: direct requirement attachments (C-M-02, including linked
    organisation shared resources, which `RequirementFile` covers), requirement action attachments, files
    attached to a comment on one of the project's own requirements, and the pictures in the project's report
    image library. `FileAsset` joins a project through each context-specific link table (and, for a library
    picture, its own `project_id`).

    Each row carries the context needed for a flat, project-wide list (the requirement, action or comment it
    came from, uploader, upload time; see `ProjectFileOut`). Comments on a change request's discussion thread
    are excluded, matching `ProjectMetricsOut.file_count` (requirement-attached content only).

    `limit`/`offset` (U-P-06): the optional pagination and `X-Total-Count` convention of
    `list_requirements`/`list_projects`. This unfiltered read is for callers with no filters; the page uses
    `POST .../files/search`, which keeps the file name text out of the URL.
    """
    return _files_page(db, response, project_id, project_scope, current_user, FileFilters(), limit, offset)


@router.post("/{project_id}/files/search", response_model=list[ProjectFileOut])
def search_project_files(
    project_id: UUID,
    body: ProjectFileSearchIn,
    response: Response,
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """The Files page's list with its filters: file name, source, file type, uploader and upload window.

    A POST so the file name typed into the search is in the body, never in a URL the access log records; it is a
    read, changes nothing and writes no audit event. The text is used only as a bound pattern and is never logged
    or traced. Access, project scope, ordering, pagination and `X-Total-Count` are exactly those of
    `GET .../files`, applied after the filters, so the count matches what the filters leave; `sort` and `order` replace the
    newest-first order.
    """
    filters = FileFilters(
        search=body.search, sources=frozenset(body.sources), kind=body.kind, uploaded_by=body.uploaded_by,
        uploaded_from=body.uploaded_from, uploaded_before=body.uploaded_before,
    )
    return _files_page(db, response, project_id, project_scope, current_user, filters, limit, offset, body.sort, body.order)


@router.get("/{project_id}/files/uploaders", response_model=list[ProjectFileUploaderOut])
def list_project_file_uploaders(
    project_id: UUID,
    project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """The people who uploaded a file in this project (and the related projects in scope): the choices of the Files
    page's "Uploaded by" filter. Each person once, sorted by name."""

    def rows_for(pid: UUID) -> list[ProjectFileUploaderOut]:
        return [ProjectFileUploaderOut(id=uid, display_name=name) for uid, name in project_uploaders(db, pid)]

    people = project_scope.collect(db, _existing_project(db, project_id), current_user.id, "requirement", rows_for)
    return sorted(people, key=lambda p: p.display_name.lower())


@router.get("/{project_id}/export")
def export_project(project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Exports this project's full structure and history as a self-
    describing zip bundle (see `services.project_export`'s module
    docstring) — directly re-importable via `POST /projects/import`, into
    this organisation or a different one, to create a brand-new project.

    Same authorization as the other structural-admin endpoints
    (`require_project_manage`): project managers, project administrators,
    or organisation admins of this project's organisation.
    """
    heavy_work.begin(project.organization_id, "export")
    bundle = export_jobs.build_project(db, project, current_user)
    export_jobs.audit_download(db, current_user, project.organization_id, project.id, bundle_size(bundle))
    return StreamingResponse(
        iter_bundle_file(bundle), media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{export_jobs.file_stem(project.name, "project")}.zip"',
            "Content-Length": str(bundle_size(bundle)),
        },
    )


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: UUID, payload: ProjectUpdate,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
):
    """Updates project settings: name/summary, the member change-request toggle (C-U-13), the template flag
    (C-E-05), visibility, status, and hierarchical-projects settings (parent, forward RBAC inheritance mode).

    Parent/inheritance validation order (docs/decisions.md's "Hierarchical projects" entry):
      1. Attaching to a new parent requires the caller to manage both this project and the target parent
         (decision 12), in the same org, and the parent must have `can_be_parent=True` (its manager has
         opted in; see `Project.can_be_parent`).
      2. Detaching (clearing `parent_project_id`) is gated by `Project.parent_required` (decision 11):
         rejected unless it is `False` or the actor holds `ORG_ADMIN`/`PROJECT_CREATOR` in the organisation.
      3. Cycle prevention (attach/reparent only).
      4. The `role_inheritance_mode`/`role_inheritance_filter_role` MIRROR_ROLE invariant, checked against the
         fully merged proposed state.
      5. C-U-08: if the change would leave zero effective managers (`get_effective_project_managers` with the
         proposed values), reject, inside the same row lock as the write to close the TOCTOU window.
    """
    if payload.name is not None:
        project.name = payload.name
    if payload.code is not None:
        new_code = change_project_code(db, project, payload.code, current_user.id)
        if new_code != project.code:
            log_event(
                db, entity_type="project", entity_id=project.id, action="code_changed", actor_id=current_user.id,
                organization_id=project.organization_id, project_id=project.id,
                detail={"from": project.code, "to": new_code},
            )
            project.code = new_code
    if payload.summary is not None:
        project.summary = payload.summary
    if "report_name" in payload.model_fields_set and payload.report_name != project.report_name:
        log_event(
            db, entity_type="project", entity_id=project.id, action="report_name_changed", actor_id=current_user.id,
            organization_id=project.organization_id, project_id=project.id,
            detail={"from": project.report_name, "to": payload.report_name},
        )
        project.report_name = payload.report_name
    if payload.allow_member_change_requests is not None:
        project.allow_member_change_requests = payload.allow_member_change_requests
    if payload.require_change_request_for_approved_links is not None:
        project.require_change_request_for_approved_links = payload.require_change_request_for_approved_links
    if payload.exempt_from_org_link_lock is not None:
        project.exempt_from_org_link_lock = payload.exempt_from_org_link_lock
    if payload.allow_ai_approvals is not None:
        # AI approval via MCP (docs/decisions.md): project half of the two-level opt-in gate (see
        # Project.allow_ai_approvals). The frontend requires an explicit acknowledgement dialog before
        # sending `allow_ai_approvals=true`, as for the org-level counterpart in update_advanced_settings.
        project.allow_ai_approvals = payload.allow_ai_approvals
    ensure_may_publish_template(
        db, current_user, project.organization_id,
        is_template=project.is_template if payload.is_template is None else payload.is_template,
        visibility=project.visibility if payload.visibility is None else payload.visibility,
        already_published=project.is_template and project.visibility == ProjectVisibility.ORG_WIDE,
    )
    if payload.is_template is not None:
        project.is_template = payload.is_template
    if payload.can_be_parent is not None:
        project.can_be_parent = payload.can_be_parent
    if payload.visibility is not None:
        project.visibility = payload.visibility
    if payload.status_id is not None:
        new_status = db.get(ProjectStatusDefinition, payload.status_id)
        if new_status is None or new_status.organization_id != project.organization_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "status_id must be a project status defined in this project's organisation.")
        project.status_id = payload.status_id

    parent_changing = "parent_project_id" in payload.model_fields_set and payload.parent_project_id != project.parent_project_id
    new_parent_id = payload.parent_project_id if "parent_project_id" in payload.model_fields_set else project.parent_project_id
    new_mode = payload.role_inheritance_mode if payload.role_inheritance_mode is not None else project.role_inheritance_mode
    new_filter_role = (
        payload.role_inheritance_filter_role if payload.role_inheritance_filter_role is not None
        else project.role_inheritance_filter_role
    )
    if new_mode != ProjectRoleInheritanceMode.MIRROR_ROLE:
        new_filter_role = None
    elif new_filter_role not in {ProjectRole.STAKEHOLDER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.PROJECT_MANAGER}:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "role_inheritance_filter_role must be one of stakeholder, project_administrator, project_manager "
            "when role_inheritance_mode is mirror_role.",
        )
    inheritance_settings_changing = (
        new_mode != project.role_inheritance_mode or new_filter_role != project.role_inheritance_filter_role
    )

    if parent_changing:
        lock_project_for_update(db, project_id)
        if new_parent_id is not None:
            # Attach/reparent: both sides must be managed by the caller.
            target_parent = db.get(Project, new_parent_id)
            if target_parent is None or target_parent.organization_id != project.organization_id:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "parent_project_id must be a project in this organisation.")
            if not can_manage_project_settings(db, current_user, target_parent):
                raise HTTPException(status.HTTP_403_FORBIDDEN, "You must manage the parent project to attach this project to it.")
            if not target_parent.can_be_parent:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    "This project has not been made eligible to be a parent — enable "
                    "\"Allow this project to be a parent\" on it first.",
                )
            if would_create_project_cycle(db, project_id, new_parent_id):
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "This would create a cycle in the project hierarchy.")
        else:
            # Detach: gated by parent_required, not by managing the old parent.
            if project.parent_required:
                org_roles = get_effective_org_roles(db, current_user.id, project.organization_id)
                if not org_roles & {OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR}:
                    raise HTTPException(
                        status.HTTP_403_FORBIDDEN,
                        "This project was created without organisation-level project-creation rights and must "
                        "remain nested under a parent; only an organisation admin or project creator can make "
                        "it standalone.",
                    )

    mode_changing_from_manager_contributing = (
        project.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ALL
        or (
            project.role_inheritance_mode == ProjectRoleInheritanceMode.MIRROR_ROLE
            and project.role_inheritance_filter_role == ProjectRole.PROJECT_MANAGER
        )
    )
    new_mode_manager_contributing = (
        new_mode == ProjectRoleInheritanceMode.MIRROR_ALL
        or (new_mode == ProjectRoleInheritanceMode.MIRROR_ROLE and new_filter_role == ProjectRole.PROJECT_MANAGER)
    )
    if mode_changing_from_manager_contributing and (not new_mode_manager_contributing or parent_changing):
        if not parent_changing:
            # Already locked above when parent_changing is True.
            lock_project_for_update(db, project_id)
        proposed_managers = get_effective_project_managers(
            db, project_id,
            mode_override=new_mode, filter_role_override_set=True, filter_role_override=new_filter_role,
            parent_override_set=True, parent_override=new_parent_id,
        )
        if not proposed_managers:
            parent_name = None
            if project.parent_project_id is not None:
                parent = db.get(Project, project.parent_project_id)
                parent_name = parent.name if parent is not None else None
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"This project's only manager is inherited from '{parent_name}'; assign a direct project manager "
                "before disabling inheritance or changing its parent." if parent_name
                else "This project's only manager is inherited from its parent; assign a direct project manager "
                "before disabling inheritance or changing its parent.",
            )

    if parent_changing:
        project.parent_project_id = new_parent_id
    if inheritance_settings_changing:
        project.role_inheritance_mode = new_mode
        project.role_inheritance_filter_role = new_filter_role

    log_event(db, entity_type="project", entity_id=project_id, action="settings_updated",
              actor_id=current_user.id, project_id=project_id, organization_id=project.organization_id,
              detail={"visibility": payload.visibility.value} if payload.visibility is not None else None)
    if parent_changing or inheritance_settings_changing:
        log_event(
            db, entity_type="project", entity_id=project_id, action="parented", actor_id=current_user.id,
            project_id=project_id, organization_id=project.organization_id,
            detail={
                "parent_project_id": str(new_parent_id) if new_parent_id else None,
                "role_inheritance_mode": new_mode.value,
                "role_inheritance_filter_role": new_filter_role.value if new_filter_role else None,
            },
        )
    if parent_changing:
        # A moved project, and everything nested under it, may be reached by other requirements.
        managed_grants.sync_organization(db, project.organization_id, actor=current_user, by_token=by_token)
    db.commit()
    db.refresh(project)
    return _project_out_with_redacted_parent(db, current_user, project)


@router.put("/{project_id}/terminology", response_model=ProjectOut)
def update_terminology(
    project_id: UUID, payload: TerminologyUpdate,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sets per-project terminology overrides (C-C-03), e.g. {"stage": "Horizon"}."""
    terminology_service.set_terminology(db, project, payload.terminology, actor_id=current_user.id)
    configuration_enforcement.require_locked_values_held(db, project, "core:terminology")
    db.commit()
    db.refresh(project)
    return _project_out_with_redacted_parent(db, current_user, project)


@router.get("/{project_id}/changes", response_model=list[ChangeEntryOut])
def get_project_changes_endpoint(
    project_id: UUID,
    response: Response,
    since: datetime | None = None,
    until: datetime | None = None,
    include_comments: bool = False,
    entity_type: list[str] = Query([], description="Only events about these entity types."),
    group: list[str] = Query(
        [],
        description=(
            "Only events about the entity types of these Type-filter groups (`records:<module>`, `records:core`, "
            "`metadata:<group>`, see `/changes/facets`). An unknown group is ignored."
        ),
    ),
    kind: list[str] = Query(
        [],
        description=(
            "Only these kinds of event (`created`, `edited`, `status`, `links`, `tags`, `access`, `comments`, "
            "`deleted`, `other`). A link, tag, role or group event has the kind of its entity type, whatever its action."
        ),
    ),
    actor: list[str] = Query(
        [], description="Only events by these people or groups, each `user:<id>`, `org_group:<id>` or `project_group:<id>`.",
    ),
    order: Literal["newest", "oldest"] = Query("newest", description="Which end of the timeline the page starts from."),
    limit: int = Query(30, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """Project changes-over-time view (C-A-10): a unified timeline of requirement/change-request/audit events,
    narrowed by time range, entity type, kind of event and person or group. Discussion comments are excluded
    unless `include_comments=true` or the `comments` kind is asked for.

    One page is read: every filter is part of each source's query and each source reads only its newest
    `offset + limit` rows, so the cost follows the page, not the project size
    (`services.changes.get_project_changes_page`). The match count, before slicing, is in `X-Total-Count`. Each
    entry carries its `kind` and, for a record of a registered type the caller may see, its `record_label`.

    Raises:
        HTTPException: 404 the project; 422 an unknown kind, a malformed person or a group of another
            organisation or project.
    """
    project = project_or_404(db, project_id)
    flt = build_filter(
        db, project, since=since, until=until, include_comments=include_comments, entity_type=entity_type,
        kinds=kind, actors=actor, oldest_first=order == "oldest", groups=group,
    )
    entries, total = get_project_changes_page(db, project, flt, limit=limit, offset=offset, viewer_id=current_user.id)
    response.headers["X-Total-Count"] = str(total)
    return entries


@router.get("/{project_id}/changes/facets")
def get_project_changes_facets(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> dict[str, Any]:
    """What the History page's filters offer for this project: the entity types it has events for, those types in
    two levels (`groups`: `{key, label, section, types}`, Records by module then Metadata), and how many events the
    unfiltered history holds (the filter panel's "N total")."""
    project = project_or_404(db, project_id)
    _, total = get_project_changes_page(db, project, ChangeFilter(), limit=1)
    entity_types = history_entity_types(db, project_id)
    return {"entity_types": entity_types, "groups": entity_groups(entity_types), "total": total}


@router.get("/{project_id}/changes/actors", response_model=list[PrincipalOut])
def get_project_changes_actors(
    project_id: UUID,
    actor: list[str] = Query([], description="`user:<id>`, `org_group:<id>` or `project_group:<id>`, as the History filter sends them."),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
):
    """The people and groups of a History filter, named for display (a filter restored from a link shows names)."""
    return named_actors(db, project_or_404(db, project_id), actor)


@router.get("/{project_id}/changes/export", responses={200: {"content": {"application/pdf": {}, "text/csv": {}}}})
def export_project_changes(
    project_id: UUID,
    since: datetime | None = None,
    until: datetime | None = None,
    include_comments: bool = False,
    entity_type: list[str] = Query([]),
    group: list[str] = Query([]),
    kind: list[str] = Query([]),
    actor: list[str] = Query([]),
    format: ReportFormat = Query("csv", description="csv (default), pdf, docx, odt, ods, xlsx or html."),
    current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> Response:
    """The filtered timeline as a file, with the page's own filters (never the full history).

    The Person column follows the personal-data export rule of the record lists. One `records_exported` audit
    event records the format, counts and filter names, never the entries.

    Raises:
        HTTPException: 404 the project; 413 more than `MAX_EXPORT_ROWS` entries (or `MAX_DOCUMENT_ROWS` for a
            PDF or Word document); 422 a bad filter.
    """
    project = project_or_404(db, project_id)
    flt = build_filter(
        db, project, since=since, until=until, include_comments=include_comments, entity_type=entity_type,
        kinds=kind, actors=actor, groups=group,
    )
    heavy_work.begin(project.organization_id, "export")
    entries, total = get_project_changes_page(db, project, flt, limit=MAX_EXPORT_ROWS, viewer_id=current_user.id)
    if total > MAX_EXPORT_ROWS or (format in DOCUMENT_FORMATS and total > MAX_DOCUMENT_ROWS):
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"This history has {total} entries, more than one file holds. Narrow the filters"
            + ("" if format in DOCUMENT_FORMATS and total <= MAX_EXPORT_ROWS else "."),
        )
    filter_keys = sorted(
        name for name, given in (
            ("since", since), ("until", until), ("include_comments", include_comments or None),
            ("entity_type", entity_type or None), ("group", group or None), ("kind", kind or None), ("actor", actor or None),
        ) if given
    )
    result, include_person = build_history_result(db, current_user, project, entries, filter_keys=filter_keys)
    stem = f"{filename_safe(project.name, fallback='project')}-history"
    if format == "csv":
        content, ext = history_csv(result), "csv"
    else:
        organization = db.get(Organization, project.organization_id)
        rendered = render_result(result, format, branding=resolve_branding(db, organization))
        content, ext = rendered.content, rendered.extension
    audit_history_export(
        db, current_user, project, fmt=ext, rows=len(entries), columns=len(result.sections[0].columns),
        filter_keys=filter_keys, omitted=not include_person,
    )
    return file_response(content, stem, ext)


@router.get("/{project_id}/metrics", response_model=ProjectMetricsOut)
def get_project_metrics(
    project_id: UUID, project_scope: ProjectScope = Depends(),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Project overview dashboard metrics (U-P-05).

    `project_scope` sums the counts over the related projects the caller can open
    (`services.project_scope`); `scope_project_count` says how many projects that was. The stage
    progress stays this project's own: stages and baselines belong to one project.
    """
    per_project = project_scope.collect(
        db, project_or_404(db, project_id), current_user.id, "requirement", lambda pid: [project_counts(db, pid)],
    )
    own = next(c for c in per_project if c.id == project_id)
    requirement_count = sum(c.requirements for c in per_project)
    completed = sum(c.completed for c in per_project)
    percent = (completed / requirement_count * 100.0) if requirement_count else 0.0
    proposed = sum(c.proposed for c in per_project)
    approved = sum(c.approved for c in per_project)
    rejected = sum(c.rejected for c in per_project)
    file_count = sum(c.files for c in per_project)
    requirements_by_status: dict[str, int] = {}
    for c in per_project:
        for key, value in c.by_status.items():
            requirements_by_status[key] = requirements_by_status.get(key, 0) + value
    own_requirement_count = own.requirements
    # Read-only: each module tier is read once per organisation or project, not once per record type.
    with memoize_module_state():
        record_counts = count_records_by_type(db, current_user, project_or_404(db, project_id), project_scope)

    stage_progress = [
        StageProgressOut(
            stage_id=row.stage_id, name=row.name, phase_name=row.phase_name, phase_kind=row.phase_kind,
            requirement_count=row.requirement_count, completed_percent=row.completed_percent,
        )
        for row in project_stage_progress(db, project_id, own_requirement_count)
    ]

    return ProjectMetricsOut(
        requirement_count=requirement_count,
        requirement_completed_percent=round(percent, 1),
        change_requests_proposed=proposed,
        change_requests_approved=approved,
        change_requests_rejected=rejected,
        file_count=file_count,
        requirements_by_status=requirements_by_status,
        stage_progress=stage_progress,
        scope_project_count=len(per_project),
        records_by_type=[RecordTypeCountOut(type=c.type, label=c.label, count=c.count) for c in record_counts],
        record_total=sum(c.count for c in record_counts),
    )
