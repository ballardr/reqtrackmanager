"""
Module: modules.workflow_capture.tests.test_workflow_capture_drawing_cases

The server draws what the browser draws: BPMN connections, shapes and labels, the layered layout of a workflow's BPMN view
and the layout of its Blueprint view, each checked against a cases file the frontend's stories also run. The backend image
holds only `backend/`, so inside it the files are not there and these tests are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture import layout_bpmn
from app.modules.workflow_capture.blueprint_layout import layout as blueprint_layout
from app.modules.workflow_capture.bpmn_notation import SIZES
from app.modules.workflow_capture.bpmn_routing import route
from app.modules.workflow_capture.bpmn_shapes import (
    error_boundary_svg,
    label_of,
    other_title,
    shape_svg,
    wrap_label,
)

_MODULE = Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture"
_CASES = _MODULE / "bpmnDrawingCases.json"
_LAYOUT_CASES = _MODULE / "bpmnLayoutCases.json"
_BLUEPRINT_CASES = _MODULE / "blueprintDrawingCases.json"

pytestmark = pytest.mark.skipif(not _CASES.is_file(), reason="the repository's frontend files are not visible")

#: The cases name a connection's ends as the browser does.
_ENDS = {
    "sourceGateway": "source_gateway", "targetGateway": "target_gateway", "sourcePool": "source_pool",
    "targetPool": "target_pool", "sourceBoundary": "source_boundary", "boundarySide": "boundary_side",
}


def _cases() -> dict:
    return json.loads(_CASES.read_text())


def test_connections_take_the_shared_paths():
    for case in _cases()["routes"]:
        ends = {_ENDS[name]: value for name, value in case["ends"].items()}
        points = route(tuple(case["a"]), tuple(case["b"]), case["kind"], **ends)
        assert [list(point) for point in points] == case["points"], case["name"]


def test_every_type_is_drawn_as_the_browser_draws_it():
    cases = _cases()["shapes"]
    assert {case["type"] for case in cases} == set(SIZES)
    for case in cases:
        assert shape_svg(case["type"], case["width"], case["height"], case.get("trigger", "none")) == case["svg"], case["type"]


def test_an_error_boundary_event_is_drawn_as_the_browser_draws_it():
    for case in _cases()["errorBoundaries"]:
        assert error_boundary_svg(case["width"], case["height"], case["symbol"]) == case["svg"]


def test_labels_are_wrapped_and_placed_alike():
    cases = _cases()
    for case in cases["wraps"]:
        assert wrap_label(case["text"], case["perLine"], case["lines"]) == case["wrapped"], case["text"]
    for case in cases["labels"]:
        lines, block = label_of(case["type"], case["name"], case["width"], case["height"])
        assert lines == case["lines"], case["type"]
        found = None if block is None else {
            "x": block.x, "y": block.y, "width": block.width, "height": block.height, "align": block.align,
        }
        assert found == case["block"], case["type"]
    for case in cases["otherTitles"]:
        assert other_title(case["tag"], case["name"]) == case["title"]


def test_a_bpmn_view_is_laid_out_as_the_browser_lays_it_out():
    cases = json.loads(_LAYOUT_CASES.read_text())["cases"]
    assert len(cases) >= 10
    for case in cases:
        assert layout_bpmn.layout(case["content"]) == case["layout"], case["name"]


def test_a_service_blueprint_is_laid_out_as_the_browser_lays_it_out():
    for case in json.loads(_BLUEPRINT_CASES.read_text())["cases"]:
        assert blueprint_layout(case["content"], case["markers"]) == case["layout"], case["name"]
