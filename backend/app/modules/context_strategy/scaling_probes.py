"""
Module: modules.context_strategy.scaling_probes

The `ScalingProbe`s for the five artefact types: create N records of each
through its real create endpoint and name its list endpoint, for the
scaling-shape guard. Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep

_BASE = "modules/context_strategy"


def _creator(path: str, body: Callable[[int], dict[str, Any]]) -> Callable[[Any, str, int, int], list[str]]:
    """A `ScalingProbe.create` that posts `body(n)` to the project's `path` for each record."""

    def create(api: Any, project_id: str, start: int, count: int) -> list[str]:
        return [api.post(f"/projects/{project_id}/{_BASE}/{path}", body(start + i))["id"] for i in range(count)]

    return create


def _create_pain_points(api: Any, project_id: str, start: int, count: int) -> list[str]:
    type_id = api.get(f"/projects/{project_id}/{_BASE}/pain-point-types")[0]["id"]
    return _creator("pain-points", lambda n: {"title": f"Probe pain point {n}", "pain_point_type_id": type_id})(
        api, project_id, start, count
    )


#: The body of a move that takes a comment.
_MOVE = {"comment": "Write guard"}


def _moves(*moves: tuple[str, int]) -> tuple[WriteStep, ...]:
    """The steps `(action, ceiling)`, each posted with a comment."""
    return tuple(WriteStep(action, ceiling, _MOVE) for action, ceiling in moves)


SCALING_PROBES = {
    "strategy": ScalingProbe(
        list_path=f"{_BASE}/strategies",
        create=_creator("strategies", lambda n: {"title": f"Probe strategy {n}", "objective": "Grow."}),
        writes=WriteCeilings(create=32, tags=44, steps=_moves(("propose", 44), ("submit-for-review", 44), ("approve", 62), ("activate", 54))),
    ),
    "future_state": ScalingProbe(
        list_path=f"{_BASE}/future-states", create=_creator("future-states", lambda n: {"title": f"Probe future state {n}"}),
        writes=WriteCeilings(create=32, tags=44, steps=_moves(("propose", 44), ("submit-for-review", 44), ("approve", 62), ("activate", 54))),
    ),
    "pain_point": ScalingProbe(
        list_path=f"{_BASE}/pain-points", create=_create_pain_points,
        writes=WriteCeilings(create=35, tags=45, steps=_moves(("triage", 39), ("accept", 50), ("address", 39), ("close", 39))),
    ),
    "guiding_principle": ScalingProbe(
        list_path=f"{_BASE}/guiding-principles",
        create=_creator(
            "guiding-principles", lambda n: {"name": f"Probe principle {n}", "principle_statement": "Prefer the simple option."}
        ),
        writes=WriteCeilings(create=32, tags=44, steps=_moves(("propose", 44), ("approve", 62), ("activate", 54))),
    ),
    "open_question": ScalingProbe(
        list_path=f"{_BASE}/open-questions", create=_creator("open-questions", lambda n: {"question": f"Probe question {n}?"}),
        writes=WriteCeilings(create=30, tags=44, steps=_moves(("investigate", 37), ("mark-ready-for-decision", 37), ("withdraw", 37))),
    ),
}
