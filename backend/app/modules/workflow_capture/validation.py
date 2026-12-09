"""
Module: modules.workflow_capture.validation

The flow check: whether a workflow's content says what happens at every step, including when an activity fails.

Responsibilities:
- `check`: the problems of a workflow's content (`versions.content_of`), the one list behind the Check workflow action,
  the gate on submitting and activating, and an import.
- `problems_of` and `require_valid`: the same with the diagram rule the workflow's owner has chosen.

Design decisions:
- `check` is a pure function of the content and of what is passed about its calls, so the live rows and a version still
  being served are checked the same way, and a written, drawn or converted diagram share the rules.
- An error blocks submitting and activating; a warning never blocks. Editing is never blocked.
- An activity (every task, call activity and sub-process) needs a failure path, unless the workflow has a default
  failure mode.
- A written diagram with no sequence connection is read in the order of its outline, so it needs no start, end or
  connections; its activities still need failure paths. With one sequence connection the full rules apply.
- A diagram with two or more pools holds one process in each pool, and each process has its own start and end. A pool
  with no step is a participant shown from outside and is not checked.
- Annotations and data objects take no part in the flow.
- A service blueprint is not a process: it asks only that every step has its place on the grid, a lane and a stage.
- A BPMN diagram also follows paths its rows do not hold (a timer or message boundary event, a link event), and an event
  sub-process or compensation activity stands alone; these are read from the document.
- A call activity that names no diagram is a warning; a call that cannot be followed is an error. A diagram that is not
  the primary one and is called needs no start event.
- A message names records by their name only and never repeats a description.

Dependencies: `bpmn_xml`, `calls`, `settings`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.modules.workflow_capture import calls, settings
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.bpmn_xml import ACTIVITIES, BpmnDocument, BpmnError
from app.modules.workflow_capture.enums import ContentRule, DiagramKind, FlowKind, LaneKind, StepType
from app.modules.workflow_capture.errors import WorkflowInvalid

Severity = Literal["error", "warning"]

_OUTSIDE_THE_FLOW = frozenset({StepType.ANNOTATION.value, StepType.DATA_OBJECT.value})
_BRANCHING = frozenset({StepType.EXCLUSIVE_GATEWAY.value, StepType.INCLUSIVE_GATEWAY.value})
#: The connections along which a step is reached.
_REACHING = frozenset({FlowKind.SEQUENCE.value, FlowKind.MESSAGE.value, FlowKind.FAILURE.value})


@dataclass(frozen=True)
class Problem:
    """One thing the check found.

    Attributes:
        severity: `error` blocks submitting and activating; `warning` does not.
        code: A stable name of the rule.
        message: What is wrong, for a person.
        diagram_id: The diagram it is about, or `None` for the workflow.
        step_id / step_code: The step it is about, or `None`.
    """

    severity: Severity
    code: str
    message: str
    diagram_id: str | None = None
    step_id: str | None = None
    step_code: str | None = None


def _about(step: Mapping[str, Any], diagram: Mapping[str, Any], code: str, text: str, severity: Severity = "error") -> Problem:
    """A problem of one step."""
    return Problem(severity, code, f'"{step["name"]}" {text}', diagram["id"], step["id"], step["code"])


def _implicit(diagram: Mapping[str, Any]) -> tuple[list[tuple[str, str]], set[str], set[str]]:
    """`(followed pairs, steps that leave without a connection, steps that stand alone)` of a BPMN diagram, by step id."""
    if diagram["kind"] != DiagramKind.BPMN.value or not diagram["diagram_xml"]:
        return [], set(), set()
    try:
        pairs, exits, alone = BpmnDocument.from_text(diagram["diagram_xml"]).implicit_paths()
    except BpmnError:
        return [], set(), set()
    ids = {step["element_id"]: step["id"] for step in diagram["steps"] if step["element_id"]}
    return (
        [(ids[a], ids[b]) for a, b in pairs if a in ids and b in ids],
        {ids[i] for i in exits if i in ids}, {ids[i] for i in alone if i in ids},
    )


def _processes(
    diagram: Mapping[str, Any], steps: Sequence[Mapping[str, Any]],
) -> list[tuple[str, list[Mapping[str, Any]]]]:
    """`(what to call it, its steps)` for each process of a diagram: one for each pool that has steps when there are two
    or more pools, else the whole diagram."""
    pools = [lane for lane in diagram["lanes"] if lane["kind"] == LaneKind.POOL.value]
    if len(pools) < 2:
        return [(f'Diagram "{diagram["name"]}"', list(steps))]
    # A lane belongs to the pool listed before it; one ahead of every pool, and a step in no pool, join the first.
    pool_of: dict[str, str] = {}
    current = pools[0]["id"]
    for lane in diagram["lanes"]:
        if lane["kind"] == LaneKind.POOL.value:
            current = lane["id"]
        pool_of[lane["id"]] = current
    held: dict[str, list[Mapping[str, Any]]] = {}
    for step in steps:
        held.setdefault(pool_of.get(step["lane_id"], pools[0]["id"]), []).append(step)
    return [
        (f'Pool "{pool["name"]}" of diagram "{diagram["name"]}"', held[pool["id"]]) for pool in pools if pool["id"] in held
    ]


def _reached(roots: set[str], pairs: Sequence[tuple[str, str]]) -> set[str]:
    """Every step reachable from `roots`."""
    following: dict[str, list[str]] = {}
    for source, target in pairs:
        following.setdefault(source, []).append(target)
    found, waiting = set(roots), list(roots)
    while waiting:
        for target in following.get(waiting.pop(), []):
            if target not in found:
                found.add(target)
                waiting.append(target)
    return found


_CALL_PROBLEMS = {
    calls.MISSING: "calls a diagram that no longer exists.",
    calls.OUT_OF_REACH: "calls a diagram that cannot be used from here.",
    calls.ARCHIVED: "calls a diagram of an archived workflow.",
    calls.NOT_ACTIVE: "calls a workflow that has not been approved.",
    calls.CYCLE: "calls a diagram that leads back to this one.",
    calls.PROPOSED: "calls a proposed workflow, which a current workflow cannot do.",
}


def _check_calls(
    diagram: Mapping[str, Any], steps: Sequence[Mapping[str, Any]], call_states: Mapping[str, str],
) -> list[Problem]:
    """The problems of what the diagram's steps call."""
    found: list[Problem] = []
    for step in steps:
        state = call_states.get(step["id"])
        if state is not None:
            found.append(_about(step, diagram, f"call_{state}", _CALL_PROBLEMS[state]))
        elif step["step_type"] == StepType.CALL_ACTIVITY.value and not step.get("called_diagram_id"):
            found.append(_about(step, diagram, "call_unset", "does not say which diagram it calls.", "warning"))
    return found


