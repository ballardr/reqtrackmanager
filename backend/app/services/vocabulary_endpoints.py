"""
Module: services.vocabulary_endpoints

Registers the endpoints of one two-tier typed list (`services.type_vocabulary.TypeVocabulary`) on an organisation and a
project router, so every administered list (external systems, Product Feedback's request channels) behaves the same.

Responsibilities:
- `register_org_vocabulary`: list, create, reorder, rename / deactivate, delete (read needs `view_dependency`, changes call
  `require_admin`). `register_project_vocabulary`: effective list (any member; a project with no configuration shows its
  ancestor's and copies it on first change), create, override, reorder, delete / hide, list hidden, restore (`require_manage`;
  reorder, hide and restore use `services.type_vocabulary_routes`).
- `VocabularySchemas`: request and response schemas, swappable for lists with extra columns.

Neither registrar commits outside its own endpoint bodies; the gates are the caller's, so this file names no module role.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from types import GenericAlias
from typing import Any, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.user import User
from app.schemas.project import OrderMove
from app.schemas.type_vocabulary import (
    EffectiveTypeOut,
    HiddenTypeOut,
    OrgTypeCreate,
    OrgTypeOut,
    OrgTypeUpdate,
    ProjectTypeCreate,
    ProjectTypeOut,
    ProjectTypeOverrideUpdate,
    RestoreTypesOut,
    RestoreTypesRequest,
)
from app.services.audit import change_detail, log_event
from app.services.ordering import move_ordered
from app.services.type_vocabulary import EffectiveType, TypeVocabulary
from app.services.type_vocabulary_routes import (
    list_hidden_types,
    move_project_type,
    remove_project_type,
    restore_hidden_types,
)

OrgGate = Callable[[Session, User, UUID], None]
ProjectGate = Callable[[Session, User, Project], None]


@dataclass(frozen=True)
class VocabularySchemas:
    """The request and response schemas of a list's endpoints. A list with `extra_columns` supplies schemas whose
    fields carry them: the create and update bodies' fields named in `extra_columns` are written to the row, and a
    response model's fields named there are read from the row (or, for the effective list, `EffectiveType.extras`)."""

    org_create: type[OrgTypeCreate] = OrgTypeCreate
    org_update: type[OrgTypeUpdate] = OrgTypeUpdate
    org_out: type[OrgTypeOut] = OrgTypeOut
    effective_out: type[EffectiveTypeOut] = EffectiveTypeOut
    project_create: type[ProjectTypeCreate] = ProjectTypeCreate
    project_override: type[ProjectTypeOverrideUpdate] = ProjectTypeOverrideUpdate
    project_out: type[ProjectTypeOut] = ProjectTypeOut


def _extras_of(vocabulary: TypeVocabulary, payload: BaseModel) -> dict[str, Any]:
    """The `extra_columns` a request body sets (only those it actually sent)."""
    sent = payload.model_dump(exclude_unset=True)
    return {c: sent[c] for c in vocabulary.extra_columns if c in sent}


def _audit_values(vocabulary: TypeVocabulary, row: Any) -> dict[str, Any]:
    """An organisation or project entry's own values as the audit trail records them (an unset value is `None`)."""
    columns = ("name", "display_order", "sort_order", "is_active", "is_enabled", *vocabulary.extra_columns)
    return {c: _plain(getattr(row, c)) for c in columns if hasattr(row, c)}


def _plain(value: Any) -> Any:
    """`value` as JSON can hold it."""
    if isinstance(value, Enum):
        return value.value
    if value is None or isinstance(value, bool | int | float | str | list | dict):
        return value
    return str(value)


def _effective_out(schemas: VocabularySchemas, entry: EffectiveType) -> BaseModel:
    """One effective-list row in the list's response schema. A schema with an `own_extras` field is told which of the extra
    columns hold the project's own value."""
    fields = schemas.effective_out.model_fields
    values = {**entry.extras, "own_extras": sorted(entry.own_extras)}
    return schemas.effective_out(
        id=entry.id, name=entry.name, display_order=entry.display_order, is_enabled=entry.is_enabled, source=entry.source,
        **{k: v for k, v in values.items() if k in fields},
    )


