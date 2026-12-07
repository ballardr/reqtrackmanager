"""
Module: decisions.configuration

The Decision Management settings a project reads through `GET /projects/{id}/configuration`: the Decision types in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- A project with no Decision types of its own reads its nearest ancestor's, as the Decision screens do.

Dependencies: `decisions.service`, `decisions.schemas`.
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from app.modules.decisions.schemas import DecisionTypeOut
from app.modules.decisions.service import resolve_effective_decision_types
from app.modules.seams import ConfigurationScope, ConfigurationSection


def _decision_types(scope: ConfigurationScope) -> list[Any]:
    """The Decision types in effect in the project."""
    rows = resolve_effective_decision_types(scope.db, scope.project.id)
    return TypeAdapter(list[DecisionTypeOut]).validate_python(rows, from_attributes=True)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="decision_types", name="Decision types", description="The Decision types a decision can take, as in effect in the project.",
        access="view", read=_decision_types,
    ),
)
