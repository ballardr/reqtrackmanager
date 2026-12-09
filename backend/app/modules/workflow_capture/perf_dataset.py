"""
Module: modules.workflow_capture.perf_dataset

The dataset generators for the `workflow` and `workflow_step` types: workflows with a written diagram and two lanes,
then steps in those diagrams joined by sequence flows, each with comments, tags, places, links, audit events and the
sequence counter.

Design decisions:
- Steps are shared out evenly among the project's generated diagrams, in outline order.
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
from app.modules.workflow_capture.enums import LaneLabel, Perspective, StepType, WorkflowStatus
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowFlow, WorkflowLane, WorkflowStep
from app.services.perf_dataset import textgen
from app.services.perf_dataset.context import PerfProjectContext
from app.services.perf_dataset.records import RecordBatch, add_comments, add_tags, created_at, link_to_earlier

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
    """Writes the project's workflows, each with one written diagram and two lanes.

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
    batch = RecordBatch.start(ctx, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX, Workflow)
    for number in range(count):
        creator, created = rng.choice(ctx.user_ids), created_at(rng)
        title = textgen.title(rng)
        proposed = number > 0 and rng.random() < 0.2
        owner = rng.choice(ctx.user_ids) if rng.random() < 0.6 else None
        record_id = batch.add(
            {
                "organization_id": None, "title": title, "purpose": textgen.sentences(rng, rng.randint(1, 2)),
                "description": textgen.paragraphs(rng, empty_chance=0.2, short_max=3),
                "perspective": (Perspective.PROPOSED if proposed else Perspective.CURRENT).value,
                "default_failure_description": textgen.sentences(rng, 1) if rng.random() < 0.5 else "",
                "default_failure_step_id": None,
                "derived_from_workflow_id": rng.choice(batch.ids) if proposed else None,
                "lane_label": LaneLabel.NAME.value,
                "status": WorkflowStatus.DRAFT.value, "owner_type": "user" if owner else None, "owner_id": owner,
                "row_version": 1,
            },
            creator=creator, at=created, title=title,
        )
        diagram_id = batch.new_id()
        batch.satellite(WorkflowDiagram, {
            "id": diagram_id, "workflow_id": record_id, "name": "Outline", "kind": "written", "position": 0,
            "is_primary": True, "row_version": 1, "created_at": created, "updated_at": created,
        })
        for position, name in enumerate(("Requester", "Handler")):
            batch.satellite(WorkflowLane, {
                "id": batch.new_id(), "diagram_id": diagram_id, "name": name, "kind": "lane", "position": position,
                "created_at": created, "updated_at": created,
            })
    batch.write()
    add_comments(ctx, batch, RecordComment, "record_id", extra=_comment_extra(ctx, WORKFLOW_ARTEFACT_TYPE))
    add_tags(ctx, batch)
    link_to_earlier(ctx, batch, [("requirement", 0.5), ("pain_point", 0.5)], degree_scale=0.5)
    return _written(ctx, start)


def _diagrams_with_lanes(ctx: PerfProjectContext) -> list[tuple]:
    """`(diagram id, lane ids)` of the project's generated diagrams, in workflow code order."""
    rows = ctx.db.execute(
        select(WorkflowDiagram.id, WorkflowLane.id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
        .join(WorkflowLane, WorkflowLane.diagram_id == WorkflowDiagram.id)
        .where(Workflow.project_id == ctx.project_uuid)
        .order_by(Workflow.unique_code, WorkflowLane.position)
    ).all()
    found: dict = {}
    for diagram_id, lane_id in rows:
        found.setdefault(diagram_id, []).append(lane_id)
    return list(found.items())


def generate_steps(ctx: PerfProjectContext) -> dict[str, int]:
    """Writes steps into the project's generated diagrams, joined in order by sequence flows.

    Args:
        ctx: The project's context.

    Returns:
        Rows written by table name.
    """
    rng = ctx.rng
    diagrams = _diagrams_with_lanes(ctx)
    count = ctx.spec.ratios.count_for(STEP_ARTEFACT_TYPE, len(ctx.shared.get("requirement", [])))
    if count == 0 or not diagrams:
        return {}
    start = dict(ctx.counts)
    batch = RecordBatch.start(ctx, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX, WorkflowStep)
    previous: dict = {}
    positions: dict = {}
    for number in range(count):
        diagram_id, lanes = diagrams[number % len(diagrams)]
        creator, created = rng.choice(ctx.user_ids), created_at(rng)
        name = textgen.title(rng)
        position = positions.get(diagram_id, 0)
        positions[diagram_id] = position + 1
        record_id = batch.add(
            {
                "organization_id": None, "diagram_id": diagram_id, "name": name,
                "description": textgen.paragraphs(rng, empty_chance=0.4, short_max=2),
                "step_type": rng.choice(_ACTIVITIES).value, "position": position, "lane_id": rng.choice(lanes),
                "removed_at": None, "row_version": 1,
            },
            creator=creator, at=created, title=name,
        )
        if diagram_id in previous:
            batch.satellite(WorkflowFlow, {
                "id": batch.new_id(), "diagram_id": diagram_id, "source_step_id": previous[diagram_id],
                "target_step_id": record_id, "flow_kind": "sequence", "label": "", "created_at": created,
                "updated_at": created,
            })
        previous[diagram_id] = record_id
    batch.write()
    add_comments(ctx, batch, RecordComment, "record_id", mean=0.2, extra=_comment_extra(ctx, STEP_ARTEFACT_TYPE))
    add_tags(ctx, batch)
    link_to_earlier(ctx, batch, [("requirement", 0.6), ("pain_point", 0.4)], degree_scale=0.3)
    return _written(ctx, start)
