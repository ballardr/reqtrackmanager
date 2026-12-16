"""
Module: modules.workflow_capture.versions

The immutable copies of a workflow: building one from the live rows, keeping it, and reading it back.

Responsibilities:
- `content_of`: a workflow's fields, lanes, areas, stages, steps and explicit connections as plain values.
- `keep`: stores a copy with the next number; `approval_version`: the copy of the content now approved;
  `publishers_since_approval`: who published into a workflow.
- `shape`: a copy as the API shapes the live workflow has, so a page draws either the same way.

Design decisions:
- A copy holds the ids of the lanes, areas, stages and steps, so a restore can bring the same records back. Connections
  are not records and are held without ids. Owners, tags, links, comments and attachments are not content.
- A step entry holds only what the person set (`lane_id`, `stage_id`, `parent_id`, `bpmn_x`, `bpmn_y`); effective values
  and implied connections are read from the entries (`outline`), as for the live rows.
- Values are ordered so that two copies of the same content compare equal.
- The caller locks the workflow row before `keep`, which makes the numbering safe.

Dependencies: this module's models, schemas and `outline`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.workflow_capture import outline, workflow_types
from app.modules.workflow_capture.enums import (
    APPROVAL_EVENTS,
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    EventTrigger,
    FlowRole,
    LaneLabel,
    LineNames,
    VersionEvent,
)
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowArea,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import AreaOut, ContentOut, FlowOut, ImpliedFlowOut, LaneOut, StageOut, StepOut


def step_entry(s: WorkflowStep) -> dict[str, Any]:
    """A step as a copy holds it."""
    return {
        "id": str(s.id), "code": s.unique_code, "name": s.name, "description": s.description,
        "step_type": s.step_type, "flow_role": s.flow_role, "trigger": s.trigger, "trigger_detail": s.trigger_detail,
        "position": s.position,
        "parent_id": str(s.parent_step_id) if s.parent_step_id else None,
        "lane_id": str(s.lane_id) if s.lane_id else None, "stage_id": str(s.stage_id) if s.stage_id else None,
        "creator_id": str(s.creator_id), "created_at": s.created_at.isoformat(),
        "called_workflow_id": str(s.called_workflow_id) if s.called_workflow_id else None,
        "bpmn_x": s.bpmn_x, "bpmn_y": s.bpmn_y, "publish_key": str(s.publish_key),
    }


def lane_entry(lane: WorkflowLane) -> dict[str, Any]:
    """A pool or lane as a copy holds it."""
    return {
        "id": str(lane.id), "name": lane.name, "kind": lane.kind,
        "pool_id": str(lane.pool_id) if lane.pool_id else None,
        "area_id": str(lane.area_id) if lane.area_id else None, "position": lane.position,
        "publish_key": str(lane.publish_key), "actor_type": lane.actor_type,
        "actor_id": str(lane.actor_id) if lane.actor_id else None,
    }


def area_entry(a: WorkflowArea) -> dict[str, Any]:
    """An area as a copy holds it."""
    return {
        "id": str(a.id), "name": a.name, "position": a.position, "line_above": a.line_above,
        "line_label": a.line_label, "publish_key": str(a.publish_key),
    }


def stage_entry(stage: WorkflowStage) -> dict[str, Any]:
    """A stage as a copy holds it."""
    return {"id": str(stage.id), "name": stage.name, "position": stage.position, "publish_key": str(stage.publish_key)}


def flow_entries(flows: Iterable[WorkflowFlow]) -> list[dict[str, Any]]:
    """Connections as a copy holds them, ordered so that two copies of the same connections compare equal."""
    return sorted(
        (
            {
                "source_step_id": str(f.source_step_id), "target_step_id": str(f.target_step_id),
                "flow_kind": f.flow_kind, "label": f.label,
            }
            for f in flows
        ),
        key=lambda f: (f["source_step_id"], f["target_step_id"], f["flow_kind"], f["label"]),
    )


def content_of(db: Session, workflow: Workflow) -> dict[str, Any]:
    """The workflow's content as it stands, in a fixed number of statements. Deleted steps are not part of it."""
    db.flush()
    lanes = list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.workflow_id == workflow.id)
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ))
    areas = list(db.scalars(
        select(WorkflowArea).where(WorkflowArea.workflow_id == workflow.id)
        .order_by(WorkflowArea.position, WorkflowArea.created_at, WorkflowArea.id)
    ))
    stages = list(db.scalars(
        select(WorkflowStage).where(WorkflowStage.workflow_id == workflow.id)
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    ))
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id, WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.workflow_id == workflow.id)
        .order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ))
    return {
        "title": workflow.title,
        "purpose": workflow.purpose,
        "description": workflow.description,
        "lane_label": workflow.lane_label,
        "line_names": workflow.line_names,
        "connection_routing": workflow.connection_routing,
        "boundary_symbol": workflow.boundary_symbol,
        "boundary_position": workflow.boundary_position,
        **workflow_types.content_entry(db, workflow),
        "hidden_views": sorted(workflow.hidden_views),
        "drawing_places": dict(workflow.drawing_places or {}),
        "default_failure_description": workflow.default_failure_description,
        "default_failure_step_id": str(workflow.default_failure_step_id) if workflow.default_failure_step_id else None,
        "lanes": [lane_entry(lane) for lane in lanes],
        "areas": [area_entry(a) for a in areas],
        "stages": [stage_entry(stage) for stage in stages],
        "steps": [step_entry(s) for s in steps],
        "flows": flow_entries(flows),
    }


