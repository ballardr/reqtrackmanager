"""
Module: modules.architecture.folder_routes

Folder endpoints, added to the project router (`add_project_folder_routes`) and the organisation router
(`add_org_folder_routes`). Each kind has its own routes (`/element-folders`, `/connection-folders`, `/diagram-folders`,
`/symbol-folders`) so the matching sub-component and manage permission gate it, and `records.RuleError` maps to its
HTTP status.

The diagram tree holds block diagrams and state machine diagrams: it is there while either sub-component is on, is changed
by whoever may manage either type, and counts and moves only the types that are on and that the caller may manage.

RBAC: project folders are readable by members with the kind's sub-component enabled and changed by the project
`architect`; symbol folders belong to the symbol library (Types and symbols sub-component, `architecture_admin`).
Organisation element and symbol folders are read and changed by `architecture_org_admin`. Every lookup is scoped to the
owner in the URL, so another owner's folder ids look absent.
"""

from __future__ import annotations

import uuid
from typing import NamedTuple

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.architecture import folders
from app.modules.architecture._shared import (
    CONNECTION_MANAGE_PERMISSION,
    DIAGRAM_MANAGE_PERMISSION,
    ELEMENT_MANAGE_PERMISSION,
    STATE_MACHINE_MANAGE_PERMISSION,
    require_architect,
    require_architecture_admin,
    require_architecture_org_admin,
)
from app.modules.architecture.enums import FolderKind
from app.modules.architecture.models import ArchitectureFolder
from app.modules.architecture.record_routes import as_http
from app.modules.architecture.records import ElementOwner
from app.modules.architecture.schemas import FolderCreate, FolderMove, FolderMoveOut, FolderOut, FolderUpdate
from app.modules.architecture.service import (
    ARCHITECTURE_MODULE_KEY,
    CONNECTION_ARTEFACT_TYPE,
    CONNECTION_SUBCOMPONENT_KEY,
    DIAGRAM_ARTEFACT_TYPE,
    DIAGRAM_SUBCOMPONENT_KEY,
    ELEMENT_ARTEFACT_TYPE,
    ELEMENT_SUBCOMPONENT_KEY,
    STATE_MACHINE_ARTEFACT_TYPE,
    STATE_MACHINE_SUBCOMPONENT_KEY,
    TYPE_SUBCOMPONENT_KEY,
)
from app.modules.architecture.visibility import Viewer
from app.modules.registry import is_module_subcomponent_enabled
from app.services.lookups import project_or_404
from app.services.rbac import require_org_subcomponent_enabled, require_project_any_subcomponent_enabled


class _Gate(NamedTuple):
    """One type of record a kind of folder holds, with what gates it in a project."""

    record_type: str | None
    subcomponent: str
    #: `None`: the symbol library's `architecture_admin` role, which also manages the project's types.
    permission: str | None


#: What each kind of folder holds in a project. The diagram tree holds two record types, each behind its own sub-component.
_KINDS: dict[FolderKind, tuple[_Gate, ...]] = {
    FolderKind.ELEMENT: (_Gate(ELEMENT_ARTEFACT_TYPE, ELEMENT_SUBCOMPONENT_KEY, ELEMENT_MANAGE_PERMISSION),),
    FolderKind.CONNECTION: (_Gate(CONNECTION_ARTEFACT_TYPE, CONNECTION_SUBCOMPONENT_KEY, CONNECTION_MANAGE_PERMISSION),),
    FolderKind.DIAGRAM: (
        _Gate(DIAGRAM_ARTEFACT_TYPE, DIAGRAM_SUBCOMPONENT_KEY, DIAGRAM_MANAGE_PERMISSION),
        _Gate(STATE_MACHINE_ARTEFACT_TYPE, STATE_MACHINE_SUBCOMPONENT_KEY, STATE_MACHINE_MANAGE_PERMISSION),
    ),
    FolderKind.SYMBOL: (_Gate(None, TYPE_SUBCOMPONENT_KEY, None),),
}

#: The kinds of the organisation's own folders, with the sub-component that gates each.
_ORG_KINDS: dict[FolderKind, str] = {FolderKind.ELEMENT: ELEMENT_SUBCOMPONENT_KEY, FolderKind.SYMBOL: TYPE_SUBCOMPONENT_KEY}


