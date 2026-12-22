"""
Module: modules.stakeholders.interface_declarations

The operations of this module that the interface coverage report (`scripts/interface_coverage.py`) finds no screen
for, declared where the code is.

Responsibilities:
- `NO_SCREEN`: operations people never reach through a screen, each with its reason.
- `INTERFACE_GAPS`: operations whose screen is still to be built, whose route is to be removed, or whose
  reachability is still to be confirmed, each with a note. An entry is deleted when its operation gets a screen or
  its route is removed; `tests/test_interface_coverage.py` fails an entry that no longer applies.

Design decisions:
- Keys are `"METHOD /path"` exactly as the route is declared, so an entry names one operation.

External dependencies: none; read through `ModuleDefinition.no_screen` and `ModuleDefinition.interface_gaps`.
"""

from __future__ import annotations

NO_SCREEN: dict[str, str] = {
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/activate": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/retire": (
        "Superseded by the lifecycle track and Withdraw; kept for API and MCP clients."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/activate": (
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
}

_UNCONFIRMED = "Reachability is unconfirmed: to be checked in the running ap" "plication, then declared, removed or given a screen."

INTERFACE_GAPS: dict[str, str] = {
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}/files/{file_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}/reaction": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/files/{file_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}/files/{file_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}/reaction": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "DELETE /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/files/{file_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/versions": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/groups": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/versions": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "GET /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/relationships": _UNCONFIRMED,
    "GET /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/groups": _UNCONFIRMED,
    "GET /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/relationships": _UNCONFIRMED,
    "PATCH /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "PATCH /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/files": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/needs/{need_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/needs/{need_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/relationships": _UNCONFIRMED,
    "POST /api/v1/projects/{project_id}/modules/stakeholders/personas/{persona_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/relationships": _UNCONFIRMED,
    "POST /api/v1/projects/{project_id}/modules/stakeholders/stakeholders/{stakeholder_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "PUT /api/v1/orgs/{organization_id}/modules/stakeholders/personas/{persona_id}/comments/{comment_id}/reaction": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
    "PUT /api/v1/orgs/{organization_id}/modules/stakeholders/stakeholders/{stakeholder_id}/comments/{comment_id}/reaction": (
        "The organisation tier of Personas and Stakeholders has no screen yet."
    ),
}
