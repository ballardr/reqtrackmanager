"""
Module: modules.workflow_capture.shapes

Reading a workflow's content: the bulk loads behind the API shapes, and the shapes themselves.

Responsibilities:
- `load` and `load_many`: a workflow's live steps, lanes, areas, stages and explicit connections with the outline read
  (`outline.resolve`), in a fixed number of statements however many workflows are asked for.
- `content_out`, `outline_out`, `step_outs`, `workflow_outs`, `lane_out`, `area_out`, `stage_out`, `flow_out`: the API shapes.
- `workflow_refs`, `source_refs` and `proposals_of`: references to other workflows as a reader may see them.

Design decisions:
- A step is always shown with its effective place, so a list, a detail and a version read the same rules.
- A list reads the whole of each workflow whose steps it shows, because a step's place depends on the steps before it.

Dependencies: `outline`, this module's models and schemas, `_shared`; core `services.principals`, `link_nesting`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.workflow_capture import outline
from app.modules.workflow_capture._shared import organization_workflows_enabled
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowArea,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
)
from app.modules.workflow_capture.schemas import (
    AreaOut,
    ContentOut,
    FlowOut,
    ImpliedFlowOut,
    LaneOut,
    OutlineNode,
    OutlineOut,
    ProposalOut,
    StageOut,
    StepOut,
    WorkflowOut,
    WorkflowRef,
)
from app.services.link_nesting import can_open_project
from app.services.principals import label_of, principal_labels, principal_ref


@dataclass
class Loaded:
    """One workflow's content as stored, with the outline read.

    Attributes:
        workflow: The workflow.
        steps: Its live steps in outline order (a parent before its children).
        lanes / areas / stages / flows: Its pools and lanes, areas, stages and explicit connections, in order.
        resolved: `outline.resolve` of the above.
    """

    workflow: Workflow
    steps: list[WorkflowStep]
    lanes: list[WorkflowLane]
    areas: list[WorkflowArea]
    stages: list[WorkflowStage]
    flows: list[WorkflowFlow]
    resolved: outline.Resolved


def resolve_rows(
    steps: Iterable[WorkflowStep], lanes: Iterable[WorkflowLane], flows: Iterable[WorkflowFlow],
) -> outline.Resolved:
    """`outline.resolve` of stored rows."""
    return outline.resolve(
        [
            outline.StepIn(
                id=str(s.id), parent_id=str(s.parent_step_id) if s.parent_step_id else None, position=s.position,
                step_type=s.step_type, place_id=str(s.lane_id) if s.lane_id else None,
                stage_id=str(s.stage_id) if s.stage_id else None, calls=s.called_workflow_id is not None,
                flow_role=s.flow_role,
            )
            for s in steps
        ],
        [
            outline.LaneIn(
                id=str(lane.id), kind=lane.kind, pool_id=str(lane.pool_id) if lane.pool_id else None,
                area_id=str(lane.area_id) if lane.area_id else None,
            )
            for lane in lanes
        ],
        [outline.FlowIn(str(f.source_step_id), str(f.target_step_id), f.flow_kind) for f in flows],
    )


def load_many(db: Session, workflows: Sequence[Workflow], *, with_flows: bool = True) -> dict[uuid.UUID, Loaded]:
    """The content of several workflows in six statements at most.

    Args:
        workflows: The workflows to load.
        with_flows: Whether to read the explicit connections; a caller that needs only each step's place leaves them out
            (the places do not depend on them).
    """
    ids = [w.id for w in workflows]
    if not ids:
        return {}
    steps: dict[uuid.UUID, list[WorkflowStep]] = {i: [] for i in ids}
    for step in db.scalars(
        select(WorkflowStep).where(WorkflowStep.workflow_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ):
        steps[step.workflow_id].append(step)
    lanes: dict[uuid.UUID, list[WorkflowLane]] = {i: [] for i in ids}
    for lane in db.scalars(
        select(WorkflowLane).where(WorkflowLane.workflow_id.in_(ids))
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ):
        lanes[lane.workflow_id].append(lane)
    areas: dict[uuid.UUID, list[WorkflowArea]] = {i: [] for i in ids}
    for area in db.scalars(
        select(WorkflowArea).where(WorkflowArea.workflow_id.in_(ids))
        .order_by(WorkflowArea.position, WorkflowArea.created_at, WorkflowArea.id)
    ):
        areas[area.workflow_id].append(area)
    stages: dict[uuid.UUID, list[WorkflowStage]] = {i: [] for i in ids}
    for stage in db.scalars(
        select(WorkflowStage).where(WorkflowStage.workflow_id.in_(ids))
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    ):
        stages[stage.workflow_id].append(stage)
    flows: dict[uuid.UUID, list[WorkflowFlow]] = {i: [] for i in ids}
    if with_flows:
        for flow in db.scalars(
            select(WorkflowFlow).where(WorkflowFlow.workflow_id.in_(ids)).order_by(WorkflowFlow.created_at, WorkflowFlow.id)
        ):
            flows[flow.workflow_id].append(flow)
    loaded: dict[uuid.UUID, Loaded] = {}
    for workflow in workflows:
        resolved = resolve_rows(steps[workflow.id], lanes[workflow.id], flows[workflow.id])
        by_id = {str(s.id): s for s in steps[workflow.id]}
        loaded[workflow.id] = Loaded(
            workflow, [by_id[i] for i in resolved.order], lanes[workflow.id], areas[workflow.id], stages[workflow.id],
            flows[workflow.id], resolved,
        )
    return loaded


def load(db: Session, workflow: Workflow, *, with_flows: bool = True) -> Loaded:
    """One workflow's content."""
    return load_many(db, [workflow], with_flows=with_flows)[workflow.id]


