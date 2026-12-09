"""
Module: modules.workflow_capture.versions

The immutable copies of a workflow: building one from the live rows, keeping it, and reading it back.

Responsibilities:
- `content_of`: a workflow's fields, diagrams (with their drawings), lanes, stages, steps and
  connections as plain values.
- `keep`: stores a copy with the next number; `activation_version`: the copy of the content now active;
  `publishers_since_activation`: who published into a workflow.
- `shape`: a copy as the API shapes the live workflow has, so a page draws either the same way.

Design decisions:
- A copy holds the ids of the diagrams, lanes, stages and steps, so a restore can bring the same records back. Connections are
  not records and are held without ids. Owners, tags, links, comments and attachments are not content.
- Values are ordered so that two copies of the same content compare equal.
- The caller locks the workflow row before `keep`, which makes the numbering safe.

Dependencies: this module's models and schemas.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.modules.workflow_capture.enums import DiagramKind, LaneLabel, VersionEvent
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import DiagramOut, FlowOut, LaneOut, StageOut, StepOut


def content_of(db: Session, workflow: Workflow) -> dict[str, Any]:
    """The workflow's content as it stands, in a fixed number of statements. Deleted steps are not part of it."""
    db.flush()
    diagrams = list(db.scalars(
        select(WorkflowDiagram).options(undefer(WorkflowDiagram.diagram_xml))
        .where(WorkflowDiagram.workflow_id == workflow.id)
        .order_by(WorkflowDiagram.position, WorkflowDiagram.created_at, WorkflowDiagram.id)
    ))
    ids = [d.id for d in diagrams]
    lanes = list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id.in_(ids))
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    )) if ids else []
    blueprints = [d.id for d in diagrams if d.kind == DiagramKind.SERVICE_BLUEPRINT.value]
    stages = list(db.scalars(
        select(WorkflowStage).where(WorkflowStage.diagram_id.in_(blueprints))
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    )) if blueprints else []
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    )) if ids else []
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.diagram_id.in_(ids)).order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    )) if ids else []
    return {
        "title": workflow.title,
        "purpose": workflow.purpose,
        "description": workflow.description,
        "perspective": workflow.perspective,
        "lane_label": workflow.lane_label,
        "default_failure_description": workflow.default_failure_description,
        "default_failure_step_id": str(workflow.default_failure_step_id) if workflow.default_failure_step_id else None,
        "derived_from_workflow_id": str(workflow.derived_from_workflow_id) if workflow.derived_from_workflow_id else None,
        "diagrams": [
            {
                "id": str(d.id), "name": d.name, "kind": d.kind, "position": d.position, "is_primary": d.is_primary,
                "diagram_xml": d.diagram_xml, "publish_key": str(d.publish_key),
                "lanes": [
                    {
                        "id": str(lane.id), "name": lane.name, "kind": lane.kind, "area": lane.area,
                        "position": lane.position, "element_id": lane.diagram_element_id,
                        "publish_key": str(lane.publish_key), "actor_type": lane.actor_type,
                        "actor_id": str(lane.actor_id) if lane.actor_id else None,
                    }
                    for lane in lanes if lane.diagram_id == d.id
                ],
                "stages": [
                    {
                        "id": str(stage.id), "name": stage.name, "position": stage.position,
                        "publish_key": str(stage.publish_key),
                    }
                    for stage in stages if stage.diagram_id == d.id
                ],
                "steps": [
                    {
                        "id": str(s.id), "code": s.unique_code, "name": s.name, "description": s.description,
                        "step_type": s.step_type, "position": s.position,
                        "lane_id": str(s.lane_id) if s.lane_id else None,
                        "stage_id": str(s.stage_id) if s.stage_id else None, "creator_id": str(s.creator_id),
                        "created_at": s.created_at.isoformat(), "element_id": s.diagram_element_id,
                        "called_diagram_id": str(s.called_diagram_id) if s.called_diagram_id else None,
                        "publish_key": str(s.publish_key),
                    }
                    for s in steps if s.diagram_id == d.id
                ],
                "flows": sorted(
                    (
                        {
                            "source_step_id": str(f.source_step_id), "target_step_id": str(f.target_step_id),
                            "flow_kind": f.flow_kind, "label": f.label, "element_id": f.diagram_element_id,
                        }
                        for f in flows if f.diagram_id == d.id
                    ),
                    key=lambda f: (f["source_step_id"], f["target_step_id"], f["flow_kind"], f["label"]),
                ),
            }
            for d in diagrams
        ],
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


def latest_of(db: Session, workflow_id: uuid.UUID, event: VersionEvent) -> WorkflowVersion | None:
    """The newest copy kept for `event`, or `None`."""
    return db.scalar(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id, WorkflowVersion.event == event.value)
        .order_by(WorkflowVersion.version_no.desc()).limit(1)
    )


