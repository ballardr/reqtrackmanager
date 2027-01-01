"""
Module: modules.decisions.scaling_probes

The module's `ScalingProbe`s: how the scaling-shape guard fills and reads decisions through the API; the options
comparison's comes from `comparisons.scaling_probes`.

Responsibilities:
- Create N decisions through the real create endpoint (the first decision type of the project) and name the list endpoint.

Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from typing import Any

from app.modules.decisions.comparisons.scaling_probes import COMPARISON_PROBE
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep

_BASE = "modules/decisions"


def _create(api: Any, project_id: str, start: int, count: int) -> list[str]:
    decision_type_id = api.get(f"/projects/{project_id}/{_BASE}/decision-types")[0]["id"]
    return [
        api.post(
            f"/projects/{project_id}/{_BASE}",
            {"title": f"Probe decision {start + i}", "decision_statement": "We will do x.", "decision_type_id": decision_type_id},
        )["id"]
        for i in range(count)
    ]


SCALING_PROBES = {
    COMPARISON_ARTEFACT_TYPE: COMPARISON_PROBE,
    "decision": ScalingProbe(
        list_path=_BASE, create=_create,
        writes=WriteCeilings(create=36, tags=44, steps=(
            WriteStep("submit-for-review", 34), WriteStep("approve", 66, {"comment": "Write guard"}),
        )),
    ),
}
