"""
Module: modules.decisions.comparisons.scaling_probes

The `ScalingProbe` of an options comparison: how the scaling and write guards create comparisons through the API and move
one along its state path.

Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep

_LIST = "modules/decisions/comparisons"
_TYPES = "modules/decisions/comparison-types"


def _create(api: Any, project_id: str, start: int, count: int) -> list[str]:
    type_id = api.get(f"/projects/{project_id}/{_TYPES}")[0]["id"]
    return [
        api.post(
            f"/projects/{project_id}/{_LIST}",
            {"title": f"Probe comparison {start + i}", "question": "Which one?", "comparison_type_id": type_id},
        )["id"]
        for i in range(count)
    ]


def _body(**values: Any) -> Callable[[Any, str], Mapping[str, Any]]:
    """A body of `values` that quotes the comparison's current `row_version`."""
    return lambda api, record_path: {"row_version": api.get(record_path)["row_version"], **values}


COMPARISON_PROBE = ScalingProbe(
    list_path=_LIST, create=_create, has_comments=False,
    writes=WriteCeilings(create=43, tags=44, steps=(
        WriteStep("start", 43, _body()), WriteStep("conclude", 49, _body()), WriteStep("approve", 66, _body(comment="Write guard")),
    )),
)
