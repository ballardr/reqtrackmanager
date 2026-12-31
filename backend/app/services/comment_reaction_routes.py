"""
Module: services.comment_reaction_routes

Adds the two reaction routes (`PUT` and `DELETE .../comments/{comment_id}/reaction`) to a record type's comment routes,
so every type with an `AttachmentKit` reacts to comments through one implementation and one response shape instead of
a pair of handlers per type.

Responsibilities:
- `add_reaction_routes`: register both routes on a router for one kit.

Design decisions:
- The record is found by the caller's own lookup (`get_record`) from the request's path ids, and access by the caller's
  own dependency (`view`), so a type keeps its module gate, project or organisation scope and not-found behaviour.
- The audit scope is the path's project or, for an organisation-scoped route, its organisation.

Dependencies: `services.module_attachments`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services import module_attachments as att


def add_reaction_routes(
    router: APIRouter, kit: att.AttachmentKit, *, record_param: str, view: Callable[..., User],
    get_record: Callable[[Session, dict[str, UUID], User], Any], collection: str = "",
) -> None:
    """Registers `PUT` and `DELETE {collection}/{record_param}/comments/{comment_id}/reaction` on `router`.

    Args:
        router: The type's comment router (its prefix already holds the project or organisation path).
        kit: The type's `AttachmentKit`.
        record_param: Name of the record id in the path (e.g. `"decision_id"`).
        view: The dependency that authorises a person who may open the record (the type's view gate).
        get_record: Loads the record from the request's path ids (all of them, as UUIDs) and the caller, or raises 404.
        collection: The path segment before the record id (e.g. `"/strategies"`); empty when the record id follows the
            router's prefix directly.
    """

    def scope_of(ids: dict[str, UUID]) -> dict[str, UUID]:
        """The audit scope named by the path."""
        return {"project_id": ids["project_id"]} if "project_id" in ids else {"organization_id": ids["organization_id"]}

    def handler(reacted: bool) -> Callable[..., None]:
        """The route function that sets (`True`) or clears (`False`) the caller's reaction."""

        def route(
            request: Request, comment_id: UUID, current_user: User = Depends(view), db: Session = Depends(get_db),
        ) -> None:
            ids = {name: UUID(str(value)) for name, value in request.path_params.items() if name.endswith("_id")}
            record = get_record(db, ids, current_user)
            att.react_to_comment(db, kit, record, comment_id, current_user, reacted=reacted, **scope_of(ids))

        return route

    path = f"{collection}/{{{record_param}}}/comments/{{comment_id}}/reaction"
    router.add_api_route(
        path, handler(True), methods=["PUT"], status_code=status.HTTP_204_NO_CONTENT,
        name=f"react_to_{kit.artefact_type}_comment", summary=f"React to a {kit.label} comment",
    )
    router.add_api_route(
        path, handler(False), methods=["DELETE"], status_code=status.HTTP_204_NO_CONTENT,
        name=f"unreact_to_{kit.artefact_type}_comment", summary=f"Remove a reaction from a {kit.label} comment",
    )
