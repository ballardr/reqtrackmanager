"""
Module: modules.product_feedback.interface_declarations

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
    "GET /api/v1/orgs/{organization_id}/modules/product_feedback/scoring-scheme": (
        "The scoring scheme as applied, read by the agent tools; screens read and edit the scheme through the shared scoring-scheme routes."
    ),
    "GET /api/v1/projects/{project_id}/modules/product_feedback/scoring-scheme": (
        "The scoring scheme as applied, read by the agent tools; screens read and edit the scheme through the shared scoring-scheme routes."
    ),
}

INTERFACE_GAPS: dict[str, str] = {}
