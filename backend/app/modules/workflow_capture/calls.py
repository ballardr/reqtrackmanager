"""
Module: modules.workflow_capture.calls

Calling one workflow from a step of another: which workflows may be called, what calls a workflow, and what a call looks
like to the person reading it.

Responsibilities:
- `targets` and `check_call`: the workflows a step may be set to call, and the refusal of any other.
- `used_by` and `require_not_called`: what calls a workflow, and the refusal of a change that would take a called workflow
  away.
- `states` and `drop_invalid`: how each call of some content stands, for the flow check and after a replay of content.
- `refs`: a called workflow as its reader may see it.

Design decisions:
- A task may call a workflow, and so may any step of a service blueprint, which holds only tasks. A step has children or a
  call, not both: BPMN has no element that is both a sub-process and a call activity (integrity), so a person who needs
  both gives a child step the call.
- A project's workflow may call a workflow of its project, of any project in the same project tree, or of the
  organisation; the organisation's own may call only the organisation's. A reader who cannot open the called workflow sees
  a locked reference that names nothing (tenant and project isolation).
- A workflow may not call itself, directly or through other workflows. Calls held by a version still being served count,
  because they are what readers follow.
- A call is part of the workflow's content, not of a drawing, so setting one changes only the step.
- Where the caller's owner requires approval, only a workflow that has been approved may be called from another one.
- A called workflow cannot be deleted, archived or replaced away (integrity: the caller's process would lose a part
  nobody there chose to remove).
- A current workflow does not call a proposed one, because it would describe how work is done with a design nobody has
  adopted. A proposal may call either. The rule holds when a call is set, when content is replayed, in the flow check and
  when a workflow's perspective changes (`proposed_callees`, `check_perspective_change`).

Dependencies: `_shared`, `approval`, `outline`; core `services.link_nesting`, `project_hierarchy`, module switches.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.workflow_capture import approval, outline
from app.modules.workflow_capture._shared import RecordOwner, organization_workflows_enabled
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import Perspective, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, WorkflowCalled
from app.modules.workflow_capture.models import Workflow, WorkflowStep, WorkflowVersion
from app.modules.workflow_capture.schemas import CallerOut, CallRef, CallTarget, UsedByOut
from app.services.link_nesting import can_open_project
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids

#: The answer for a workflow that does not exist and for one that may not be called, which must read the same.
CALL_REFUSED = "That workflow does not exist or cannot be called from here."
#: The longest chain of calls followed.
_MAX_DEPTH = 100

#: How a call stands (`states`); a call that stands well has no entry.
MISSING = "missing"
OUT_OF_REACH = "out_of_reach"
ARCHIVED = "archived"
NOT_ACTIVE = "not_active"
CYCLE = "cycle"
PROPOSED = "proposed"
CANNOT_CALL = "cannot_call"

#: The answer for a call a current workflow may not make.
CURRENT_CALLS_PROPOSED = "A current workflow cannot call a proposed one."


def _current_calls_proposed(caller_perspective: str, called_perspective: str) -> bool:
    """Whether a workflow of the first perspective may not call one of the second."""
    return caller_perspective == Perspective.CURRENT.value and called_perspective == Perspective.PROPOSED.value


def may_call(step_type: str, *, has_children: bool = False) -> bool:
    """Whether a step of this type may call a workflow: a task without children."""
    return step_type in outline.TASKS and not has_children


def _tree(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """Every project of the tree the project belongs to."""
    root = get_project_chain_ids(db, project_id)[-1]
    return {root} | get_descendant_project_ids(db, root)


def _switched_on(db: Session, project_id: uuid.UUID) -> bool:
    return is_module_subcomponent_enabled(db, project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)


def in_reach(db: Session, owner: RecordOwner, target: Workflow) -> bool:
    """Whether a workflow of `owner` may call `target`, whoever is asking."""
    if target.organization_id is not None:
        if target.organization_id != owner.organization_id:
            return False
        return owner.project is None or organization_workflows_enabled(db, owner.organization_id)
    if owner.project is None or target.project_id is None:
        return False
    if target.project_id == owner.project.id:
        return True
    return target.project_id in _tree(db, owner.project.id) and _switched_on(db, target.project_id)


def _may_open(db: Session, actor: User, owner: RecordOwner, workflow: Workflow) -> bool:
    """Whether `actor`, reading a record of `owner`, may be told about `workflow`. Its own owner's workflows are already
    open to them; another project's needs a role there that the credential reaches."""
    if workflow.project_id is None or workflow.project_id == owner.project_id:
        return True
    return can_open_project(db, actor.id, workflow.project_id)


