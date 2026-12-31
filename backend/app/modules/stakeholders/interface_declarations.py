"""
Module: modules.stakeholders.interface_declarations

The operations of this module that the interface coverage report (`scripts/interface_coverage.py`) finds no screen
for, declared where the code is.

Responsibilities:
- `NO_SCREEN`: operations people never reach through a screen, each with its reason.
- `INTERFACE_GAPS`: operations whose screen is still to be built, each with a note. An entry is deleted when its
  operation gets a screen or its route is removed; `tests/test_interface_coverage.py` fails an entry that no longer
  applies.

Design decisions:
- Keys are `"METHOD /path"` exactly as the route is declared, so an entry names one operation.

External dependencies: none; read through `ModuleDefinition.no_screen` and `ModuleDefinition.interface_gaps`.
"""

from __future__ import annotations

NO_SCREEN: dict[str, str] = {
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/needs/{need_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "GET /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/relationships": (
        "Typed convenience read for API and agent clients; the record page links through the shared Links panel."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/relationships": (
        "Typed convenience create for API and agent clients; the record page links through the shared Links panel."
    ),
    "GET /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/relationships": (
        "Typed convenience read for API and agent clients; the record page links through the shared Links panel."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/relationships": (
        "Typed convenience create for API and agent clients; the record page links through the shared Links panel."
    ),
    "DELETE /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/relationships/{link_id}": (
        "Typed convenience removal for API and agent clients; the record page removes links in the shared Links panel."
    ),
    "DELETE /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/relationships/{link_id}": (
        "Typed convenience removal for API and agent clients; the record page removes links in the shared Links panel."
    ),
    "GET /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/groups": (
        "The stakeholder's groups for API and agent clients; the record carries its groups, and the page sets them through the groups field."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/groups": (
        "The stakeholder's groups for API and agent clients; the record carries its groups, and the page sets them through the groups field."
    ),
}

INTERFACE_GAPS: dict[str, str] = {}