def add_project_folder_routes(router: APIRouter) -> None:
    """Adds the folder routes of a project's elements, connections, diagrams and symbols to `router` (the project router)."""
    for kind, gates in _KINDS.items():
        view = require_project_any_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, tuple(g.subcomponent for g in gates))
        _add_project_kind(router, kind, view, gates)


def _add_project_kind(router: APIRouter, kind: FolderKind, view, gates: tuple[_Gate, ...]) -> None:
    base = f"/{kind.value}-folders"

    def enabled(db: Session, project_id: uuid.UUID) -> list[_Gate]:
        """The record types of the kind that are switched on in the project (all of a kind with one type: `view` checked it)."""
        if len(gates) == 1:
            return list(gates)
        return [g for g in gates if is_module_subcomponent_enabled(db, project_id, ARCHITECTURE_MODULE_KEY, g.subcomponent)]

    def types_of(found: list[_Gate]) -> frozenset[str] | None:
        """The record types of `found`, or `None` for the symbol library, whose rows have no record type."""
        return frozenset(g.record_type for g in found if g.record_type is not None) or None

    def managed(db: Session, user: User, project: Project) -> list[_Gate]:
        """The record types the caller may manage; the refusal of the last one when there is none."""
        allowed: list[_Gate] = []
        refusal: HTTPException | None = None
        for gate in enabled(db, project.id):
            try:
                if gate.permission is None:
                    require_architecture_admin(db, user, project)
                else:
                    require_architect(db, user, project, gate.permission)
                allowed.append(gate)
            except HTTPException as exc:
                refusal = exc
        if refusal is not None and not allowed:
            raise refusal
        return allowed

    def owner_for_write(db: Session, user: User, project_id: uuid.UUID) -> ElementOwner:
        project = project_or_404(db, project_id)
        managed(db, user, project)
        return ElementOwner.of_project(project)

    def outs(db: Session, owner: ElementOwner, user: User, project_id: uuid.UUID, rows: list[ArchitectureFolder]) -> list[FolderOut]:
        viewer = Viewer.of_user(user, project_or_404(db, project_id))
        return folders.folder_outs(db, owner, rows, types_of(enabled(db, project_id)), viewer)

    def out(db: Session, owner: ElementOwner, user: User, project_id: uuid.UUID, folder_id: uuid.UUID) -> FolderOut:
        return outs(db, owner, user, project_id, [folders.get_folder(db, owner, folder_id, kind=kind.value)])[0]

    @router.get(base, response_model=list[FolderOut], name=f"list_project_{kind.value}_folders")
    def list_folders(project_id: uuid.UUID, current_user: User = Depends(view), db: Session = Depends(get_db)):
        """The project's folders of this kind with their paths and the number of records directly in each."""
        owner = ElementOwner.of_project(project_or_404(db, project_id))
        return outs(db, owner, current_user, project_id, folders.list_folders(db, owner, kind.value))

    @router.post(base, response_model=FolderOut, status_code=status.HTTP_201_CREATED, name=f"create_project_{kind.value}_folder")
    def create_folder(
        project_id: uuid.UUID, payload: FolderCreate, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Creates a folder. Needs the Architect role."""
        owner = owner_for_write(db, current_user, project_id)
        folder = as_http(lambda: folders.create_folder(db, owner, current_user, kind, payload))
        db.commit()
        return out(db, owner, current_user, project_id, folder.id)

    @router.put(f"{base}/{{folder_id}}", response_model=FolderOut, name=f"update_project_{kind.value}_folder")
    def update_folder(
        project_id: uuid.UUID, folder_id: uuid.UUID, payload: FolderUpdate,
        current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Renames, moves or reorders a folder."""
        owner = owner_for_write(db, current_user, project_id)
        as_http(lambda: folders.get_folder(db, owner, folder_id, kind=kind.value))
        as_http(lambda: folders.update_folder(db, owner, current_user, folder_id, payload))
        db.commit()
        return out(db, owner, current_user, project_id, folder_id)

    @router.delete(f"{base}/{{folder_id}}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_project_{kind.value}_folder")
    def delete_folder(
        project_id: uuid.UUID, folder_id: uuid.UUID, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Deletes a folder; its records and sub-folders move to its parent."""
        owner = owner_for_write(db, current_user, project_id)
        as_http(lambda: folders.get_folder(db, owner, folder_id, kind=kind.value))
        as_http(lambda: folders.delete_folder(db, owner, current_user, folder_id))
        db.commit()

    @router.post(f"{base}/move-records", response_model=FolderMoveOut, name=f"move_project_{kind.value}_records")
    def move_records(
        project_id: uuid.UUID, payload: FolderMove, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Puts records in a folder (`null` for the top level). A block diagram and a state machine diagram may be moved
        together; 404, moving nothing, for a record of a type the caller may not manage."""
        project = project_or_404(db, project_id)
        allowed = types_of(managed(db, current_user, project))
        moved = as_http(lambda: folders.move_records(
            db, ElementOwner.of_project(project), current_user, kind, payload.record_ids, payload.folder_id, record_types=allowed,
        ))
        db.commit()
        return FolderMoveOut(moved=moved)


def add_org_folder_routes(router: APIRouter) -> None:
    """Adds the folder routes of the organisation's own elements and symbols to `router` (the organisation router)."""
    for kind, subcomponent in _ORG_KINDS.items():
        _add_org_kind(router, kind, require_org_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, subcomponent))


def _add_org_kind(router: APIRouter, kind: FolderKind, view) -> None:
    base = f"/{kind.value}-folders"

    def owner_for(db: Session, user: User, organization_id: uuid.UUID) -> ElementOwner:
        require_architecture_org_admin(db, user, organization_id=organization_id)
        organization = db.get(Organization, organization_id)
        if organization is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization not found.")
        return ElementOwner.of_organization(organization)

    def out(db: Session, owner: ElementOwner, folder_id: uuid.UUID) -> FolderOut:
        return folders.folder_outs(db, owner, [folders.get_folder(db, owner, folder_id, kind=kind.value)])[0]

    @router.get(base, response_model=list[FolderOut], name=f"list_org_{kind.value}_folders")
    def list_folders(organization_id: uuid.UUID, current_user: User = Depends(view), db: Session = Depends(get_db)):
        """The organisation's folders of this kind with their paths and the number of records directly in each."""
        owner = owner_for(db, current_user, organization_id)
        return folders.folder_outs(db, owner, folders.list_folders(db, owner, kind.value))

    @router.post(base, response_model=FolderOut, status_code=status.HTTP_201_CREATED, name=f"create_org_{kind.value}_folder")
    def create_folder(
        organization_id: uuid.UUID, payload: FolderCreate, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Creates a folder."""
        owner = owner_for(db, current_user, organization_id)
        folder = as_http(lambda: folders.create_folder(db, owner, current_user, kind, payload))
        db.commit()
        return out(db, owner, folder.id)

    @router.put(f"{base}/{{folder_id}}", response_model=FolderOut, name=f"update_org_{kind.value}_folder")
    def update_folder(
        organization_id: uuid.UUID, folder_id: uuid.UUID, payload: FolderUpdate,
        current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Renames, moves or reorders a folder."""
        owner = owner_for(db, current_user, organization_id)
        as_http(lambda: folders.get_folder(db, owner, folder_id, kind=kind.value))
        as_http(lambda: folders.update_folder(db, owner, current_user, folder_id, payload))
        db.commit()
        return out(db, owner, folder_id)

    @router.delete(f"{base}/{{folder_id}}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_org_{kind.value}_folder")
    def delete_folder(
        organization_id: uuid.UUID, folder_id: uuid.UUID, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Deletes a folder; its records and sub-folders move to its parent."""
        owner = owner_for(db, current_user, organization_id)
        as_http(lambda: folders.get_folder(db, owner, folder_id, kind=kind.value))
        as_http(lambda: folders.delete_folder(db, owner, current_user, folder_id))
        db.commit()

    @router.post(f"{base}/move-records", response_model=FolderMoveOut, name=f"move_org_{kind.value}_records")
    def move_records(
        organization_id: uuid.UUID, payload: FolderMove, current_user: User = Depends(view), db: Session = Depends(get_db),
    ):
        """Puts records in a folder (`null` for the top level)."""
        owner = owner_for(db, current_user, organization_id)
        moved = as_http(lambda: folders.move_records(db, owner, current_user, kind, payload.record_ids, payload.folder_id))
        db.commit()
        return FolderMoveOut(moved=moved)
