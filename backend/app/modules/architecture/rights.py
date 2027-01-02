"""
Module: modules.architecture.rights

What a person may do to an element, a connection or a diagram, for its page (`ModuleDefinition.record_rights`).

Responsibilities:
- `RECORD_RIGHTS`: the providers by record type.

Design decisions:
- One right, `edit`, covers content, files, ports, sharing and every move: the routes gate them all with the type's one
  manage permission (`_shared.require_architect`), which each provider calls.
- An element shared into the project from the organisation or another project is changed where it is owned, so nothing is
  held on it here; the organisation's administrators of Architecture change its own.

Dependencies: `_shared` (the checks), `services.record_rights`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.architecture import _shared as sh
from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureDiagram,
    ArchitectureElement,
    ArchitectureStateMachineDiagram,
)
from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    DIAGRAM_ARTEFACT_TYPE,
    ELEMENT_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
)
from app.modules.seams import RecordRightsProvider
from app.services.record_rights import is_allowed, names

EDIT = "edit"

_Record = (
    type[ArchitectureElement] | type[ArchitectureConnection] | type[ArchitectureDiagram] | type[ArchitectureStateMachineDiagram]
)
#: The types a project's record page asks about, with the permission every change of one needs.
_PERMISSION_OF: dict[str, tuple[_Record, str]] = {
    ELEMENT_ARTEFACT_TYPE: (ArchitectureElement, sh.ELEMENT_MANAGE_PERMISSION),
    CONNECTION_ARTEFACT_TYPE: (ArchitectureConnection, sh.CONNECTION_MANAGE_PERMISSION),
    DIAGRAM_ARTEFACT_TYPE: (ArchitectureDiagram, sh.DIAGRAM_MANAGE_PERMISSION),
    STATE_MACHINE_ARTEFACT_TYPE: (ArchitectureStateMachineDiagram, sh.STATE_MACHINE_MANAGE_PERMISSION),
}


def _editing(model: _Record, permission: str) -> Callable[[Session, User, Project, uuid.UUID], frozenset[str]]:
    """The `held` callable of a type whose every change needs `permission` in the project that owns the record."""

    def held(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
        """Edit, on a record of the project."""
        if db.scalar(select(model.project_id).where(model.id == record_id)) != project.id:
            return frozenset()
        return names(edit=is_allowed(sh.require_architect, db, user, project, permission))

    return held


def _organization_element(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID) -> frozenset[str]:
    """Edit, on an element of the organisation."""
    return names(edit=is_allowed(sh.require_architecture_org_admin, db, user, organization_id=organization_id))


RECORD_RIGHTS = {
    artefact_type: RecordRightsProvider(
        frozenset({EDIT}), _editing(model, permission), _organization_element if model is ArchitectureElement else None,
    )
    for artefact_type, (model, permission) in _PERMISSION_OF.items()
}
