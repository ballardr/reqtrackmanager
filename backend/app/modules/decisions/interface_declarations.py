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

_ORG_TYPES = "The organisation's comparison types have no settings panel yet; they are managed through the API."
_PROJECT_TYPES = "The project's comparison types have no settings panel yet; they are managed through the API."
_ORG_SETTINGS = "The organisation's comparison settings have no panel yet; they are managed through the API."
_RECORD = "Options comparisons have no page yet; they are reached through the API and the agent tools."

_EVALUATOR = "/api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}"

INTERFACE_GAPS: dict[str, str] = {
    "POST /api/v1/orgs/{organization_id}/modules/decisions/comparison-types/{type_id}/move": _ORG_TYPES,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparison-types/{type_ref_id}/move": _PROJECT_TYPES,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}": _RECORD,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/files/{file_id}": _RECORD,
    "GET /api/v1/orgs/{organization_id}/modules/decisions/comparison-types": _ORG_TYPES,
    "POST /api/v1/orgs/{organization_id}/modules/decisions/comparison-types": _ORG_TYPES,
    "PATCH /api/v1/orgs/{organization_id}/modules/decisions/comparison-types/{type_id}": _ORG_TYPES,
    "DELETE /api/v1/orgs/{organization_id}/modules/decisions/comparison-types/{type_id}": _ORG_TYPES,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparison-types": _PROJECT_TYPES,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparison-types/hidden": _PROJECT_TYPES,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparison-types/restore": _PROJECT_TYPES,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparison-types/{type_ref_id}": _PROJECT_TYPES,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparison-types/{type_ref_id}": _PROJECT_TYPES,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/approve": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/conclude": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/files": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/files": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/reopen": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/return": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/start": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/apply-template": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/order": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}": _RECORD,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weights": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/from-records": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/order": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}": _RECORD,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files": _RECORD,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files/{file_id}": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores/confirm": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/ranking": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/recommended-options": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/conclusion-check": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/decision": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions/{version_number}": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions/{version_number}/options": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions/{version_number}/judgements": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}": _RECORD,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/withdraw": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/reinstate": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/scores": _RECORD,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/scores": _RECORD,
    f"GET {_EVALUATOR}/criteria/{{criterion_id}}/judgements": _RECORD,
    f"PUT {_EVALUATOR}/criteria/{{criterion_id}}/judgements": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/submit": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/withdraw-submission": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring/open": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring/reopen": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/moderation": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements/question": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements/question": _RECORD,
    f"GET {_EVALUATOR}/criteria/{{criterion_id}}/judgements/question": _RECORD,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals/confirm": _RECORD,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals/discard": _RECORD,
    f"GET {_EVALUATOR}/proposals": _RECORD,
    f"POST {_EVALUATOR}/proposals/confirm": _RECORD,
    f"POST {_EVALUATOR}/proposals/discard": _RECORD,
    "GET /api/v1/orgs/{organization_id}/modules/decisions/comparison-settings": _ORG_SETTINGS,
    "PUT /api/v1/orgs/{organization_id}/modules/decisions/comparison-settings": _ORG_SETTINGS,
}
