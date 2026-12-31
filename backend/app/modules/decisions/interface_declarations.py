"""
Module: modules.decisions.interface_declarations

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
    "GET /api/v1/projects/{project_id}/modules/decisions/{decision_id}/relationships": (
        "Read through the agent tools' relationship part; the page's Links panel reads the shared artefact link route."
    ),
    "POST /api/v1/projects/{project_id}/modules/decisions/{decision_id}/propose": (
        "The released alias of the move to Under review, kept for API and agent clients; the Promote control calls the submit-for-review route."
    ),
}

INTERFACE_GAPS: dict[str, str] = {}
