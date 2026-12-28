"""
Module: modules.architecture.scaling_probes

The `ScalingProbe`s for the `architecture_element`, `architecture_connection`, `architecture_diagram`,
`architecture_state_machine_diagram` and `architecture_state` artefact types: how the scaling-shape guard fills and reads them through the API.

Responsibilities:
- Create N elements (children of the first, each with a port), N connections (between elements the
  probe creates) or N diagrams (each placing the same few probe elements) through the real create
  endpoints, and name the list endpoints.

Design decisions:
- Every type takes comments through the generic record comments, so each is read at its own `/comments` route.
- Diagrams are of the inside of one scope element and each draws its outer connection as a boundary box, realised by an
  inner connection, so the box reads are part of the measurement.
- Every record goes in a two-level folder, so the folder paths read for a list, a detail and a bundle are measured.
- Each diagram places the same fixed number of elements, so the statements behind a diagram's list, detail and
  bundle export are compared at two diagram counts, not two diagram sizes; the resolver's cost with a large diagram
  is guarded by its own test.

Dependencies: `modules.registry` (`ScalingProbe`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    DIAGRAM_ARTEFACT_TYPE,
    ELEMENT_ARTEFACT_TYPE,
    STATE_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
)
from app.modules.registry import ScalingProbe, WriteCeilings, WriteStep

_BASE = "modules/architecture"


def _vocabulary_ids(api: Any, project_id: str) -> tuple[str, str]:
    """The first element type and connection type the project offers."""
    element_type = api.get(f"/projects/{project_id}/{_BASE}/element-types")[0]["id"]
    connection_type = api.get(f"/projects/{project_id}/{_BASE}/connection-types")[0]["id"]
    return element_type, connection_type


def _folder_id(api: Any, project_id: str, kind: str, start: int, name: str = "Probe folder") -> str:
    """A two-level folder for the probe's records (so the folder paths are part of what is measured); the folder is
    created before the records so a probe's last `post` is still the record under test. Two types that share a kind of
    folder give a different `name`, since a name is unique beside its siblings."""
    top = api.post(f"/projects/{project_id}/{_BASE}/{kind}-folders", {"name": f"{name} {start}"})
    return api.post(f"/projects/{project_id}/{_BASE}/{kind}-folders", {"name": "Sub", "parent_id": top["id"]})["id"]


def _create_elements(api: Any, project_id: str, start: int, count: int) -> list[str]:
    element_type, connection_type = _vocabulary_ids(api, project_id)
    folder_id = _folder_id(api, project_id, "element", start)
    ids: list[str] = []
    for i in range(count):
        body: dict[str, Any] = {
            "name": f"Probe element {start + i}", "description": "A part of the probe system.", "display_note": "Probe note.",
            "element_type_id": element_type, "folder_id": folder_id,
            "ports": [{"name": "Main", "direction": "both", "connection_type_id": connection_type}],
        }
        if ids:
            body["parent_id"] = ids[0]
        ids.append(api.post(f"/projects/{project_id}/{_BASE}/elements", body)["id"])
    return ids


def _create_connections(api: Any, project_id: str, start: int, count: int) -> list[str]:
    element_type, connection_type = _vocabulary_ids(api, project_id)
    folder_id = _folder_id(api, project_id, "connection", start)
    ends = [
        api.post(
            f"/projects/{project_id}/{_BASE}/elements",
            {"name": f"Probe end {start + i}", "element_type_id": element_type, "ports": [{"name": "Main"}]},
        )
        for i in range(count + 1)
    ]
    return [
        api.post(
            f"/projects/{project_id}/{_BASE}/connections",
            {
                "name": f"Probe connection {start + i}", "connection_type_id": connection_type,
                "source_element_id": ends[i]["id"], "source_port_id": ends[i]["ports"][0]["id"],
                "target_element_id": ends[i + 1]["id"], "target_port_id": ends[i + 1]["ports"][0]["id"],
                "protocol": "v1", "folder_id": folder_id,
            },
        )["id"]
        for i in range(count)
    ]


#: How many elements each probe diagram places.
_PLACED = 3


def _create_diagrams(api: Any, project_id: str, start: int, count: int) -> list[str]:
    """Creates `count` diagrams of the inside of one scope element, each placing the same inner elements and drawing the
    scope's outer connection as a boundary box that an inner connection realises, so the boundary reads and the bundle
    section are measured. The last `post` places an element (the request the creation check runs as another person)."""
    element_type, connection_type = _vocabulary_ids(api, project_id)
    base = f"/projects/{project_id}/{_BASE}"
    folder_id = _folder_id(api, project_id, "diagram", start)
    scope = api.post(f"{base}/elements", {"name": f"Probe scope {start}", "element_type_id": element_type, "ports": [{"name": "Main"}]})
    outside = api.post(f"{base}/elements", {"name": f"Probe outside {start}", "element_type_id": element_type})
    ends = [
        api.post(
            f"{base}/elements",
            {"name": f"Probe diagram element {start}-{i}", "element_type_id": element_type, "parent_id": scope["id"], "ports": [{"name": "Main"}]},
        )
        for i in range(_PLACED)
    ]
    api.post(
        f"{base}/connections",
        {
            "name": f"Probe diagram connection {start}", "connection_type_id": connection_type,
            "source_element_id": ends[0]["id"], "target_element_id": ends[1]["id"],
        },
    )
    outer = api.post(
        f"{base}/connections",
        {
            "name": f"Probe outer connection {start}", "connection_type_id": connection_type,
            "source_element_id": scope["id"], "target_element_id": outside["id"],
        },
    )
    inner = api.post(
        f"{base}/connections",
        {
            "name": f"Probe realising connection {start}", "connection_type_id": connection_type,
            "source_element_id": ends[0]["id"], "target_element_id": scope["id"],
        },
    )
    api.put(f"{base}/connections/{inner['id']}/realisations", {"version": inner["version"], "outer_connection_ids": [outer["id"]]})
    ids: list[str] = []
    for i in range(count):
        diagram = api.post(
            f"{base}/diagrams",
            {
                "name": f"Probe diagram {start + i}", "purpose": "A view of the probe system.", "scope_element_id": scope["id"],
                "folder_id": folder_id,
            },
        )
        diagram = api.put(f"{base}/diagrams/{diagram['id']}/layout", {
            "version": diagram["version"],
            "placements": [{"element_id": end["id"], "x": order * 200, "y": 0} for order, end in enumerate(ends[:-1])],
            "boundaries": [{"connection_id": outer["id"], "x": -240, "y": 0}],
            "notes": [
                {
                    "title": "Probe title", "text": "Probe note\nsecond line", "x": 0, "y": -120, "tone": "info",
                    "text_align": "center", "size_mode": "automatic",
                    "leaders": [{"kind": "element", "element_id": ends[0]["id"], "start_point": "bottom"}],
                },
                {"text": "Probe line note", "x": 200, "y": -120, "leaders": [{"kind": "connection", "connection_id": outer["id"]}]},
                {
                    "text": "Probe spot note", "x": 400, "y": -120,
                    "leaders": [{
                        "kind": "point", "x": 440, "y": -220, "points": [{"x": 420, "y": -180}], "line_shape": "spline",
                        "start_style": "dot", "end_style": "arrow",
                    }],
                },
            ],
        })
        diagram = api.post(
            f"{base}/diagrams/{diagram['id']}/placements",
            {"version": diagram["version"], "element_id": ends[-1]["id"], "x": (_PLACED - 1) * 200, "y": 0},
        )
        ids.append(diagram["id"])
    return ids


#: The states each probe state machine diagram holds (an initial marker, two nested states and a final marker).
_PROBE_STATES = 4


def _create_state_machines(api: Any, project_id: str, start: int, count: int, label: str = "Probe state machine") -> tuple[list[str], list[str]]:
    """Creates `count` state machine diagrams describing one element, each with the same few states (one nested in
    another) and transitions, and returns the diagram ids and the state ids. Every diagram holds the same fixed number
    of states, so the statements behind the lists, detail, comments and bundle export are compared at two diagram
    counts. The last `post` adds a transition (the request the creation check runs as another person)."""
    element_type, _connection_type = _vocabulary_ids(api, project_id)
    base = f"/projects/{project_id}/{_BASE}"
    element = api.post(f"{base}/elements", {"name": f"Probe behaviour {start}", "element_type_id": element_type})
    folder_id = _folder_id(api, project_id, "diagram", start, f"{label} folder")
    diagram_ids: list[str] = []
    state_ids: list[str] = []
    for i in range(count):
        diagram = api.post(
            f"{base}/state-machine-diagrams",
            {"name": f"Probe state machine {start + i}", "description": "The modes of the probe element.",
             "element_id": element["id"], "folder_id": folder_id},
        )
        version = diagram["version"]
        made: list[dict[str, Any]] = []
        for name, kind, parent in (
            ("Start", "initial", None), ("Running", "state", None), ("Idle", "state", 1), ("Stop", "final", None),
        ):
            body = {
                "version": version, "name": f"{name} {start + i}", "kind": kind, "description": "A state of the probe.",
                "entry_action": "start()" if kind == "state" else "",
                "label": "" if kind == "state" else "Probe", "label_position": "inside" if kind == "state" else "right",
                "x": len(made) * 200.0, "y": 0.0,
                "parent_state_id": made[parent]["id"] if parent is not None else None,
            }
            state = api.post(f"{base}/state-machine-diagrams/{diagram['id']}/states", body)
            version = state["state_machine_diagram_version"]
            made.append(state)
        transitions: list[dict[str, Any]] = []
        for slot, (source, target, event) in enumerate(((0, 1, ""), (1, 3, "halt"), (2, 2, "tick"))):
            if slot == 2:
                # Notes with a leader to a state, a transition and a point go in before the last transition, so the last
                # `post` stays the create under test (it quotes the version the layout save leaves).
                saved = api.put(f"{base}/state-machine-diagrams/{diagram['id']}/layout", {
                    "version": version, "states": [], "transitions": [],
                    "notes": [
                        {
                            "title": "Probe title", "text": "Probe note\nsecond line", "x": 0, "y": -120, "tone": "info",
                            "text_align": "center", "size_mode": "automatic",
                            "leaders": [{"kind": "state", "state_id": made[1]["id"], "start_point": "bottom"}],
                        },
                        {"text": "Probe line note", "x": 200, "y": -120, "leaders": [{"kind": "transition", "transition_id": transitions[1]["id"]}]},
                        {
                            "text": "Probe spot note", "x": 400, "y": -120,
                            "leaders": [{
                                "kind": "point", "x": 440, "y": -220, "points": [{"x": 420, "y": -180}], "line_shape": "spline",
                                "start_style": "dot", "end_style": "arrow",
                            }],
                        },
                    ],
                })
                version = saved["version"]
            transition = api.post(
                f"{base}/state-machine-diagrams/{diagram['id']}/transitions",
                {"version": version, "source_state_id": made[source]["id"], "target_state_id": made[target]["id"], "event": event},
            )
            version = transition["state_machine_diagram_version"]
            transitions.append(transition)
        diagram_ids.append(diagram["id"])
        state_ids.extend(s["id"] for s in made)
    return diagram_ids, state_ids


def _create_machine_ids(api: Any, project_id: str, start: int, count: int) -> list[str]:
    """Creates `count` state machine diagrams and returns their ids."""
    return _create_state_machines(api, project_id, start, count)[0]


def _create_state_ids(api: Any, project_id: str, start: int, count: int) -> list[str]:
    """Creates enough state machine diagrams to hold `count` states and returns the state ids (rounded up to whole
    diagrams, so the list's size is a multiple of `_PROBE_STATES`)."""
    diagrams = max(1, -(-count // _PROBE_STATES))
    return _create_state_machines(api, project_id, start, diagrams, "Probe state")[1]


def _move(status: str) -> Callable[[Any, str], dict[str, Any]]:
    """The body of a move to `status`, which quotes the record's current version."""

    def body(api: Any, record: str) -> dict[str, Any]:
        return {"version": api.get(record)["version"], "status": status}

    return body


def _review_and_active(review: int, activate: int) -> tuple[WriteStep, ...]:
    """The two moves of a record's state path, with their ceilings."""
    return (WriteStep("status", review, _move("under_review")), WriteStep("status", activate, _move("active")))


SCALING_PROBES = {
    ELEMENT_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/elements", create=_create_elements,
        writes=WriteCeilings(create=71, tags=45, steps=_review_and_active(67, 67)),
    ),
    CONNECTION_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/connections", create=_create_connections,
        writes=WriteCeilings(create=67, tags=44, steps=_review_and_active(64, 64)),
    ),
    DIAGRAM_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/diagrams", create=_create_diagrams,
        writes=WriteCeilings(create=55, tags=44, steps=_review_and_active(62, 62)),
    ),
    STATE_MACHINE_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/state-machine-diagrams", create=_create_machine_ids,
        writes=WriteCeilings(create=55, tags=45, steps=_review_and_active(63, 65)),
    ),
    # A state has no create endpoint of its own, so `create` holds the last request of its probe: drawing a transition.
    STATE_ARTEFACT_TYPE: ScalingProbe(
        list_path=f"{_BASE}/states", create=_create_state_ids, has_comments=False, writes=WriteCeilings(create=31, tags=46),
    ),
}
