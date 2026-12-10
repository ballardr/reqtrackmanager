"""
Module: modules.workflow_capture.tests.test_workflow_capture_connection_separation

The rules that keep connections apart (`connection_separation`): a side that carries departures and arrivals keeps them on
separate points, connections between one pair of shapes in opposite directions never share a line, `separate` gives every
connection its own point, short jogs are drawn at 45 degrees, and outlines of diamonds and circles are met on the outline.
The rules are also checked over every shared drawing case. Skipped, for the shared cases, where the repository's frontend
files are not visible.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture.blueprint_layout import overlaps
from app.modules.workflow_capture.bpmn_routing import route
from app.modules.workflow_capture.connection_separation import Connection, line_overlaps, separate

_MODULE = Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture"
_BPMN = _MODULE / "bpmnLayoutCases.json"
_BLUEPRINT = _MODULE / "blueprintDrawingCases.json"

A = (100, 100, 120, 80)
B_BELOW = (100, 300, 120, 80)
B_RIGHT = (400, 100, 120, 80)
HUB = (300, 200, 120, 80)


def _connection(name: str, source: str, target: str, boxes: dict, **ends) -> Connection:
    a, b = boxes[source], boxes[target]
    return Connection(name, source, target, route(a, b, "sequence", **ends), a, b, source, target)


def _apart(paths: dict[str, list], routing: str, pairs: list[tuple[str, str, str]]) -> list[str]:
    return line_overlaps([(name, source, target, paths[name]) for name, source, target in pairs], routing)


@pytest.mark.parametrize("routing", ["merge", "separate"])
def test_connections_in_opposite_directions_never_share_a_line(routing):
    for boxes in ({"a": A, "b": B_BELOW}, {"a": A, "b": B_RIGHT}, {"a": A, "b": (300, 300, 120, 80)}, {"a": A, "b": (160, 100, 120, 80)}):
        connections = [_connection("ab", "a", "b", boxes), _connection("ba", "b", "a", boxes)]
        paths = separate(connections, routing)
        assert _apart(paths, routing, [("ab", "a", "b"), ("ba", "b", "a")]) == [], boxes
    # Before the rule, two aligned shapes drew both connections along one line.
    boxes = {"a": A, "b": B_BELOW}
    assert line_overlaps(
        [("ab", "a", "b", route(A, B_BELOW, "sequence")), ("ba", "b", "a", route(B_BELOW, A, "sequence"))],
    ) == ["connection ab shares a stretch of line with connection ba"]
    paths = separate([_connection("ab", "a", "b", boxes), _connection("ba", "b", "a", boxes)], routing)
    # The two ends of one connection line up, so it stays one straight line, and the line travelling down is left of the other.
    assert [len(p) for p in paths.values()] == [2, 2]
    assert paths["ab"][0][0] == paths["ab"][1][0] < paths["ba"][0][0] == paths["ba"][1][0]


def test_a_side_with_departures_and_arrivals_keeps_them_on_separate_points():
    boxes = {"a": A, "b": B_RIGHT, "c": (400, 300, 120, 80)}
    for routing in ("merge", "separate"):
        connections = [_connection("ab", "a", "b", boxes), _connection("ca", "c", "a", boxes)]
        paths = separate(connections, routing)
        starts = {tuple(paths["ab"][0]), tuple(paths["ca"][-1])}
        assert len(starts) == 2


def test_merge_lets_arrivals_share_a_point_and_separate_does_not():
    boxes = {"a": (0, 0, 120, 80), "b": (0, 200, 120, 80), "hub": HUB}
    connections = [_connection("ah", "a", "hub", boxes), _connection("bh", "b", "hub", boxes)]
    merged = separate(connections, "merge")
    assert merged["ah"][-1] == merged["bh"][-1]
    assert _apart(merged, "merge", [("ah", "a", "hub"), ("bh", "b", "hub")]) == []
    apart = separate(connections, "separate")
    assert apart["ah"][-1] != apart["bh"][-1]
    assert _apart(apart, "separate", [("ah", "a", "hub"), ("bh", "b", "hub")]) == []
    # Spread evenly about the middle of the side, in the order the other ends lie.
    middle = HUB[1] + HUB[3] // 2
    assert (apart["ah"][-1][1], apart["bh"][-1][1]) == (middle - 6, middle + 6)


def test_separate_gives_six_arrivals_six_points_and_no_shared_line():
    boxes = {f"s{n}": (0, n * 110, 120, 80) for n in range(6)} | {"hub": (300, 220, 120, 80)}
    connections = [_connection(f"c{n}", f"s{n}", "hub", boxes) for n in range(6)]
    paths = separate(connections, "separate")
    assert len({tuple(p[-1]) for p in paths.values()}) == 6
    assert _apart(paths, "separate", [(f"c{n}", f"s{n}", "hub") for n in range(6)]) == []


def test_a_short_jog_made_by_a_move_is_drawn_at_45_degrees_and_a_long_one_at_right_angles():
    boxes = {"a": (0, 0, 120, 80), "b": (0, 200, 120, 80), "hub": HUB}
    connections = [_connection("ah", "a", "hub", boxes), _connection("bh", "b", "hub", boxes), _connection("hp", "hub", "b", boxes)]
    for path in separate(connections, "separate").values():
        for (ax, ay), (bx, by) in zip(path, path[1:], strict=False):
            assert ax == bx or ay == by or abs(bx - ax) == abs(by - ay)
    straight = {"a": (0, 0, 120, 80), "b": (300, 0, 120, 80), "c": (300, 100, 120, 80)}
    paths = separate([_connection("ab", "a", "b", straight), _connection("ac", "a", "c", straight)], "separate")
    assert paths["ab"] == [(120, 34), (207, 34), (213, 40), (300, 40)]
    assert paths["ac"] == [(120, 46), (210, 46), (210, 140), (300, 140)]
    # A jog of more than 24 stays at right angles.
    tall = {"a": (0, 0, 120, 80), "b": (300, 300, 120, 80), "c": (300, 0, 120, 80)}
    paths = separate([_connection("ab", "a", "b", tall), _connection("ac", "a", "c", tall)], "separate")
    assert paths["ab"] == [(120, 46), (210, 46), (210, 340), (300, 340)]


def test_an_end_on_a_diamond_or_circle_meets_its_outline():
    diamond, event = (300, 200, 50, 50), (300, 200, 36, 36)
    for box, outline in ((diamond, "diamond"), (event, "circle")):
        boxes = {"a": (0, 0, 120, 80), "b": (0, 200, 120, 80), "x": box}
        connections = [
            Connection(
                name, name[0], "x", route(boxes[name[0]], box, "sequence"), boxes[name[0]], box, name[0], "x",
                destination_outline=outline,
            ) for name in ("a", "b")
        ]
        paths = separate(connections, "separate")
        for name, path in paths.items():
            tip = path[-1]
            assert tip[0] > box[0], (outline, name, "the end is drawn inside the box, on the outline")


def test_a_fixed_connection_and_a_self_connection_are_left_as_routed():
    boxes = {"a": A, "b": B_RIGHT}
    fixed = Connection("f", "a", "b", [(220, 140), (400, 140)], A, B_RIGHT, "a", "b", fixed=True)
    loop = Connection("l", "a", "a", route(A, A, "sequence"), A, A, "a", "a")
    other = _connection("ab", "a", "b", boxes)
    paths = separate([fixed, loop, other], "separate")
    assert paths["f"] == [(220, 140), (400, 140)] and paths["l"] == list(loop.points)


def test_the_same_input_gives_the_same_paths():
    boxes = {"a": A, "b": B_BELOW, "c": B_RIGHT}
    connections = [_connection("ab", "a", "b", boxes), _connection("ba", "b", "a", boxes), _connection("ac", "a", "c", boxes)]
    assert separate(connections, "separate") == separate(connections, "separate")


def _blueprint_overlaps(case: dict) -> list[str]:
    return overlaps(case["layout"], case["content"].get("connection_routing", "merge"))


@pytest.mark.skipif(not _BPMN.is_file(), reason="the repository's frontend files are not visible")
def test_no_shared_bpmn_case_has_two_connections_along_one_line():
    cases = json.loads(_BPMN.read_text())["cases"]
    assert len(cases) >= 20
    for case in cases:
        routing = case["content"].get("connection_routing", "merge")
        flows = case["layout"]["flows"]
        found = line_overlaps([(f["id"], f["source"], f["target"], f["points"]) for f in flows], routing)
        assert found == [], case["name"]
        # An arrow head lies along a straight last stretch.
        assert all(f["points"][-1][0] == f["points"][-2][0] or f["points"][-1][1] == f["points"][-2][1] for f in flows), case["name"]


@pytest.mark.skipif(not _BLUEPRINT.is_file(), reason="the repository's frontend files are not visible")
def test_no_shared_blueprint_case_has_two_connections_along_one_line_or_a_text_over_one():
    for case in json.loads(_BLUEPRINT.read_text())["cases"]:
        assert _blueprint_overlaps(case) == [], case["name"]


@pytest.mark.skipif(not _BPMN.is_file(), reason="the repository's frontend files are not visible")
def test_no_point_of_a_shared_case_is_both_an_arrival_and_a_departure_unless_it_is_a_merge():
    for case in json.loads(_BPMN.read_text())["cases"]:
        flows = case["layout"]["flows"]
        starts = {tuple(f["points"][0]) for f in flows}
        ends = {tuple(f["points"][-1]) for f in flows}
        assert starts.isdisjoint(ends), case["name"]


def _pair(b: tuple[int, int, int, int], extra: list[Connection] | None = None) -> dict[str, list]:
    """The paths of a connection and its return, both routed along the left and right sides, with `extra` beside them."""
    a = (0, 0, 100, 40)
    y = b[1] + b[3] // 2
    forward = Connection("ab", "a", "b", [(100, 20), (110, 20), (110, y), (b[0], y)], a, b, "a", "b")
    back = Connection("ba", "b", "a", [(b[0], y), (110, y), (110, 20), (100, 20)], b, a, "b", "a")
    return separate([forward, back, *(extra or [])], "merge")


def test_a_return_connection_leaves_and_arrives_on_sides_the_first_one_does_not_use():
    paths = _pair((120, 200, 100, 40))
    assert paths["ba"][0] == (170, 200) and paths["ba"][-1] == (50, 40)
    assert paths["ab"][0][0] == 100 and paths["ab"][-1][0] == 120
    assert _apart(paths, "merge", [("ab", "a", "b"), ("ba", "b", "a")]) == []


def test_a_return_connection_stays_on_the_same_sides_without_room_or_with_a_shape_in_the_way():
    near = _pair((120, 50, 100, 40))
    assert near["ba"][0][0] == 120 and near["ba"][-1][0] == 100
    blocker = Connection("cd", "c", "d", [(0, 80), (0, 90)], (40, 80, 100, 100), (40, 190, 10, 10), "c", "d")
    blocked = _pair((120, 200, 100, 40), [blocker])
    assert blocked["ba"][0][0] == 120 and blocked["ba"][-1][0] == 100
