"""
Module: modules.workflow_capture.tests.test_workflow_capture_outline

The outline resolution: what a step's unset pool, lane, area and stage inherit, which connections the outline implies,
how steps group into processes, and which steps are activities. The resolution cases are the file the browser's own
tests also run, so the server and the browser read an outline the same way. The backend image holds only `backend/`, so
inside it the file is not there and those cases are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture import outline
from app.modules.workflow_capture.outline import FlowIn, LaneIn, StepIn

_CASES = (
    Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture" / "outlineCases.json"
)


def _read(case: dict) -> outline.Resolved:
    return outline.resolve(
        [StepIn(**s) for s in case["steps"]], [LaneIn(**lane) for lane in case["lanes"]],
        [FlowIn(**f) for f in case["flows"]],
    )


@pytest.mark.skipif(not _CASES.is_file(), reason="the repository's frontend files are not visible")
def test_the_shared_outline_cases_resolve_as_the_browser_resolves_them():
    for case in json.loads(_CASES.read_text())["resolve"]:
        resolved = _read(case)
        assert resolved.order == case["order"], case["name"]
        assert resolved.numbers == case["numbers"], case["name"]
        assert outline.implied_pairs(resolved) == [tuple(p) for p in case["implied"]], case["name"]
        assert resolved.event_looks == case["event_looks"], case["name"]
        for step_id, (pool, lane, area, stage) in case["effective"].items():
            found = resolved.effective[step_id]
            assert (found.pool_id, found.lane_id, found.area_id, found.stage_id) == (pool, lane, area, stage), (
                case["name"], step_id,
            )


def test_a_number_is_the_place_in_the_outline_and_follows_a_step_that_moves():
    before = outline.resolve(_steps(("a", None, "task"), ("b", None, "task"), ("c", "a", "task")), [], [])
    assert before.numbers == {"a": "1", "c": "1.1", "b": "2"}
    after = outline.resolve(_steps(("a", None, "task"), ("c", None, "task"), ("b", "c", "task")), [], [])
    assert after.numbers == {"a": "1", "c": "2", "b": "2.1"}


def _steps(*steps: tuple) -> list[StepIn]:
    """`(id, parent, type)` or `(id, parent, type, place)` as steps, positioned in the order given."""
    counts: dict[str | None, int] = {}
    made = []
    for step_id, parent, step_type, *place in steps:
        index = counts.get(parent, 0)
        counts[parent] = index + 1
        made.append(StepIn(step_id, parent, index, step_type, place[0] if place else None))
    return made


def test_a_process_is_the_steps_of_one_parent_in_one_pool():
    lanes = [LaneIn("p1", "pool"), LaneIn("p2", "pool")]
    resolved = outline.resolve(
        _steps(
            ("a", None, "event", "p1"), ("b", None, "task"), ("c", None, "task", "p2"), ("d", "b", "task"),
            ("e", "b", "event"),
        ),
        lanes, [],
    )
    found = {(p.parent_id, p.pool_id, p.step_ids) for p in resolved.processes}
    assert found == {(None, "p1", ("a", "b")), (None, "p2", ("c",)), ("b", "p1", ("d", "e"))}
    assert resolved.containers == frozenset({"b"})


def test_a_step_with_children_or_a_call_is_an_activity_and_events_and_gateways_are_not():
    assert outline.activity("task", calls=False, has_children=False)
    assert outline.activity("transaction", calls=False, has_children=False)
    assert outline.activity("task", calls=True, has_children=False)
    assert outline.activity("exclusive_gateway", calls=False, has_children=True)
    assert not outline.activity("event", calls=False, has_children=False)
    assert not outline.activity("exclusive_gateway", calls=False, has_children=False)
    assert not outline.activity("annotation", calls=False, has_children=False)


def test_the_derived_type_names_what_the_outline_makes_of_a_step():
    assert outline.derived_type("task", calls=True, has_children=False) == "call_activity"
    assert outline.derived_type("task", calls=False, has_children=True) == "sub_process"
    assert outline.derived_type("user_task", calls=False, has_children=False) == "user_task"
    assert outline.derived_type("transaction", calls=False, has_children=True) == "transaction"


def test_an_event_is_drawn_as_the_start_intermediate_or_end_event_its_connections_make_it():
    assert outline.derived_type("event", event_look="start") == "start_event"
    assert outline.derived_type("event", event_look="end") == "end_event"
    assert outline.derived_type("event", event_look="intermediate") == "intermediate_event"
    assert outline.derived_type("event") == "intermediate_event"
    assert outline.derived_type("event", calls=True, has_children=True, event_look="end") == "end_event"


def test_a_role_only_removes_the_implied_connection_on_its_own_side():
    steps = [
        StepIn("a", None, 0, "task"), StepIn("e", None, 1, "event", flow_role="end"), StepIn("s", None, 2, "event", flow_role="start"),
        StepIn("b", None, 3, "task"),
    ]
    resolved = outline.resolve(steps, [], [])
    assert outline.implied_pairs(resolved) == [("a", "e", "sequence"), ("s", "b", "sequence")]
    assert resolved.event_looks == {"e": "end", "s": "start"}


def test_a_role_on_a_step_that_is_not_an_event_changes_nothing():
    steps = [StepIn("a", None, 0, "task", flow_role="end"), StepIn("b", None, 1, "task", flow_role="start")]
    resolved = outline.resolve(steps, [], [])
    assert outline.implied_pairs(resolved) == [("a", "b", "sequence")]
    assert resolved.event_looks == {}
