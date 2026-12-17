"""
Module: modules.workflow_capture.tests.test_workflow_capture_layout

The rules of the BPMN layout and of the drawing built from it, on small hand-made levels: layering, stacking, bands,
saved positions, failure events, equal bytes for equal content, and text that cannot become markup.
"""

from __future__ import annotations

from typing import Any

from app.modules.workflow_capture import layout_bpmn
from app.modules.workflow_capture.blueprint_layout import layout as blueprint_layout
from app.modules.workflow_capture.blueprint_svg import render_blueprint
from app.modules.workflow_capture.bpmn_svg import render_drawing


def _step(step_id: str, name: str = "", step_type: str = "task", pool=None, lane=None, x=None, y=None, **extra) -> dict:
    return {"id": step_id, "name": name or step_id, "type": step_type, "pool_id": pool, "lane_id": lane, "x": x, "y": y, **extra}


def _flow(flow_id: str, source: str, target: str, kind: str = "sequence", label: str = "") -> dict:
    return {"id": flow_id, "source": source, "target": target, "kind": kind, "label": label}


def _level(steps: list[dict], flows: list[dict], pools=(), lanes=()) -> dict:
    return {"pools": list(pools), "lanes": list(lanes), "steps": steps, "flows": flows}


def _at(drawn: dict) -> dict[str, tuple[int, int]]:
    return {s["id"]: (s["x"], s["y"]) for s in drawn["steps"]}


def test_steps_are_layered_by_the_longest_path_and_branches_are_stacked():
    drawn = layout_bpmn.layout(_level(
        [_step("a"), _step("b"), _step("c"), _step("d")],
        [_flow("1", "a", "b"), _flow("2", "a", "c"), _flow("3", "b", "d"), _flow("4", "c", "d"), _flow("5", "a", "d")],
    ))
    at = _at(drawn)
    assert at["a"][0] < at["b"][0] == at["c"][0] < at["d"][0]
    assert at["b"][1] < at["c"][1]


def test_a_cycle_is_cut_where_it_closes_and_a_self_connection_is_ignored_for_layers():
    drawn = layout_bpmn.layout(_level(
        [_step("a"), _step("b"), _step("c")],
        [_flow("1", "a", "b"), _flow("2", "b", "c"), _flow("3", "c", "a"), _flow("4", "b", "b")],
    ))
    at = _at(drawn)
    assert at["a"][0] < at["b"][0] < at["c"][0]
    assert {f["id"] for f in drawn["flows"]} == {"1", "2", "3", "4"}


def test_a_step_in_a_lane_sits_inside_the_lane_band_inside_its_pool():
    pools = [{"id": "p", "name": "Shop"}]
    lanes = [{"id": "l1", "name": "Sales", "pool_id": "p"}, {"id": "l2", "name": "Stock", "pool_id": "p"}]
    drawn = layout_bpmn.layout(_level(
        [_step("a", pool="p", lane="l1"), _step("b", pool="p", lane="l2")], [_flow("1", "a", "b")], pools, lanes,
    ))
    pool = drawn["pools"][0]
    bands = {lane["id"]: lane for lane in drawn["lanes"]}
    for step in drawn["steps"]:
        lane = bands["l1" if step["id"] == "a" else "l2"]
        assert lane["y"] <= step["y"] and step["y"] + step["height"] <= lane["y"] + lane["height"]
        assert pool["y"] <= step["y"] and step["x"] + step["width"] <= pool["x"] + pool["width"]
    assert bands["l1"]["y"] + bands["l1"]["height"] == bands["l2"]["y"]


def test_pools_have_one_width_and_their_layers_line_up():
    pools = [{"id": "p1", "name": "One"}, {"id": "p2", "name": "Two"}]
    lanes = [{"id": "l", "name": "Lane", "pool_id": "p2"}]
    drawn = layout_bpmn.layout(_level(
        [_step("a", pool="p1"), _step("b", pool="p2", lane="l")], [_flow("1", "a", "b", "message")], pools, lanes,
    ))
    assert len({p["width"] for p in drawn["pools"]}) == 1
    assert _at(drawn)["a"][0] == _at(drawn)["b"][0]


