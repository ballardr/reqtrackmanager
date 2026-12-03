"""
Module: context_strategy.configuration

The Context and Strategy settings a project reads through `GET /projects/{id}/configuration`: the Pain Point types in effect
and who may submit a Pain Point.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Dependencies: `context_strategy.project_router` (imported when a section is read, so the router and module do not import
each other).
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection


def _pain_point_types(scope: ConfigurationScope) -> list[Any]:
    """The Pain Point types in effect in the project."""
    from app.modules.context_strategy.project_router import list_project_pain_point_types

    return list_project_pain_point_types(scope.project.id, scope.user, scope.db)


def _pain_point_settings(scope: ConfigurationScope) -> Any:
    """Who may submit a Pain Point and where that comes from."""
    from app.modules.context_strategy.project_router import get_pain_point_settings

    return get_pain_point_settings(scope.project.id, scope.user, scope.db)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="pain_point_types", name="Pain Point types", description="The Pain Point types in effect in the project.",
        access="view", read=_pain_point_types, sub_component="pain_point",
    ),
    ConfigurationSection(
        key="pain_point_settings", name="Pain Point submission", description="Who may submit a Pain Point and where that comes from.",
        access="view", read=_pain_point_settings, sub_component="pain_point",
    ),
)
