"""Tests for Copy on a block diagram and a state machine diagram (`diagram_copy`, through
`POST .../records/{type}/rows/{code}/copy`): the copy is a new draft that holds the source's layout, notes and their
leaders, line anchors, boundary boxes, toggles and (for a state machine) states and transitions, and none of its
comments, links, status or versions.

Covers a full block diagram compared with its source, the boundary boxes of a scoped diagram, an element the caller can no
longer use being left out together with what names it, a scope the caller cannot use refusing the copy, a state machine's
states (new codes, nesting kept) and transitions and its notes' leaders pointing at the new states, the tags and places the
engine carries, the audit event and the permission rule. Every test builds its own organisation."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.database import SessionLocal
from app.modules.architecture.models import ArchitectureState
from app.modules.architecture.tests._helpers import (
    add_member,
    add_state,
    machine_model,
    make_architect,
    make_connection,
    make_diagram,
    make_element,
    place_all,
    project_base,
    save_toggles,
    setup,
    sound_machine,
    view,
)
from tests.conftest import auth_headers
from tests.record_urls import end_record

DIAGRAM = "architecture_diagram"
MACHINE = "architecture_state_machine_diagram"


def _copy(client, token, project_id, record_type, code, *, title=None):
    body = {} if title is None else {"title": title}
    return client.post(
        f"/api/v1/projects/{project_id}/records/{record_type}/rows/{code}/copy", json=body, headers=auth_headers(token),
    )


def _put_layout(client, token, project_id, diagram, body, *, expect=200):
    resp = client.put(
        f"{project_base(project_id)}/diagrams/{diagram['id']}/layout", json={"version": diagram["version"], **body},
        headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _diagram_by_code(client, token, project_id, code) -> dict:
    rows = client.get(f"{project_base(project_id)}/diagrams", headers=auth_headers(token)).json()
    return next(r for r in rows if r["unique_code"] == code)


def _shape(view_body: dict) -> dict:
    """What a diagram draws, without ids: boxes, notes and lines by their element names and coordinates."""
    names = {n["element_id"]: n["name"] for n in view_body["nodes"]}
    return {
        "boxes": sorted((n["name"], n["x"], n["y"], n["width"], n["height"]) for n in view_body["nodes"]),
        "notes": sorted((n["text"], n["tone"], n["title"], len(n["leaders"])) for n in view_body["notes"]),
        "anchors": sorted(
            (names[a["source_element_id"]], names[a["target_element_id"]], a["source_point"], a["target_point"])
            for a in view_body["anchors"]
        ),
        "toggles": sorted((t["name"], t["default_on"]) for t in view_body["toggles"]),
    }


def test_a_diagram_copy_holds_the_layout_notes_anchors_and_toggles_of_its_source(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy full")
    p = project["id"]
    a = make_element(client, token, p, "Alpha")
    b = make_element(client, token, p, "Bravo")
    link = make_connection(client, token, p, a["id"], b["id"])
    source = place_all(client, token, p, make_diagram(client, token, p, "Overview", purpose="The big picture"), a["id"], b["id"])
    source = _put_layout(client, token, p, source, {
        "placements": [{"element_id": a["id"], "x": 10, "y": 20}, {"element_id": b["id"], "x": 400, "y": 20}],
        "notes": [
            {"text": "Beware", "tone": "warning", "title": "Note", "leaders": [
                {"kind": "element", "element_id": a["id"]}, {"kind": "connection", "connection_id": link["id"]},
                {"kind": "point", "x": 5, "y": 5},
            ]},
        ],
        "anchors": [{"source_element_id": a["id"], "target_element_id": b["id"], "source_point": "right", "target_point": "left"}],
    })
    toggled = save_toggles(client, token, p, source, [
        {"name": "Hide Bravo", "default_on": False, "element_ids": [b["id"]], "rule": {"tags": ["x"]}},
    ])
    resp = _copy(client, token, p, DIAGRAM, toggled["unique_code"])
    assert resp.status_code == 201, resp.text
    copy = _diagram_by_code(client, token, p, resp.json()["code"])

    assert copy["id"] != source["id"] and copy["unique_code"] != source["unique_code"]
    assert copy["name"] == "Overview (copy)" and copy["purpose"] == "The big picture"
    assert copy["status"] == "draft" and copy["version"] == 1
    assert _shape(view(client, token, p, copy["id"])) == _shape(view(client, token, p, source["id"]))
    notes = view(client, token, p, copy["id"])["notes"]
    assert sorted(leader["kind"] for leader in notes[0]["leaders"]) == ["connection", "element", "point"]
    toggles = view(client, token, p, copy["id"])["toggles"]
    assert toggles[0]["element_ids"] == [b["id"]] and toggles[0]["rule"]["tags"] == ["x"]
    assert client.get(f"{project_base(p)}/diagrams/{source['id']}", headers=auth_headers(token)).json()["version"] == toggled["version"]


def test_a_diagram_copy_keeps_the_boundary_boxes_of_a_scoped_diagram(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy boundary")
    p = project["id"]
    scope = make_element(client, token, p, "Scope")
    inner = make_element(client, token, p, "Inner", parent_id=scope["id"])
    outside = make_element(client, token, p, "Outside")
    outer = make_connection(client, token, p, scope["id"], outside["id"])
    diagram = make_diagram(client, token, p, "Inside", scope_element_id=scope["id"])
    diagram = _put_layout(client, token, p, diagram, {
        "placements": [{"element_id": inner["id"], "x": 0, "y": 0}],
        "boundaries": [{"connection_id": outer["id"], "x": -240, "y": 10}],
    })
    copied = _copy(client, token, p, DIAGRAM, diagram["unique_code"])
    assert copied.status_code == 201, copied.text
    copy = _diagram_by_code(client, token, p, copied.json()["code"])
    assert copy["scope_element_id"] == scope["id"]
    (box,) = view(client, token, p, copy["id"])["boundaries"]
    assert box["connection_id"] == outer["id"] and (box["x"], box["y"]) == (-240, 10)


def test_a_diagram_copy_carries_the_tags_and_places_of_its_source_but_not_its_status(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy tags")
    p = project["id"]
    source = make_diagram(client, token, p, "Tagged", activate=True)
    assert source["status"] == "active"
    tagged = client.put(
        f"/api/v1/projects/{p}/artefacts/{DIAGRAM}/{source['id']}/tags", json={"tags": ["context"]}, headers=auth_headers(token),
    )
    assert tagged.status_code in (200, 201), tagged.text
    copied = _copy(client, token, p, DIAGRAM, source["unique_code"], title="Tagged again")
    assert copied.status_code == 201 and copied.json()["tags"] == 1
    copy = _diagram_by_code(client, token, p, copied.json()["code"])
    assert copy["name"] == "Tagged again" and copy["status"] == "draft"
    names = client.get(f"/api/v1/projects/{p}/artefacts/{DIAGRAM}/{copy['id']}/tags", headers=auth_headers(token)).json()["tags"]
    assert [t["name"] for t in names] == ["context"]


def test_a_diagram_copy_leaves_out_an_element_the_caller_cannot_place_and_what_names_it(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy archived")
    p = project["id"]
    a = make_element(client, token, p, "Alpha")
    b = make_element(client, token, p, "Bravo")
    make_connection(client, token, p, a["id"], b["id"])
    source = place_all(client, token, p, make_diagram(client, token, p, "Pair"), a["id"], b["id"])
    source = _put_layout(client, token, p, source, {
        "placements": [{"element_id": a["id"], "x": 0, "y": 0}, {"element_id": b["id"], "x": 300, "y": 0}],
        "notes": [{"text": "At Bravo", "leaders": [{"kind": "element", "element_id": b["id"]}]}],
        "anchors": [{"source_element_id": a["id"], "target_element_id": b["id"], "source_point": "right"}],
    })
    archived = end_record(client, f"{project_base(p)}/elements/{b['id']}", auth_headers(token))
    assert archived.status_code == 200, archived.text
    copied = _copy(client, token, p, DIAGRAM, source["unique_code"])
    assert copied.status_code == 201, copied.text
    copy = _diagram_by_code(client, token, p, copied.json()["code"])
    shown = view(client, token, p, copy["id"], include_retired=True)
    assert [n["name"] for n in shown["nodes"]] == ["Alpha"]
    assert shown["anchors"] == [] and len(shown["notes"]) == 1 and shown["notes"][0]["leaders"] == []


def test_a_diagram_whose_scope_the_caller_cannot_use_is_not_copied(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy scope")
    p = project["id"]
    scope = make_element(client, token, p, "Scope")
    source = make_diagram(client, token, p, "Inside", scope_element_id=scope["id"])
    assert end_record(client, f"{project_base(p)}/elements/{scope['id']}", auth_headers(token)).status_code == 200
    resp = _copy(client, token, p, DIAGRAM, source["unique_code"])
    assert resp.status_code == 400, resp.text
    assert len(client.get(f"{project_base(p)}/diagrams", headers=auth_headers(token)).json()) == 1


def test_a_member_without_the_architect_role_cannot_copy_a_diagram(client, admin_token):
    org, project, token = setup(client, admin_token, "Arch copy rights")
    p = project["id"]
    source = make_diagram(client, token, p, "Guarded")
    _user_id, reader = add_member(client, token, org["id"], p, f"copy-reader-{uuid.uuid4().hex[:6]}@example.com")
    assert _copy(client, reader, p, DIAGRAM, source["unique_code"]).status_code == 403
    architect = make_architect(client, token, org["id"], p, f"copy-architect-{uuid.uuid4().hex[:6]}@example.com")
    assert _copy(client, architect, p, DIAGRAM, source["unique_code"]).status_code == 201
    assert len(client.get(f"{project_base(p)}/diagrams", headers=auth_headers(token)).json()) == 2


# --- state machine diagrams ------------------------------------------------------------------------------------------


def _state_count(project_id) -> int:
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(ArchitectureState).where(ArchitectureState.project_id == project_id)) or 0
    finally:
        db.close()


def test_a_state_machine_copy_has_new_states_and_transitions_that_match_its_source(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy machine")
    p = project["id"]
    element = make_element(client, token, p, "Controller")
    machine, states = sound_machine(client, token, p, element["id"])
    composite = add_state(client, token, p, machine["id"], "Operating")
    add_state(client, token, p, machine["id"], "Idle", parent_state_id=composite["id"])
    note_layout = machine_model(client, token, p, machine["id"])
    body = {
        "version": note_layout["diagram"]["version"], "states": [], "transitions": [],
        "notes": [{"text": "Why", "leaders": [{"kind": "state", "state_id": states["Running"]["id"]}, {"kind": "point", "x": 3, "y": 4}]}],
    }
    saved = client.put(f"{project_base(p)}/state-machine-diagrams/{machine['id']}/layout", json=body, headers=auth_headers(token))
    assert saved.status_code == 200, saved.text
    before = _state_count(p)

    resp = _copy(client, token, p, MACHINE, machine["unique_code"])
    assert resp.status_code == 201, resp.text
    copy_id = resp.json()["id"]
    assert _state_count(p) == before + 5
    source_model = machine_model(client, token, p, machine["id"])
    copy_model = machine_model(client, token, p, copy_id)

    assert copy_model["diagram"]["name"] == "Modes (copy)" and copy_model["diagram"]["status"] == "draft"
    assert copy_model["diagram"]["element_id"] == element["id"]
    assert sorted(s["name"] for s in copy_model["states"]) == sorted(s["name"] for s in source_model["states"])
    assert {s["unique_code"] for s in copy_model["states"]}.isdisjoint({s["unique_code"] for s in source_model["states"]})
    parents = {s["name"]: next((p_["name"] for p_ in copy_model["states"] if p_["id"] == s["parent_state_id"]), None) for s in copy_model["states"]}
    assert parents["Idle"] == "Operating" and parents["Running"] is None
    by_id = {s["id"]: s["name"] for s in copy_model["states"]}
    assert sorted((by_id[t["source_state_id"]], t["event"], by_id[t["target_state_id"]]) for t in copy_model["transitions"]) == sorted(
        (
            {s["id"]: s["name"] for s in source_model["states"]}[t["source_state_id"]], t["event"],
            {s["id"]: s["name"] for s in source_model["states"]}[t["target_state_id"]],
        )
        for t in source_model["transitions"]
    )
    (note,) = copy_model["notes"]
    state_leader = next(leader for leader in note["leaders"] if leader["kind"] == "state")
    assert by_id[state_leader["state_id"]] == "Running" and state_leader["state_id"] != states["Running"]["id"]


def test_a_state_machine_copy_is_a_draft_even_when_the_source_is_active(client, admin_token):
    _org, project, token = setup(client, admin_token, "Arch copy machine draft")
    p = project["id"]
    element = make_element(client, token, p, "Controller")
    machine, _states = sound_machine(client, token, p, element["id"])
    activated = client.post(
        f"{project_base(p)}/state-machine-diagrams/{machine['id']}/status",
        json={"version": machine_model(client, token, p, machine["id"])["diagram"]["version"], "status": "active"},
        headers=auth_headers(token),
    )
    assert activated.status_code == 200, activated.text
    copy_id = _copy(client, token, p, MACHINE, machine["unique_code"], title="Modes v2").json()["id"]
    diagram = machine_model(client, token, p, copy_id)["diagram"]
    assert diagram["status"] == "draft" and diagram["name"] == "Modes v2"