def keep(
    db: Session, workflow: Workflow, actor_id: uuid.UUID, event: VersionEvent, comment: str = "",
    *, content: dict[str, Any] | None = None, source_workflow_id: uuid.UUID | None = None,
    source_version_no: int | None = None,
) -> WorkflowVersion:
    """Stores a copy of the workflow (of `content` when the caller already read it). The source is given for a copy that
    a publish made. The caller commits."""
    latest = db.scalar(select(func.max(WorkflowVersion.version_no)).where(WorkflowVersion.workflow_id == workflow.id))
    version = WorkflowVersion(
        workflow_id=workflow.id, version_no=(latest or 0) + 1, event=event.value, comment=comment,
        content=content if content is not None else content_of(db, workflow), created_by=actor_id,
        created_at=datetime.now(UTC), source_workflow_id=source_workflow_id, source_version_no=source_version_no,
    )
    db.add(version)
    db.flush()
    return version


def latest_of(db: Session, workflow_id: uuid.UUID, *events: VersionEvent) -> WorkflowVersion | None:
    """The newest copy kept for any of `events`, or `None`."""
    return db.scalar(
        select(WorkflowVersion)
        .where(WorkflowVersion.workflow_id == workflow_id, WorkflowVersion.event.in_([e.value for e in events]))
        .order_by(WorkflowVersion.version_no.desc()).limit(1)
    )


def publishers_since_approval(db: Session, workflow_id: uuid.UUID) -> set[uuid.UUID]:
    """Who published content into the workflow since it was last approved."""
    approved = latest_of(db, workflow_id, *APPROVAL_EVENTS)
    return set(db.scalars(select(WorkflowVersion.created_by).where(
        WorkflowVersion.workflow_id == workflow_id,
        WorkflowVersion.event == VersionEvent.PUBLISHED_FROM_PROJECT.value,
        WorkflowVersion.version_no > (approved.version_no if approved else 0),
    ).order_by(WorkflowVersion.created_by)))


def approval_version(db: Session, workflow: Workflow, actor_id: uuid.UUID) -> WorkflowVersion:
    """The copy of an approved workflow's content: the one taken when it was approved, or a new one when none matches (an
    imported workflow whose history does not hold its content)."""
    content = content_of(db, workflow)
    found = latest_of(db, workflow.id, *APPROVAL_EVENTS)
    if found is not None and found.content == content:
        return found
    return keep(db, workflow, actor_id, VersionEvent.APPROVED, content=content)


def list_of(db: Session, workflow_id: uuid.UUID) -> list[WorkflowVersion]:
    """A workflow's copies, newest first."""
    return list(db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id)
        .order_by(WorkflowVersion.version_no.desc())
    ))


