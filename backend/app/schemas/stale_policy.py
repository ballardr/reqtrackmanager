"""
Module: schemas.stale_policy

Request and response schemas of the stale record policy (`routers.stale_policy`): the threshold rows of an organisation and of
a project, the thresholds in force for each record type, and the standing of one record (`StaleStateOut`).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.stale_policy import MAX_STALE_DAYS


class StaleRowIn(BaseModel):
    """Set one record type's thresholds (or every type's, with `*`): whole days without activity before the reminder
    (required) and before the automatic abandon (optional, later than the reminder)."""

    artefact_type: str = Field(max_length=64)
    remind_after_days: int = Field(ge=1, le=MAX_STALE_DAYS)
    abandon_after_days: int | None = Field(default=None, ge=2, le=MAX_STALE_DAYS)
    post_comment: bool = False
    abandon_reason_id: UUID | None = None


class StaleRowOut(BaseModel):
    """One stored threshold row of a tier."""

    artefact_type: str
    remind_after_days: int | None
    abandon_after_days: int | None
    post_comment: bool
    abandon_reason_id: UUID | None


class StaleEffectiveOut(BaseModel):
    """The thresholds in force for one record type of the owner, with the source that decided each, so a screen shows where
    a value comes from. `profile_names` names the governance profiles behind a `profile` source. `specific` says some source
    gives the type thresholds of its own, rather than the `*` row alone."""

    artefact_type: str
    label: str
    remind_after_days: int | None
    abandon_after_days: int | None
    post_comment: bool
    remind_source: str | None
    abandon_source: str | None
    profile_names: list[str]
    specific: bool


class StaleTypeOut(BaseModel):
    """A record type a threshold may be set for: `*` (every type) first, then the types with a working state."""

    artefact_type: str
    label: str
    can_abandon: bool


class StaleReasonOut(BaseModel):
    """An organisation end reason an automatic abandon may name."""

    id: UUID
    name: str


class StalePolicyOut(BaseModel):
    """A tier's own rows, what is in force for every record type that has a working state, the types a row may be set for
    and the reasons an automatic abandon may name."""

    rows: list[StaleRowOut]
    effective: list[StaleEffectiveOut]
    types: list[StaleTypeOut]
    reasons: list[StaleReasonOut]


class StaleStateOut(BaseModel):
    """A record's standing under its stale policy: when it was last touched and when the reminder and the automatic abandon
    fall due. Present only for a record in a working state that a policy applies to."""

    last_activity_at: datetime
    idle_days: int
    remind_after_days: int
    abandon_after_days: int | None
    remind_at: datetime
    abandon_at: datetime | None
    reminded_at: datetime | None
    remind_source: str | None
    abandon_source: str | None
    reminder_due: bool
    can_confirm: bool
