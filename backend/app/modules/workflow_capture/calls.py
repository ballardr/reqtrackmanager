"""
Module: modules.workflow_capture.calls

Calling one diagram from a step of another: which diagrams may be called, what calls a diagram, and what a call looks
like to the person reading it.

Responsibilities:
- `targets` and `check_call`: the diagrams a step may be set to call, and the refusal of any other.
- `used_by` and `require_not_called`: what calls a diagram, and the refusal of a change that would take a called diagram
  away.
- `states` and `drop_invalid`: how each call of some content stands, for the flow check and after a replay of content.
- `refs`: a called diagram as its reader may see it.

Design decisions:
- A call activity may call a diagram, and so may any step of a service blueprint.
- A project's workflow may call a diagram of the same workflow, of its project, of any project in the same project tree,
  or of the organisation; the organisation's own may call only the organisation's. A reader who cannot open the called
  workflow sees a locked reference that names nothing (tenant and project isolation).
- A diagram may not call itself, directly or through other diagrams. Calls held by a version still being served count,
  because they are what readers follow.
- A call is part of the workflow's content, not of a BPMN document, so setting one leaves the diagram's drawing and its
  version number alone.
- Where the caller's owner requires approval, only content that has been approved may be called from another workflow.
- A called diagram cannot be deleted, archived or replaced away (integrity: the caller's process would lose a part
  nobody there chose to remove).
- A current workflow does not call a proposed one, because it would describe how work is done with a design nobody has
  adopted. A proposal may call either. The rule holds when a call is set, when content is replayed, in the flow check and
  when a workflow's perspective changes (`proposed_callees`, `check_perspective_change`).

Dependencies: `_shared`, `approval`; core `services.link_nesting`, `project_hierarchy`, module switches.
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
from app.modules.workflow_capture import approval
from app.modules.workflow_capture._shared import RecordOwner, organization_workflows_enabled
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.enums import DiagramKind, Perspective, StepType, WorkflowStatus
from app.modules.workflow_capture.errors import DiagramCalled, RuleError
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import CallerOut, CallRef, CallTarget, CallTargetDiagram, UsedByOut
from app.services.link_nesting import can_open_project
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids

#: The answer for a diagram that does not exist and for one that may not be called, which must read the same.
CALL_REFUSED = "That diagram does not exist or cannot be called from here."
#: The longest chain of calls followed.
_MAX_DEPTH = 100

#: How a call stands (`states`); a call that stands well has no entry.
MISSING = "missing"
OUT_OF_REACH = "out_of_reach"
ARCHIVED = "archived"
NOT_ACTIVE = "not_active"
CYCLE = "cycle"
PROPOSED = "proposed"

#: The answer for a call a current workflow may not make.
CURRENT_CALLS_PROPOSED = "A current workflow cannot call a proposed one."


def _current_calls_proposed(caller_perspective: str, called_perspective: str) -> bool:
    """Whether a workflow of the first perspective may not call one of the second."""
    return caller_perspective == Perspective.CURRENT.value and called_perspective == Perspective.PROPOSED.value


def may_call(diagram_kind: str, step_type: str) -> bool:
    """Whether a step of this type in a diagram of this kind may call a diagram."""
    return step_type == StepType.CALL_ACTIVITY.value or diagram_kind == DiagramKind.SERVICE_BLUEPRINT.value


def _tree(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """Every project of the tree the project belongs to."""
    root = get_project_chain_ids(db, project_id)[-1]
    return {root} | get_descendant_project_ids(db, root)


def _switched_on(db: Session, project_id: uuid.UUID) -> bool:
    return is_module_subcomponent_enabled(db, project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)


def in_reach(db: Session, owner: RecordOwner, target: Workflow) -> bool:
    """Whether a workflow of `owner` may call a diagram of `target`, whoever is asking."""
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


def _served_content(db: Session, workflow: Workflow) -> dict[str, Any] | None:
    """The content of the version being served while the workflow is revised, or `None`."""
    if workflow.active_version_id is None:
        return None
    version = db.get(WorkflowVersion, workflow.active_version_id)
    return None if version is None else version.content


def _content_calls(content: Mapping[str, Any]) -> Iterable[tuple[str, Mapping[str, Any], uuid.UUID]]:
    """`(calling diagram id, step entry, called diagram id)` of each call a copy of a workflow holds."""
    for diagram in content["diagrams"]:
        for step in diagram["steps"]:
            if step.get("called_diagram_id"):
                yield diagram["id"], step, uuid.UUID(step["called_diagram_id"])


def _called_from(db: Session, diagram_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The diagrams the given diagrams call, as they stand and as any version being served holds them."""
    ids = list(diagram_ids)
    found: set[uuid.UUID] = {
        target for target in db.scalars(select(WorkflowStep.called_diagram_id).where(
            WorkflowStep.diagram_id.in_(ids), WorkflowStep.removed_at.is_(None),
            WorkflowStep.called_diagram_id.is_not(None),
        )) if target is not None
    }
    wanted = {str(i) for i in ids}
    served = db.scalars(
        select(WorkflowVersion.content).join(Workflow, Workflow.active_version_id == WorkflowVersion.id)
        .where(Workflow.id.in_(select(WorkflowDiagram.workflow_id).where(WorkflowDiagram.id.in_(ids))))
        .order_by(WorkflowVersion.id)
    )
    for content in served:
        found.update(target for diagram_id, _, target in _content_calls(content) if diagram_id in wanted)
    return found