def test_a_saved_position_is_used_as_given_in_the_coordinates_of_the_pool_and_nothing_else_moves():
    plain = layout_bpmn.layout(_level([_step("a"), _step("b"), _step("c")], [_flow("1", "a", "b"), _flow("2", "b", "c")]))
    moved = layout_bpmn.layout(_level(
        [_step("a"), _step("b", x=400, y=250), _step("c")], [_flow("1", "a", "b"), _flow("2", "b", "c")],
    ))
    assert _at(moved)["b"] == (400, 250)
    assert _at(moved)["a"] == _at(plain)["a"]
    pools = [{"id": "p", "name": "Second"}, ]
    inside = layout_bpmn.layout(_level([_step("a", pool="p", x=300, y=40)], [], pools))
    assert _at(inside)["a"] == (300, inside["pools"][0]["y"] + 40)


def test_a_pool_grows_to_hold_a_saved_position_so_a_connection_always_meets_a_shape_inside_it():
    pools = [{"id": "p", "name": "Shop"}, {"id": "q", "name": "Supplier"}]
    drawn = layout_bpmn.layout(_level(
        [_step("a", pool="p", x=-50, y=-30), _step("b", pool="p", x=900, y=500), _step("c", pool="q")], [_flow("1", "a", "b")], pools,
    ))
    first, second = drawn["pools"]
    boxes = {s["id"]: s for s in drawn["steps"]}
    assert (boxes["a"]["x"], boxes["a"]["y"]) == (layout_bpmn.POOL_STRIP, first["y"])
    assert (boxes["b"]["x"], boxes["b"]["y"]) == (900, first["y"] + 500)
    assert first["width"] == second["width"] >= boxes["b"]["x"] + boxes["b"]["width"]
    assert first["height"] >= 500 + boxes["b"]["height"]
    assert second["y"] >= first["y"] + first["height"]
    end = drawn["flows"][0]["points"][-1]
    assert boxes["b"]["x"] <= end[0] <= boxes["b"]["x"] + boxes["b"]["width"]
    assert first["y"] <= end[1] <= first["y"] + first["height"]


