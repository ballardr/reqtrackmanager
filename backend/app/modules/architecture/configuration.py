"""
Module: architecture.configuration

The System Architecture settings a project reads through `GET /projects/{id}/configuration`: the element types, connection
types and domains in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- Symbols are not listed: they are image files, not settings a record needs.

Dependencies: `architecture.service` (the vocabularies), `architecture.schemas`.
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from app.modules.architecture.schemas import ConnectionTypeOut, DomainOut, ElementTypeOut
from app.modules.architecture.service import (
    CONNECTION_TYPES,
    DOMAINS,
    ELEMENT_TYPES,
    TYPE_SUBCOMPONENT_KEY,
)
from app.modules.seams import ConfigurationScope, ConfigurationSection


def _rows(scope: ConfigurationScope, vocabulary: Any, out: Any) -> list[Any]:
    """A vocabulary's effective rows (organisation defaults not hidden, then the project's own) in the list's response schema."""
    rows = vocabulary.resolve_effective(scope.db, scope.project.id, scope.project.organization_id).rows
    return TypeAdapter(list[out]).validate_python(rows, from_attributes=True)


def _element_types(scope: ConfigurationScope) -> list[Any]:
    """The element types in effect in the project."""
    return _rows(scope, ELEMENT_TYPES, ElementTypeOut)


def _connection_types(scope: ConfigurationScope) -> list[Any]:
    """The connection types in effect in the project."""
    return _rows(scope, CONNECTION_TYPES, ConnectionTypeOut)


def _domains(scope: ConfigurationScope) -> list[Any]:
    """The domains in effect in the project."""
    return _rows(scope, DOMAINS, DomainOut)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="element_types", name="Element types", description="The element types in effect in the project.",
        access="view", read=_element_types, sub_component=TYPE_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="connection_types", name="Connection types", description="The connection types in effect in the project.",
        access="view", read=_connection_types, sub_component=TYPE_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="domains", name="Domains", description="The domains in effect in the project.",
        access="view", read=_domains, sub_component=TYPE_SUBCOMPONENT_KEY,
    ),
)
