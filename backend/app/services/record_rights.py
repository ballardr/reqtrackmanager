"""
Module: services.record_rights

What a person may do to one record, from the module that owns its type, for the record's page to draw only what they may use.

Responsibilities:
- `rights_of`: the rights the person holds on a record.

Design decisions:
- It informs the page and authorises nothing: each route keeps its own check, which the provider calls too.
- A right states who may act, never whether the record's state allows the act now.
- Core names no type. A type whose module registers no provider (`ModuleDefinition.record_rights`) is not known here.

Dependencies: `modules.registry`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_record_rights_provider


def rights_of(db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID) -> list[str] | None:
    """The rights `user` holds on a record of the project.

    Args:
        db: Active session (read only).
        user: The person.
        project: The record's project.
        artefact_type: The record type.
        record_id: The record, which the person may read.

    Returns:
        The names in alphabetical order, or `None` for a type that declares no rights.
    """
    provider = get_record_rights_provider(artefact_type)
    return None if provider is None else sorted(provider.held(db, user, project, record_id) & provider.rights)
