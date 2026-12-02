"""
Module: routers.setup_files

Routes that export a module's setup to a file and import one with a preview, for an organisation
(`/orgs/{organization_id}/modules/{module_key}/setup-files/...`) and for a project
(`/projects/{project_id}/modules/{module_key}/setup-files/...`), built for a module that declares a `setup_file` and included in
that module's own routers.

Responsibilities:
- `sections`: the sections the file can carry at the level, each with whether the person may export it.
- `export`: the file for the sections named (all when none), audited as one event with section keys.
- `preview`: the plan an import would carry out, writing nothing.
- `apply`: the same plan, kept. Refused for a personal access token and for a preview the data has moved away from.

Design decisions:
- The gate is the permission the module's `SetupFileDefinition` names; a section needing a further right is skipped for an
  importer who lacks it, never refused wholesale. The module need not be switched on: its switches section can turn it on.
- Preview and apply call the one function (`setup_files.run`), so what was previewed is what is applied; a 409 asks the person
  to preview again when the data no longer matches.
- Applying needs a signed-in person: a token may export and preview, not write.

Dependencies: `services.setup_files`, `schemas.setup_file`, `services.rbac`.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token, used_personal_access_token
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.schemas.setup_file import SetupApplyIn, SetupImportIn, SetupPlanOut, SetupSectionOut
from app.services import setup_files
from app.services.lookups import project_or_404
from app.services.rbac import require_permission


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    """The organisation, or 404."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _plan_out(plan: setup_files.SetupPlan) -> SetupPlanOut:
    """The plan as the API shape."""
    return SetupPlanOut.model_validate({**asdict(plan), "can_apply": setup_files.has_changes(plan)})


def _run(
    db: Session, *, module_key: str, organization: Organization, project: Project | None, user: User, payload: SetupImportIn,
    apply: bool,
) -> setup_files.SetupPlan:
    """Plans (and, for an apply, writes) the import."""
    scope = setup_files.new_scope(db, organization, project, user, replace=payload.replace, options=payload.options)
    return setup_files.run(scope, module_key, payload.file.model_dump(), include=payload.include, apply=apply)


def _apply(
    db: Session, *, module_key: str, organization: Organization, project: Project | None, user: User, payload: SetupApplyIn,
) -> SetupPlanOut:
    """Previews, compares the fingerprint with the person's, applies and commits.

    Raises:
        HTTPException: 409 when the plan no longer matches the preview the person saw.
    """
    seen = _run(db, module_key=module_key, organization=organization, project=project, user=user, payload=payload, apply=False)
    if seen.digest != payload.preview_digest:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "The setup has changed since the preview. Preview the import again.")
    plan = _run(db, module_key=module_key, organization=organization, project=project, user=user, payload=payload, apply=True)
    db.commit()
    return _plan_out(plan)


def _sections_out(scope: Any, module_key: str) -> list[SetupSectionOut]:
    """Each section of the level with whether the person may use it."""
    out: list[SetupSectionOut] = []
    for key, owner, section in setup_files.sections_for(module_key, scope.level):
        why = setup_files.unavailable_reason(scope, module_key, owner, section)
        out.append(SetupSectionOut(key=key, name=section.name, description=section.description, available=why is None, reason=why))
    return out


