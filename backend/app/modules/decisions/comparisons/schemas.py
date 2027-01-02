"""
Module: modules.decisions.comparisons.schemas

Request and response models of the options comparison API.

Design decisions:
- An update and a move quote the `row_version` they were based on; a stale one is refused.
- `ComparisonOut` is built by the router (names, lock, overdue mark and the legal next states are not columns).
- Scoring settings are read here and changed with the matrix they belong to.
- The type list's own models add the template to the generic ones of `schemas.type_vocabulary`.
- A setting left out of a settings update is kept, and null removes the choice, so the next level applies.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.models.assessment import ScoringMode, WeightingMethod
from app.modules.decisions.comparisons.enums import ComparisonStatus, ModerationBy
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.comparisons.type_templates import TemplateIn, TypeTemplate
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow
from app.schemas.type_vocabulary import (
    EffectiveTypeOut,
    OrgTypeCreate,
    OrgTypeOut,
    OrgTypeUpdate,
    ProjectTypeCreate,
    ProjectTypeOut,
    ProjectTypeOverrideUpdate,
)
from app.services.vocabulary_endpoints import VocabularySchemas

#: The most characters of a reason or an approval comment.
REASON_LIMIT = 10_000
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=REASON_LIMIT)]


class ComparisonCreate(BaseModel):
    """A new comparison, always a draft. The owner is the creator when none is named. `apply_template`: the comparison starts with
    the scoring settings and evaluation criteria of its type, where the type has a template; false starts with only the criteria the
    type enforces."""

    title: Annotated[str, name_of(OptionsComparison.title)]
    comparison_type_id: UUID
    question: str | None = None
    owner: PrincipalRef | None = None
    moderator: PrincipalRef | None = None
    due_date: date | None = None
    apply_template: bool = True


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


class RecommendedOption(BaseModel):
    """An option the comparison recommends."""

    id: UUID
    label: str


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
    spread_threshold: Decimal
    scoring_opened_at: datetime | None
    scoring_opened_reason: str | None
    rescored_after_opening: bool
    summary: str | None
    recommendation: str | None
    recommendation_reason: str | None
    recommended_options: list[RecommendedOption]
    record_codes: list[str] = Field(
        default_factory=list, description="Codes of this project's own records that names here may start with. They leave out the project code.",
    )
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


class SupportingComparison(ProjectScopedRow):
    """An options comparison linked to a Decision, with what it recommends."""

    id: UUID
    project_id: UUID
    unique_code: str
    title: str
    status: ComparisonStatus
    recommendation: str | None = Field(description="What is recommended, in Markdown.")
    recommended_options: list[RecommendedOption]
    record_codes: list[str] = Field(
        default_factory=list, description="Codes of this project's own records that names here may start with. They leave out the project code.",
    )


class ComparisonTypeOrgCreate(OrgTypeCreate):
    """A new organisation comparison type with its optional template."""

    template: TemplateIn = None


class ComparisonTypeOrgUpdate(OrgTypeUpdate):
    """Partial change of an organisation comparison type. The template is replaced as a whole, and null removes it."""

    template: TemplateIn = None


class ComparisonTypeOrgOut(OrgTypeOut):
    """An organisation comparison type."""

    template: TypeTemplate | None = None


class ComparisonTypeEffectiveOut(EffectiveTypeOut):
    """One comparison type of a project's list; `template` is the one in effect there."""

    template: TypeTemplate | None = None
    own_extras: list[str] = Field(default=[], description="Holds `template` when the template is the project's own.")


class ComparisonTypeProjectCreate(ProjectTypeCreate):
    """A comparison type of a project's own."""

    template: TemplateIn = None


class ComparisonTypeProjectOverride(ProjectTypeOverrideUpdate):
    """Partial override of a comparison type in one project. The template is replaced as a whole, and null follows the
    organisation's. A template without criteria gives only those the organisation enforces."""

    template: TemplateIn = None


class ComparisonTypeProjectOut(ProjectTypeOut):
    """A raw project comparison type row: `template` is null where the organisation's applies."""

    template: TypeTemplate | None = None


#: The request and response models of the comparison type list at both levels.
TYPE_SCHEMAS = VocabularySchemas(
    org_create=ComparisonTypeOrgCreate, org_update=ComparisonTypeOrgUpdate, org_out=ComparisonTypeOrgOut,
    effective_out=ComparisonTypeEffectiveOut, project_create=ComparisonTypeProjectCreate,
    project_override=ComparisonTypeProjectOverride, project_out=ComparisonTypeProjectOut,
)


_Source = Literal["project", "parent_project", "organization", "default"]


class ComparisonSettingsOut(BaseModel):
    """The comparison settings in effect in a project, where each comes from, the project's own choices, and what it follows
    without them."""

    concluded_counts_as_approved: bool
    concluded_counts_as_approved_source: _Source
    own_concluded_counts_as_approved: bool | None
    inherited_concluded_counts_as_approved: bool
    inherited_concluded_counts_as_approved_source: _Source
    moderation_by: ModerationBy
    moderation_by_source: _Source
    own_moderation_by: ModerationBy | None
    inherited_moderation_by: ModerationBy
    inherited_moderation_by_source: _Source


class OrgComparisonSettingsOut(BaseModel):
    """The comparison settings that apply to the organisation's projects without a choice of their own, and the
    organisation's own choices."""

    concluded_counts_as_approved: bool
    own_concluded_counts_as_approved: bool | None
    moderation_by: ModerationBy
    own_moderation_by: ModerationBy | None


class ComparisonSettingsUpdate(BaseModel):
    """Choices of a project or an organisation. `concluded_counts_as_approved`: a Concluded comparison counts as approved where
    a rule asks for an approved record. `moderation_by`: who may open independent scores and record the agreed ones."""

    concluded_counts_as_approved: bool | None = None
    moderation_by: ModerationBy | None = None

    def choices(self) -> dict[str, Any]:
        """The settings the request names."""
        return {name: getattr(self, name) for name in self.model_fields_set}
