"""
Module: schemas.withdrawal

Request and response schemas of the standard end-state moves (`routers.withdrawal`): Withdraw, Abandon, Reinstate, Restart
and Reopen, the overlay an ended record carries and the reinstate window settings.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.record_outcome import OUTCOME_NOTE_LIMIT
from app.schemas.lifecycle_parts import PartRefIn
from app.schemas.stale_policy import StaleStateOut
from app.schemas.type_vocabulary import (
    EffectiveTypeOut,
    OrgTypeCreate,
    OrgTypeOut,
    OrgTypeUpdate,
    ProjectTypeCreate,
    ProjectTypeOut,
    ProjectTypeOverrideUpdate,
)


class WithdrawIn(BaseModel):
    """Withdraw an approved record or abandon one in a working state: a reason (chosen from the list, or a bare kind), a
    note and, for Superseded or Replaced, the successor. `parts` names the parts of a withdrawn record that are withdrawn with
    it, with the same reason and note (`services.lifecycle_parts`); it is ignored by Abandon."""

    reason_id: UUID | None = None
    reason_kind: str | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=OUTCOME_NOTE_LIMIT)
    successor_type: str | None = Field(default=None, max_length=64)
    successor_id: UUID | None = None
    parts: list[PartRefIn] = Field(default_factory=list, max_length=500)


class ArchiveIn(BaseModel):
    """The released archive call, accepted as Abandon or Withdraw: the note the move carries."""

    note: str | None = Field(default=None, max_length=OUTCOME_NOTE_LIMIT)


class CommentIn(BaseModel):
    """A comment for Reinstate (required), Restart or Reopen (optional)."""

    comment: str | None = Field(default=None, max_length=OUTCOME_NOTE_LIMIT)
    to: str | None = Field(default=None, max_length=40)


class OutcomeOut(BaseModel):
    """The overlay on a Withdrawn or Abandoned record, with whether and until when it may be reinstated (Withdrawn only)."""

    end_kind: str
    reason_kind: str | None
    reason_name: str | None
    note: str | None
    successor_type: str | None
    successor_id: UUID | None
    successor_label: str | None = None
    previous_state: str | None
    acted_by: UUID | None
    withdrawn_at: datetime
    window_days: int | None
    window_source: str
    reinstate_until: datetime | None
    can_reinstate: bool


class RestartedOut(BaseModel):
    """The new record a Restart of a Withdrawn record made, with how many of the old record's links it carries."""

    id: UUID
    code: str
    links_copied: int
    links_skipped: int


class EndStateOut(BaseModel):
    """What a record's end-state moves are right now: its state kind, its overlay and the moves the caller may make, and how
    many of its links point to a record that left force and wait for a person (`links_to_review`). `has_parts` says the type
    has parts that move with the record (`services.lifecycle_parts`). `restarted_as` is set
    on the response to a Restart that made a copy."""

    state: str
    kind: str | None
    outcome: OutcomeOut | None
    can_withdraw: bool
    can_abandon: bool = False
    can_reinstate: bool
    can_restart: bool
    reopen_to: list[str]
    links_to_review: int = 0
    has_parts: bool = False
    stale: StaleStateOut | None = None
    restarted_as: RestartedOut | None = None


class ReinstateWindowIn(BaseModel):
    """Set the reinstate window: days after a withdrawal (`0` never), or `null` for no limit."""

    days: int | None = Field(default=None, ge=0, le=36500)


class ReinstateWindowOut(BaseModel):
    """The reinstate window of one tier and the one in force."""

    has_setting: bool
    days: int | None
    effective_days: int | None
    effective_source: str


class ReasonOrgCreate(OrgTypeCreate):
    """A new organisation reason name over a kind; a name over Other may be limited to one end kind."""

    kind: str = Field(max_length=16)
    end_kind: str | None = Field(default=None, max_length=16)


class ReasonOrgUpdate(OrgTypeUpdate):
    """Partial change of an organisation reason (the kind is changed too)."""

    kind: str | None = Field(default=None, max_length=16)
    end_kind: str | None = Field(default=None, max_length=16)


class ReasonOrgOut(OrgTypeOut):
    """An organisation end reason."""

    kind: str
    end_kind: str | None = None


class ReasonEffectiveOut(EffectiveTypeOut):
    """One reason of a project's effective list."""

    kind: str | None = None
    end_kind: str | None = None


class ReasonProjectCreate(ProjectTypeCreate):
    """A reason of a project's own."""

    kind: str = Field(max_length=16)
    end_kind: str | None = Field(default=None, max_length=16)


class ReasonProjectOverride(ProjectTypeOverrideUpdate):
    """Partial override of a reason in one project (the kind stays the organisation's)."""


class ReasonProjectOut(ProjectTypeOut):
    """A raw project reason row."""

    kind: str | None = None
    end_kind: str | None = None
