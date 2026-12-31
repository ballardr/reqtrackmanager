"""
Module: modules.decisions.comparisons.schemas

Request and response models of the options comparison API.

Design decisions:
- An update and a move quote the `row_version` they were based on; a stale one is refused.
- `ComparisonOut` is built by the router (names, lock, overdue mark and the legal next states are not columns).
- Scoring settings are read here and changed with the matrix they belong to.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.models.assessment import ScoringMode, WeightingMethod
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import OptionsComparison
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow

#: The most characters of a reason or an approval comment.
REASON_LIMIT = 10_000
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=REASON_LIMIT)]


class ComparisonCreate(BaseModel):
    """A new comparison, always a draft. The owner is the creator when none is named."""

    title: Annotated[str, name_of(OptionsComparison.title)]
    comparison_type_id: UUID
    question: str | None = None
    owner: PrincipalRef | None = None
    moderator: PrincipalRef | None = None
    due_date: date | None = None


class ComparisonUpdate(BaseModel):
    """Every editable field of a comparison, replaced together."""

    row_version: int
    title: Annotated[str, name_of(OptionsComparison.title)]
    comparison_type_id: UUID
    question: str | None = None
    owner: PrincipalRef
    moderator: PrincipalRef | None = None
    due_date: date | None = None
    summary: str | None = None
    recommendation: str | None = None


class ComparisonMove(BaseModel):
    """A move that needs no reason."""

    row_version: int


class ComparisonApprove(ComparisonMove):
    """An approval, with an optional comment (required of the creator where the project's separation rule asks for one)."""

    comment: str | None = Field(default=None, max_length=REASON_LIMIT)


class ComparisonReasonMove(ComparisonMove):
    """A move back to work, which always says why."""

    reason: _Reason


class ComparisonOut(ProjectScopedRow):
    """One comparison."""

    id: UUID
    project_id: UUID
    unique_code: str
    title: str
    question: str | None
    comparison_type_id: UUID
    comparison_type_name: str | None = None
    status: ComparisonStatus
    allowed_next_statuses: list[ComparisonStatus]
    owner: PrincipalOut
    moderator: PrincipalOut | None
    due_date: date | None
    is_overdue: bool
    scale_min: int
    scale_max: int
    weighting_method: WeightingMethod
    scoring_mode: ScoringMode
    summary: str | None
    recommendation: str | None
    concluded_at: datetime | None
    concluded_by_id: UUID | None
    concluded_by_name: str | None = None
    approved_at: datetime | None
    approved_by_id: UUID | None
    approved_by_name: str | None = None
    approval_comment: str | None
    status_reason: str | None
    creator_id: UUID
    is_locked: bool
    row_version: int
    created_at: datetime
    updated_at: datetime


class ComparisonSettingsOut(BaseModel):
    """What a project has chosen for its comparisons, and where the value in effect comes from."""

    concluded_counts_as_approved: bool
    source: Literal["project", "parent_project", "default"]
    own_concluded_counts_as_approved: bool | None


class ComparisonSettingsUpdate(BaseModel):
    """The project's own choice, or null to follow its parent project."""

    concluded_counts_as_approved: bool | None
