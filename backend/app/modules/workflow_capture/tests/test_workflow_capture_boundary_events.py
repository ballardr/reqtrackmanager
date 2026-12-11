"""
Module: modules.workflow_capture.tests.test_workflow_capture_boundary_events

The two settings that decide how an error boundary event is drawn, *Boundary event symbol* and *Boundary event position*:
stored with the workflow, validated, copied by Derive, carried by a project bundle, the list's CSV and a version restore,
and followed by the downloaded picture; and the drawing rule that no activity text or marker meets an event on any edge.
Each API test builds its own organisation.
"""

from __future__ import annotations

import math

import pytest

from app.modules.workflow_capture.bpmn_notation import BOUNDARY_SIZE, SIZES
from app.modules.workflow_capture.bpmn_shapes import ACTIVITY_TEXT_INSET, CHAR_WIDTH, LINE_HEIGHT, label_of
from app.modules.workflow_capture.layout_bpmn import layout
from app.modules.workflow_capture.tests._helpers import add_flow, add_step, create_workflow, detail, project_base, setup
from tests.conftest import auth_headers


def _put(client, token, base: str, workflow_id: str, **fields):
    current = detail(client, token, base, workflow_id)
    return client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": current["row_version"], **fields}, headers=auth_headers(token),
    )


def test_a_workflow_draws_a_cross_on_the_edge_until_told_otherwise_and_rejects_other_values(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Boundary Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Default")
    for shown in (workflow, workflow["content"]):
        assert shown["boundary_symbol"] == "cross" and shown["boundary_position"] == "on_edge"
    custom = create_workflow(client, token, base, "Custom", boundary_symbol="bolt", boundary_position="outside")
    assert (custom["boundary_symbol"], custom["boundary_position"]) == ("bolt", "outside")
    for bad in ({"boundary_symbol": "star"}, {"boundary_position": "inside"}):
        assert client.post(f"{base}/workflows", json={"title": "Bad", **bad}, headers=auth_headers(token)).status_code == 422
        assert _put(client, token, base, workflow["id"], **bad).status_code == 422
    changed = _put(client, token, base, workflow["id"], boundary_symbol="exclamation", boundary_position="outside")
    assert changed.status_code == 200, changed.text
    assert changed.json()["content"]["boundary_symbol"] == "exclamation"
    assert changed.json()["content"]["boundary_position"] == "outside"
    assert detail(client, token, base, workflow["id"])["boundary_symbol"] == "exclamation"


def test_the_downloaded_picture_follows_the_symbol_and_the_position(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Boundary Picture Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Pictured")
    first = add_step(client, token, base, workflow["id"], "Review", step_type="user_task")["id"]
    second = add_step(client, token, base, workflow["id"], "Retake", step_type="user_task")["id"]
    add_flow(client, token, base, workflow["id"], first, second, flow_kind="failure")
    wf = f"{base}/workflows/{workflow['id']}"

    def picture() -> str:
        found = client.get(f"{wf}/views/bpmn?format=svg", headers=headers)
        assert found.status_code == 200, found.text
        return found.text

    def file() -> str:
        return client.get(f"{wf}/views/bpmn", headers=headers).text

    cross, on_edge_file = picture(), file()
    assert _put(client, token, base, workflow["id"], boundary_symbol="bolt").status_code == 200
    bolt = picture()
    assert bolt != cross
    assert _put(client, token, base, workflow["id"], boundary_symbol="exclamation").status_code == 200
    assert picture() not in (cross, bolt)
    assert _put(client, token, base, workflow["id"], boundary_position="outside").status_code == 200
    assert file() != on_edge_file


def test_derive_a_bundle_the_csv_and_a_restore_carry_both_settings(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Boundary Carry Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Source", boundary_symbol="bolt", boundary_position="outside")

    derived = client.post(
        f"{base}/workflows/derive", json={"source_workflow_id": workflow["id"], "title": "Proposal"}, headers=headers,
    )
    assert derived.status_code == 201, derived.text
    assert (derived.json()["boundary_symbol"], derived.json()["boundary_position"]) == ("bolt", "outside")

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    copy = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WF Boundary Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert copy.status_code in (200, 201), copy.text
    copied = copy.json().get("project", copy.json())
    listed = client.get(f"{project_base(copied['id'])}/workflows", headers=headers).json()
    assert {(w["title"], w["boundary_symbol"], w["boundary_position"]) for w in listed} == {
        ("Source", "bolt", "outside"), ("Proposal", "bolt", "outside"),
    }

    url = f"/api/v1/projects/{project['id']}/records/workflow"
    exported = client.get(f"{url}/export", params={"format": "csv"}, headers=headers)
    assert exported.status_code == 200, exported.text
    header = exported.text.splitlines()[0]
    assert "boundary_symbol" in header and "boundary_position" in header
    assert ",Lightning bolt," in exported.text and ",Outside the edge," in exported.text
    edited = exported.text.replace(",Lightning bolt,", ",Cross,").replace(",Outside the edge,", ",On the edge,")
    applied = client.post(
        f"{url}/import", files={"file": ("workflows.csv", edited.encode(), "text/csv")}, params={"dry_run": "false"},
        headers=headers,
    )
    assert applied.status_code == 200, applied.text
    assert {(w["boundary_symbol"], w["boundary_position"]) for w in client.get(f"{base}/workflows", headers=headers).json()} == {
        ("cross", "on_edge"),
    }

    kept = create_workflow(client, token, base, "Versioned", boundary_symbol="exclamation", boundary_position="outside")
    saved = client.post(f"{base}/workflows/{kept['id']}/versions", json={}, headers=headers)
    assert saved.status_code == 201, saved.text
    assert saved.json()["content"]["boundary_symbol"] == "exclamation"
    assert _put(client, token, base, kept["id"], boundary_symbol="cross", boundary_position="on_edge").status_code == 200
    current = detail(client, token, base, kept["id"])
    restored = client.post(
        f"{base}/workflows/{kept['id']}/versions/{saved.json()['id']}/restore", json={"row_version": current["row_version"]},
        headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert (restored.json()["boundary_symbol"], restored.json()["boundary_position"]) == ("exclamation", "outside")


# The drawing rule, on the pure layout the browser and the server share.

_BW, _BH = BOUNDARY_SIZE


def _step(step_id: str, name: str, step_type: str, x: int, y: int) -> dict:
    return {"id": step_id, "name": name, "type": step_type, "pool_id": None, "lane_id": None, "x": x, "y": y}


def _failure(flow_id: str, target: str, place: dict | None = None) -> dict:
    return {"id": flow_id, "source": "a", "target": target, "kind": "failure", "label": "unusable", **({"boundary": place} if place else {})}


def _content(host_type: str, flows: list[dict], position: str = "on_edge", name: str = "Review the pictures after landing") -> dict:
    steps = [_step("a", name, host_type, 300, 200)] + [
        _step(target, target, "task", 40 + 160 * n, 500) for n, target in enumerate(sorted({f["target"] for f in flows}))
    ]
    return {"pools": [], "lanes": [], "steps": steps, "flows": flows, "boundary_position": position}


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _text_box(step: dict, name: str) -> tuple[float, float, float, float]:
    """The block of an activity's label as drawn: centred, as wide as its longest line."""
    lines, _ = label_of(step["type"], name, step["width"], step["height"])
    width = max(len(line) for line in lines) * CHAR_WIDTH
    height = len(lines) * LINE_HEIGHT
    return (step["x"] + (step["width"] - width) / 2, step["y"] + (step["height"] - height) / 2, width, height)


_EVERY_EDGE = [
    _failure("1", "t", {"side": "top", "offset": 0}), _failure("2", "r", {"side": "right", "offset": 40}),
    _failure("3", "l", {"side": "left", "offset": 40}), _failure("4", "b"),
]


@pytest.mark.parametrize("position", ["on_edge", "outside"])
@pytest.mark.parametrize("host_type", sorted(t for t in SIZES if t in ("task", "user_task", "sub_process", "call_activity")))
@pytest.mark.parametrize(
    "name", ["Pay", "Review the pictures after landing", "Raise the purchase order with the preferred supplier and record the date"],
)
def test_no_text_of_an_activity_meets_an_event_on_any_edge(host_type, name, position):
    laid = layout(_content(host_type, _EVERY_EDGE, position, name))
    host = next(s for s in laid["steps"] if s["id"] == "a")
    assert len(laid["boundaries"]) == 4
    text = _text_box(host, name)
    for event in laid["boundaries"]:
        assert not _overlap(text, (event["x"], event["y"], event["width"], event["height"])), (event["side"], position)


def test_a_wide_inset_keeps_the_text_inside_the_activity():
    lines, _ = label_of("task", "Raise the purchase order with the preferred supplier", 120, 80)
    assert max(len(line) for line in lines) * CHAR_WIDTH <= 120 - 2 * ACTIVITY_TEXT_INSET


def test_an_event_is_centred_on_the_edge_or_wholly_outside_it():
    for position in ("on_edge", "outside"):
        laid = layout(_content("user_task", _EVERY_EDGE, position))
        host = next(s for s in laid["steps"] if s["id"] == "a")
        for event in laid["boundaries"]:
            cx, cy = event["x"] + _BW / 2, event["y"] + _BH / 2
            edge = {"top": host["y"], "bottom": host["y"] + host["height"], "left": host["x"], "right": host["x"] + host["width"]}[
                event["side"]
            ]
            along = cy if event["side"] in ("top", "bottom") else cx
            shift = 0 if position == "on_edge" else {"top": -1, "left": -1, "bottom": 1, "right": 1}[event["side"]] * _BW / 2
            assert math.isclose(along, edge + shift), (event["side"], position)
            if position == "outside":
                assert not _overlap((host["x"], host["y"], host["width"], host["height"]), (event["x"], event["y"], _BW, _BH))


def test_events_on_one_edge_never_meet_each_other_a_corner_or_the_marker_of_a_sub_process():
    for host_type in ("user_task", "sub_process"):
        for count in (1, 2, 3):
            flows = [_failure(str(n), f"x{n}") for n in range(count)]
            laid = layout(_content(host_type, flows))
            host = next(s for s in laid["steps"] if s["id"] == "a")
            events = sorted(laid["boundaries"], key=lambda e: e["x"])
            for first, second in zip(events, events[1:], strict=False):
                assert first["x"] + first["width"] <= second["x"], (host_type, count)
            for event in events:
                assert event["x"] >= host["x"] + 4 and event["x"] + event["width"] <= host["x"] + host["width"] - 4
            if host_type == "sub_process" and count <= 2:
                marker = (host["x"] + host["width"] / 2 - 7, host["y"] + host["height"] - 17, 14, 14)
                for event in events:
                    assert not _overlap(marker, (event["x"], event["y"], event["width"], event["height"])), count


def test_an_event_on_the_top_edge_keeps_off_the_sign_of_an_activity():
    laid = layout(_content("user_task", [_failure("1", "t", {"side": "top", "offset": 0})]))
    host = next(s for s in laid["steps"] if s["id"] == "a")
    event = laid["boundaries"][0]
    sign = (host["x"] + 6, host["y"] + 6, 16, 16)
    assert not _overlap(sign, (event["x"], event["y"], event["width"], event["height"]))
