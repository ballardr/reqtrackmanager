"""
Module: modules.workflow_capture.validation

The flow check: whether a workflow's content says what happens at every step, including when an activity fails.

Responsibilities:
- `check`: the problems of a workflow's content (`versions.content_of`), the one list behind the Check workflow action,
  the gate on submitting and activating, and an import.
- `problems_of` and `require_valid`: the same with the content rule the workflow's owner has chosen.

Design decisions:
- `check` is a pure function of the content and of what is passed about its calls, so the live rows and a version still
  being served are checked the same way. It reads the resolved graph (`outline`): explicit connections plus the ones the
  outline implies.
- An error blocks submitting and activating; a warning never blocks. Editing is never blocked.
- An activity (a task, a transaction, any step that calls a workflow and any step with children) needs a failure path,
  unless the workflow has a default failure mode.
- Each process (the steps of one parent in one pool) is entered from an automatic start before its first step, or from its
  one explicit start event, and its last step leaves to an automatic end. Any other step with no way out is a dead end, so
  a branch that finishes the process needs an explicit end event.
- Annotations and data objects take no part in the flow.
- A call that cannot be followed is an error. A message names records by their name only and never repeats a description.

Dependencies: `outline`, `calls`, `settings`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.modules.workflow_capture import calls, outline, settings
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.enums import ContentRule, FlowKind, StepType
from app.modules.workflow_capture.errors import WorkflowInvalid

Severity = Literal["error", "warning"]

#: The connections along which a step is reached.
_REACHING = frozenset({FlowKind.SEQUENCE.value, FlowKind.MESSAGE.value, FlowKind.FAILURE.value})


@dataclass(frozen=True)
class Problem:
    """One thing the check found.

    Attributes:
        severity: `error` blocks submitting and activating; `warning` does not.
        code: A stable name of the rule.
        message: What is wrong, for a person.
        step_id / step_code: The step it is about, or `None` for the workflow.
    """

    severity: Severity
    code: str
    message: str
    step_id: str | None = None
    step_code: str | None = None


def _about(step: Mapping[str, Any], code: str, text: str, severity: Severity = "error") -> Problem:
    """A problem of one step."""
    return Problem(severity, code, f'"{step["name"]}" {text}', step["id"], step["code"])


def _reached(roots: set[str], pairs: list[tuple[str, str]]) -> set[str]:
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
    calls.MISSING: "calls a workflow that no longer exists.",
    calls.OUT_OF_REACH: "calls a workflow that cannot be used from here.",
    calls.ARCHIVED: "calls an archived workflow.",
    calls.NOT_ACTIVE: "calls a workflow that has not been approved.",
    calls.CYCLE: "calls a workflow that leads back to this one.",
    calls.PROPOSED: "calls a proposed workflow, which a current workflow cannot do.",
    calls.CANNOT_CALL: "calls a workflow, which only a task without child steps can do.",
}


def check(
    content: Mapping[str, Any], *, content_rule: str, call_states: Mapping[str, str] | None = None,
) -> list[Problem]:
    """The problems of a workflow's content, those of the workflow first and then step by step in outline order.

    Args:
        content: A workflow as `versions.content_of` holds it.
        content_rule: A `ContentRule` value: whether a workflow with no steps is an error.
        call_states: `{step id: what is wrong with its call}` (`calls.states`).

    Returns:
        The problems, empty when there are none.
    """
    resolved = outline.resolve(*outline.inputs_of_content(content))
    by_id = {s["id"]: s for s in content["steps"]}
    flowing = [by_id[i] for i in resolved.order if by_id[i]["step_type"] not in outline.OUTSIDE_THE_FLOW]
    found: list[Problem] = []
    if not flowing:
        severity: Severity = "error" if content_rule == ContentRule.STEPS_REQUIRED.value else "warning"
        return [Problem(severity, "no_steps", "The workflow has no steps.")]

    has_default = bool(content["default_failure_description"].strip())
    handler = content["default_failure_step_id"] if has_default else None
    flows = content["flows"]
    sequence = [f for f in flows if f["flow_kind"] == FlowKind.SEQUENCE.value]
    failing = {f["source_step_id"] for f in flows if f["flow_kind"] == FlowKind.FAILURE.value}
    leaving = {f["source_step_id"] for f in sequence} | {i.source_id for i in resolved.implied}

    roots: set[str] = set()
    for process in resolved.processes:
        group = [by_id[i] for i in process.step_ids]
        starts = [s["id"] for s in group if s["step_type"] == StepType.START_EVENT.value]
        if len(starts) > 1:
            found.append(Problem(
                "error", "multiple_starts", f"{_name_of(process, by_id, content)} has {len(starts)} start events; a "
                "process has exactly one.",
            ))
        roots.update(starts or [group[0]["id"]])
        last = group[-1]
        if last["step_type"] != StepType.END_EVENT.value:
            leaving.add(last["id"])
    pairs = [
        *((f["source_step_id"], f["target_step_id"]) for f in flows if f["flow_kind"] in _REACHING),
        *((i.source_id, i.target_id) for i in resolved.implied),
    ]
    reached = _reached(roots | ({handler} if handler else set()), pairs)

    for step in flowing:
        step_id, step_type = step["id"], step["step_type"]
        is_activity = outline.activity(
            step_type, calls=bool(step.get("called_workflow_id")), has_children=step_id in resolved.containers,
        )
        if not has_default and is_activity and step_id not in failing:
            found.append(_about(
                step, "no_failure_path", "has no failure path, and the workflow has no default failure mode.",
            ))
        if step_type != StepType.END_EVENT.value and step_id not in leaving:
            found.append(_about(step, "no_outgoing", "has no outgoing sequence connection."))
        if step_id not in reached:
            found.append(_about(step, "unreachable", "cannot be reached from the start."))
        if step_type in outline.BRANCHING:
            branches = [f for f in sequence if f["source_step_id"] == step_id]
            if len(branches) > 1 and any(not f["label"].strip() for f in branches):
                found.append(_about(step, "unlabelled_branch", "has outgoing connections with no label.", "warning"))
        state = (call_states or {}).get(step_id)
        if state is not None:
            found.append(_about(step, f"call_{state}", _CALL_PROBLEMS[state]))
    return found


def _name_of(process: outline.Process, by_id: Mapping[str, Mapping[str, Any]], content: Mapping[str, Any]) -> str:
    """What to call a process in a message: its pool, its container or the workflow."""
    if process.parent_id is not None:
        return f'Step "{by_id[process.parent_id]["name"]}"'
    if process.pool_id is not None:
        name = next((lane["name"] for lane in content["lanes"] if lane["id"] == process.pool_id), "")
        return f'Pool "{name}"'
    return "The workflow"


def content_rule_for(db: Session, owner: RecordOwner) -> str:
    """The content rule that applies to the owner's workflows."""
    return settings.resolve(db, owner, settings.CONTENT_RULE).value or ContentRule.OPTIONAL.value


def problems_of(
    db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any],
) -> list[Problem]:
    """`check` with the content rule of the workflow's owner and how its calls stand."""
    call_states = calls.states(db, owner, workflow_id, content)
    return check(content, content_rule=content_rule_for(db, owner), call_states=call_states)


def require_valid(db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any]) -> None:
    """Refuses content that has an error.

    Raises:
        WorkflowInvalid: It has one; it carries every problem found.
    """
    problems = problems_of(db, owner, workflow_id, content)
    if any(problem.severity == "error" for problem in problems):
        raise WorkflowInvalid(problems)
