"""
Module: modules.workflow_capture.perf_dataset

The dataset generators for the `workflow` and `workflow_step` types: workflows with two lanes, then
steps in those workflows, each with comments, tags, places, links, audit events and the sequence counter.

Design decisions:
- Steps are shared out evenly among the project's generated workflows, as top-level steps in outline order; the
  connections between them are implied by the outline, so no explicit flow rows are written.
- Generated records are project-owned; organisation-owned workflows are not generated (their number does not grow with a
  project).

Dependencies: `perf_dataset.records`, this module's models.
"""

from __future__ import annotations

from sqlalchemy import select

from app.models.record_comment import RecordComment
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
)
from app.modules.workflow_capture.enums import (
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    LaneLabel,
    LineNames,
    StepType,
    WorkflowStatus,
)
from app.modules.workflow_capture.models import (
    ProjectWorkflowType,
    Workflow,
    WorkflowLane,
    WorkflowStep,
    WorkflowTypeDefinition,
)
from app.services.perf_dataset import textgen
from app.services.perf_dataset.context import PerfProjectContext
from app.services.perf_dataset.records import (
    RecordBatch,
    add_comments,
    add_tags,
    created_at,
    link_to_earlier,
    project_type_ids,
)

_ACTIVITIES = (
    StepType.TASK, StepType.USER_TASK, StepType.SERVICE_TASK, StepType.MANUAL_TASK, StepType.EXCLUSIVE_GATEWAY,
)


def _written(ctx: PerfProjectContext, start: dict[str, int]) -> dict[str, int]:
    """Rows written since `start`, by table name."""
    return {table: ctx.counts.get(table, 0) - start.get(table, 0) for table in ctx.counts}


def _comment_extra(ctx: PerfProjectContext, artefact_type: str) -> dict:
    """The columns of the shared record comment besides those `add_comments` fills."""
    return {"project_id": ctx.project_uuid, "organization_id": None, "artefact_type": artefact_type, "pin_id": None}


def generate_workflows(ctx: PerfProjectContext) -> dict[str, int]:
    """Writes the project's workflows, each with two lanes.

    Args:
        ctx: The project's context.

    Returns:
        Rows written by table name.
    """
    rng = ctx.rng
    count = ctx.spec.ratios.count_for(WORKFLOW_ARTEFACT_TYPE, len(ctx.shared.get("requirement", [])))
    if count == 0:
        return {}
    start = dict(ctx.counts)
    type_ids = project_type_ids(ctx, ProjectWorkflowType, WorkflowTypeDefinition)
    batch = RecordBatch.start(ctx, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX, Workflow)
    for _ in range(count):
        creator, created = rng.choice(ctx.user_ids), created_at(rng)
        title = textgen.title(rng)
        owner = rng.choice(ctx.user_ids) if rng.random() < 0.6 else None
        record_id = batch.add(
            {
                "organization_id": None, "title": title, "purpose": textgen.sentences(rng, rng.randint(1, 2)),
                "description": textgen.paragraphs(rng, empty_chance=0.2, short_max=3),
                "default_failure_description": textgen.sentences(rng, 1) if rng.random() < 0.5 else "",
                "default_failure_step_id": None,
                "project_type_id": rng.choice(type_ids) if type_ids and rng.random() < 0.8 else None, "org_type_id": None,
                "lane_label": LaneLabel.NAME.value, "line_names": LineNames.HEADER.value,
                "connection_routing": ConnectionRouting.MERGE.value, "hidden_views": [], "drawing_places": {},
                "boundary_symbol": BoundarySymbol.CROSS.value, "boundary_position": BoundaryPosition.ON_EDGE.value,
                "status": WorkflowStatus.DRAFT.value, "owner_type": "user" if owner else None, "owner_id": owner,
                "row_version": 1,
            },
            creator=creator, at=created, title=title,
        )
        for position, name in enumerate(("Requester", "Handler")):
            batch.satellite(WorkflowLane, {
                "id": batch.new_id(), "workflow_id": record_id, "name": name, "kind": "lane", "position": position,
                "created_at": created, "updated_at": created,
            })
    batch.write()
    add_comments(ctx, batch, RecordComment, "record_id", extra=_comment_extra(ctx, WORKFLOW_ARTEFACT_TYPE))
    add_tags(ctx, batch)
    link_to_earlier(ctx, batch, [("requirement", 0.5), ("pain_point", 0.5)], degree_scale=0.5)
    return _written(ctx, start)


def _workflows_with_lanes(ctx: PerfProjectContext) -> list[tuple]:
    """`(workflow id, lane ids)` of the project's generated workflows, in workflow code order."""
    rows = ctx.db.execute(
        select(Workflow.id, WorkflowLane.id)
        .join(WorkflowLane, WorkflowLane.workflow_id == Workflow.id)
        .where(Workflow.project_id == ctx.project_uuid)
        .order_by(Workflow.unique_code, WorkflowLane.position)
    ).all()
    found: dict = {}
    for workflow_id, lane_id in rows:
        found.setdefault(workflow_id, []).append(lane_id)
    return list(found.items())


def generate_steps(ctx: PerfProjectContext) -> dict[str, int]:
    """Writes steps into the project's generated workflows, in outline order.

    Args:
        ctx: The project's context.

    Returns:
        Rows written by table name.
    """
    rng = ctx.rng
    workflows = _workflows_with_lanes(ctx)
    count = ctx.spec.ratios.count_for(STEP_ARTEFACT_TYPE, len(ctx.shared.get("requirement", [])))
    if count == 0 or not workflows:
        return {}
    start = dict(ctx.counts)
    batch = RecordBatch.start(ctx, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX, WorkflowStep)
    positions: dict = {}
    for number in range(count):
        workflow_id, lanes = workflows[number % len(workflows)]
        creator, created = rng.choice(ctx.user_ids), created_at(rng)
        name = textgen.title(rng)
        position = positions.get(workflow_id, 0)
        positions[workflow_id] = position + 1
        batch.add(
            {
                "organization_id": None, "workflow_id": workflow_id, "name": name,
                "description": textgen.paragraphs(rng, empty_chance=0.4, short_max=2),
                "step_type": rng.choice(_ACTIVITIES).value, "flow_role": "automatic", "trigger": "none", "trigger_detail": "",
                "position": position, "lane_id": rng.choice(lanes),
                "removed_at": None, "row_version": 1,
            },
            creator=creator, at=created, title=name,
        )
    batch.write()
    add_comments(ctx, batch, RecordComment, "record_id", mean=0.2, extra=_comment_extra(ctx, STEP_ARTEFACT_TYPE))
    add_tags(ctx, batch)
    link_to_earlier(ctx, batch, [("requirement", 0.6), ("pain_point", 0.4)], degree_scale=0.3)
    return _written(ctx, start)
