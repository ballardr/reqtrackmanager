"""
Module: modules.workflow_capture.tests.test_workflow_capture_places

The places a person gave the automatic start and end events and the error boundary events of the BPMN view: the key and
validation rules, the drawing built from them, and their storage through the endpoint, a kept version, a derived
workflow and a project bundle. Each test builds its own organisation.
"""

from __future__ import annotations

import re
import uuid

from app.modules.workflow_capture import drawing_places, layout_bpmn
from app.modules.workflow_capture.tests._helpers import (
    add_member,
    built_workflow,
    detail,
    project_base,
    setup,
)
from tests.conftest import auth_headers

A, B, C = (str(uuid.uuid4()) for _ in range(3))


def test_a_place_is_kept_only_when_valid_and_naming_records_that_exist():
    top = drawing_places.auto_key("start", None, None)
    pooled = drawing_places.auto_key("end", A, B)
    gone = drawing_places.auto_key("end", C, None)
    sent = {
        top: {"x": 10, "y": -5, "extra": 1},
        pooled: {"x": 1, "y": 2},
        gone: {"x": 1, "y": 2},
        drawing_places.boundary_key(A, B): {"side": "left", "offset": 12},
        drawing_places.boundary_key(B, A): {"side": "diagonal", "offset": 12},
        f"boundary:{A}:{C}": {"side": "top", "offset": 3},
        "auto-start-top-none-x": {"x": 1, "y": 2},
        "other": {"x": 1, "y": 2},
        drawing_places.auto_key("start", A, None): {"x": True, "y": 2},
        drawing_places.auto_key("start", B, None): {"x": 10**7, "y": 2},
        drawing_places.auto_key("start", None, A): {"x": 1.5, "y": 2},
        f"boundary:{B}:{B}": {"side": "top", "offset": -1},
    }
    kept = drawing_places.clean(sent, {A, B})
    assert kept == {
        top: {"x": 10, "y": -5}, pooled: {"x": 1, "y": 2},
        drawing_places.boundary_key(A, B): {"side": "left", "offset": 12},
    }
    assert drawing_places.clean("nothing", {A}) == {} and drawing_places.clean(None, {A}) == {}


def test_a_workflow_keeps_at_most_the_places_a_limit_allows():
    many = {f"boundary:{uuid.uuid4()}:{uuid.uuid4()}": {"side": "top", "offset": 1} for _ in range(drawing_places.MAX_PLACES + 5)}
    ids = {token for key in many for token in re.findall(r"[0-9a-f-]{36}", key)}
    assert len(drawing_places.clean(many, ids)) == drawing_places.MAX_PLACES


def test_places_follow_the_ids_of_a_copy_and_a_bundle():
    kept = drawing_places.clean(
        {drawing_places.auto_key("start", A, B): {"x": 4, "y": 5}, drawing_places.boundary_key(A, C): {"side": "right", "offset": 9}},
        {A, B, C},
    )
    new = {A: str(uuid.uuid4()), B: str(uuid.uuid4()), C: str(uuid.uuid4())}
    assert drawing_places.translate(kept, new) == {
        drawing_places.auto_key("start", new[A], new[B]): {"x": 4, "y": 5},
        drawing_places.boundary_key(new[A], new[C]): {"side": "right", "offset": 9},
    }
    entries = drawing_places.to_entries(kept, {A: "s1", B: "p1", C: "s2"})
    assert drawing_places.from_entries(entries, {"s1": new[A], "s2": new[C]}, {"p1": new[B]}) == drawing_places.translate(kept, new)
    assert drawing_places.from_entries(entries, {"s1": new[A]}, {"p1": new[B]}) == {
        drawing_places.auto_key("start", new[A], new[B]): {"x": 4, "y": 5},
    }
    assert drawing_places.from_entries("nothing", {}, {}) == {}


