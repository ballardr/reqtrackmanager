"""
Module: services.interface_declarations_core

The core operations that people never reach through a screen, and the core operations a screen has still to
expose, as read by the interface coverage report (`scripts/interface_coverage.py`, `services.interface_inventory`).

Responsibilities:
- `NO_SCREEN`: `{"METHOD /path/glob": reason}` for a core operation that exists for something other than a screen
  (health and metrics probes, authentication callbacks, token exchange, inbound provisioning, MCP and API clients).
- `INTERFACE_GAPS`: `{"METHOD /path/glob": note}` for a core operation whose screen is planned, with the owner of
  the work. An entry is removed when its screen ships; the guard test fails an entry that a screen now reaches.

Design decisions:
- A module declares its own entries on `ModuleDefinition.no_screen` and `interface_gaps`; this table never names a
  module's route.
- A glob uses `*` for any characters; the path is written as in the route (`{project_id}` stays literal).
- Every entry carries a reason: the guard test (`tests/test_interface_coverage.py`) fails an operation with no screen
  and no entry, and an entry that matches no operation or an operation that has a screen.

External dependencies: none.
"""

from __future__ import annotations

NO_SCREEN: dict[str, str] = {
    "LIFECYCLE project_stage": (
        "Stage moves are made in the stage plan table and on the project status page, which carry the stage workflow's own controls."
    ),
    "LIFECYCLE component_stage": "Component stage moves are made in the component tracks list, which carries its own controls.",
    "DELETE /scim/v2/Groups/{group_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "DELETE /scim/v2/Users/{user_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /api/v1/auth/oidc/callback": "Redirect target of the identity provider; the sign-in screen starts the flow and receives its result.",
    "GET /api/v1/files/{file_id}": "Served to the browser as an image, download or attachment address, never read as data by a screen.",
    "GET /api/v1/system/modules/mcp-families": "Read by the MCP server at start-up; no person calls it.",
    "GET /api/v1/system/modules/mcp-record-types": "Read by the MCP server at start-up; no person calls it.",
    "GET /api/v1/system/modules/mcp-tools": "Read by the MCP server at start-up; no person calls it.",
    "GET /api/v1/system/storage-health": "Operator probe of the file storage; not a screen.",
    "GET /health": "Probe read by the container health check and the Prometheus scrape.",
    "GET /metrics": "Probe read by the container health check and the Prometheus scrape.",
    "GET /scim/v2/Groups": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /scim/v2/Groups/{group_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /scim/v2/ResourceTypes": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /scim/v2/ServiceProviderConfig": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /scim/v2/Users": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /scim/v2/Users/{user_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "PATCH /scim/v2/Groups/{group_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "PATCH /scim/v2/Users/{user_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "POST /api/v1/auth/media-token": "Called by the API client itself to sign file addresses; no screen calls it.",
    "POST /scim/v2/Groups": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "POST /scim/v2/Users": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "PUT /scim/v2/Groups/{group_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "PUT /scim/v2/Users/{user_id}": "Inbound provisioning by an identity provider over SCIM; no person calls it.",
    "GET /api/v1/orgs/{organization_id}/people/me": (
        "The signed-in person's identifier and handle in an organisation, read by the agent tools; screens read the person from the session."
    ),
    "GET /api/v1/projects/{project_id}/configuration": (
        "One read of a project's effective configuration for API and agent clients; each section is shown and edited on its own settings screen."
    ),
    "GET /api/v1/projects/{project_id}/files": (
        "A plain list of a project's files for API clients; the Files screen reads the same files through the search route, with filters and paging."
    ),
    "GET /api/v1/projects/{project_id}/metrics": (
        "The project overview counts for API clients; the overview screen reads the same counts through its dashboard metrics route."
    ),
    "GET /api/v1/projects/{project_id}/people": (
        "The project's members and groups for the agent tools; screens read members and groups through their own routes and the principal picker."
    ),
    "GET /api/v1/projects/{project_id}/people/assignees": (
        "The principals a record accepts as owner or assignee, read by the agent tools; screens offer the same choices through the principal picker."
    ),
    "GET /api/v1/projects/{project_id}/tags/records": (
        "Records of any type with a tag, for API and agent clients; people find tagged records through each list's tag filter and the search."
    ),
    "GET /api/v1/system/modules": (
        "The module registry for API and agent clients; the server Modules tab reads each module's state through the module defaults routes."
    ),
}
"""Core operations people never reach through a screen, each with its reason."""

INTERFACE_GAPS: dict[str, str] = {
    "DELETE /api/v1/auth/me/avatar": "A person cannot remove their profile picture yet.",
    "DELETE /api/v1/projects/{project_id}/actions/{action_id}/results": "A requirement's result for an action cannot be cleared on a screen yet.",
}
"""Core operations whose screen is still to be built, each with a note."""