def _uuid(value: str | None) -> uuid.UUID | None:
    return uuid.UUID(value) if value else None


def _step_out(step: WorkflowStep, held: Loaded, names: Mapping[str, str]) -> StepOut:
    """One step in its API shape."""
    eff = held.resolved.effective[str(step.id)]
    workflow = held.workflow
    return StepOut(
        id=step.id, project_id=step.project_id, organization_id=step.organization_id, unique_code=step.unique_code,
        name=step.name, description=step.description, step_type=step.step_type, flow_role=step.flow_role,
        event_look=held.resolved.event_looks.get(str(step.id)), parent_step_id=step.parent_step_id,
        position=step.position, depth=eff.depth, has_children=str(step.id) in held.resolved.containers,
        number=held.resolved.numbers[str(step.id)],
        lane_id=step.lane_id, stage_id=step.stage_id, effective_pool_id=_uuid(eff.pool_id),
        effective_lane_id=_uuid(eff.lane_id), effective_area_id=_uuid(eff.area_id),
        effective_stage_id=_uuid(eff.stage_id), pool_name=names.get(eff.pool_id or ""),
        lane_name=names.get(eff.lane_id or ""), area_name=names.get(eff.area_id or ""),
        stage_name=names.get(eff.stage_id or ""), bpmn_x=step.bpmn_x, bpmn_y=step.bpmn_y,
        call_target_id=step.called_workflow_id, workflow_id=workflow.id, workflow_code=workflow.unique_code,
        workflow_title=workflow.title, row_version=step.row_version, created_at=step.created_at,
        updated_at=step.updated_at,
    )


def _names(held: Loaded) -> dict[str, str]:
    """`{id: name}` of the lanes, areas and stages of a workflow."""
    return {
        **{str(lane.id): lane.name for lane in held.lanes}, **{str(a.id): a.name for a in held.areas},
        **{str(s.id): s.name for s in held.stages},
    }


def step_outs(db: Session, steps: Sequence[WorkflowStep]) -> list[StepOut]:
    """The API shapes of several steps, each with its effective place, in a fixed number of statements."""
    if not steps:
        return []
    workflows = list(db.scalars(
        select(Workflow).where(Workflow.id.in_({s.workflow_id for s in steps})).order_by(Workflow.id)
    ))
    loaded = load_many(db, workflows, with_flows=False)
    names = {workflow_id: _names(held) for workflow_id, held in loaded.items()}
    return [_step_out(step, loaded[step.workflow_id], names[step.workflow_id]) for step in steps]


