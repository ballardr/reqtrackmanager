"""
Module: services.record_rights

What a person may do to one record, from the owner of its type, for the record's page to draw only what they may use.

Responsibilities:
- `rights_of`, `organization_rights_of`: the rights the person holds on a record read in a project, or on one the
  organisation owns read from the organisation's own page.
- `is_allowed`: turns a route's own guard into a yes or no, for a provider to state a right without restating the rule.
- `names`: the names of the rights that are held.

Design decisions:
- It informs the page and authorises nothing: each route keeps its own check, which the provider calls too.
- A template project is read-only for everyone below its managers (`services.template_guard`), whatever right they hold.
- A right states who may act, never whether the record's state allows the act now.
- Names no module's type: the providers are `ModuleDefinition.record_rights` and, for a core type,
  `services.record_rights_core`.

Dependencies: `modules.registry`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_record_rights_provider
from app.services.rbac import can_manage_project_settings


def is_allowed(guard: Callable[..., Any], *args: Any, **kwargs: Any) -> bool:
    """Whether a route's guard admits the person.

    Args:
        guard: The check the route calls, which raises a 403 for a person it refuses.
        args: Its positional arguments.
        kwargs: Its keyword arguments.

    Returns:
        `False` when the guard answers 403, else `True`.

    Raises:
        HTTPException: Any other refusal of the guard, which is not about the person.
    """
    try:
        guard(*args, **kwargs)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            return False
        raise
    return True


def names(**held: bool) -> frozenset[str]:
    """The names of the rights that are held."""
    return frozenset(name for name, has in held.items() if has)


def rights_of(db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID) -> list[str] | None:
    """The rights `user` holds on a record read in a project.

    Args:
        db: Active session (read only).
        user: The person.
        project: The project the record is read in.
        artefact_type: The record type.
        record_id: The record, which the person may read.

    Returns:
        The names in alphabetical order, or `None` for a type that declares no rights.
    """
    provider = get_record_rights_provider(artefact_type)
    if provider is None:
        return None
    if project.is_template and not can_manage_project_settings(db, user, project):
        return []
    return sorted(provider.held(db, user, project, record_id) & provider.rights)


def organization_rights_of(
    db: Session, user: User, organization_id: uuid.UUID, artefact_type: str, record_id: uuid.UUID,
) -> list[str] | None:
    """The rights `user` holds on a record the organisation owns, read from the organisation's own page.

    Args:
        db: Active session (read only).
        user: The person.
        organization_id: The organisation that owns the record.
        artefact_type: The record type.
        record_id: The record, which the person may read.

    Returns:
        The names in alphabetical order, or `None` for a type that states no rights on an organisation's record.
    """
    provider = get_record_rights_provider(artefact_type)
    if provider is None or provider.held_in_organization is None:
        return None
    return sorted(provider.held_in_organization(db, user, organization_id, record_id) & provider.rights)
