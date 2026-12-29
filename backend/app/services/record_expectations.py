"""
Module: services.record_expectations

What a project asks of a record of one type: the links and fields its rules and policies expect, before the record exists
or, for a record, what it still lacks.

Responsibilities:
- `expectations_of`: checks that the caller may read the type (and the record), asks every registered provider in effect
  for the project (`ModuleDefinition.record_expectation_providers`) and merges the answers, the strongest level first.

Design decisions:
- Core holds no expectation of its own and imports no module; a project with no module that registers one gets an empty
  answer, never an error.
- The answer informs. Nothing here refuses, changes or stores anything.
- Reading what a type is asked needs the type's `view` permission, as reading its records does; a record the caller cannot
  open is a 404.

Dependencies: `modules.registry`, `services.governance_seams` (whether a module's part is in effect), `services.link_graph`
(which records a person sees), `services.rbac`.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import ExpectationLevel, RecordExpectation, RecordExpectations
from app.services.governance_seams import registration_active
from app.services.link_graph import ArtefactResolver
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, permission_satisfied

_LEVELS = tuple(ExpectationLevel)


def expectations_of(
    db: Session, project: Project, artefact_type: str, record_id: uuid.UUID | None, viewer: User,
) -> RecordExpectations:
    """What the project asks of records of a type, or what one record still lacks.

    Args:
        db: Active session (read only).
        project: The project; the caller has checked that the viewer is a member.
        artefact_type: The record type; a retired name stands for the type that holds its records.
        record_id: The record, or `None` for what any new record of the type is asked.
        viewer: The person asking.

    Returns:
        The expectations, Blocking first and then by name, and the names of those that could not be judged.

    Raises:
        HTTPException: 404 for a type the project does not have or a record the viewer cannot open; 403 when the viewer may
            not read records of the type.
    """
    artefact_type = registry.resolve_retired_type_name(artefact_type)
    if (
        artefact_type not in registry.get_all_registered_artefact_types()
        or not registry.artefact_type_enabled_for_project(db, artefact_type, project.id)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record type not found.")
    held = get_effective_permissions(db, viewer.id, project_id=project.id)
    if not permission_satisfied(held, encode_permission(artefact_type, "view")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may not read records of this type.")
    if record_id is not None:
        resolver = ArtefactResolver(db, project, viewer.id)
        resolver.resolve({artefact_type: {record_id}})
        if resolver.visible((artefact_type, record_id)) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found.")
    entries: list[RecordExpectation] = []
    unevaluated: list[str] = []
    with registry.memoize_module_state():
        for module_key, provider in registry.get_record_expectation_providers():
            if registration_active(db, project.id, module_key, provider.sub_component):
                found = provider.expectations(db, project, artefact_type, record_id, viewer)
                entries.extend(found.entries)
                unevaluated.extend(found.unevaluated)
    entries.sort(key=lambda e: (_LEVELS.index(e.level), e.name.casefold()))
    return RecordExpectations(tuple(entries), tuple(sorted(set(unevaluated))))