F = TypeVar("F", bound=Callable[..., Any])


def _body(**types: type[BaseModel]) -> Callable[[F], F]:
    """Gives an endpoint function's parameters the request schemas of the list being registered (a list with extra
    columns supplies its own), which a static annotation cannot name because they are chosen per registration."""

    def apply(fn: F) -> F:
        fn.__annotations__.update(types)
        return fn

    return apply


def _list_of(model: type[BaseModel]) -> Any:
    """`list[model]` as a response model, for a model chosen per registration."""
    return GenericAlias(list, (model,))


def _as_conflict(fn: Callable[..., Any], *args: Any) -> Any:
    """Calls `fn`, translating `ValueError` (an entry still in use) into HTTP 409."""
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def register_org_vocabulary(
    router: APIRouter, *, path: str, vocabulary: TypeVocabulary, entity_type: str, view_dependency,
    require_admin: OrgGate, schemas: VocabularySchemas | None = None,
) -> None:
    """Adds the organisation-tier endpoints of `vocabulary` under `path` (e.g. `/external-systems`) to `router`.

    Args:
        router: The organisation router (`organization_id` in its prefix).
        path: The list's path under the router.
        vocabulary: The list.
        entity_type: The audit entity name and route-name stem.
        view_dependency: The FastAPI dependency gating every endpoint (who may open the list at all).
        require_admin: `(db, user, organization_id)` raising 403 unless the caller may change the list.
        schemas: Request and response schemas; the generic ones by default.
    """
    schemas = schemas or VocabularySchemas()
    org_model = vocabulary.org_model
    label = vocabulary.label

    def _get(db: Session, organization_id: UUID, type_id: UUID):
        row = db.get(org_model, type_id)
        if row is None or row.organization_id != organization_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{label} not found.")
        return row

    @router.get(path, response_model=_list_of(schemas.org_out), name=f"list_{entity_type}")
    def list_entries(organization_id: UUID, current_user: User = Depends(view_dependency), db: Session = Depends(get_db)):
        """The organisation's entries in order, inactive ones included (an administrator re-activates them)."""
        return db.scalars(
            select(org_model).where(org_model.organization_id == organization_id).order_by(org_model.sort_order, org_model.id)
        ).all()

    @router.post(path, response_model=schemas.org_out, status_code=status.HTTP_201_CREATED, name=f"create_{entity_type}")
    @_body(payload=schemas.org_create)
    def create_entry(
        organization_id: UUID, payload: OrgTypeCreate, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Adds an entry at the end of the order. Needs the list admin role; 400 on a duplicate name."""
        require_admin(db, current_user, organization_id)
        try:
            extras = _extras_of(vocabulary, payload)
            vocabulary.check_extras(db, organization_id, None, extras)
            row = vocabulary.create_org_type(db, organization_id, payload.name, **extras)
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        log_event(db, entity_type=entity_type, entity_id=row.id, action="created", actor_id=current_user.id,
                  organization_id=organization_id, detail={"name": row.name})
        db.commit()
        db.refresh(row)
        return row

    @router.post(path + "/{type_id}/move", response_model=schemas.org_out, name=f"move_{entity_type}")
    def move_entry(
        organization_id: UUID, type_id: UUID, payload: OrderMove, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Moves an entry one place up or down, or to a position. Needs the list admin role."""
        require_admin(db, current_user, organization_id)
        _get(db, organization_id, type_id)
        result = move_ordered(db, org_model, [org_model.organization_id == organization_id], type_id, payload)
        if result.moved:
            log_event(db, entity_type=entity_type, entity_id=type_id, action="reordered", actor_id=current_user.id,
                      organization_id=organization_id, detail=result.detail)
        db.commit()
        db.refresh(result.row)
        return result.row

    @router.patch(path + "/{type_id}", response_model=schemas.org_out, name=f"update_{entity_type}")
    @_body(payload=schemas.org_update)
    def update_entry(
        organization_id: UUID, type_id: UUID, payload: OrgTypeUpdate, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Renames and/or activates / deactivates an entry (records reference it by id, so a rename reaches them all)."""
        require_admin(db, current_user, organization_id)
        row = _get(db, organization_id, type_id)
        before = _audit_values(vocabulary, row)
        if payload.name is not None:
            clash = db.scalar(select(org_model.id).where(
                org_model.organization_id == organization_id, org_model.name == payload.name, org_model.id != type_id,
            ))
            if clash is not None:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, f"A {label.lower()} with this name already exists.")
            if payload.name != row.name:
                _as_conflict(vocabulary.require_name_free, db, organization_id, None, row.name)
            row.name = payload.name
        if payload.is_active is False and row.is_active:
            _as_conflict(vocabulary.require_name_not_required, db, organization_id, None, row.name)
        if payload.is_active is not None:
            row.is_active = payload.is_active
        extras = _extras_of(vocabulary, payload)
        try:
            vocabulary.check_extras(db, organization_id, None, extras)
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        for column, value in extras.items():
            setattr(row, column, value)
        log_event(db, entity_type=entity_type, entity_id=row.id, action="updated", actor_id=current_user.id,
                  organization_id=organization_id,
                  detail=change_detail(before, _audit_values(vocabulary, row), name=row.name))
        db.commit()
        db.refresh(row)
        return row

    @router.delete(path + "/{type_id}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{entity_type}")
    def delete_entry(
        organization_id: UUID, type_id: UUID, current_user: User = Depends(view_dependency), db: Session = Depends(get_db),
    ):
        """Deletes an entry; 409 while any record or project still uses it (deactivate it instead)."""
        require_admin(db, current_user, organization_id)
        row = _get(db, organization_id, type_id)
        before = _audit_values(vocabulary, row)
        _as_conflict(vocabulary.delete_org_type, db, row)
        log_event(db, entity_type=entity_type, entity_id=type_id, action="deleted", actor_id=current_user.id,
                  organization_id=organization_id, detail=change_detail(before, None, name=before.get("name")))
        db.commit()


def register_project_vocabulary(
    router: APIRouter, *, path: str, vocabulary: TypeVocabulary, entity_type: str, view_dependency,
    require_manage: ProjectGate, schemas: VocabularySchemas | None = None,
) -> None:
    """Adds the project-tier endpoints of `vocabulary` under `path` to `router` (prefix: a project in the URL).

    Args:
        router: The project router (`project_id` in its prefix).
        path: The list's path under the router.
        vocabulary: The list.
        entity_type: The audit entity name stem (`project_<entity_type>`) and route-name stem.
        view_dependency: The FastAPI dependency gating every endpoint (who may open the list at all).
        require_manage: `(db, user, project)` raising 403 unless the caller may change the project's list.
        schemas: Request and response schemas; the generic ones by default.
    """
    schemas = schemas or VocabularySchemas()

    def _project(db: Session, project_id: UUID) -> Project:
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
        return project

    _manage = require_manage

    def _own(db: Session, project: Project, type_ref_id: UUID | None = None) -> UUID | None:
        """Gives the project its own copy of an inherited list before it is changed (the caller commits), and
        translates an id taken from the inherited list to the copy's."""
        mapping = vocabulary.materialize_inherited(db, project.id)
        return mapping.get(type_ref_id, type_ref_id) if type_ref_id is not None else None

    @router.get(path, response_model=_list_of(schemas.effective_out), name=f"list_project_{entity_type}")
    def list_effective(project_id: UUID, current_user: User = Depends(view_dependency), db: Session = Depends(get_db)):
        """The project's effective list: organisation entries with overrides applied (hidden ones left out) plus
        the project's own. Open to any member so a picker can be filled."""
        project = _project(db, project_id)
        return [_effective_out(schemas, e) for e in vocabulary.resolve_effective(db, project_id, project.organization_id)]

    @router.post(path, response_model=schemas.project_out, status_code=status.HTTP_201_CREATED, name=f"create_project_{entity_type}")
    @_body(payload=schemas.project_create)
    def create_local(
        project_id: UUID, payload: ProjectTypeCreate, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Adds an entry of this project's own. Needs the triager role; 400 on a duplicate name."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        _own(db, project)
        try:
            extras = _extras_of(vocabulary, payload)
            vocabulary.check_extras(db, project.organization_id, project_id, extras)
            row = vocabulary.create_project_local(db, project_id, payload.name, display_order=payload.display_order, **extras)
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        log_event(db, entity_type=f"project_{entity_type}", entity_id=row.id, action="created", actor_id=current_user.id,
                  project_id=project_id, detail={"name": payload.name})
        db.commit()
        db.refresh(row)
        return row

    @router.put(path + "/{type_ref_id}", response_model=schemas.project_out, name=f"override_project_{entity_type}")
    @_body(payload=schemas.project_override)
    def override(
        project_id: UUID, type_ref_id: UUID, payload: ProjectTypeOverrideUpdate,
        current_user: User = Depends(view_dependency), db: Session = Depends(get_db),
    ):
        """Renames, reorders and/or enables / disables an entry here; an organisation entry gets its override row on
        first use. `type_ref_id` is an id from the effective list."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        type_ref_id = _own(db, project, type_ref_id) or type_ref_id
        try:
            row = vocabulary.get_or_create_project_type(db, project_id, project.organization_id, type_ref_id)
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        before = _audit_values(vocabulary, row)
        if payload.name is not None and payload.name != vocabulary.row_name(db, row):
            _as_conflict(vocabulary.require_name_free, db, project.organization_id, project_id, vocabulary.row_name(db, row))
        if payload.is_enabled is False and row.is_enabled:
            _as_conflict(
                vocabulary.require_name_not_required, db, project.organization_id, project_id, vocabulary.row_name(db, row),
            )
        extras = _extras_of(vocabulary, payload)
        try:
            vocabulary.check_extras(db, project.organization_id, project_id, extras)
        except ValueError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        vocabulary.set_override(
            db, row, name=payload.name, display_order=payload.display_order, is_enabled=payload.is_enabled, extras=extras,
        )
        log_event(db, entity_type=f"project_{entity_type}", entity_id=row.id, action="updated", actor_id=current_user.id,
                  project_id=project_id, detail=change_detail(before, _audit_values(vocabulary, row)))
        db.commit()
        db.refresh(row)
        return row

    @router.post(path + "/{type_ref_id}/move", response_model=_list_of(schemas.effective_out), name=f"move_project_{entity_type}")
    def move_effective_entry(
        project_id: UUID, type_ref_id: UUID, payload: OrderMove, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Moves an entry in this project's list, one place up or down or to a position, and returns the list. The
        organisation's order is unchanged."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        move_project_type(db, vocabulary, project, type_ref_id, payload, current_user, f"project_{entity_type}")
        return [_effective_out(schemas, e) for e in vocabulary.resolve_effective(db, project_id, project.organization_id)]

    @router.delete(path + "/{type_ref_id}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_project_{entity_type}")
    def delete_or_hide(
        project_id: UUID, type_ref_id: UUID, current_user: User = Depends(view_dependency), db: Session = Depends(get_db),
    ):
        """Deletes the project's own entry, or hides an organisation entry here (restore it with `POST .../restore`);
        existing records keep what they hold. 409 while a project's own entry is in use."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        type_ref_id = _own(db, project, type_ref_id) or type_ref_id
        remove_project_type(db, vocabulary, project, type_ref_id, current_user, f"project_{entity_type}")

    @router.get(path + "/hidden", response_model=list[HiddenTypeOut], name=f"list_hidden_project_{entity_type}")
    def hidden(project_id: UUID, current_user: User = Depends(view_dependency), db: Session = Depends(get_db)):
        """The organisation entries this project has hidden. Needs the triager role."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        return list_hidden_types(db, vocabulary, project)

    @router.post(path + "/restore", response_model=RestoreTypesOut, name=f"restore_project_{entity_type}")
    def restore(
        project_id: UUID, payload: RestoreTypesRequest, current_user: User = Depends(view_dependency),
        db: Session = Depends(get_db),
    ):
        """Shows hidden organisation entries here again: all, or only `org_type_ids`. Needs the triager role."""
        project = _project(db, project_id)
        _manage(db, current_user, project)
        _own(db, project)
        return restore_hidden_types(db, vocabulary, project, payload, current_user, f"project_{entity_type}")