def lane_out(lane: WorkflowLane) -> LaneOut:
    """The API shape of a lane, with its actor not yet resolved (`actors.fill` does that for a reader)."""
    actor_ref = None if lane.actor_type is None or lane.actor_id is None else (lane.actor_type, lane.actor_id)
    return LaneOut(
        id=lane.id, name=lane.name, kind=lane.kind, pool_id=lane.pool_id, area_id=lane.area_id, position=lane.position,
        actor_ref=actor_ref,
    )


def area_out(area: WorkflowArea) -> AreaOut:
    """The API shape of an area."""
    return AreaOut(
        id=area.id, name=area.name, position=area.position, line_above=area.line_above, line_label=area.line_label,
    )


def stage_out(stage: WorkflowStage) -> StageOut:
    """The API shape of a stage."""
    return StageOut(id=stage.id, name=stage.name, position=stage.position)


def flow_out(flow: WorkflowFlow) -> FlowOut:
    """The API shape of an explicit connection."""
    return FlowOut(
        id=flow.id, source_step_id=flow.source_step_id, target_step_id=flow.target_step_id, flow_kind=flow.flow_kind,
        label=flow.label,
    )


def content_out(db: Session, workflow: Workflow) -> ContentOut:
    """A workflow's live content with the outline read, in a fixed number of statements."""
    held = load(db, workflow)
    names = _names(held)
    return ContentOut(
        workflow_id=workflow.id, lane_label=workflow.lane_label, line_names=workflow.line_names,
        connection_routing=workflow.connection_routing, boundary_symbol=workflow.boundary_symbol,
        boundary_position=workflow.boundary_position,
        hidden_views=sorted(workflow.hidden_views), drawing_places=dict(workflow.drawing_places or {}),
        lanes=[lane_out(lane) for lane in held.lanes], areas=[area_out(a) for a in held.areas],
        stages=[stage_out(s) for s in held.stages], steps=[_step_out(s, held, names) for s in held.steps],
        flows=[flow_out(f) for f in held.flows],
        implied_flows=[
            ImpliedFlowOut(source_step_id=uuid.UUID(i.source_id), target_step_id=uuid.UUID(i.target_id), flow_kind=i.kind)
            for i in held.resolved.implied
        ],
    )


def outline_out(content: ContentOut) -> OutlineOut:
    """The steps of `content` as a tree, a step's children in their order, with the connections that apply to it."""
    nodes = {step.id: OutlineNode(step=step) for step in content.steps}
    roots: list[OutlineNode] = []
    for step in content.steps:
        parent = nodes.get(step.parent_step_id) if step.parent_step_id else None
        (roots if parent is None else parent.children).append(nodes[step.id])
    return OutlineOut(
        workflow_id=content.workflow_id, nodes=roots, flows=content.flows, implied_flows=content.implied_flows,
    )


def workflow_refs(db: Session, user: User, workflow_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, WorkflowRef]:
    """`{id: reference}` for the workflows that exist, locked where the caller cannot open the owner."""
    ids = set(workflow_ids)
    if not ids:
        return {}
    # query-order-ok: collected into a mapping keyed by workflow
    found = db.execute(
        select(Workflow, Project.code).outerjoin(Project, Project.id == Workflow.project_id).where(Workflow.id.in_(ids))
    ).all()
    openable = {
        project_id: can_open_project(db, user.id, project_id)
        for project_id in {w.project_id for w, _ in found if w.project_id}
    }
    return {
        w.id: WorkflowRef(id=w.id, locked=True) if w.project_id is not None and not openable[w.project_id] else WorkflowRef(
            id=w.id, unique_code=w.unique_code, title=w.title, project_id=w.project_id, organization_id=w.organization_id,
            from_project_code=project_code,
        )
        for w, project_code in found
    }


