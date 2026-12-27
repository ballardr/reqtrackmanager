"""
Module: services.record_subtypes

The lists of sub-types a project offers for a record type (a Requirement's Requirement types, a Decision's Decision
types), reached by the record type, so a policy can require a sub-type by name without knowing the list that holds it.

Responsibilities:
- `register`: names the list that classifies a record type. `services.type_vocabulary.TypeVocabulary` registers every
  list with a `subtype_of`; the action types, which have a list of their own shape, are registered here.
- `offered`: the names a project offers, `ensure`: make a project offer a name.

Design decisions:
- A name is compared without case, as a traceability rule compares a record's sub-type.
- `ensure` uses what exists before it adds: an entry that is disabled is enabled, a hidden organisation entry is restored,
  and only then is an entry of the project's own added. A project that shows its ancestor's list gets its own copy first,
  so the ancestor's list is never changed.
- `ensure` flushes and writes no audit event: the caller records what it asked for.

Dependencies: `services.project_hierarchy`, `models.action_type`; the lists register themselves.
"""

from __future__ import annotations

from typing import Literal, Protocol

from sqlalchemy.orm import Session

from app.models.action_type import ActionTypeDefinition
from app.models.project import Project
from app.services.project_hierarchy import resolve_effective_action_types

#: What `ensure` did: nothing, enabled a disabled entry, restored a hidden organisation entry, or added an entry.
EnsureOutcome = Literal["unchanged", "enabled", "restored", "created"]
#: Longest sub-type name any registered list stores.
NAME_MAX_LENGTH = 100
ACTION_ARTEFACT_TYPE = "requirement_action"


class SubtypeList(Protocol):
    """The list of sub-types of one record type."""

    def offered(self, db: Session, project: Project) -> list[str]:
        """The names the project offers for a new record, in display order."""
        ...

    def ensure(self, db: Session, project: Project, name: str) -> EnsureOutcome:
        """Makes the project offer `name` (flushed, not committed).

        Raises:
            ValueError: When the list refuses the name.
        """
        ...


_lists: dict[str, SubtypeList] = {}


def register(artefact_type: str, subtypes: SubtypeList) -> None:
    """Names the list that holds the sub-types of `artefact_type`; a later registration replaces an earlier one."""
    _lists[artefact_type] = subtypes


def has_list(artefact_type: str) -> bool:
    """Whether the record type has a list of sub-types a project can add to."""
    return artefact_type in _lists


def artefact_types() -> list[str]:
    """Every record type with a list of sub-types, in name order."""
    return sorted(_lists)


def same_name(first: str, second: str) -> bool:
    """Whether two sub-type names are the same one."""
    return first.strip().casefold() == second.strip().casefold()


def offered(db: Session, project: Project, artefact_type: str) -> list[str]:
    """The sub-types of `artefact_type` the project offers; empty for a type without a list.

    Args:
        db: Active session (read only).
        project: The project.
        artefact_type: The record type.
    """
    found = _lists.get(artefact_type)
    return [] if found is None else found.offered(db, project)


def ensure(db: Session, project: Project, artefact_type: str, name: str) -> EnsureOutcome:
    """Makes the project offer the sub-type `name` (flushed, not committed, not audited).

    Args:
        db: Active session.
        project: The project.
        artefact_type: The record type.
        name: The sub-type.

    Returns:
        What was done.

    Raises:
        KeyError: When the record type has no list.
        ValueError: When the list refuses the name.
    """
    if any(same_name(name, existing) for existing in offered(db, project, artefact_type)):
        return "unchanged"
    return _lists[artefact_type].ensure(db, project, name)


class _ActionTypes:
    """The action types as a list of sub-types: a project's own, or its nearest ancestor's when it has none."""

    def offered(self, db: Session, project: Project) -> list[str]:
        """The project's effective action types."""
        return [row.name for row in resolve_effective_action_types(db, project.id)]

    def ensure(self, db: Session, project: Project, name: str) -> EnsureOutcome:
        """Adds the action type to the project's own, copying the ancestor's list first when the project follows it."""
        listed = resolve_effective_action_types(db, project.id)
        names = [row.name for row in listed if row.project_id != project.id]
        position = len(listed) - len(names)
        for offset, each in enumerate([*names, name]):
            db.add(ActionTypeDefinition(project_id=project.id, name=each, sort_order=position + offset))
        db.flush()
        return "created"


register(ACTION_ARTEFACT_TYPE, _ActionTypes())