def test_each_failure_connection_leaves_its_own_boundary_event_on_the_bottom_edge_of_the_activity():
    drawn = layout_bpmn.layout(_level(
        [_step("a"), _step("b"), _step("c")], [_flow("1", "a", "b", "failure"), _flow("2", "a", "c", "failure")],
    ))
    assert [b["flow_id"] for b in drawn["boundaries"]] == ["1", "2"]
    task = next(s for s in drawn["steps"] if s["id"] == "a")
    centres = [b["x"] + b["width"] // 2 for b in drawn["boundaries"]]
    assert centres == sorted(set(centres)) and task["x"] < centres[0] < centres[1] < task["x"] + task["width"]
    assert all(b["y"] + b["height"] // 2 == task["y"] + task["height"] for b in drawn["boundaries"])


def test_a_note_takes_the_layer_of_the_step_it_is_joined_to():
    drawn = layout_bpmn.layout(_level(
        [_step("a"), _step("b"), _step("n", step_type="annotation")], [_flow("1", "a", "b"), _flow("2", "n", "b", "association")],
    ))
    boxes = {s["id"]: s for s in drawn["steps"]}
    note, step = boxes["n"], boxes["b"]
    assert note["x"] + note["width"] // 2 == step["x"] + step["width"] // 2 or note["x"] <= step["x"] + step["width"]


def test_a_wider_step_pushes_the_layers_after_it_along():
    narrow = layout_bpmn.layout(_level([_step("a"), _step("b")], [_flow("1", "a", "b")]))
    wide = layout_bpmn.layout(_level([_step("a", width=400, height=100), _step("b")], [_flow("1", "a", "b")]))
    assert _at(wide)["b"][0] > _at(narrow)["b"][0]
    first = next(s for s in wide["steps"] if s["id"] == "a")
    assert first["x"] + first["width"] < _at(wide)["b"][0]


def test_the_same_level_is_drawn_to_the_same_bytes_and_words_cannot_become_markup():
    steps = [_step("a", 'Pay <b onload="x">& "go"</b>'), _step("b", "Ship\x00ping")]
    flows = [_flow("1", "a", "b", label="<script>alert(1)</script>")]
    first = render_drawing(layout_bpmn.layout(_level(steps, flows)))
    assert first == render_drawing(layout_bpmn.layout(_level(steps, flows)))
    assert "<script" not in first and "<b " not in first and "\x00" not in first
    assert "&lt;" in first and first.startswith("<svg")


def test_a_blueprint_draws_the_lines_of_its_areas_with_their_own_words_and_a_step_with_no_lane_in_the_implicit_lane_first():
    content = {
        "areas": [
            {"id": "a1", "name": "Front", "line_above": False, "line_label": ""},
            {"id": "a2", "name": "Back", "line_above": True, "line_label": "Line of visibility <1>"},
        ],
        "lanes": [{"id": "l2", "name": "Back lane", "area_id": "a2"}, {"id": "l1", "name": "Front lane", "area_id": "a1"}],
        "stages": [{"id": "s", "name": "One"}],
        "steps": [
            {"id": "x", "name": "Greet", "lane_id": "l1", "stage_id": "s", "children": 2},
            {"id": "y", "name": "Lost", "lane_id": None, "stage_id": "s", "children": 0},
        ],
        "flows": [],
    }
    drawn = blueprint_layout(content, {})
    assert [line["name"] for line in drawn["lines"]] == ["Line of visibility <1>"]
    assert [(lane["id"], lane["implicit"]) for lane in drawn["lanes"]] == [("implicit-lane", True), ("l1", False), ("l2", False)]
    front = drawn["lanes"][1]
    assert drawn["lines"][0]["y"] > front["y"] + front["height"] - 1
    assert [(stage["id"], stage["implicit"]) for stage in drawn["stages"]] == [("s", False)]
    assert [step["id"] for step in drawn["steps"]] == ["y", "x"]
    assert drawn["steps"][1]["marker_lines"] == ["2 child steps"]
    assert drawn["lines"][0]["y"] < drawn["lanes"][-1]["y"] + drawn["lanes"][-1]["height"]
    svg = render_blueprint(content, {})
    assert "Line of visibility &lt;1&gt;" in svg
    assert "No lane</text>" in svg and 'font-style="italic"' in svg and "not on the grid" not in svg


def test_a_blueprint_draws_the_implicit_stage_before_the_named_stages_in_their_stored_order():
    content: dict[str, Any] = {
        "areas": [], "lanes": [{"id": "l1", "name": "Front lane", "area_id": None}],
        "stages": [{"id": "s2", "name": "Second"}, {"id": "s1", "name": "First"}],
        "steps": [
            {"id": "a", "name": "Placed", "lane_id": "l1", "stage_id": "s1", "children": 0},
            {"id": "b", "name": "Unplaced", "lane_id": "l1", "stage_id": None, "children": 0},
        ],
        "flows": [],
    }
    drawn = blueprint_layout(content, {})
    assert [(stage["id"], stage["implicit"]) for stage in drawn["stages"]] == [("implicit-stage", True), ("s2", False), ("s1", False)]
    xs = [stage["x"] for stage in drawn["stages"]]
    assert xs == sorted(xs) and len(set(xs)) == 3
    by_id = {step["id"]: step for step in drawn["steps"]}
    assert by_id["b"]["x"] < by_id["a"]["x"]
    without = blueprint_layout({**content, "steps": content["steps"][:1]}, {})
    assert [stage["id"] for stage in without["stages"]] == ["s2", "s1"]
