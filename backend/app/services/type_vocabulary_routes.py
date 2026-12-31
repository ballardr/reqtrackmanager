"""
Module: services.type_vocabulary_routes

The shared bodies of the project-side endpoints every typed vocabulary offers: "delete" a type (hides an organisation
default, deletes a project-local type), list hidden defaults, restore them (`HideableVocabulary`), and move an entry of the
project's list (`MovableVocabulary`). A module's router
keeps its own paths, permission dependency and audit entity name, so these actions cannot drift between vocabularies.

Takes any `vocabulary` with `remove_type`, `list_hidden` and `restore_hidden` (`TypeVocabulary`, or the Pain Point adapter
in `modules.context_strategy.service`).
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.schemas.project import OrderMove
from app.schemas.type_vocabulary import HiddenTypeOut, RestoreTypesOut, RestoreTypesRequest
from app.services.audit import log_event
from app.services.ordering import OrderedMove


class HideableVocabulary(Protocol):
    """What the endpoint bodies need from a vocabulary."""

    label: str

    def remove_type(self, db: Session, project_id: UUID, organization_id: UUID, type_ref_id: UUID) -> tuple[str, UUID]: ...
    def list_hidden(self, db: Session, project_id: UUID, organization_id: UUID) -> list: ...
    def restore_hidden(
        self, db: Session, project_id: UUID, organization_id: UUID, org_type_ids: set[UUID] | None = None,
    ) -> list: ...


class MovableVocabulary(Protocol):
    """What `move_project_type` needs from a vocabulary."""

    label: str

    def move_type(
        self, db: Session, project_id: UUID, organization_id: UUID, type_ref_id: UUID, move: OrderMove,
    ) -> OrderedMove: ...


def move_project_type(
    db: Session, vocabulary: MovableVocabulary, project: Project, type_ref_id: UUID, move: OrderMove, actor: User,
    entity_type: str,
) -> None:
    """Moves an entry of the project's effective list, audits a change of place as one event and commits.

    Raises:
        HTTPException: 404 if the id is no type of this project; 400 if the position is beyond the last entry.
    """
    try:
        result = vocabulary.move_type(db, project.id, project.organization_id, type_ref_id, move)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{vocabulary.label} not found.") from exc
    if result.moved:
        log_event(db, entity_type=entity_type, entity_id=result.row.id, action="reordered", actor_id=actor.id,
                  project_id=project.id, detail=result.detail)
    db.commit()


def remove_project_type(
    db: Session, vocabulary: HideableVocabulary, project: Project, type_ref_id: UUID, actor: User, entity_type: str,
) -> None:
    """Deletes a project-local type or hides an organisation default, audits it and commits.

    Raises:
        HTTPException: 404 if the id is no type of this project; 409 if a local
            type is still in use.
    """
    try:
        action, entity_id = vocabulary.remove_type(db, project.id, project.organization_id, type_ref_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{vocabulary.label} not found.") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    # Hiding an organisation default is also part of the organisation's audit log; deleting a project's own row is not.
    log_event(db, entity_type=entity_type, entity_id=entity_id, action=action, actor_id=actor.id, project_id=project.id,
              organization_id=project.organization_id, organization_control=action == "hidden")
    db.commit()


def list_hidden_types(db: Session, vocabulary: HideableVocabulary, project: Project) -> list[HiddenTypeOut]:
    """The organisation defaults hidden in the project."""
    return [HiddenTypeOut.model_validate(t) for t in vocabulary.list_hidden(db, project.id, project.organization_id)]


def restore_hidden_types(
    db: Session, vocabulary: HideableVocabulary, project: Project, payload: RestoreTypesRequest, actor: User,
    entity_type: str,
) -> RestoreTypesOut:
    """Shows hidden organisation defaults again (all, or those in `payload`), audits each and commits."""
    wanted = None if payload.org_type_ids is None else set(payload.org_type_ids)
    restored = vocabulary.restore_hidden(db, project.id, project.organization_id, wanted)
    for org_type in restored:
        log_event(db, entity_type=entity_type, entity_id=org_type.id, action="restored", actor_id=actor.id,
                  project_id=project.id, organization_id=project.organization_id, organization_control=True)
    db.commit()
    return RestoreTypesOut(restored=[HiddenTypeOut.model_validate(t) for t in restored])