def reaches(db: Session, start: uuid.UUID, goal: uuid.UUID) -> bool:
    """Whether diagram `start` is `goal`, or calls it directly or through others."""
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
    """One step that calls a diagram.

    Attributes:
        workflow: The calling workflow.
        diagram_id: The calling diagram.
        step_id / step_code / step_name: The calling step.
        target_diagram_id: The diagram it calls.
    """

    workflow: Workflow
    diagram_id: uuid.UUID
    step_id: uuid.UUID
    step_code: str
    step_name: str
    target_diagram_id: uuid.UUID


def used_by(db: Session, diagram_ids: Collection[uuid.UUID]) -> list[Caller]:
    """Every step that calls one of the diagrams, as it stands or in a version being served, ordered by the calling
    workflow and step."""
    ids = list(diagram_ids)
    if not ids:
        return []
    found: dict[tuple[uuid.UUID, uuid.UUID], Caller] = {}
    rows = db.execute(
        select(WorkflowStep, Workflow)
        .join(WorkflowDiagram, WorkflowDiagram.id == WorkflowStep.diagram_id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .where(WorkflowStep.called_diagram_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(Workflow.unique_code, WorkflowStep.unique_code, WorkflowStep.id)
    )
    for step, workflow in rows:
        assert step.called_diagram_id is not None
        found[(step.id, step.called_diagram_id)] = Caller(
            workflow, step.diagram_id, step.id, step.unique_code, step.name, step.called_diagram_id,
        )
    holding = or_(*(
        WorkflowVersion.content.contains({"diagrams": [{"steps": [{"called_diagram_id": str(i)}]}]}) for i in ids
    ))
    served = db.execute(
        select(Workflow, WorkflowVersion.content).join(WorkflowVersion, Workflow.active_version_id == WorkflowVersion.id)
        .where(holding).order_by(Workflow.unique_code, Workflow.id)
    )
    wanted = set(ids)
    for workflow, content in served:
        for diagram_id, step, target in _content_calls(content):
            key = (uuid.UUID(step["id"]), target)
            if target in wanted and key not in found:
                found[key] = Caller(
                    workflow, uuid.UUID(diagram_id), key[0], step.get("code") or "", step["name"], target,
                )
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
            project_id=workflow.project_id, organization_id=workflow.organization_id, diagram_id=caller.diagram_id,
            step_id=caller.step_id, step_code=caller.step_code, step_name=caller.step_name,
            target_diagram_id=caller.target_diagram_id, from_project_code=codes.get(workflow.project_id),
        ))
    return UsedByOut(callers=shown, hidden=hidden)


def require_not_called(
    db: Session, actor: User, owner: RecordOwner, diagram_ids: Collection[uuid.UUID], *, remedy: str,
    within_workflow: uuid.UUID | None = None, within_diagrams: Collection[uuid.UUID] = (),
) -> None:
    """Refuses a change that would take away diagrams something else calls.

    Args:
        db: Active session.
        actor: Who is making the change.
        owner: The owner of the diagrams.
        diagram_ids: The diagrams that would go.
        remedy: What the caller of this function was doing, for the message.
        within_workflow: A workflow whose own calls do not count, because the change replaces or removes them too.
        within_diagrams: Diagrams whose calls do not count, for the same reason.

    Raises:
        DiagramCalled: Something outside them calls one of the diagrams.
    """
    gone = set(within_diagrams)
    callers = [
        c for c in used_by(db, diagram_ids) if c.workflow.id != within_workflow and c.diagram_id not in gone
    ]
    if callers:
        raise DiagramCalled(caller_outs(db, actor, owner, callers), remedy)