def _level() -> dict:
    return {
        "pools": [{"id": "p", "name": "Shop"}], "lanes": [],
        "steps": [
            {"id": "a", "name": "Pack", "type": "task", "pool_id": "p", "lane_id": None, "x": 100, "y": 60},
            {"id": "t", "name": "Retry", "type": "task", "pool_id": "p", "lane_id": None, "x": 400, "y": 60},
        ],
        "flows": [
            {"id": "f", "source": "a", "target": "t", "kind": "failure", "label": ""},
        ],
    }


def _event(drawn: dict) -> tuple[int, int, int, int]:
    found = drawn["boundaries"][0]
    return found["x"], found["y"], found["width"], found["height"]


def test_an_error_boundary_event_sits_on_the_edge_and_the_distance_it_was_given():
    level = _level()
    assert layout_bpmn.layout(level)["boundaries"][0]["side"] == "bottom"
    step = layout_bpmn.layout(level)["steps"][0]
    for side, offset, centre in (
        ("top", 60, (step["x"] + 60, step["y"])),
        ("bottom", 90, (step["x"] + 90, step["y"] + step["height"])),
        ("left", 30, (step["x"], step["y"] + 30)),
        # A distance past the end of an edge, or in a corner, is kept clear of the corner.
        ("right", 10_000, (step["x"] + step["width"], step["y"] + step["height"] - 16)),
        ("top", 0, (step["x"] + 36, step["y"])),
    ):
        level["flows"][0]["boundary"] = {"side": side, "offset": offset}
        drawn = layout_bpmn.layout(level)
        x, y, w, h = _event(drawn)
        assert drawn["boundaries"][0]["side"] == side
        assert (x + w // 2, y + h // 2) == centre
        points = drawn["flows"][0]["points"]
        assert points[0] in ([x + w // 2, y], [x + w // 2, y + h], [x, y + h // 2], [x + w, y + h // 2])


def test_events_with_no_place_share_the_bottom_edge_beside_one_with_a_place():
    level = _level()
    level["steps"].append({"id": "u", "name": "Other", "type": "task", "pool_id": "p", "lane_id": None, "x": 400, "y": 200})
    level["flows"] += [
        {"id": "g", "source": "a", "target": "u", "kind": "failure", "label": "", "boundary": {"side": "top", "offset": 50}},
        {"id": "h", "source": "a", "target": "u", "kind": "failure", "label": ""},
    ]
    drawn = layout_bpmn.layout(level)
    sides = {b["flow_id"]: b["side"] for b in drawn["boundaries"]}
    assert sides == {"f": "bottom", "g": "top", "h": "bottom"}
    bottom = sorted(b["x"] for b in drawn["boundaries"] if b["side"] == "bottom")
    assert bottom[0] < bottom[1] and len(set(bottom)) == 2


def test_an_automatic_event_with_a_place_is_drawn_there_and_the_pool_holds_it():
    level = {
        "pools": [{"id": "p", "name": "Shop"}], "lanes": [],
        "steps": [
            {"id": "s", "name": "", "type": "start_event", "pool_id": "p", "lane_id": None, "x": 500, "y": 220},
            {"id": "a", "name": "Pack", "type": "task", "pool_id": "p", "lane_id": None, "x": None, "y": None},
        ],
        "flows": [{"id": "1", "source": "s", "target": "a", "kind": "sequence", "label": ""}],
    }
    drawn = layout_bpmn.layout(level)
    start = next(s for s in drawn["steps"] if s["id"] == "s")
    pool = drawn["pools"][0]
    assert (start["x"], start["y"]) == (500, 220)
    assert pool["y"] + pool["height"] >= start["y"] + start["height"] and pool["width"] >= start["x"] + start["width"]


def _put(client, token, base: str, workflow_id: str, places: dict):
    return client.put(f"{base}/workflows/{workflow_id}/places", json={"places": places}, headers=auth_headers(token))


def _places(first: dict, second: dict) -> dict:
    return {
        drawing_places.auto_key("start", None, None): {"x": 240, "y": 40},
        drawing_places.boundary_key(first["id"], second["id"]): {"side": "top", "offset": 25},
        f"boundary:{uuid.uuid4()}:{second['id']}": {"side": "top", "offset": 25},
    }


def test_places_are_stored_returned_with_the_content_and_drawn(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Places Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    wf = f"{base}/workflows/{workflow['id']}"

    resp = _put(client, token, base, workflow["id"], _places(first, second))
    assert resp.status_code == 200, resp.text
    expected = {
        drawing_places.auto_key("start", None, None): {"x": 240, "y": 40},
        drawing_places.boundary_key(first["id"], second["id"]): {"side": "top", "offset": 25},
    }
    assert resp.json()["places"] == dict(sorted(expected.items()))
    assert detail(client, token, base, workflow["id"])["content"]["drawing_places"] == dict(sorted(expected.items()))

    picture = client.get(f"{wf}/views/bpmn", headers=auth_headers(token))
    assert picture.status_code == 200, picture.text
    start = re.search(r'bpmnElement="Step_auto-start-top-none"><dc:Bounds x="(-?\d+)" y="(-?\d+)"', picture.text)
    assert start and (int(start.group(1)), int(start.group(2))) == (240, 40)

    cleared = _put(client, token, base, workflow["id"], {})
    assert cleared.status_code == 200 and cleared.json()["places"] == {}
    assert detail(client, token, base, workflow["id"])["content"]["drawing_places"] == {}


def test_places_need_the_right_to_change_the_workflow_and_a_workflow_that_exists(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Places Rights Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    _, reader = add_member(client, token, org["id"], project["id"], "places-reader@example.com")
    assert _put(client, reader, base, workflow["id"], _places(first, second)).status_code == 403
    assert _put(client, token, base, str(uuid.uuid4()), {}).status_code == 404
    assert client.put(
        f"{base}/workflows/{workflow['id']}/places", json={"places": "nothing"}, headers=auth_headers(token),
    ).status_code == 422


def test_places_are_kept_by_a_version_a_derived_workflow_and_a_project_bundle(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Places Carry Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base)
    assert _put(client, token, base, workflow["id"], _places(first, second)).status_code == 200
    version = client.post(f"{base}/workflows/{workflow['id']}/versions", json={"comment": "Placed"}, headers=headers).json()
    assert _put(client, token, base, workflow["id"], {}).status_code == 200
    before = detail(client, token, base, workflow["id"])
    restored = client.post(
        f"{base}/workflows/{workflow['id']}/versions/{version['id']}/restore",
        json={"row_version": before["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    shown = restored.json()["content"]
    assert shown["drawing_places"] == {
        drawing_places.auto_key("start", None, None): {"x": 240, "y": 40},
        drawing_places.boundary_key(
            *(next(s["id"] for s in shown["steps"] if s["name"] == name) for name in (first["name"], second["name"])),
        ): {"side": "top", "offset": 25},
    }

    derived = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": workflow["id"], "title": "Proposal"}, headers=headers,
    )
    assert derived.status_code == 201, derived.text
    copy = derived.json()["content"]
    new_ids = {s["name"]: s["id"] for s in copy["steps"]}
    assert copy["drawing_places"] == {
        drawing_places.auto_key("start", None, None): {"x": 240, "y": 40},
        drawing_places.boundary_key(new_ids[first["name"]], new_ids[second["name"]]): {"side": "top", "offset": 25},
    }
    assert new_ids[first["name"]] != first["id"]

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WF Places Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert imported.status_code in (200, 201), imported.text
    target = imported.json().get("project", imported.json())
    listed = client.get(f"{project_base(target['id'])}/workflows", headers=headers).json()
    original = next(w for w in listed if w["title"] == "Order goods")
    carried = detail(client, token, project_base(target["id"]), original["id"])["content"]
    steps = {s["name"]: s["id"] for s in carried["steps"]}
    assert carried["drawing_places"] == {
        drawing_places.auto_key("start", None, None): {"x": 240, "y": 40},
        drawing_places.boundary_key(steps[first["name"]], steps[second["name"]]): {"side": "top", "offset": 25},
    }
