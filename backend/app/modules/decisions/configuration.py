"""
Module: decisions.configuration

The Decision Management settings a project reads through `GET /projects/{id}/configuration`: the Decision types
and the comparison types in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- The list is the project's effective one (organisation types with the project's overrides, minus the ones it hid, plus
  its own); a project with no configuration of its own reads its nearest ancestor's, as the Decision screens do.

Dependencies: `decisions.service`, `schemas.type_vocabulary`.
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from app.modules.decisions.comparisons.configuration_settings import CONFIGURATION_SECTIONS as COMPARISON_SECTIONS
from app.modules.decisions.service import DECISION_SUBCOMPONENT_KEY, DECISION_TYPES
from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.schemas.type_vocabulary import EffectiveTypeOut


def _decision_types(scope: ConfigurationScope) -> list[Any]:
    """The Decision types in effect in the project."""
    rows = DECISION_TYPES.resolve_effective(scope.db, scope.project.id, scope.project.organization_id)
    return TypeAdapter(list[EffectiveTypeOut]).validate_python(rows, from_attributes=True)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="decision_types", name="Decision types", description="The Decision types a decision can take, as in effect in the project.",
        access="view", read=_decision_types, sub_component=DECISION_SUBCOMPONENT_KEY,
    ),
    *COMPARISON_SECTIONS,
)
