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

_PARTS = "Options, evaluation criteria, weights and scores are edited through the API and the agent tools until the evaluation matrix exists."
_EVALUATORS = "Independent scoring has no screen yet; evaluators score through the API and the agent tools."
_JUDGING = "Pairwise judgements and the confirmation of proposed values have no screen yet; they are made through the API and the agent tools."
_VERSION = "A version's page shows its result; the options and judgements it was based on are read through the API and the agent tools."

_EVALUATOR = "/api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}"

INTERFACE_GAPS: dict[str, str] = {
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring": _PARTS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria": _PARTS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/order": _PARTS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}": _PARTS,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}": _PARTS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements": _JUDGING,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements": _JUDGING,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weights": _PARTS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements": _JUDGING,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements": _JUDGING,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options": _PARTS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options": _PARTS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/from-records": _PARTS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/order": _PARTS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}": _PARTS,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}": _PARTS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files": _PARTS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files": _PARTS,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/options/{option_id}/files/{file_id}": _PARTS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores": _PARTS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores": _PARTS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scores/confirm": _JUDGING,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/recommended-options": _PARTS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions/{version_number}/options": _VERSION,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/versions/{version_number}/judgements": _VERSION,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators": _EVALUATORS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}": _EVALUATORS,
    "DELETE /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/withdraw": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/reinstate": _EVALUATORS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/scores": _EVALUATORS,
    "PUT /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/scores": _EVALUATORS,
    f"GET {_EVALUATOR}/criteria/{{criterion_id}}/judgements": _JUDGING,
    f"PUT {_EVALUATOR}/criteria/{{criterion_id}}/judgements": _JUDGING,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/submit": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/evaluators/{evaluator_id}/withdraw-submission": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring/open": _EVALUATORS,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/scoring/reopen": _EVALUATORS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/moderation": _EVALUATORS,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/weight-judgements/question": _JUDGING,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/criteria/{criterion_id}/judgements/question": _JUDGING,
    f"GET {_EVALUATOR}/criteria/{{criterion_id}}/judgements/question": _JUDGING,
    "GET /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals": _JUDGING,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals/confirm": _JUDGING,
    "POST /api/v1/projects/{project_id}/modules/decisions/comparisons/{comparison_id}/proposals/discard": _JUDGING,
    f"GET {_EVALUATOR}/proposals": _JUDGING,
    f"POST {_EVALUATOR}/proposals/confirm": _JUDGING,
    f"POST {_EVALUATOR}/proposals/discard": _JUDGING,
}