def _was_approved(workflow: Workflow) -> bool:
    return workflow.status == WorkflowStatus.ACTIVE.value or workflow.active_version_id is not None


def _content_calls(content: Mapping[str, Any]) -> Iterable[tuple[Mapping[str, Any], uuid.UUID]]:
    """`(step entry, called workflow id)` of each call a copy of a workflow holds."""
    for step in content["steps"]:
        if step.get("called_workflow_id"):
            yield step, uuid.UUID(step["called_workflow_id"])


def _called_from(db: Session, workflow_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The workflows the given workflows call, as they stand and as any version being served holds them."""
    ids = list(workflow_ids)
    found: set[uuid.UUID] = {
        target for target in db.scalars(select(WorkflowStep.called_workflow_id).where(
            WorkflowStep.workflow_id.in_(ids), WorkflowStep.removed_at.is_(None),
            WorkflowStep.called_workflow_id.is_not(None),
        )) if target is not None
    }
    served = db.scalars(
        select(WorkflowVersion.content).join(Workflow, Workflow.active_version_id == WorkflowVersion.id)
        .where(Workflow.id.in_(ids)).order_by(WorkflowVersion.id)
    )
    for content in served:
        found.update(target for _, target in _content_calls(content))
    return found


def reaches(db: Session, start: uuid.UUID, goal: uuid.UUID) -> bool:
    """Whether workflow `start` is `goal`, or calls it directly or through others."""
    seen, frontier = {start}, {start}
    for _ in range(_MAX_DEPTH):
        if goal in seen:
            return True
        frontier = _called_from(db, frontier) - seen
        if not frontier:
            return False
        seen |= frontier
    return True  # a chain this long is treated as a cycle rather than followed further


@dataclass(frozen=True)
class Caller:
    """One step that calls a workflow.

    Attributes:
        workflow: The calling workflow.
        step_id / step_code / step_name: The calling step.
        target_workflow_id: The workflow it calls.
    """

    workflow: Workflow
    step_id: uuid.UUID
    step_code: str
    step_name: str
    target_workflow_id: uuid.UUID


def used_by(db: Session, workflow_ids: Collection[uuid.UUID]) -> list[Caller]:
    """Every step that calls one of the workflows, as it stands or in a version being served, ordered by the calling
    workflow and step."""
    ids = list(workflow_ids)
    if not ids:
        return []
    found: dict[tuple[uuid.UUID, uuid.UUID], Caller] = {}
    rows = db.execute(
        select(WorkflowStep, Workflow).join(Workflow, Workflow.id == WorkflowStep.workflow_id)
        .where(WorkflowStep.called_workflow_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(Workflow.unique_code, WorkflowStep.unique_code, WorkflowStep.id)
    )
    for step, workflow in rows:
        assert step.called_workflow_id is not None
        found[(step.id, step.called_workflow_id)] = Caller(
            workflow, step.id, step.unique_code, step.name, step.called_workflow_id,
        )
    holding = or_(*(
        WorkflowVersion.content.contains({"steps": [{"called_workflow_id": str(i)}]}) for i in ids
    ))
    served = db.execute(
        select(Workflow, WorkflowVersion.content).join(WorkflowVersion, Workflow.active_version_id == WorkflowVersion.id)
        .where(holding).order_by(Workflow.unique_code, Workflow.id)
    )
    wanted = set(ids)
    for workflow, content in served:
        for step, target in _content_calls(content):
            key = (uuid.UUID(step["id"]), target)
            if target in wanted and key not in found:
                found[key] = Caller(workflow, key[0], step.get("code") or "", step["name"], target)
    return sorted(found.values(), key=lambda c: (c.workflow.unique_code, c.step_code, str(c.step_id)))


def _project_codes(db: Session, workflows: Iterable[Workflow]) -> dict[uuid.UUID | None, str]:
    """`{project id: project code}` for the projects that own any of the workflows."""
    ids = {w.project_id for w in workflows if w.project_id is not None}
    if not ids:
        return {}
    # query-order-ok: collected into a mapping keyed by project
    rows = db.execute(select(Project.id, Project.code).where(Project.id.in_(ids)))
    return {project_id: code for project_id, code in rows}


def caller_outs(db: Session, actor: User, owner: RecordOwner, callers: Sequence[Caller]) -> UsedByOut:
    """The callers `actor` may be told about, and how many more there are."""
    open_to: dict[uuid.UUID, bool] = {}
    codes = _project_codes(db, (c.workflow for c in callers))
    shown: list[CallerOut] = []
    hidden = 0
    for caller in callers:
        workflow = caller.workflow
        if workflow.id not in open_to:
            open_to[workflow.id] = _may_open(db, actor, owner, workflow)
        if not open_to[workflow.id]:
            hidden += 1
            continue
        shown.append(CallerOut(
            workflow_id=workflow.id, unique_code=workflow.unique_code, title=workflow.title,
            project_id=workflow.project_id, organization_id=workflow.organization_id, step_id=caller.step_id,
            step_code=caller.step_code, step_name=caller.step_name, target_workflow_id=caller.target_workflow_id,
            from_project_code=codes.get(workflow.project_id),
        ))
    return UsedByOut(callers=shown, hidden=hidden)


def require_not_called(
    db: Session, actor: User, owner: RecordOwner, workflow_ids: Collection[uuid.UUID], *, remedy: str,
    within_workflow: uuid.UUID | None = None,
) -> None:
    """Refuses a change that would take away workflows something else calls.

    Args:
        db: Active session.
        actor: Who is making the change.
        owner: The owner of the workflows.
        workflow_ids: The workflows that would go.
        remedy: What the caller of this function was doing, for the message.
        within_workflow: A workflow whose own calls do not count, because the change replaces or removes them too.

    Raises:
        WorkflowCalled: Something outside them calls one of the workflows.
    """
    callers = [c for c in used_by(db, workflow_ids) if c.workflow.id != within_workflow]
    if callers:
        raise WorkflowCalled(caller_outs(db, actor, owner, callers), remedy)


def check_call(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, step_type: str, target_workflow_id: uuid.UUID,
    *, has_children: bool = False,
) -> None:
    """Refuses to have a step of `workflow` call `target_workflow_id`.

    Raises:
        RuleError: 400. A workflow that does not exist and one that may not be called read the same.
    """
    if has_children:
        raise RuleError("A step with child steps cannot call a workflow. Give one of its child steps the call.", 400)
    if not may_call(step_type):
        raise RuleError("Only a task can call a workflow.", 400)
    called = db.get(Workflow, target_workflow_id)
    if called is None or not in_reach(db, owner, called) or not _may_open(db, actor, owner, called):
        raise RuleError(CALL_REFUSED, 400)
    if called.id == workflow.id:
        raise RuleError("A workflow cannot call itself.", 400)
    if _current_calls_proposed(workflow.perspective, called.perspective):
        raise RuleError(CURRENT_CALLS_PROPOSED, 400)
    if called.status == WorkflowStatus.ARCHIVED.value:
        raise RuleError("An archived workflow cannot be called.", 400)
    if approval.resolve(db, owner).required and not _was_approved(called):
        raise RuleError("Approval is required here, so only an approved workflow can be called.", 400)
    if reaches(db, called.id, workflow.id):
        raise RuleError("That call would make the workflow call itself.", 400)


def states(
    db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any],
) -> dict[str, str]:
    """How the calls of a workflow's content stand.

    Returns:
        `{step id: problem}`; a call with nothing wrong has no entry.
    """
    parents = {s["parent_id"] for s in content["steps"] if s.get("parent_id")}
    problems: dict[str, str] = {}
    required: bool | None = None
    for step, target_id in _content_calls(content):
        if step["id"] in parents or not may_call(step["step_type"]):
            problems[step["id"]] = CANNOT_CALL
            continue
        called = db.get(Workflow, target_id)
        if called is None or called.id == workflow_id:
            problems[step["id"]] = MISSING
            continue
        if not in_reach(db, owner, called):
            problems[step["id"]] = OUT_OF_REACH
            continue
        if called.status == WorkflowStatus.ARCHIVED.value:
            problems[step["id"]] = ARCHIVED
            continue
        if _current_calls_proposed(content["perspective"], called.perspective):
            problems[step["id"]] = PROPOSED
            continue
        if required is None:
            required = approval.resolve(db, owner).required
        if required and not _was_approved(called):
            problems[step["id"]] = NOT_ACTIVE
            continue
        if reaches(db, target_id, workflow_id):
            problems[step["id"]] = CYCLE
    return problems


def drop_invalid(db: Session, owner: RecordOwner, steps: Iterable[WorkflowStep]) -> int:
    """Clears each call that may not stand: the step cannot call, the workflow is gone or out of reach, a current workflow
    would call a proposed one, or the call would make a cycle. For steps given content by a replay or brought back, not
    chosen by a person now.

    Args:
        db: Active session; changes are flushed.
        owner: The owner of the steps.
        steps: The steps to check.

    Returns:
        How many calls were cleared.
    """
    calling = [s for s in steps if s.called_workflow_id is not None]
    if not calling:
        return 0
    parents = set(db.scalars(
        select(WorkflowStep.parent_step_id).where(
            WorkflowStep.parent_step_id.in_([s.id for s in calling]), WorkflowStep.removed_at.is_(None),
        ).order_by(WorkflowStep.parent_step_id)
    ))
    perspectives = {
        workflow_id: perspective for workflow_id, perspective in db.execute(
            select(Workflow.id, Workflow.perspective).where(Workflow.id.in_({s.workflow_id for s in calling}))
            .order_by(Workflow.id)
        )
    }
    cleared = 0
    for step in calling:
        target_id = step.called_workflow_id
        assert target_id is not None
        called = db.get(Workflow, target_id)
        # Tried without the call in place, so the step's own call is not what closes the loop.
        step.called_workflow_id = None
        db.flush()
        if (
            may_call(step.step_type, has_children=step.id in parents) and called is not None
            and called.id != step.workflow_id and in_reach(db, owner, called)
            and not _current_calls_proposed(perspectives[step.workflow_id], called.perspective)
            and not reaches(db, target_id, step.workflow_id)
        ):
            step.called_workflow_id = target_id
        else:
            cleared += 1
        db.flush()
    return cleared


def refs(
    db: Session, actor: User, owner: RecordOwner, workflow_ids: Collection[uuid.UUID],
) -> dict[uuid.UUID, CallRef]:
    """Each called workflow as `actor` may see it. One they may not open, or that is out of reach, is a locked reference
    that names nothing."""
    ids = list(set(workflow_ids))
    if not ids:
        return {}
    # query-order-ok: collected into a mapping keyed by workflow
    rows = db.execute(
        select(Workflow, Project.code).outerjoin(Project, Project.id == Workflow.project_id).where(Workflow.id.in_(ids))
    )
    found: dict[uuid.UUID, CallRef] = {}
    for workflow, project_code in rows:
        if in_reach(db, owner, workflow) and _may_open(db, actor, owner, workflow):
            found[workflow.id] = CallRef(
                locked=False, workflow_id=workflow.id, unique_code=workflow.unique_code, title=workflow.title,
                project_id=workflow.project_id, organization_id=workflow.organization_id, status=workflow.status,
                from_project_code=project_code,
            )
    return {i: found.get(i, CallRef(locked=True)) for i in ids}


def targets(db: Session, owner: RecordOwner, actor: User, workflow: Workflow) -> list[CallTarget]:
    """The workflows a step of `workflow` may call, in code order."""
    held = []
    if owner.project is None or organization_workflows_enabled(db, owner.organization_id):
        held.append(Workflow.organization_id == owner.organization_id)
    if owner.project is not None:
        projects = [
            project_id for project_id in sorted(_tree(db, owner.project.id))
            if project_id == owner.project.id
            or (_switched_on(db, project_id) and can_open_project(db, actor.id, project_id))
        ]
        held.append(Workflow.project_id.in_(projects))
    if not held:
        return []
    required = approval.resolve(db, owner).required
    # The workflows that already lead to this one: calling any of them would close a loop.
    leading = {workflow.id}
    frontier = {workflow.id}
    for _ in range(_MAX_DEPTH):
        frontier = {c.workflow.id for c in used_by(db, frontier)} - leading
        if not frontier:
            break
        leading |= frontier
    candidates = [
        w for w in db.scalars(select(Workflow).where(or_(*held)).order_by(Workflow.unique_code, Workflow.id))
        if w.id not in leading and w.status != WorkflowStatus.ARCHIVED.value and (not required or _was_approved(w))
        and not _current_calls_proposed(workflow.perspective, w.perspective)
    ]
    codes = _project_codes(db, candidates)
    return [
        CallTarget(
            workflow_id=c.id, unique_code=c.unique_code, title=c.title, project_id=c.project_id,
            organization_id=c.organization_id, status=c.status, from_project_code=codes.get(c.project_id),
        )
        for c in candidates
    ]


def proposed_callees(db: Session, contents: Iterable[Mapping[str, Any]]) -> list[Workflow]:
    """The proposed workflows that the calls of any of `contents` reach, in code order."""
    ids: set[uuid.UUID] = set()
    for content in contents:
        ids |= {target for _, target in _content_calls(content)}
    if not ids:
        return []
    return list(db.scalars(
        select(Workflow).where(Workflow.id.in_(ids), Workflow.perspective == Perspective.PROPOSED.value)
        .order_by(Workflow.unique_code, Workflow.id)
    ))


def check_perspective_change(
    db: Session, actor: User, owner: RecordOwner, workflow: Workflow, new: str, contents: Iterable[Mapping[str, Any]],
) -> None:
    """Refuses a change of perspective that would make a current workflow call a proposed one.

    Args:
        db: Active session.
        actor: Who is making the change.
        owner: The owner of the workflow.
        workflow: The workflow, before the change.
        new: The perspective it would have.
        contents: The content as it stands and any version still served, whose calls count.

    Raises:
        WorkflowCalled: 409. The workflow would become proposed while a current workflow calls it.
        RuleError: 409. The workflow would become current while it calls a proposed one.
    """
    if new == workflow.perspective:
        return
    if new == Perspective.PROPOSED.value:
        callers = [
            c for c in used_by(db, [workflow.id])
            if c.workflow.id != workflow.id and c.workflow.perspective == Perspective.CURRENT.value
        ]
        if callers:
            raise WorkflowCalled(
                caller_outs(db, actor, owner, callers), "making it a proposal", noun="a workflow that would "
                "become a proposal, and a current workflow cannot call a proposed one",
            )
        return
    callee = proposed_callees(db, contents)
    if callee:
        raise RuleError(
            f"{CURRENT_CALLS_PROPOSED} This workflow calls a proposed workflow ({callee[0].unique_code}"
            f"{' and others' if len(callee) > 1 else ''}). Remove those calls first.", 409,
        )