def publishers_since_activation(db: Session, workflow_id: uuid.UUID) -> set[uuid.UUID]:
    """Who published content into the workflow since it was last activated."""
    activated = latest_of(db, workflow_id, VersionEvent.ACTIVATED)
    return set(db.scalars(select(WorkflowVersion.created_by).where(
        WorkflowVersion.workflow_id == workflow_id,
        WorkflowVersion.event == VersionEvent.PUBLISHED_FROM_PROJECT.value,
        WorkflowVersion.version_no > (activated.version_no if activated else 0),
    ).order_by(WorkflowVersion.created_by)))


def activation_version(db: Session, workflow: Workflow, actor_id: uuid.UUID) -> WorkflowVersion:
    """The copy of an active workflow's content: the one taken when it was activated, or a new one when none matches (an
    imported workflow whose history does not hold its content)."""
    content = content_of(db, workflow)
    found = latest_of(db, workflow.id, VersionEvent.ACTIVATED)
    if found is not None and found.content == content:
        return found
    return keep(db, workflow, actor_id, VersionEvent.ACTIVATED, content=content)


def list_of(db: Session, workflow_id: uuid.UUID) -> list[WorkflowVersion]:
    """A workflow's copies, newest first."""
    return list(db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id)
        .order_by(WorkflowVersion.version_no.desc())
    ))


def shape(workflow: Workflow, version: WorkflowVersion) -> list[DiagramOut]:
    """The diagrams of a copy in the API shapes of live ones. A step's code may be empty for a step that was imported
    with the history only."""
    content = version.content
    diagrams = []
    for d in content["diagrams"]:
        lane_names = {lane["id"]: lane["name"] for lane in d["lanes"]}
        stage_names = {stage["id"]: stage["name"] for stage in d["stages"]}
        diagram_id = uuid.UUID(d["id"])
        diagrams.append(DiagramOut(
            id=diagram_id, workflow_id=workflow.id, name=d["name"], kind=d["kind"], position=d["position"],
            is_primary=d["is_primary"], row_version=0, lane_label=content.get("lane_label", LaneLabel.NAME.value),
            lanes=[
                LaneOut(
                    id=uuid.UUID(lane["id"]), name=lane["name"], kind=lane["kind"], area=lane["area"],
                    position=lane["position"], diagram_element_id=lane["element_id"],
                    actor_ref=(lane["actor_type"], uuid.UUID(lane["actor_id"])) if lane.get("actor_id") else None,
                )
                for lane in d["lanes"]
            ],
            stages=[
                StageOut(id=uuid.UUID(stage["id"]), name=stage["name"], position=stage["position"])
                for stage in d["stages"]
            ],
            steps=[
                StepOut(
                    id=uuid.UUID(s["id"]), project_id=workflow.project_id, organization_id=workflow.organization_id,
                    unique_code=s["code"] or "", name=s["name"], description=s["description"], step_type=s["step_type"],
                    position=s["position"], lane_id=uuid.UUID(s["lane_id"]) if s["lane_id"] else None,
                    lane_name=lane_names.get(s["lane_id"]),
                    stage_id=uuid.UUID(s["stage_id"]) if s["stage_id"] else None,
                    stage_name=stage_names.get(s["stage_id"]), diagram_id=diagram_id, diagram_name=d["name"],
                    workflow_id=workflow.id, workflow_code=workflow.unique_code, workflow_title=content["title"],
                    row_version=0, created_at=datetime.fromisoformat(s["created_at"]), updated_at=version.created_at,
                    diagram_element_id=s["element_id"],
                    call_target_id=uuid.UUID(s["called_diagram_id"]) if s.get("called_diagram_id") else None,
                )
                for s in d["steps"]
            ],
            flows=[
                FlowOut(
                    id=uuid.uuid5(version.id, f"{d['id']}:{number}"),
                    source_step_id=uuid.UUID(f["source_step_id"]), target_step_id=uuid.UUID(f["target_step_id"]),
                    flow_kind=f["flow_kind"], label=f["label"], diagram_element_id=f["element_id"],
                )
                for number, f in enumerate(d["flows"])
            ],
        ))
    return diagrams