def _check_process_diagram(
    diagram: Mapping[str, Any], steps: Sequence[Mapping[str, Any]], *, has_default: bool, handler: str | None,
    called: bool,
) -> list[Problem]:
    """The problems of a written or BPMN diagram that has steps in its flow."""
    pairs, exits, alone = _implicit(diagram)
    flows = diagram["flows"]
    sequence = [f for f in flows if f["flow_kind"] == FlowKind.SEQUENCE.value]
    failing = {f["source_step_id"] for f in flows if f["flow_kind"] == FlowKind.FAILURE.value}
    connected = diagram["kind"] != DiagramKind.WRITTEN.value or bool(sequence)

    found: list[Problem] = []
    without_start: set[str] = set()
    leaving = {f["source_step_id"] for f in sequence} | exits
    starts = {s["id"] for s in steps if s["step_type"] == StepType.START_EVENT.value}
    if connected:
        for name, group in _processes(diagram, steps):
            own = sum(1 for s in group if s["id"] in starts)
            if own == 0:
                without_start.update(s["id"] for s in group)
                # A diagram only entered by a call starts where its caller sends it.
                severity: Severity = "warning" if called and not diagram["is_primary"] else "error"
                found.append(Problem(severity, "missing_start", f"{name} has no start event.", diagram["id"]))
            elif own > 1:
                found.append(Problem(
                    "error", "multiple_starts", f"{name} has {own} start events; a process has exactly one.", diagram["id"],
                ))
            if not any(s["step_type"] == StepType.END_EVENT.value for s in group):
                found.append(Problem("error", "missing_end", f"{name} has no end event.", diagram["id"]))
    roots = starts | alone | ({handler} if handler else set())
    reached = _reached(roots, [
        *((f["source_step_id"], f["target_step_id"]) for f in flows if f["flow_kind"] in _REACHING), *pairs,
    ])

    for step in steps:
        step_id, step_type = step["id"], step["step_type"]
        if not has_default and step_type in ACTIVITIES and step_id not in failing and step_id not in alone:
            found.append(_about(
                step, diagram, "no_failure_path", "has no failure path, and the workflow has no default failure mode.",
            ))
        if not connected:
            continue
        if step_type != StepType.END_EVENT.value and step_id not in leaving and step_id not in alone:
            found.append(_about(step, diagram, "no_outgoing", "has no outgoing sequence connection."))
        if step_id not in reached and step_id not in without_start:
            found.append(_about(step, diagram, "unreachable", "cannot be reached from the start."))
        if step_type in _BRANCHING:
            branches = [f for f in sequence if f["source_step_id"] == step_id]
            if len(branches) > 1 and any(not f["label"].strip() for f in branches):
                found.append(_about(
                    step, diagram, "unlabelled_branch", "has outgoing connections with no label.", "warning",
                ))
    return found


