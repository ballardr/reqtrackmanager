"""
Module: modules.workflow_capture.schemas

The request and response shapes of the module's API.

Design decisions:
- An update names only the fields it changes (`model_fields_set`), and quotes the `row_version` it was based on.
- A list row (`WorkflowOut`, `StepOut`) derives from `ProjectScopedRow`, so a list widened to related projects can
  say where each row came from.
- `derived_from` is a reference that is `locked` when the caller cannot open its owner: it then carries no title.

Dependencies: `schemas.principal`, `schemas.project_scope`, this module's enums.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.modules.workflow_capture.constants import NAME_MAX, TEXT_MAX
from app.modules.workflow_capture.enums import DiagramKind, FlowKind, LaneKind, Perspective, StepType
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow

_NAME = Field(min_length=1, max_length=NAME_MAX)
_OPTIONAL_NAME = Field(default=None, min_length=1, max_length=NAME_MAX)


class WorkflowCreate(BaseModel):
    """A new workflow. It starts as a draft."""

    title: str = _NAME
    purpose: str = Field(default="", max_length=TEXT_MAX)
    description: str = Field(default="", max_length=TEXT_MAX)
    perspective: Perspective = Perspective.CURRENT
    derived_from_workflow_id: uuid.UUID | None = None
    owner: PrincipalRef | None = None


class WorkflowUpdate(BaseModel):
    """Changes to a workflow; an omitted field is unchanged."""

    row_version: int
    title: str | None = _OPTIONAL_NAME
    purpose: str | None = Field(default=None, max_length=TEXT_MAX)
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    perspective: Perspective | None = None
    derived_from_workflow_id: uuid.UUID | None = None
    owner: PrincipalRef | None = None


class DiagramCreate(BaseModel):
    """A new diagram of a workflow."""

    name: str = _NAME
    kind: DiagramKind = DiagramKind.WRITTEN
    is_primary: bool = False


class DiagramUpdate(BaseModel):
    """Changes to a diagram; an omitted field is unchanged."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    position: int | None = Field(default=None, ge=0)
    is_primary: bool | None = None


class LaneCreate(BaseModel):
    """A new pool or lane, added after the diagram's existing ones."""

    name: str = _NAME
    kind: LaneKind = LaneKind.LANE


class LaneUpdate(BaseModel):
    """Changes to a lane; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    kind: LaneKind | None = None
    position: int | None = Field(default=None, ge=0)


class StepCreate(BaseModel):
    """A new step, added after the diagram's existing ones unless `position` is given."""

    name: str = _NAME
    description: str = Field(default="", max_length=TEXT_MAX)
    step_type: StepType = StepType.TASK
    lane_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class StepUpdate(BaseModel):
    """Changes to a step; an omitted field is unchanged."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    step_type: StepType | None = None
    lane_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class FlowCreate(BaseModel):
    """A new connection between two steps of one diagram."""

    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: FlowKind = FlowKind.SEQUENCE
    label: str = Field(default="", max_length=NAME_MAX)


class FlowUpdate(BaseModel):
    """Changes to a flow; an omitted field is unchanged."""

    flow_kind: FlowKind | None = None
    label: str | None = Field(default=None, max_length=NAME_MAX)


class WorkflowRef(BaseModel):
    """Another workflow named by a record. `locked` means the caller cannot open it, so only its id is given."""

    id: uuid.UUID
    locked: bool = False
    unique_code: str | None = None
    title: str | None = None
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None


class WorkflowOut(ProjectScopedRow):
    """A workflow as a list row."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    unique_code: str
    title: str
    purpose: str
    description: str
    perspective: str
    derived_from: WorkflowRef | None = None
    status: str
    owner: PrincipalOut | None = None
    diagram_count: int = 0
    step_count: int = 0
    row_version: int
    created_at: datetime
    updated_at: datetime


class LaneOut(BaseModel):
    """A pool or lane."""

    id: uuid.UUID
    name: str
    kind: str
    position: int


class FlowOut(BaseModel):
    """A connection between two steps."""

    id: uuid.UUID
    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: str
    label: str


class StepOut(ProjectScopedRow):
    """A step, with where it sits."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    unique_code: str
    name: str
    description: str
    step_type: str
    position: int
    lane_id: uuid.UUID | None
    lane_name: str | None = None
    diagram_id: uuid.UUID
    diagram_name: str
    workflow_id: uuid.UUID
    workflow_code: str
    workflow_title: str
    row_version: int
    created_at: datetime
    updated_at: datetime


class DiagramOut(BaseModel):
    """A diagram with what it holds."""

    id: uuid.UUID
    workflow_id: uuid.UUID
    name: str
    kind: str
    position: int
    is_primary: bool
    row_version: int
    lanes: list[LaneOut] = Field(default_factory=list)
    steps: list[StepOut] = Field(default_factory=list)
    flows: list[FlowOut] = Field(default_factory=list)


class WorkflowDetailOut(WorkflowOut):
    """A workflow with its diagrams."""

    diagrams: list[DiagramOut] = Field(default_factory=list)


class CapabilitiesOut(BaseModel):
    """What the caller may change here."""

    manage_workflows: bool
