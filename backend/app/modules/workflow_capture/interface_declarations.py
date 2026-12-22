"""
Module: modules.workflow_capture.interface_declarations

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

NO_SCREEN: dict[str, str] = {}

_UNCONFIRMED = "Reachability is unconfirmed: to be checked in the running ap" "plication, then declared, removed or given a screen."

INTERFACE_GAPS: dict[str, str] = {
    "GET /api/v1/orgs/{organization_id}/modules/workflow_capture/steps": _UNCONFIRMED,
    "GET /api/v1/orgs/{organization_id}/modules/workflow_capture/workflows/{workflow_id}/outline": _UNCONFIRMED,
    "GET /api/v1/projects/{project_id}/modules/workflow_capture/steps/{record_id}/comments": (
        "Superseded by the shared record comment routes; no screen, test or client calls it. To be removed."
    ),
    "GET /api/v1/projects/{project_id}/modules/workflow_capture/workflows/{record_id}/comments": (
        "Superseded by the shared record comment routes; no screen, test or client calls it. To be removed."
    ),
    "GET /api/v1/projects/{project_id}/modules/workflow_capture/workflows/{workflow_id}/outline": _UNCONFIRMED,
    "PATCH /api/v1/orgs/{organization_id}/modules/workflow_capture/workflow-types/{type_id}": "A workflow type cannot be edited on a screen yet.",
    "POST /api/v1/orgs/{organization_id}/modules/workflow_capture/workflows/{workflow_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/orgs/{organization_id}/modules/workflow_capture/workflows/{workflow_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/workflow_capture/steps/{record_id}/comments": (
        "Superseded by the shared record comment routes; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/workflow_capture/workflows/{record_id}/comments": (
        "Superseded by the shared record comment routes; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/workflow_capture/workflows/{workflow_id}/archive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
    "POST /api/v1/projects/{project_id}/modules/workflow_capture/workflows/{workflow_id}/unarchive": (
        "Superseded by Abandon and Withdraw; no screen, test or client calls it. To be removed."
    ),
}
