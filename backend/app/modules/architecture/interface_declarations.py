"""
Module: modules.architecture.interface_declarations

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
    f"GET /api/v1/{scope}/modules/architecture/collections/{{collection_id}}": (
        "One collection by its identifier, for API clients; the Sharing screen reads the list, which holds the same details."
    )
    for scope in ("orgs/{organization_id}", "projects/{project_id}")
}

INTERFACE_GAPS: dict[str, str] = {}
