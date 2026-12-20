"""
Module: modules.stakeholders.project_router

Project-scoped API for the Stakeholders & Personas module, mounted at
`/api/v1/projects/{project_id}/modules/stakeholders`: project Persona CRUD/lifecycle/comments/files,
the project's Persona type vocabulary, and the per-project weight and visibility overrides of an org persona.

Reads return the project's own personas and the organisation's live org-scoped ones, each with the
project's `effective_weight`. Mutations target project-scoped personas only; an org persona is edited
through the org router. The overrides are the exceptions: a project may override the weight of any
persona it can see and hide an org persona (nearest ancestor project's setting wins). A hidden persona
is absent from the list and 404s, so it cannot be scored or linked; `include_hidden=true` lists it for the manage UI.

RBAC: sub-component enablement to view, `_shared.require_persona_manage` to change anything. Files
resolve through `service.resolve_persona_file_project_id`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.user import User
from app.modules.stakeholders import _shared as sh
from app.modules.stakeholders._principals import PERSONA_PRINCIPAL_FIELDS, versions_out
from app.modules.stakeholders.enums import PersonaScope, PersonaStatus
from app.modules.stakeholders.models import Persona
from app.modules.stakeholders.schemas import (
    PersonaCommentCreate,
    PersonaCommentOut,
    PersonaCommentUpdate,
    PersonaCreate,
    PersonaOut,
    PersonaTransitionRequest,
    PersonaUpdate,
    PersonaVersionOut,
    PersonaWeightSet,
    VisibilitySet,
)
from app.modules.stakeholders.service import (
    PERSONA_ARTEFACT_TYPE,
    PERSONA_TYPES,
    archive_persona,
    clear_project_persona_visibility,
    clear_project_persona_weight,
    get_current_persona_version,
    project_personas,
    set_project_persona_visibility,
    set_project_persona_weight,
    unarchive_persona,
)
from app.schemas.file import FileAssetOut
from app.schemas.type_vocabulary import (
    EffectiveTypeOut,
    HiddenTypeOut,
    ProjectTypeCreate,
    ProjectTypeOut,
    ProjectTypeOverrideUpdate,
    RestoreTypesOut,
    RestoreTypesRequest,
)
from app.services.audit import log_event
from app.services.comment_reaction_routes import add_reaction_routes
from app.services.lookups import project_or_404
from app.services.project_scope import ProjectScope
from app.services.rbac import require_project_subcomponent_enabled
from app.services.tags import TagFilter
from app.services.type_vocabulary_routes import list_hidden_types, remove_project_type, restore_hidden_types

router = APIRouter(prefix="/api/v1/projects/{project_id}/modules/stakeholders", tags=["stakeholders-project"])

_SCOPE = PersonaScope.PROJECT
_require_view = require_project_subcomponent_enabled("stakeholders", "persona")


def _project(db: Session, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def _get(db: Session, project_id: UUID, persona_id: UUID) -> Persona:
    """A project-scoped persona of this project (404 for anything else)."""
    return sh.get_persona_in_scope(db, _SCOPE, project_id=project_id, persona_id=persona_id)


def _get_visible(db: Session, project: Project, persona_id: UUID) -> Persona:
    """A persona this project can read: its own, or its organisation's unless hidden from it."""
    return sh.get_visible_persona(db, project, persona_id)


def _get_org_persona(db: Session, project: Project, persona_id: UUID) -> Persona:
    """An org persona of the project's organisation, hidden or not (404 otherwise)."""
    return sh.get_persona_in_scope(
        db, PersonaScope.ORGANIZATION, organization_id=project.organization_id, persona_id=persona_id
    )


def _require_manage(db: Session, user: User, project: Project) -> None:
    sh.require_persona_manage(db, user, _SCOPE, organization_id=project.organization_id, project_id=project.id)


def _out(db: Session, persona: Persona, project_id: UUID) -> PersonaOut:
    return sh.persona_to_out(db, persona, get_current_persona_version(db, persona.id), project_id=project_id)


# --- Persona type vocabulary (project half) ----------------------------------


