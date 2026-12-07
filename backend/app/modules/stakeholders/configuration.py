"""
Module: stakeholders.configuration

The Stakeholders settings a project reads through `GET /projects/{id}/configuration`: the Persona types and Stakeholder
types in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Dependencies: `services.project_configuration`, `stakeholders.service`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.modules.stakeholders.service import PERSONA_TYPES, STAKEHOLDER_TYPES
from app.services.project_configuration import vocabulary_values


def _persona_types(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The Persona types in effect in the project."""
    return vocabulary_values(scope.db, scope.project, PERSONA_TYPES)


def _stakeholder_types(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The Stakeholder types in effect in the project."""
    return vocabulary_values(scope.db, scope.project, STAKEHOLDER_TYPES)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="persona_types", name="Persona types", description="The Persona types in effect in the project.",
        access="view", read=_persona_types, sub_component="persona",
    ),
    ConfigurationSection(
        key="stakeholder_types", name="Stakeholder types", description="The Stakeholder types in effect in the project.",
        access="view", read=_stakeholder_types, sub_component="stakeholder",
    ),
)
