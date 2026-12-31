"""
Module: schemas.lifecycle_parts

Request and response shapes of the parts a record moves with (`services.lifecycle_parts`): the preview of an approval or a
withdrawal and the parts a withdrawal names.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class PartRefIn(BaseModel):
    """A part named in a withdrawal: its registered type and id."""

    artefact_type: str = Field(max_length=64)
    id: UUID


class LifecyclePartOut(BaseModel):
    """One part in a preview.

    Attributes:
        artefact_type / id / code / title: Which record it is.
        state / state_label: Its current state.
        target / target_label: The state the action moves it to, `None` when it cannot move.
        used_by: Codes of the other live records that use it.
        blocked: Why the caller may not move it, or `None`.
        offered: Whether the action takes it by default.
    """

    artefact_type: str
    id: UUID
    code: str
    title: str
    state: str
    state_label: str
    target: str | None
    target_label: str | None
    used_by: list[str]
    blocked: str | None
    offered: bool


class LifecyclePartsOut(BaseModel):
    """The parts an approval or a withdrawal of a record would move, in the order they move."""

    action: str
    parts: list[LifecyclePartOut]