def routers_for(module_key: str) -> tuple[APIRouter, APIRouter]:
    """The organisation and project routers of one module's setup file, to be included in that module's own organisation
    router and project router (so the paths are `<module router prefix>/setup-files/...` and the module's MCP tools can name them).

    Args:
        module_key: A module with a `setup_file`.

    Returns:
        `(organization router, project router)`, each with the prefix `/setup-files`.
    """
    definition = setup_files.definition_for(module_key)
    org_manage = require_permission(definition.org_permission)
    project_manage = require_permission(definition.project_permission)
    org_router = APIRouter(prefix="/setup-files", tags=["setup files"])
    project_router = APIRouter(prefix="/setup-files", tags=["setup files"])

    @org_router.get("/sections", response_model=list[SetupSectionOut])
    def org_sections(organization_id: UUID, current_user: User = Depends(org_manage), db: Session = Depends(get_db)) -> list[SetupSectionOut]:
        """The sections a setup file of the organisation carries, with whether the person may use each."""
        org = _org_or_404(db, organization_id)
        return _sections_out(setup_files.new_scope(db, org, None, current_user), module_key)

    @org_router.get("/export")
    def export_org(
        organization_id: UUID, section: list[str] | None = Query(default=None), current_user: User = Depends(org_manage),
        by_token: bool = Depends(used_personal_access_token), db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        """The organisation's setup file: the sections named by `section` (repeatable), else all."""
        org = _org_or_404(db, organization_id)
        scope = setup_files.new_scope(db, org, None, current_user)
        file = setup_files.export_file(scope, module_key, section)
        setup_files.log_export(scope, module_key, file, by_token=by_token)
        db.commit()
        return file

    @org_router.post("/preview", response_model=SetupPlanOut)
    def preview_org(
        organization_id: UUID, payload: SetupImportIn, current_user: User = Depends(org_manage), db: Session = Depends(get_db),
    ) -> SetupPlanOut:
        """What importing the file into the organisation would create, change, remove, refuse and skip. Writes nothing."""
        org = _org_or_404(db, organization_id)
        plan = _run(db, module_key=module_key, organization=org, project=None, user=current_user, payload=payload, apply=False)
        db.rollback()
        return _plan_out(plan)

    @org_router.post("/apply", response_model=SetupPlanOut, dependencies=[Depends(refuse_personal_access_token)])
    def apply_org(
        organization_id: UUID, payload: SetupApplyIn, current_user: User = Depends(org_manage), db: Session = Depends(get_db),
    ) -> SetupPlanOut:
        """Imports the file into the organisation, as previewed. Needs a signed-in person."""
        return _apply(db, module_key=module_key, organization=_org_or_404(db, organization_id), project=None, user=current_user, payload=payload)

    @project_router.get("/sections", response_model=list[SetupSectionOut])
    def project_sections(project_id: UUID, current_user: User = Depends(project_manage), db: Session = Depends(get_db)) -> list[SetupSectionOut]:
        """The sections a setup file of the project carries, with whether the person may use each."""
        project = project_or_404(db, project_id)
        org = db.get_one(Organization, project.organization_id)
        return _sections_out(setup_files.new_scope(db, org, project, current_user), module_key)

    @project_router.get("/export")
    def export_project(
        project_id: UUID, section: list[str] | None = Query(default=None), current_user: User = Depends(project_manage),
        by_token: bool = Depends(used_personal_access_token), db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        """The project's setup file: the sections named by `section` (repeatable), else all."""
        project = project_or_404(db, project_id)
        org = db.get_one(Organization, project.organization_id)
        scope = setup_files.new_scope(db, org, project, current_user)
        file = setup_files.export_file(scope, module_key, section)
        setup_files.log_export(scope, module_key, file, by_token=by_token)
        db.commit()
        return file

    @project_router.post("/preview", response_model=SetupPlanOut)
    def preview_project(
        project_id: UUID, payload: SetupImportIn, current_user: User = Depends(project_manage), db: Session = Depends(get_db),
    ) -> SetupPlanOut:
        """What importing the file into the project would create, change, remove, refuse and skip. Writes nothing."""
        project = project_or_404(db, project_id)
        org = db.get_one(Organization, project.organization_id)
        plan = _run(db, module_key=module_key, organization=org, project=project, user=current_user, payload=payload, apply=False)
        db.rollback()
        return _plan_out(plan)

    @project_router.post("/apply", response_model=SetupPlanOut, dependencies=[Depends(refuse_personal_access_token)])
    def apply_project(
        project_id: UUID, payload: SetupApplyIn, current_user: User = Depends(project_manage), db: Session = Depends(get_db),
    ) -> SetupPlanOut:
        """Imports the file into the project, as previewed. Needs a signed-in person."""
        project = project_or_404(db, project_id)
        org = db.get_one(Organization, project.organization_id)
        return _apply(db, module_key=module_key, organization=org, project=project, user=current_user, payload=payload)

    return org_router, project_router
