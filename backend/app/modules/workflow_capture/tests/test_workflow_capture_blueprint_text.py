"""
Module: modules.workflow_capture.tests.test_workflow_capture_blueprint_text

The text of a service blueprint: where the names of its lines are written (`line_names`), the room a corridor keeps for the
words of a connection, where those words are placed, and the rule that no text meets another text, a step or a line.
Each rule is checked on small hand-made content and on every shared drawing case. Skipped, for the shared cases, where the
repository's frontend files are not visible.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture import blueprint_layout as grid
from app.modules.workflow_capture.blueprint_layout import layout, overlaps, text_width
from app.modules.workflow_capture.blueprint_svg import render_blueprint
from app.modules.workflow_capture.enums import LINE_NAMES_LABEL, LineNames

_MODULE = Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture"
_CASES = _MODULE / "blueprintDrawingCases.json"


def _content(flows: list[dict] | None = None, line_names: str | None = None, steps: list[dict] | None = None,
             stages: int = 3, name: str = "Line of visibility") -> dict:
    """Two lanes (the second below a named line), `stages` stages and, by default, one step in each stage of the first lane."""
    content = {
        "areas": [
            {"id": "a1", "name": "Front", "line_above": False, "line_label": ""},
            {"id": "a2", "name": "Back", "line_above": True, "line_label": name},
        ],
        "lanes": [{"id": "l1", "name": "Customer", "area_id": "a1"}, {"id": "l2", "name": "Staff", "area_id": "a2"}],
        "stages": [{"id": f"s{n}", "name": f"Stage {n}"} for n in range(1, stages + 1)],
        "steps": steps if steps is not None else [
            {"id": f"x{n}", "name": f"Step {n}", "lane_id": "l1", "stage_id": f"s{n}", "children": 0}
            for n in range(1, stages + 1)
        ],
        "flows": flows or [],
    }
    if line_names is not None:
        content["line_names"] = line_names
    return content


def _flow(flow_id: str, source: str, target: str, label: str = "", kind: str = "sequence") -> dict:
    return {"id": flow_id, "source_step_id": source, "target_step_id": target, "flow_kind": kind, "label": label}


def _box(drawn: dict, flow_id: str) -> dict:
    return next(f for f in drawn["flows"] if f["id"] == flow_id)["label_box"]


def test_line_names_are_written_in_the_header_column_by_default():
    drawn = layout(_content(), {})
    line = drawn["lines"][0]
    assert line["lines"] == ["Line of visibility"] and line["anchor"] == "start" and line["x"] == grid.LINE_NAME_INSET
    box = line["box"]
    assert box["x"] == grid.LINE_NAME_INSET and box["x"] + box["width"] < grid.HEADER_WIDTH
    assert box["y"] + box["height"] < line["y"] < box["y"] + box["height"] + 6
    assert overlaps(drawn) == []


def test_line_names_at_the_right_edge_end_at_the_edge_and_hidden_ones_are_not_drawn():
    right = layout(_content(line_names="right"), {})
    line = right["lines"][0]
    assert line["anchor"] == "end" and line["x"] == right["width"] - 4
    assert line["box"]["x"] + line["box"]["width"] == right["width"] - 4
    hidden = layout(_content(line_names="hidden"), {})
    assert hidden["lines"][0]["lines"] == [] and hidden["lines"][0]["box"] is None
    assert "Line of visibility" in render_blueprint(_content(line_names="right"), {})
    assert "Line of visibility" in render_blueprint(_content(), {})
    assert "Line of visibility" not in render_blueprint(_content(line_names="hidden"), {})


def test_the_band_of_a_line_grows_with_the_lines_of_its_name_and_a_long_name_ends_with_an_ellipsis():
    one = layout(_content(), {})
    two = layout(_content(name="Line of internal interaction between teams"), {})
    hidden = layout(_content(line_names="hidden"), {})
    assert two["lines"][0]["lines"] == ["Line of internal interaction", "between teams"]
    assert two["height"] - one["height"] == grid.LINE_NAME_STEP
    long = layout(_content(name="word " * 40), {})
    assert len(long["lines"][0]["lines"]) == 2 and long["lines"][0]["lines"][1].endswith("…")
    assert long["lines"][0]["box"]["x"] + long["lines"][0]["box"]["width"] < grid.HEADER_WIDTH
    assert hidden["height"] <= one["height"]
    for drawn in (one, two, long, hidden):
        assert overlaps(drawn) == []


def test_every_line_name_mode_has_a_label_and_a_value():
    assert {mode.value for mode in LineNames} == set(grid.LINE_NAMES) == set(LINE_NAMES_LABEL)


def test_a_corridor_grows_to_the_words_of_the_connections_that_use_it():
    plain = layout(_content([_flow("1", "x1", "x2")]), {})
    worded = layout(_content([_flow("1", "x1", "x2", "Yes, within the agreed time")]), {})
    words = worded["flows"][0]["label"]
    needed = max(text_width(line, grid.LABEL_SIZE) for line in words) + grid.ROOM_PAD
    assert [s["width"] for s in plain["stages"]] == [grid.CELL_WIDTH] * 3
    assert [s["width"] for s in worded["stages"]] == [grid.CELL_WIDTH + needed, grid.CELL_WIDTH, grid.CELL_WIDTH]
    assert worded["stages"][1]["x"] == plain["stages"][1]["x"] + needed
    assert worded["width"] == plain["width"] + needed


def test_a_connection_that_goes_back_uses_the_corridor_of_the_stage_before_and_puts_its_words_left_of_the_line():
    steps = [
        {"id": "a", "name": "First", "lane_id": "l1", "stage_id": "s1", "children": 0},
        {"id": "c", "name": "Third", "lane_id": "l2", "stage_id": "s3", "children": 0},
    ]
    drawn = layout(_content([_flow("1", "c", "a", "Needs another visit")], steps=steps), {})
    words = drawn["flows"][0]
    needed = text_width("Needs another visit", grid.LABEL_SIZE) + grid.ROOM_PAD
    assert [s["width"] for s in drawn["stages"]] == [grid.CELL_WIDTH, grid.CELL_WIDTH + needed, grid.CELL_WIDTH]
    gutter = words["points"][1][0]
    assert words["label_anchor"] == "end" and words["label_box"]["x"] + words["label_box"]["width"] < gutter
    assert overlaps(drawn) == []


def test_words_on_a_connection_between_stacked_steps_run_beside_the_column_not_between_them():
    steps = [
        {"id": "a", "name": "First", "lane_id": "l1", "stage_id": "s1", "children": 0},
        {"id": "b", "name": "Second", "lane_id": "l1", "stage_id": "s1", "children": 0},
    ]
    straight = layout(_content([_flow("1", "a", "b")], steps=steps, stages=1), {})
    worded = layout(_content([_flow("1", "a", "b", "approved")], steps=steps, stages=1), {})
    assert len(straight["flows"][0]["points"]) == 2 and len(worded["flows"][0]["points"]) == 4
    assert overlaps(worded) == []
    assert worded["flows"][0]["label_box"]["x"] > worded["flows"][0]["points"][1][0]


def test_the_failure_connection_of_the_demo_workflow_keeps_its_words_off_the_line_and_the_steps():
    steps = [
        {"id": "1", "name": "Request the inspection", "lane_id": "l1", "stage_id": "s1", "children": 0},
        {"id": "2", "name": "Fly the pattern", "lane_id": "l1", "stage_id": "s2", "children": 0},
        {"id": "3", "name": "Transfer the pictures from the memory card", "lane_id": "l1", "stage_id": "s2", "children": 0},
        {"id": "4", "name": "Review the pictures", "lane_id": "l2", "stage_id": "s3", "children": 2},
    ]
    flows = [_flow("a", "1", "2"), _flow("b", "2", "3"), _flow("c", "3", "4"), _flow("f", "4", "2", "Pictures unusable", "failure")]
    drawn = layout(_content(flows, steps=steps), {"3": ["PAI-001", "Fail point"]})
    assert overlaps(drawn) == []
    box = _box(drawn, "f")
    old_centre = next(f for f in drawn["flows"] if f["id"] == "f")["points"][1][0]
    assert not box["x"] <= old_centre <= box["x"] + box["width"], "the words are not drawn across the line"


def test_the_rule_reports_words_over_a_step_a_line_a_rule_and_other_words():
    drawn = layout(_content([_flow("1", "x1", "x2", "Yes"), _flow("2", "x2", "x3", "No")]), {})
    assert overlaps(drawn) == []
    step = drawn["steps"][0]
    on_step = json.loads(json.dumps(drawn))
    on_step["flows"][0]["label_box"] = {"x": step["x"] + 5, "y": step["y"] + 5, "width": 30, "height": 12}
    assert any("meets step x1" in found for found in overlaps(on_step))
    on_line = json.loads(json.dumps(drawn))
    y = on_line["lines"][0]["y"]
    on_line["flows"][0]["label_box"] = {"x": 300, "y": y - 6, "width": 30, "height": 12}
    assert any("meets line" in found for found in overlaps(on_line))
    on_rule = json.loads(json.dumps(drawn))
    lane = on_rule["lanes"][0]
    on_rule["flows"][0]["label_box"] = {"x": 300, "y": lane["y"] + lane["height"] - 6, "width": 30, "height": 12}
    assert any("meets rule" in found for found in overlaps(on_rule))
    on_words = json.loads(json.dumps(drawn))
    on_words["flows"][1]["label_box"] = dict(on_words["flows"][0]["label_box"])
    assert any("meets words of connection" in found for found in overlaps(on_words))


def test_a_name_at_the_right_edge_is_reported_where_a_connection_passes_through_it_and_the_header_column_is_not():
    steps = [
        {"id": "a", "name": "First", "lane_id": "l1", "stage_id": "s1", "children": 0},
        {"id": "c", "name": "Third", "lane_id": "l2", "stage_id": "s1", "children": 0},
    ]
    flows = [_flow("1", "a", "c", kind="message")]
    right = layout(_content(flows, steps=steps, stages=1, line_names="right"), {})
    assert "name of line Line of visibility meets connection 1" in overlaps(right)
    for mode in ("header", "hidden"):
        assert overlaps(layout(_content(flows, steps=steps, stages=1, line_names=mode), {})) == []


def test_text_width_is_a_whole_number_estimated_at_half_an_em_and_a_bit():
    assert text_width("", 10) == 1
    assert text_width("Pictures unusable", 10) == 94
    assert text_width("x" * 20, 9) == 100


def test_the_words_of_a_connection_cannot_become_markup_and_equal_content_gives_equal_bytes():
    content = _content([_flow("1", "x1", "x2", "<script>alert(1)</script> & \"go\"")])
    first = render_blueprint(content, {})
    assert first == render_blueprint(content, {})
    assert "<script" not in first and "&lt;script&gt;" in first


@pytest.mark.skipif(not _CASES.is_file(), reason="the repository's frontend files are not visible")
def test_no_text_of_a_shared_case_meets_another_text_a_step_or_a_line():
    cases = json.loads(_CASES.read_text())["cases"]
    assert len(cases) >= 10
    for case in cases:
        assert overlaps(case["layout"]) == [], case["name"]
    modes = {case["content"].get("line_names", "header") for case in cases}
    assert modes == set(grid.LINE_NAMES)