@router.get("/persona-types", response_model=list[EffectiveTypeOut])
def list_project_persona_types(project_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db)):
    """The project's effective Persona type list (org types with overrides
    applied, plus project-local ones). Open to any project member so a type
    picker can be populated."""
    project = _project(db, project_id)
    return PERSONA_TYPES.resolve_effective(db, project_id, project.organization_id)


@router.post("/persona-types", response_model=ProjectTypeOut, status_code=status.HTTP_201_CREATED)
def create_project_local_persona_type(
    project_id: UUID, payload: ProjectTypeCreate, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    try:
        row = PERSONA_TYPES.create_project_local(db, project_id, payload.name, display_order=payload.display_order)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    log_event(db, entity_type="project_persona_type", entity_id=row.id, action="created", actor_id=current_user.id,
              project_id=project_id, detail={"name": payload.name})
    db.commit()
    db.refresh(row)
    return row


@router.put("/persona-types/{type_ref_id}", response_model=ProjectTypeOut)
def override_project_persona_type(
    project_id: UUID, type_ref_id: UUID, payload: ProjectTypeOverrideUpdate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Partial override of a type here. `type_ref_id` is an
    `EffectiveTypeOut.id`: an org type gets its override row on first use."""
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    try:
        row = PERSONA_TYPES.get_or_create_project_type(db, project_id, project.organization_id, type_ref_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    PERSONA_TYPES.set_override(db, row, name=payload.name, display_order=payload.display_order, is_enabled=payload.is_enabled)
    log_event(db, entity_type="project_persona_type", entity_id=row.id, action="updated", actor_id=current_user.id,
              project_id=project_id)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/persona-types/{type_ref_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_persona_type(
    project_id: UUID, type_ref_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Deletes a project-local type, or hides an organisation default in this
    project (restore it with `POST /persona-types/restore`); `type_ref_id` is an
    `EffectiveTypeOut.id`. Hiding keeps the project's row, so existing records
    are unaffected. 409 while a project-local type is still in use."""
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    remove_project_type(db, PERSONA_TYPES, project, type_ref_id, current_user, "project_persona_type")


@router.get("/persona-types/hidden", response_model=list[HiddenTypeOut])
def list_hidden_project_persona_types(
    project_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """The organisation defaults this project has hidden. Needs the manage role."""
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    return list_hidden_types(db, PERSONA_TYPES, project)


@router.post("/persona-types/restore", response_model=RestoreTypesOut)
def restore_hidden_project_persona_types(
    project_id: UUID, payload: RestoreTypesRequest, current_user: User = Depends(_require_view),
    db: Session = Depends(get_db),
):
    """Shows hidden organisation defaults in this project again: every one, or
    only `org_type_ids`. Needs the manage role."""
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    return restore_hidden_types(db, PERSONA_TYPES, project, payload, current_user, "project_persona_type")


# --- Persona CRUD ------------------------------------------------------------


@router.post("/personas", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
def create_project_persona(
    project_id: UUID, payload: PersonaCreate, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Creates a project-scoped persona in `DRAFT`. Requires the persona
    owner role (or FGAC grant)."""
    project = _project(db, project_id)
    _require_manage(db, current_user, project)
    return sh.create_persona_from_payload(
        db, _SCOPE, payload, current_user, organization_id=project.organization_id, project_id=project_id,
    )


@router.get("/personas", response_model=list[PersonaOut])
def list_project_personas(
    project_id: UUID, include_archived: bool = False, include_org: bool = True, include_hidden: bool = False,
    tag_filter: TagFilter = Depends(), current_user: User = Depends(_require_view), db: Session = Depends(get_db),
    project_scope: ProjectScope = Depends(),
):
    """The project's personas, plus the organisation's unless `include_org=false`.
    Org personas hidden from the project are left out unless `include_hidden=true`
    (the manage UI), where they carry `project_hidden`."""

    def rows_for(pid: UUID) -> list:
        """This endpoint's rows for one project of the scope."""
        project = _project(db, pid)
        personas = project_personas(
            db, project, include_archived=include_archived, include_org=include_org, include_hidden=include_hidden
        )
        personas = tag_filter.keep(db, pid, PERSONA_ARTEFACT_TYPE, personas)
        return sh.personas_to_out(db, personas, project_id=pid)

    return project_scope.collect(
        db, project_or_404(db, project_id), current_user.id, PERSONA_ARTEFACT_TYPE, rows_for,
        gate=("stakeholders", "persona"),
    )


@router.get("/personas/{persona_id}", response_model=PersonaOut)
def get_project_persona(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return _out(db, _get_visible(db, _project(db, project_id), persona_id), project_id)


@router.put("/personas/{persona_id}", response_model=PersonaOut)
def update_project_persona(
    project_id: UUID, persona_id: UUID, payload: PersonaUpdate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    return sh.update_persona_from_payload(
        db, persona, payload, current_user, organization_id=project.organization_id, project_id=project_id,
    )


@router.get("/personas/{persona_id}/versions", response_model=list[PersonaVersionOut])
def list_project_persona_versions(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return versions_out(
        db, PersonaVersionOut, _get_visible(db, _project(db, project_id), persona_id).versions, PERSONA_PRINCIPAL_FIELDS,
    )


@router.post("/personas/{persona_id}/archive", response_model=PersonaOut)
def archive_project_persona(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    archive_persona(db, persona, current_user)
    log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action="archived",
              actor_id=current_user.id, project_id=project_id)
    db.commit()
    return _out(db, persona, project_id)


@router.post("/personas/{persona_id}/unarchive", response_model=PersonaOut)
def unarchive_project_persona(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    unarchive_persona(db, persona, current_user)
    log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action="unarchived",
              actor_id=current_user.id, project_id=project_id)
    db.commit()
    return _out(db, persona, project_id)


@router.post("/personas/{persona_id}/activate", response_model=PersonaOut)
def activate_project_persona(
    project_id: UUID, persona_id: UUID, payload: PersonaTransitionRequest | None = None,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """`DRAFT` -> `ACTIVE`, or Reinstate for a withdrawn record."""
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    return sh.transition_persona_endpoint(
        db, persona, PersonaStatus.ACTIVE, current_user, action="activated",
        comment=payload.comment if payload else None, project_id=project_id,
    )


@router.post("/personas/{persona_id}/retire", response_model=PersonaOut)
def retire_project_persona(
    project_id: UUID, persona_id: UUID, payload: PersonaTransitionRequest | None = None,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """`ACTIVE` -> `WITHDRAWN` with the reason Retired."""
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    return sh.transition_persona_endpoint(
        db, persona, PersonaStatus.WITHDRAWN, current_user, action="withdrawn",
        comment=payload.comment if payload else None, project_id=project_id,
    )


# --- Weight override ---------------------------------------------------------


@router.put("/personas/{persona_id}/weight", response_model=PersonaOut)
def set_project_persona_weight_endpoint(
    project_id: UUID, persona_id: UUID, payload: PersonaWeightSet,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Sets this project's weight override for a persona it can see (its own
    or an org persona)."""
    project = _project(db, project_id)
    persona = _get_visible(db, project, persona_id)
    _require_manage(db, current_user, project)
    set_project_persona_weight(db, project_id, persona.id, payload.weight)
    log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action="weight_override_set",
              actor_id=current_user.id, project_id=project_id, detail={"weight": payload.weight})
    db.commit()
    return _out(db, persona, project_id)


@router.delete("/personas/{persona_id}/weight", response_model=PersonaOut)
def clear_project_persona_weight_endpoint(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Removes this project's weight override, reverting to inherited/own weight."""
    project = _project(db, project_id)
    persona = _get_visible(db, project, persona_id)
    _require_manage(db, current_user, project)
    if clear_project_persona_weight(db, project_id, persona.id):
        log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action="weight_override_cleared",
                  actor_id=current_user.id, project_id=project_id)
    db.commit()
    return _out(db, persona, project_id)


# --- Visibility override (hide an org persona from this project) ------------


@router.put("/personas/{persona_id}/visibility", response_model=PersonaOut)
def set_project_persona_visibility_endpoint(
    project_id: UUID, persona_id: UUID, payload: VisibilitySet,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Hides an org persona from this project (`hidden=true`) or, if a parent
    project hides it, shows it again here (`hidden=false`). Writes only this
    project's override; the shared persona, its links and weights are untouched."""
    project = _project(db, project_id)
    persona = _get_org_persona(db, project, persona_id)
    _require_manage(db, current_user, project)
    sh.apply_value_error_as_conflict(set_project_persona_visibility, db, project, persona, payload.hidden)
    log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id,
              action="visibility_hidden" if payload.hidden else "visibility_shown", actor_id=current_user.id,
              project_id=project_id)
    db.commit()
    return _out(db, persona, project_id)


@router.delete("/personas/{persona_id}/visibility", response_model=PersonaOut)
def clear_project_persona_visibility_endpoint(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """Removes this project's own override, reverting to the inherited (else visible) state."""
    project = _project(db, project_id)
    persona = _get_org_persona(db, project, persona_id)
    _require_manage(db, current_user, project)
    if clear_project_persona_visibility(db, project_id, persona.id):
        log_event(db, entity_type=PERSONA_ARTEFACT_TYPE, entity_id=persona.id, action="visibility_reset",
                  actor_id=current_user.id, project_id=project_id)
    db.commit()
    return _out(db, persona, project_id)


# --- Comments ----------------------------------------------------------------


@router.post("/personas/{persona_id}/comments", response_model=PersonaCommentOut, status_code=status.HTTP_201_CREATED)
def add_project_persona_comment(
    project_id: UUID, persona_id: UUID, payload: PersonaCommentCreate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    persona = _get_visible(db, _project(db, project_id), persona_id)
    return sh.add_comment(db, persona, current_user, payload.body, project_id=project_id)


@router.get("/personas/{persona_id}/comments", response_model=list[PersonaCommentOut])
def list_project_persona_comments(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return sh.list_comments(db, _get_visible(db, _project(db, project_id), persona_id), current_user)


@router.patch("/personas/{persona_id}/comments/{comment_id}", response_model=PersonaCommentOut)
def edit_project_persona_comment(
    project_id: UUID, persona_id: UUID, comment_id: UUID, payload: PersonaCommentUpdate,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    persona = _get_visible(db, _project(db, project_id), persona_id)
    return sh.edit_comment(db, persona, comment_id, current_user, payload.body, project_id=project_id)


@router.delete("/personas/{persona_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_persona_comment(
    project_id: UUID, persona_id: UUID, comment_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    """The comment's author, or a person with `manage` on the type; its files are deleted with it."""
    persona = _get_visible(db, _project(db, project_id), persona_id)
    sh.delete_comment(db, persona, comment_id, current_user, project_id=project_id)


add_reaction_routes(
    router, sh.PERSONA_ATTACHMENTS, collection="/personas", record_param="persona_id", view=_require_view,
    get_record=lambda db, ids, user: _get_visible(db, _project(db, ids["project_id"]), ids["persona_id"]),
)


@router.post("/personas/{persona_id}/comments/{comment_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_project_persona_comment_attachment(
    project_id: UUID, persona_id: UUID, comment_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get_visible(db, project, persona_id)
    return await sh.attach_to_comment(
        db, persona, comment_id, current_user, file, organization_id=project.organization_id, project_id=project_id,
    )


@router.delete("/personas/{persona_id}/comments/{comment_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_persona_comment_attachment(
    project_id: UUID, persona_id: UUID, comment_id: UUID, file_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    persona = _get_visible(db, _project(db, project_id), persona_id)
    sh.remove_comment_attachment(db, persona, comment_id, file_id, current_user, project_id=project_id)


# --- Direct files ------------------------------------------------------------


@router.post("/personas/{persona_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_project_persona_file(
    project_id: UUID, persona_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    return await sh.attach_file(db, persona, current_user, file, organization_id=project.organization_id, project_id=project_id)


@router.get("/personas/{persona_id}/files", response_model=list[FileAssetOut])
def list_project_persona_files(
    project_id: UUID, persona_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    return sh.list_files(db, _get_visible(db, _project(db, project_id), persona_id))


@router.delete("/personas/{persona_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_project_persona_file(
    project_id: UUID, persona_id: UUID, file_id: UUID,
    current_user: User = Depends(_require_view), db: Session = Depends(get_db),
):
    project = _project(db, project_id)
    persona = _get(db, project_id, persona_id)
    _require_manage(db, current_user, project)
    sh.unlink_file(db, persona, file_id, current_user, project_id=project_id)
