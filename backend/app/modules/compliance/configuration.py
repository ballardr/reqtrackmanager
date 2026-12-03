"""
Module: compliance.configuration

The Compliance settings a project reads through `GET /projects/{id}/configuration`: the standards assigned to the project.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Design decisions:
- The organisation-level lists (action types, relationship types) are read through the Compliance lookup tools; only what
  the project itself chooses is a project setting.

Dependencies: `compliance.project_router.assignment`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection


def _standards(scope: ConfigurationScope) -> list[Any]:
    """The standards assigned to the project, with the version of each and whether it is archived."""
    from app.modules.compliance.project_router.assignment import list_project_compliance

    return list_project_compliance(scope.project.id, scope.user, scope.db)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="standards", name="Assigned standards", description="The compliance standards assigned to the project.",
        access="view", read=_standards,
    ),
)