def check_call(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, diagram: WorkflowDiagram, step_type: str,
    target_diagram_id: uuid.UUID,
) -> None:
    """Refuses to have a step of `diagram` call `target_diagram_id`.

    Raises:
        RuleError: 400. A diagram that does not exist and one that may not be called read the same.
    """
    if not may_call(diagram.kind, step_type):
        raise RuleError("Only a call activity, or a step of a service blueprint, can call a diagram.", 400)
    target = db.get(WorkflowDiagram, target_diagram_id)
    called = db.get(Workflow, target.workflow_id) if target is not None else None
    if target is None or called is None or not in_reach(db, owner, called) or not _may_open(db, actor, owner, called):
        raise RuleError(CALL_REFUSED, 400)
    if called.id != workflow.id:
        if _current_calls_proposed(workflow.perspective, called.perspective):
            raise RuleError(CURRENT_CALLS_PROPOSED, 400)
        if called.status == WorkflowStatus.ARCHIVED.value:
            raise RuleError("An archived workflow cannot be called.", 400)
        if approval.resolve(db, owner).required:
            if not _was_approved(called):
                raise RuleError("Approval is required here, so only an approved workflow can be called.", 400)
            served = _served_content(db, called)
            if served is not None and str(target.id) not in {d["id"] for d in served["diagrams"]}:
                raise RuleError("That diagram is not part of the approved version of its workflow.", 400)
    if reaches(db, target.id, diagram.id):
        raise RuleError("That call would make the diagram call itself.", 400)


def states(
    db: Session, owner: RecordOwner, workflow_id: uuid.UUID, content: Mapping[str, Any],
) -> tuple[dict[str, str], frozenset[str]]:
    """How the calls of a workflow's content stand, and which of its diagrams something calls.

    Returns:
        `({step id: problem}, ids of the content's called diagrams)`; a call with nothing wrong has no entry.
    """
    own = {d["id"] for d in content["diagrams"]}
    calls = list(_content_calls(content))
    problems: dict[str, str] = {}
    called_own = {str(target) for _, _, target in calls if str(target) in own}
    if own:
        called_own |= {str(c.target_diagram_id) for c in used_by(db, [uuid.UUID(i) for i in own])
                       if c.workflow.id != workflow_id}
    required: bool | None = None
    for diagram_id, step, target_id in calls:
        if str(target_id) not in own:
            target = db.get(WorkflowDiagram, target_id)
            called = db.get(Workflow, target.workflow_id) if target is not None else None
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
        if reaches(db, target_id, uuid.UUID(diagram_id)):
            problems[step["id"]] = CYCLE
    return problems, frozenset(called_own)


def drop_invalid(db: Session, owner: RecordOwner, steps: Iterable[tuple[WorkflowStep, str]]) -> int:
    """Clears each call that may not stand: the step cannot call, the diagram is gone or out of reach, a current workflow
    would call a proposed one, or the call would make a cycle. For steps given content by a replay or brought back, not chosen by a person now.

    Args:
        db: Active session; changes are flushed.
        owner: The owner of the steps.
        steps: `(step, kind of its diagram)`.

    Returns:
        How many calls were cleared.
    """
    cleared = 0
    for step, kind in steps:
        target_id = step.called_diagram_id
        if target_id is None:
            continue
        target = db.get(WorkflowDiagram, target_id)
        called = db.get(Workflow, target.workflow_id) if target is not None else None
        caller = db.scalar(
            select(Workflow.perspective).join(WorkflowDiagram, WorkflowDiagram.workflow_id == Workflow.id)
            .where(WorkflowDiagram.id == step.diagram_id)
        )
        # Tried without the call in place, so the step's own call is not what closes the loop.
        step.called_diagram_id = None
        db.flush()
        if (
            may_call(kind, step.step_type) and called is not None and in_reach(db, owner, called)
            and not (caller is not None and _current_calls_proposed(caller, called.perspective))
            and not reaches(db, target_id, step.diagram_id)
        ):
            step.called_diagram_id = target_id
        else:
            cleared += 1
        db.flush()
    return cleared


def refs(
    db: Session, actor: User, owner: RecordOwner, diagram_ids: Collection[uuid.UUID],
) -> dict[uuid.UUID, CallRef]:
    """Each called diagram as `actor` may see it. One they may not open, or that is out of reach, is a locked reference
    that names nothing."""
    ids = list(set(diagram_ids))
    if not ids:
        return {}
    # query-order-ok: collected into a mapping keyed by diagram
    rows = db.execute(
        select(WorkflowDiagram.id, WorkflowDiagram.name, Workflow, Project.code)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .outerjoin(Project, Project.id == Workflow.project_id).where(WorkflowDiagram.id.in_(ids))
    )
    found: dict[uuid.UUID, CallRef] = {}
    open_to: dict[uuid.UUID, bool] = {}
    for diagram_id, name, workflow, project_code in rows:
        if workflow.id not in open_to:
            open_to[workflow.id] = in_reach(db, owner, workflow) and _may_open(db, actor, owner, workflow)
        if open_to[workflow.id]:
            found[diagram_id] = CallRef(
                locked=False, diagram_id=diagram_id, diagram_name=name, workflow_id=workflow.id,
                unique_code=workflow.unique_code, title=workflow.title, project_id=workflow.project_id,
                organization_id=workflow.organization_id, status=workflow.status, from_project_code=project_code,
            )
    return {i: found.get(i, CallRef(locked=True)) for i in ids}


