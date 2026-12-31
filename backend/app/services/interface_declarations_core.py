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
    "GET /api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/page-panels": (
        "Requested by the page loader for every record page; the page's components are answered from it by their own addresses."
    ),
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
    "GET /api/v1/orgs/{organization_id}/report-packs/{pack_id}/versions/{version}": (
        "One saved version of a report pack with its definition, for API clients; the pack page lists the versions and opens the current one."
    ),
    "GET /api/v1/projects/{project_id}/report-packs/{pack_id}/versions/{version}": (
        "One saved version of a report pack with its definition, for API clients; the pack page lists the versions and opens the current one."
    ),
    "GET /api/v1/orgs/{organization_id}/scoring-schemes": (
        "Every scoring scheme of an organisation in one read, for API clients; each settings screen reads the one scheme it shows."
    ),
    "GET /api/v1/orgs/{organization_id}/service-users": (
        "The service users on their own, for API clients; people find them in the organisation's user list, marked as service users."
    ),
    "GET /api/v1/projects/{project_id}/artefacts/{record_type}/expectations": (
        "What a project expects of a record, read by the agent tools before they create or change one; screens show it as each field and check."
    ),
    "GET /api/v1/projects/{project_id}/records/by-external-reference": (
        "The records that carry an outside key, for an integration; people find them with the external reference filter and the search."
    ),
    "GET /api/v1/system/modules": (
        "The module registry for API and agent clients; the server Modules tab reads each module's state through the module defaults routes."
    ),
}
"""Core operations people never reach through a screen, each with its reason."""

INTERFACE_GAPS: dict[str, str] = {
    f"{method} /api/v1/{scope}/module-role-links{path}": (
        "The switches that let one module's roles also carry another's; their settings screen comes with the options comparison screens."
    )
    for scope in ("orgs/{organization_id}", "projects/{project_id}")
    for method, path in (("GET", ""), ("PUT", "/{module_key}/{link_key}"))
}
"""Core operations whose screen is still to be built, each with a note."""
