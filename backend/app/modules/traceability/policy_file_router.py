"""
Module: modules.traceability.policy_file_router

Routes that export governance policy to a file and import one with a preview, for an organisation's profiles
(`/orgs/{organization_id}/modules/traceability/policy-files/...`) and for a project's own profiles and policy
(`/projects/{project_id}/modules/traceability/policy-files/...`).

Responsibilities:
- `export`: the file for the profiles named (all when none), audited as one event with counts.
- `preview`: the plan an import would carry out, writing nothing.
- `apply`: the same plan, kept. Refused for a personal access token and for a preview the data has moved away from.

Design decisions:
- The right to export, preview and apply is the right to manage the destination's governance; a policy kind needing another
  right (traceability rules and matrices) is skipped for an importer who lacks it, never refused wholesale.
- Preview and apply call the one function (`policy_file.run`), so what was previewed is what is applied; the apply carries the
  preview's fingerprint and a 409 asks the person to preview again when it no longer matches.
- Applying needs a signed-in person: a token may export and preview, not write (the rule that a token cannot loosen
  approval restrictions or change access).

Dependencies: `modules.traceability.policy_file`, `policy_file_schemas`, `services.rbac` (gates), `services.request_memo`.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token, used_personal_access_token
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.traceability import policy_file
from app.modules.traceability._shared import MANAGE_ORG_GOVERNANCE, MANAGE_PROJECT_GOVERNANCE, TRACEABILITY_MODULE_KEY
from app.modules.traceability.policy_file_schemas import PlanOut, PolicyApplyIn, PolicyImportIn
from app.services.lookups import project_or_404
from app.services.rbac import require_org_module_enabled, require_permission, require_project_module_enabled

org_routes = APIRouter()
project_routes = APIRouter()

_org_manage = require_permission(MANAGE_ORG_GOVERNANCE)
_project_manage = require_permission(MANAGE_PROJECT_GOVERNANCE)
_org_guards = [Depends(require_org_module_enabled(TRACEABILITY_MODULE_KEY))]
_project_guards = [Depends(require_project_module_enabled(TRACEABILITY_MODULE_KEY))]


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    """The organisation, or 404."""
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _plan_out(plan: policy_file.Plan) -> PlanOut:
    """The plan as the API shape."""
    body = asdict(plan)
    return PlanOut.model_validate({**body, "can_apply": policy_file.has_changes(plan)})


def _selections(payload: PolicyImportIn) -> list[policy_file.Selection]:
    """The person's per-profile choices."""
    return [policy_file.Selection(s.file_name, (s.target_name or "").strip() or None, s.include) for s in payload.selections]


def _run(
    db: Session, *, organization: Organization, project: Project | None, user: User, payload: PolicyImportIn, apply: bool,
) -> policy_file.Plan:
    """Plans (and, for an apply, writes) the import."""
    return policy_file.run(
        db, organization=organization, project=project, user=user, file=payload.file.model_dump(),
        selections=_selections(payload), include_own_policies=payload.include_own_policies, apply=apply,
        replace=payload.replace,
    )


def _apply(
    db: Session, *, organization: Organization, project: Project | None, user: User, payload: PolicyApplyIn,
) -> PlanOut:
    """Previews, compares the fingerprint with the person's, applies and commits.

    Raises:
        HTTPException: 409 when the plan no longer matches the preview the person saw.
    """
    seen = _run(db, organization=organization, project=project, user=user, payload=payload, apply=False)
    if seen.digest != payload.preview_digest:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "The policy has changed since the preview. Preview the import again.")
    plan = _run(db, organization=organization, project=project, user=user, payload=payload, apply=True)
    db.commit()
    return _plan_out(plan)


@org_routes.get("/policy-files/export", dependencies=_org_guards)
def export_org_policy_file(
    organization_id: UUID, profile_id: list[UUID] | None = Query(default=None), kind: list[str] | None = Query(default=None),
    current_user: User = Depends(_org_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """The policy file of the organisation's profiles: those named by `profile_id` (repeatable), else all, limited to the
    policy kinds named by `kind` (repeatable, `<module>:<key>`) when given."""
    org = _org_or_404(db, organization_id)
    file = policy_file.export_file(db, org, None, profile_id, kinds=kind)
    policy_file.log_export(db, organization=org, project=None, file=file, actor_id=current_user.id, by_token=by_token)
    db.commit()
    return file


@org_routes.post("/policy-files/preview", response_model=PlanOut, dependencies=_org_guards)
def preview_org_policy_import(
    organization_id: UUID, payload: PolicyImportIn, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> PlanOut:
    """What importing the file into the organisation's profiles would create, change, refuse and skip. Writes nothing."""
    org = _org_or_404(db, organization_id)
    plan = _run(db, organization=org, project=None, user=current_user, payload=payload, apply=False)
    db.rollback()
    return _plan_out(plan)


@org_routes.post(
    "/policy-files/apply", response_model=PlanOut, dependencies=[*_org_guards, Depends(refuse_personal_access_token)],
)
def apply_org_policy_import(
    organization_id: UUID, payload: PolicyApplyIn, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> PlanOut:
    """Imports the file into the organisation's profiles, as previewed. Needs a signed-in person."""
    return _apply(db, organization=_org_or_404(db, organization_id), project=None, user=current_user, payload=payload)


@project_routes.get("/policy-files/export", dependencies=_project_guards)
def export_project_policy_file(
    project_id: UUID, profile_id: list[UUID] | None = Query(default=None), kind: list[str] | None = Query(default=None),
    include_own_policies: bool = True, scope: Literal["own", "in_effect"] = "own",
    current_user: User = Depends(_project_manage), by_token: bool = Depends(used_personal_access_token),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """The policy file of the project: with `scope=own` its own profiles (those named by `profile_id`, else all) and its own
    policy; with `scope=in_effect` every profile whose policy applies to it and the own policy it follows. `kind`
    (repeatable) limits the file to those policy kinds."""
    project = project_or_404(db, project_id)
    org = db.get_one(Organization, project.organization_id)
    file = policy_file.export_file(
        db, org, project, profile_id, include_own_policies=include_own_policies, kinds=kind, scope=scope,
    )
    policy_file.log_export(db, organization=org, project=project, file=file, actor_id=current_user.id, by_token=by_token)
    db.commit()
    return file


@project_routes.post("/policy-files/preview", response_model=PlanOut, dependencies=_project_guards)
def preview_project_policy_import(
    project_id: UUID, payload: PolicyImportIn, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> PlanOut:
    """What importing the file into the project's own profiles and policy would create, change, refuse and skip."""
    project = project_or_404(db, project_id)
    org = db.get_one(Organization, project.organization_id)
    plan = _run(db, organization=org, project=project, user=current_user, payload=payload, apply=False)
    db.rollback()
    return _plan_out(plan)


@project_routes.post(
    "/policy-files/apply", response_model=PlanOut, dependencies=[*_project_guards, Depends(refuse_personal_access_token)],
)
def apply_project_policy_import(
    project_id: UUID, payload: PolicyApplyIn, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> PlanOut:
    """Imports the file into the project's own profiles and policy, as previewed. Needs a signed-in person."""
    project = project_or_404(db, project_id)
    org = db.get_one(Organization, project.organization_id)
    return _apply(db, organization=org, project=project, user=current_user, payload=payload)