def check(
    content: Mapping[str, Any], *, content_rule: str, call_states: Mapping[str, str] | None = None,
    called: frozenset[str] = frozenset(),
) -> list[Problem]:
    """The problems of a workflow's content, those of the workflow first and then diagram by diagram.

    Args:
        content: A workflow as `versions.content_of` holds it.
        content_rule: A `ContentRule` value: whether a missing or empty diagram is an error.
        call_states: `{step id: what is wrong with its call}` (`calls.states`).
        called: Ids of the content's diagrams that something calls.

    Returns:
        The problems, empty when there are none.
    """
    needs_diagram: Severity = "error" if content_rule == ContentRule.DIAGRAM_REQUIRED.value else "warning"
    no_empty: Severity = "warning" if content_rule == ContentRule.OPTIONAL.value else "error"
    has_default = bool(content["default_failure_description"].strip())
    handler = content["default_failure_step_id"] if has_default else None
    if not content["diagrams"]:
        return [Problem(needs_diagram, "no_diagram", "The workflow has no diagram.")]
    found: list[Problem] = []
    for diagram in content["diagrams"]:
        blueprint = diagram["kind"] == DiagramKind.SERVICE_BLUEPRINT.value
        steps = [s for s in diagram["steps"] if s["step_type"] not in _OUTSIDE_THE_FLOW]
        if not steps:
            found.append(Problem(no_empty, "empty_diagram", f'Diagram "{diagram["name"]}" has no steps.', diagram["id"]))
        elif blueprint:
            for step in steps:
                if step["lane_id"] is None:
                    found.append(_about(step, diagram, "no_lane", "is not in a lane."))
                if step["stage_id"] is None:
                    found.append(_about(step, diagram, "no_stage", "is not in a stage."))
        else:
            found.extend(_check_process_diagram(
                diagram, steps, has_default=has_default, handler=handler, called=diagram["id"] in called,
            ))
        found.extend(_check_calls(diagram, steps, call_states or {}))
    return found


def content_rule_for(db: Session, owner: RecordOwner) -> str:
    """The diagram rule that applies to the owner's workflows."""
    return settings.resolve(db, owner, settings.CONTENT_RULE).value or ContentRule.OPTIONAL.value


def problems_of(
    db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any],
) -> list[Problem]:
    """`check` with the diagram rule of the workflow's owner and how its calls stand."""
    call_states, called = calls.states(db, owner, workflow_id, content)
    return check(content, content_rule=content_rule_for(db, owner), call_states=call_states, called=called)


def require_valid(db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any]) -> None:
    """Refuses content that has an error.

    Raises:
        WorkflowInvalid: It has one; it carries every problem found.
    """
    problems = problems_of(db, owner, workflow_id, content)
    if any(problem.severity == "error" for problem in problems):
        raise WorkflowInvalid(problems)
