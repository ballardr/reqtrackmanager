"""
Module: services.scaling_probes_core

The `ScalingProbe`s of the core artefact types: how the scaling-shape guard (`tests/test_scaling_shapes.py`) fills each
through its public API.

Responsibilities:
- Declare, per core type, the list endpoint and a `create` that makes N records through the real create endpoint.

Design decisions:
- Core owns these types, so they register here; a module uses `ModuleDefinition.scaling_probes`.
- Records are made through the API, not the ORM, so a probe exercises the same create path, gates, numbering and audit.
- A probe fetches its own prerequisites on every call; the guard calls it once per data size.

Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from typing import Any

from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep


def _component_and_category(api: Any, project_id: str) -> tuple[str, str]:
    """A category of the project with the component it belongs to, creating them when the project has none."""
    base = f"/projects/{project_id}"
    categories = api.get(f"{base}/categories")
    if categories:
        return categories[0]["component_id"], categories[0]["id"]
    components = api.get(f"{base}/components")
    component_id = components[0]["id"] if components else api.post(
        f"{base}/components", {"name": "Software", "prefix": "SW"}
    )["id"]
    category_id = api.post(f"{base}/categories", {"name": "Performance", "prefix": "PERF", "component_id": component_id})["id"]
    return component_id, category_id


def _further_place(api: Any, project_id: str, category_id: str) -> dict[str, str]:
    """A second component and category (created once), where each probe requirement also sits as an alias."""
    base = f"/projects/{project_id}"
    others = [c for c in api.get(f"{base}/categories") if c["id"] != category_id]
    if others:
        return {"component_id": others[0]["component_id"], "category_id": others[0]["id"]}
    component = api.post(f"{base}/components", {"name": "Hardware", "prefix": "HW"})
    category = api.post(f"{base}/categories", {"name": "Interfaces", "prefix": "IF", "component_id": component["id"]})
    return {"component_id": component["id"], "category_id": category["id"]}


def _create_requirements(api: Any, project_id: str, start: int, count: int) -> list[str]:
    component_id, category_id = _component_and_category(api, project_id)
    further = _further_place(api, project_id, category_id)
    return [
        api.post(
            f"/projects/{project_id}/requirements",
            {"name": f"Probe requirement {start + i}", "component_id": component_id, "category_id": category_id,
             "keywords": [f"kw{start + i}"], "additional_places": [further]},
        )["id"]
        for i in range(count)
    ]


def _create_actions(api: Any, project_id: str, start: int, count: int) -> list[str]:
    action_type_id = api.get(f"/projects/{project_id}/action-types")[0]["id"]
    return [
        api.post(f"/projects/{project_id}/actions", {"title": f"Probe action {start + i}", "action_type_id": action_type_id})["id"]
        for i in range(count)
    ]


def _create_change_requests(api: Any, project_id: str, start: int, count: int) -> list[str]:
    component_id, category_id = _component_and_category(api, project_id)
    return [
        api.post(
            f"/projects/{project_id}/change-requests",
            {"kind": "new_requirement", "proposed_name": f"Probe change {start + i}", "proposed_component_id": component_id,
             "proposed_category_id": category_id, "reason": "Scaling probe"},
        )["id"]
        for i in range(count)
    ]


def _action_edit(api: Any, record: str) -> dict[str, Any]:
    """The body of an action edit: a new title, keeping the action's type."""
    return {"title": "Changed", "action_type_id": api.get(record)["action_type_id"]}


CORE_SCALING_PROBES: dict[str, ScalingProbe] = {
    "requirement": ScalingProbe(
        list_path="requirements", create=_create_requirements,
        writes=WriteCeilings(create=58, tags=39, steps=(WriteStep("approve", 64), WriteStep("complete", 21))),
    ),
    "requirement_action": ScalingProbe(
        list_path="actions", create=_create_actions,
        writes=WriteCeilings(create=26, tags=38, steps=(WriteStep("", 21, _action_edit, method="PATCH"),)),
    ),
    "change_request": ScalingProbe(
        list_path="change-requests", create=_create_change_requests,
        writes=WriteCeilings(create=33, tags=39, steps=(
            WriteStep("submit", 50), WriteStep("decide", 91, {"approve": True, "comment": "Write guard"}),
        )),
    ),
}