def _proposal_openable(
    workflow: Workflow, projects: Mapping[uuid.UUID, bool], organisations: Mapping[uuid.UUID, bool],
) -> bool:
    """Whether a derived workflow's owner is open to the viewer (project or organisation level)."""
    if workflow.project_id is not None:
        return projects[workflow.project_id]
    return workflow.organization_id is not None and organisations[workflow.organization_id]


def proposals_of(db: Session, user: User, workflow: Workflow) -> list[ProposalOut]:
    """The workflows drawn up from `workflow` that `user` may open, in code order: those of a project the person can open
    where the module is on, and the organisation's while its workflows are on."""
    found = list(db.scalars(
        select(Workflow).where(Workflow.derived_from_workflow_id == workflow.id).order_by(Workflow.unique_code, Workflow.id)
    ))
    if not found:
        return []
    projects = {w.project_id: w for w in found if w.project_id is not None}
    # query-order-ok: collected into a mapping keyed by project
    codes = {
        project_id: code for project_id, code in db.execute(select(Project.id, Project.code).where(Project.id.in_(projects)))
    } if projects else {}
    openable = {
        project_id: can_open_project(db, user.id, project_id)
        and is_module_subcomponent_enabled(db, project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
        for project_id in sorted(projects)
    }
    organisation_on = {
        w.organization_id: organization_workflows_enabled(db, w.organization_id) for w in found if w.organization_id
    }
    return [
        ProposalOut(
            id=w.id, unique_code=w.unique_code, title=w.title, project_id=w.project_id,
            organization_id=w.organization_id, from_project_code=codes.get(w.project_id) if w.project_id else None,
            status=w.status, perspective=w.perspective, adopted_at=w.adopted_at,
        )
        for w in found
        if _proposal_openable(w, openable, organisation_on)
    ]


def source_refs(db: Session, user: User, workflows: Sequence[Workflow]) -> dict[uuid.UUID, WorkflowRef]:
    """`{source id: reference}` for the workflows' sources."""
    return workflow_refs(db, user, [w.derived_from_workflow_id for w in workflows if w.derived_from_workflow_id])


def step_counts(db: Session, workflow_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Live steps per workflow."""
    ids = list(workflow_ids)
    # query-order-ok: fills a dict keyed by workflow id
    return {
        workflow_id: count for workflow_id, count in db.execute(
            select(WorkflowStep.workflow_id, func.count())
            .where(WorkflowStep.workflow_id.in_(ids), WorkflowStep.removed_at.is_(None))
            .group_by(WorkflowStep.workflow_id)
        ).all()
    }


def workflow_outs(db: Session, user: User, workflows: Sequence[Workflow]) -> list[WorkflowOut]:
    """The API shapes of several workflows in a fixed number of statements."""
    if not workflows:
        return []
    owners = principal_labels(db, [principal_ref(w.owner_type, w.owner_id) for w in workflows])
    steps = step_counts(db, (w.id for w in workflows))
    sources = source_refs(db, user, workflows)
    return [
        WorkflowOut(
            id=w.id, project_id=w.project_id, organization_id=w.organization_id, unique_code=w.unique_code, title=w.title,
            purpose=w.purpose, description=w.description, perspective=w.perspective,
            default_failure_description=w.default_failure_description,
            default_failure_step_id=w.default_failure_step_id, lane_label=w.lane_label, line_names=w.line_names,
            connection_routing=w.connection_routing, boundary_symbol=w.boundary_symbol,
            boundary_position=w.boundary_position,
            hidden_views=sorted(w.hidden_views),
            derived_from=sources.get(w.derived_from_workflow_id) if w.derived_from_workflow_id else None,
            adopted_at=w.adopted_at, status=w.status, has_pending_revision=w.approved_version_id is not None,
            owner=label_of(owners, w.owner_type, w.owner_id), step_count=steps.get(w.id, 0), row_version=w.row_version,
            created_at=w.created_at, updated_at=w.updated_at,
        )
        for w in workflows
    ]

