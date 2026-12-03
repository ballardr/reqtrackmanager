"""
Module: risk_management.configuration

The Risk Management settings a project reads through `GET /projects/{id}/configuration`: the Risk types in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- The scoring scheme is read through core's `scoring` section, which covers every registered scheme.

Dependencies: `services.project_configuration`, `risk_management.service`.
"""

from __future__ import annotations

from typing import Any

from app.modules.risk_management.service import RISK_SUBCOMPONENT_KEY, RISK_TYPES
from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.services.project_configuration import vocabulary_values


def _risk_types(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The Risk types in effect in the project."""
    return vocabulary_values(scope.db, scope.project, RISK_TYPES)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="risk_types", name="Risk types", description="The Risk types a risk can take, as in effect in the project.",
        access="view", read=_risk_types, sub_component=RISK_SUBCOMPONENT_KEY,
    ),
)