def shape(workflow: Workflow, version: WorkflowVersion) -> ContentOut:
    """The content of a copy in the API shapes of the live content. A step's code may be empty for a step that was
    imported with the history only. Effective places and implied connections are read from the copy's own steps."""
    content = version.content
    lanes = [
        LaneOut(
            id=uuid.UUID(lane["id"]), name=lane["name"], kind=lane["kind"],
            pool_id=uuid.UUID(lane["pool_id"]) if lane.get("pool_id") else None,
            area_id=uuid.UUID(lane["area_id"]) if lane.get("area_id") else None, position=lane["position"],
            actor_ref=(lane["actor_type"], uuid.UUID(lane["actor_id"])) if lane.get("actor_id") else None,
        )
        for lane in content["lanes"]
    ]
    areas = [
        AreaOut(
            id=uuid.UUID(a["id"]), name=a["name"], position=a["position"], line_above=a["line_above"],
            line_label=a["line_label"],
        )
        for a in content["areas"]
    ]
    stages = [
        StageOut(id=uuid.UUID(stage["id"]), name=stage["name"], position=stage["position"]) for stage in content["stages"]
    ]
    flows = [
        FlowOut(
            id=uuid.uuid5(version.id, f"flow:{number}"), source_step_id=uuid.UUID(f["source_step_id"]),
            target_step_id=uuid.UUID(f["target_step_id"]), flow_kind=f["flow_kind"], label=f["label"],
        )
        for number, f in enumerate(content["flows"])
    ]
    resolved = outline.resolve(*outline.inputs_of_content(content))
    names = {
        **{str(lane.id): lane.name for lane in lanes}, **{str(a.id): a.name for a in areas},
        **{str(s.id): s.name for s in stages},
    }
    by_id = {s["id"]: s for s in content["steps"]}
    steps = []
    for step_id in resolved.order:
        s = by_id[step_id]
        eff = resolved.effective[step_id]
        steps.append(StepOut(
            id=uuid.UUID(step_id), project_id=workflow.project_id, organization_id=workflow.organization_id,
            unique_code=s["code"] or "", name=s["name"], description=s["description"], step_type=s["step_type"],
            flow_role=s.get("flow_role", FlowRole.AUTOMATIC.value), trigger=s.get("trigger", EventTrigger.NONE.value),
            trigger_detail=s.get("trigger_detail", ""), event_look=resolved.event_looks.get(step_id),
            parent_step_id=uuid.UUID(s["parent_id"]) if s.get("parent_id") else None, position=s["position"],
            depth=eff.depth, has_children=step_id in resolved.containers, number=resolved.numbers[step_id],
            lane_id=uuid.UUID(s["lane_id"]) if s["lane_id"] else None,
            stage_id=uuid.UUID(s["stage_id"]) if s["stage_id"] else None,
            effective_pool_id=_uuid(eff.pool_id), effective_lane_id=_uuid(eff.lane_id),
            effective_area_id=_uuid(eff.area_id), effective_stage_id=_uuid(eff.stage_id),
            pool_name=names.get(eff.pool_id or ""), lane_name=names.get(eff.lane_id or ""),
            area_name=names.get(eff.area_id or ""), stage_name=names.get(eff.stage_id or ""),
            bpmn_x=s.get("bpmn_x"), bpmn_y=s.get("bpmn_y"), workflow_id=workflow.id,
            workflow_code=workflow.unique_code, workflow_title=content["title"], row_version=0,
            created_at=datetime.fromisoformat(s["created_at"]), updated_at=version.created_at,
            call_target_id=uuid.UUID(s["called_workflow_id"]) if s.get("called_workflow_id") else None,
        ))
    return ContentOut(
        workflow_id=workflow.id, lane_label=content.get("lane_label", LaneLabel.NAME.value),
        line_names=content.get("line_names", LineNames.HEADER.value),
        connection_routing=content.get("connection_routing", ConnectionRouting.MERGE.value),
        boundary_symbol=content.get("boundary_symbol", BoundarySymbol.CROSS.value),
        boundary_position=content.get("boundary_position", BoundaryPosition.ON_EDGE.value),
        hidden_views=list(content.get("hidden_views", [])), drawing_places=dict(content.get("drawing_places") or {}),
        lanes=lanes, areas=areas, stages=stages, steps=steps,
        flows=flows,
        implied_flows=[
            ImpliedFlowOut(source_step_id=uuid.UUID(i.source_id), target_step_id=uuid.UUID(i.target_id), flow_kind=i.kind)
            for i in resolved.implied
        ],
    )


def _uuid(value: str | None) -> uuid.UUID | None:
    return uuid.UUID(value) if value else None
