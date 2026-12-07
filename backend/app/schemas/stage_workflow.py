"""
Module: schemas.stage_workflow

Request and response shapes for stage workflows (`routers.stage_workflows`) and the stage
transition request (`routers.projects.stages`).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models.enums import StagePhaseKind
from app.models.stage_workflow import MAX_WORKFLOW_NAME_LENGTH
from app.schemas.principal import PrincipalOut, PrincipalRef


class PhaseWrite(BaseModel):
    """A status in a workflow being saved; `id` is set for an existing status so it keeps its identity."""

    id: UUID | None = None
    name: str = Field(max_length=MAX_WORKFLOW_NAME_LENGTH)
    kind: StagePhaseKind


class WorkflowWrite(BaseModel):
    """Create or replace a workflow: its name and its statuses in order (the first is the start)."""

    name: str = Field(max_length=MAX_WORKFLOW_NAME_LENGTH)
    phases: list[PhaseWrite]


class PhaseOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    name: str
    kind: StagePhaseKind
    sort_order: int


class WorkflowUsageOut(BaseModel):
    """Who follows a workflow: in a project, that project's stage names and counts; at the organisation tier, counts only."""

    stage_names: list[str]
    stage_count: int
    track_count: int
    project_count: int


class WorkflowOut(BaseModel):
    id: UUID
    name: str
    scope: Literal["organisation", "project"]
    sort_order: int
    phases: list[PhaseOut]
    in_use: bool
    used_by: WorkflowUsageOut
    # In a project's list, the names of the governance profiles that require the workflow (it cannot be hidden).
    required_by: list[str] = Field(default_factory=list)
    # In a project's list, whether the workflow may be chosen for a stage or track. A workflow that may not is listed
    # because a stage or track follows it, or because it is the project's own and not in effect.
    offered: bool = True
    # The project's own workflow, kept while the organisation does not allow the project its own; it can only be deleted.
    not_in_effect: bool = False
    # In a project's list, a parent project's workflow: it is changed there, not here.
    inherited: bool = False


class HiddenWorkflowOut(BaseModel):
    id: UUID
    name: str


class RestoreWorkflowsRequest(BaseModel):
    """Workflows to show again; omit to restore every hidden one."""

    workflow_ids: list[UUID] | None = None


class StageTransitionRequest(BaseModel):
    """Move a stage to a status of its workflow. `cascade_to_requirements` applies only when the status
    is a closed one (it marks the stage's approved requirements completed)."""

    phase_id: UUID
    cascade_to_requirements: bool = False


class ComponentPhasesSettingSet(BaseModel):
    """Set the project's own component-statuses switch; `null` follows the nearest ancestor."""

    mode: Literal["on", "off"] | None = None


class ComponentTrackUpdate(BaseModel):
    """Change one component's track for a stage. Only the fields sent change: `workflow_id` null returns to the
    stage's workflow, `owner` null clears the owner."""

    workflow_id: UUID | None = None
    not_applicable: bool | None = None
    owner: PrincipalRef | None = None


class UnavailablePhaseOut(BaseModel):
    """A status of the workflow a stage or track cannot move to now, with the reason a picker shows. A status of the
    workflow that is neither the current one nor listed here is reachable."""

    phase_id: UUID
    reason: str
    # True when the phase's kind is turned off in the project, false when it is not reachable from the current kind.
    turned_off: bool = False


class ComponentTrackOut(BaseModel):
    """One component's standing in one stage (a component with no stored row shows the stage's defaults)."""

    component_id: UUID
    stage_id: UUID
    workflow_id: UUID
    workflow_name: str
    phase_id: UUID
    phase_name: str
    phase_kind: StagePhaseKind
    not_applicable: bool
    customised: bool
    owner: PrincipalOut | None = None
    approved_at: datetime | None = None
    completed_at: datetime | None = None
    previous_closed: bool
    can_move: bool
    unavailable_phases: list[UnavailablePhaseOut] = Field(default_factory=list)


class ComponentPhasesOut(BaseModel):
    """The project's component-statuses state: the effective mode, its own setting and, when on, every track."""

    mode: Literal["on", "off"]
    own_mode: Literal["on", "off"] | None
    inherited: bool
    tracks: list[ComponentTrackOut]


class PhasePlanSet(BaseModel):
    """Set or clear the expected range of one status of a stage (`component_id` null) or of a component's track.
    Both dates null clears the range."""

    phase_id: UUID
    component_id: UUID | None = None
    expected_from: date | None = None
    expected_to: date | None = None


class PhaseRange(BaseModel):
    """The expected range of one status; both dates null clears it."""

    phase_id: UUID
    expected_from: date | None = None
    expected_to: date | None = None


class PhaseRangesSet(BaseModel):
    """Set or clear the expected ranges of several statuses of one stage (`component_id` null) or of one component's track."""

    component_id: UUID | None = None
    ranges: list[PhaseRange] = Field(min_length=1, max_length=100)

    @field_validator("ranges")
    @classmethod
    def _one_range_per_status(cls, ranges: list[PhaseRange]) -> list[PhaseRange]:
        """Raises `ValueError` when a status is named twice, since only one of its ranges could be kept."""
        if len({r.phase_id for r in ranges}) != len(ranges):
            raise ValueError("Each status may be listed once.")
        return ranges


class PhasePlanOut(BaseModel):
    """A status's expected range (calendar dates) and actual start and completion (UTC instants)."""

    stage_id: UUID
    component_id: UUID | None
    phase_id: UUID
    expected_from: date | None
    expected_to: date | None
    started_at: datetime | None
    completed_at: datetime | None


class PhaseReminderSettingSet(BaseModel):
    """Set the project's own reminder lead time in days; `null` follows the nearest ancestor."""

    lead_days: int | None = Field(default=None, ge=0, le=365)


class PhasePlansOut(BaseModel):
    """The project's status schedule: every stored plan and the reminder lead time that applies."""

    lead_days: int
    own_lead_days: int | None
    inherited: bool
    plans: list[PhasePlanOut]


class StageUsageOut(BaseModel):
    """Whether the project uses its stages beyond the default one (a navigation hint)."""

    in_use: bool


class StagePreviewOut(BaseModel):
    """What one stage holds, for a preview before it is deleted or its workflow is changed.

    `requirements` and `change_request_proposals` are the records that target the stage: a delete moves them to the stage
    chosen with `reassign_to`. `component_tracks` and `status_schedule_rows` are removed with the stage. `baselines`
    are immutable history: any one refuses a delete. `can_delete` and `delete_blocked_reason` say whether a delete would
    be refused now for a reason of the stage itself (a baseline, or the project's only stage).
    """

    stage_id: UUID
    requirements: int
    change_request_proposals: int
    component_tracks: int
    status_schedule_rows: int
    baselines: int
    can_delete: bool
    delete_blocked_reason: str | None = None