def targets(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, diagram: WorkflowDiagram,
) -> list[CallTarget]:
    """The workflows and diagrams a step of `diagram` may call, in code order."""
    held = [Workflow.id == workflow.id]
    if owner.project is None or organization_workflows_enabled(db, owner.organization_id):
        held.append(Workflow.organization_id == owner.organization_id)
    if owner.project is not None:
        projects = [
            project_id for project_id in sorted(_tree(db, owner.project.id))
            if project_id == owner.project.id
            or (_switched_on(db, project_id) and can_open_project(db, actor.id, project_id))
        ]
        held.append(Workflow.project_id.in_(projects))
    required = approval.resolve(db, owner).required
    candidates = [
        w for w in db.scalars(select(Workflow).where(or_(*held)).order_by(Workflow.unique_code, Workflow.id))
        if w.id == workflow.id or (
            w.status != WorkflowStatus.ARCHIVED.value and (not required or _was_approved(w))
            and not _current_calls_proposed(workflow.perspective, w.perspective)
        )
    ]
    diagrams: dict[uuid.UUID, list[WorkflowDiagram]] = {}
    for found in db.scalars(
        select(WorkflowDiagram).where(WorkflowDiagram.workflow_id.in_([w.id for w in candidates]))
        .order_by(WorkflowDiagram.position, WorkflowDiagram.created_at, WorkflowDiagram.id)
    ):
        diagrams.setdefault(found.workflow_id, []).append(found)
    # The diagrams that already lead to this one: calling any of them would close a loop.
    leading = {diagram.id}
    frontier = {diagram.id}
    for _ in range(_MAX_DEPTH):
        frontier = {c.diagram_id for c in used_by(db, frontier)} - leading
        if not frontier:
            break
        leading |= frontier
    codes = _project_codes(db, candidates)
    out = []
    for candidate in candidates:
        offered = [d for d in diagrams.get(candidate.id, []) if d.id not in leading]
        if required and candidate.id != workflow.id:
            served = _served_content(db, candidate)
            if served is not None:
                approved = {d["id"] for d in served["diagrams"]}
                offered = [d for d in offered if str(d.id) in approved]
        if offered:
            out.append(CallTarget(
                workflow_id=candidate.id, unique_code=candidate.unique_code, title=candidate.title,
                project_id=candidate.project_id, organization_id=candidate.organization_id, status=candidate.status,
                diagrams=[CallTargetDiagram(id=d.id, name=d.name, kind=d.kind, is_primary=d.is_primary) for d in offered],
                from_project_code=codes.get(candidate.project_id),
            ))
    return out


def proposed_callees(db: Session, contents: Iterable[Mapping[str, Any]]) -> list[Workflow]:
    """The proposed workflows that the calls of any of `contents` reach, other than the content's own, in code order."""
    ids: set[uuid.UUID] = set()
    for content in contents:
        own = {d["id"] for d in content["diagrams"]}
        ids |= {target for _, _, target in _content_calls(content) if str(target) not in own}
    if not ids:
        return []
    return list(db.scalars(
        select(Workflow).where(
            Workflow.id.in_(select(WorkflowDiagram.workflow_id).where(WorkflowDiagram.id.in_(ids))),
            Workflow.perspective == Perspective.PROPOSED.value,
        ).order_by(Workflow.unique_code, Workflow.id)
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
        DiagramCalled: 409. The workflow would become proposed while a current workflow calls it.
        RuleError: 409. The workflow would become current while it calls a proposed one.
    """
    if new == workflow.perspective:
        return
    if new == Perspective.PROPOSED.value:
        diagram_ids = list(db.scalars(
            select(WorkflowDiagram.id).where(WorkflowDiagram.workflow_id == workflow.id).order_by(WorkflowDiagram.id)
        ))
        callers = [
            c for c in used_by(db, diagram_ids)
            if c.workflow.id != workflow.id and c.workflow.perspective == Perspective.CURRENT.value
        ]
        if callers:
            raise DiagramCalled(
                caller_outs(db, actor, owner, callers), "making it a proposal", noun="a diagram of a workflow that would "
                "become a proposal, and a current workflow cannot call a proposed one",
            )
        return
    callee = proposed_callees(db, contents)
    if callee:
        raise RuleError(
            f"{CURRENT_CALLS_PROPOSED} This workflow calls a proposed workflow ({callee[0].unique_code}"
            f"{' and others' if len(callee) > 1 else ''}). Remove those calls first.", 409,
        )
