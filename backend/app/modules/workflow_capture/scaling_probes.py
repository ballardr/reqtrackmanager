"""
Module: modules.workflow_capture.scaling_probes

The `ScalingProbe`s for the `workflow` and `workflow_step` artefact types: how the scaling-shape guard fills and reads
them through the API, and the statement ceilings of their write requests.

Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from typing import Any

from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
)

_BASE = f"modules/{WORKFLOW_CAPTURE_MODULE_KEY}"


def _create_workflows(api: Any, project_id: str, start: int, count: int) -> list[str]:
    type_id = api.get(f"/projects/{project_id}/{_BASE}/workflow-types")[0]["id"]
    return [
        api.post(
            f"/projects/{project_id}/{_BASE}/workflows",
            {"title": f"Probe workflow {start + i}", "workflow_type_id": type_id},
        )["id"]
        for i in range(count)
    ]


def _create_steps(api: Any, project_id: str, start: int, count: int) -> list[str]:
    base = f"/projects/{project_id}/{_BASE}/workflows"
    workflow = api.post(base, {"title": f"Probe step holder {start}"})["id"]
    return [
        api.post(f"{base}/{workflow}/steps", {"name": f"Probe step {start + i}"})["id"]
        for i in range(count)
    ]


def _quoting(**values: Any):
    """A body of `values` that quotes the record's current `row_version`."""

    def body(api: Any, record_path: str) -> dict[str, Any]:
        return {"row_version": api.get(record_path)["row_version"], **values}

    return body


_RENAMED = "Renamed by the write guard"


SCALING_PROBES = {
    WORKFLOW_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/workflows", create=_create_workflows,
        writes=WriteCeilings(create=74, tags=45, steps=(
            WriteStep("", 64, _quoting(title=_RENAMED), method="PUT"),
            WriteStep("versions", 36, {"comment": "Write guard"}),
            WriteStep("transition", 98, _quoting(to="in_review")),
            WriteStep("transition", 109, _quoting(to="approved")),
            WriteStep("start-revision", 80, _quoting()),
            WriteStep("", 65, _quoting(title=f"{_RENAMED} again"), method="PUT"),
            WriteStep("discard-revision", 82, _quoting()),
            WriteStep("transition", 96, _quoting(to="archived")),
            WriteStep("transition", 94, _quoting(to="draft")),
        )),
    ),
    STEP_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/steps", create=_create_steps,
        writes=WriteCeilings(create=41, tags=45, steps=(WriteStep("", 33, _quoting(name=_RENAMED), method="PUT"),)),
    ),
}
