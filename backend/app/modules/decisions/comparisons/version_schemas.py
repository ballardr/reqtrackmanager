"""
Module: modules.decisions.comparisons.version_schemas

Request and response models of a comparison's conclusion and its versions, and the form a version is stored in.

Design decisions:
- A version is stored as the response models of the live comparison, so a screen shows a version and the comparison the same way
  and the two cannot drift.
- Stored text holds no person's name: people are identifiers, and their names are read when the version is.
- The names of options are held once, by `ComparisonVersionOption`, so the erasure of a record that gave an option its name changes
  one place. Everything else refers to the option by id.

Dependencies: `part_schemas`.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.assessment import ScoringMode, WeightingMethod
from app.models.enums import PrincipalType
from app.modules.decisions.comparisons.enums import VersionEnd
from app.modules.decisions.comparisons.models import ComparisonOption
from app.modules.decisions.comparisons.part_schemas import (
    CriteriaOut,
    EnforcedGap,
    EvaluatorOut,
    JudgementsOut,
    ModerationCell,
    OptionOut,
    RankingOut,
)
from app.modules.decisions.comparisons.schemas import REASON_LIMIT, ComparisonMove, ComparisonOut, RecommendedOption
from app.modules.decisions.models import Decision
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut

#: The most options one request may recommend.
MAX_RECOMMENDED = 1000

WarningKind = Literal["no_options", "no_criteria", "weights", "incomplete", "needs_reassessment", "unconfirmed", "unagreed"]


class ConclusionWarning(BaseModel):
    """Something the person who concludes or approves should know. It never stops them."""

    kind: WarningKind
    count: int = Field(description="How many options, criteria or values it is about.")
    text: str


# --- concluding -------------------------------------------------------------------------------------------------------


_REASON = Field(
    default=None, max_length=REASON_LIMIT, description=(
        "Why the recommended options are not the highest ranked, in Markdown. Required when they are not. Left out, the reason given "
        "for the same options is kept."
    ),
)


class RecommendationUpdate(ComparisonMove):
    """The options recommended, replacing those recommended before. None, one or several."""

    option_ids: list[UUID] = Field(max_length=MAX_RECOMMENDED)
    reason: str | None = _REASON


class ComparisonConclude(ComparisonMove):
    """Concludes a comparison. Every field left out keeps what the comparison holds."""

    recommended_option_ids: list[UUID] | None = Field(default=None, max_length=MAX_RECOMMENDED)
    recommendation_reason: str | None = _REASON
    summary: str | None = Field(default=None, description="The result in words, in Markdown.")
    recommendation: str | None = Field(default=None, description="What is recommended, in Markdown.")


class ConclusionCheck(BaseModel):
    """What concluding, or approving, the comparison as it is now would rest on.

    While evaluators' scores are sealed `scores_withheld` is true and nothing else is said, because a warning would disclose what
    they have scored."""

    row_version: int
    scores_withheld: bool
    recommended_options: list[RecommendedOption]
    reason_required: bool | None = Field(description="The recommended options are not the highest ranked; null while scores are sealed.")
    warnings: list[ConclusionWarning]
    enforced_gaps: list[EnforcedGap] = Field(
        default=[], description="What the comparison's type enforces and the comparison lacks. Unlike a warning, each stops the conclusion.",
    )


class ComparisonConcluded(ComparisonOut):
    """The concluded comparison, the number of the version stored and what the person should know."""

    version_number: int
    warnings: list[ConclusionWarning]


class DecisionFromComparison(BaseModel):
    """A new draft Decision. The title is the comparison's when left out."""

    decision_type_id: UUID
    title: Annotated[str | None, name_of(Decision.title)] = None


class DecisionCreated(BaseModel):
    """The draft Decision and what the person should know, such as a link a rule did not allow."""

    decision_id: UUID
    unique_code: str
    is_linked: bool
    notices: list[str]


# --- stored form ------------------------------------------------------------------------------------------------------


class StoredPrincipal(BaseModel):
    """A person or group by identifier."""

    type: PrincipalType
    id: UUID


class StoredEvaluator(BaseModel):
    """An evaluator as a version holds one."""

    id: UUID
    evaluator: StoredPrincipal
    all_criteria: bool
    criterion_ids: list[UUID]
    submitted_at: datetime | None = None
    submitted_by_id: UUID | None = None
    withdrawn_at: datetime | None = None
    withdrawn_reason: str | None = None


class StoredJudgements(BaseModel):
    """One set of pairwise answers: about the criteria when `criterion_id` is null, agreed when `evaluator_id` is."""

    criterion_id: UUID | None = None
    evaluator_id: UUID | None = None
    answers: JudgementsOut


class VersionFile(BaseModel):
    """A file that was attached when the comparison was concluded. `file_id` is null for a file the comparison does not hold."""

    file_id: UUID | None
    filename: str
    option_id: UUID | None = None


class VersionHeader(BaseModel):
    """What the comparison itself said."""

    title: str
    question: str | None = None
    comparison_type_name: str | None = None
    scale_min: int
    scale_max: int
    weighting_method: WeightingMethod
    scoring_mode: ScoringMode
    spread_threshold: Decimal
    scoring_opened_at: datetime | None = None
    scoring_opened_by_id: UUID | None = None
    scoring_opened_by_name: str | None = None
    scoring_opened_reason: str | None = None
    rescored_after_opening: bool = False
    summary: str | None = None
    recommendation: str | None = None
    recommendation_reason: str | None = None
    warnings: list[ConclusionWarning] = []
    files: list[VersionFile] = []


class StoredContent(VersionHeader):
    """`ComparisonVersion.content`.

    Attributes:
        record_labels: By record, the texts it was named with here, so its erasure finds a part that took its name.
        record_codes: The codes of the project's own records it named, which its names may start with.
    """

    owner: StoredPrincipal | None = None
    moderator: StoredPrincipal | None = None
    criteria: CriteriaOut
    ranking: RankingOut
    evaluators: list[StoredEvaluator] = []
    judgements: list[StoredJudgements] = []
    record_labels: dict[UUID, list[str]] = {}
    record_codes: list[str] = []


class StoredOption(BaseModel):
    """`ComparisonVersionOption.content`: the option with its scores, and what was moderated where evaluators scored."""

    option: OptionOut
    moderation: list[ModerationCell] = []


# --- reading versions -------------------------------------------------------------------------------------------------


class VersionRow(BaseModel):
    """One conclusion of the comparison, without its content."""

    version_number: int
    is_current: bool = Field(description="It is the comparison's present conclusion: it has been neither returned nor reopened.")
    option_count: int
    recommended_options: list[RecommendedOption]
    record_codes: list[str] = Field(
        default_factory=list, description="Codes of this project's own records that names here may start with. They leave out the project code.",
    )
    concluded_at: datetime
    concluded_by_id: UUID | None
    concluded_by_name: str | None = None
    approved_at: datetime | None
    approved_by_id: UUID | None
    approved_by_name: str | None = None
    approval_comment: str | None
    is_self_approved: bool
    ended_as: VersionEnd | None
    ended_at: datetime | None
    ended_by_id: UUID | None
    ended_by_name: str | None = None
    ended_reason: str | None


class VersionsPage(BaseModel):
    """A page of versions, the latest first."""

    total_count: int
    items: list[VersionRow]


class VersionOut(VersionRow, VersionHeader):
    """A version without its options and answers, which are read apart. `row_version` in the parts is the comparison's when it was
    concluded."""

    owner: PrincipalOut | None
    moderator: PrincipalOut | None
    shows_individual: bool = Field(description="Whether the reader is shown each evaluator's scores and reasons.")
    criteria: CriteriaOut
    ranking: RankingOut
    evaluators: list[EvaluatorOut]


class VersionOptionOut(OptionOut):
    """An option as the version holds it. `moderation` has one entry per criterion where evaluators scored."""

    moderation: list[ModerationCell] = []


class VersionOptionsPage(BaseModel):
    """A page of a version's options."""

    total_count: int
    shows_individual: bool
    items: list[VersionOptionOut]


OPTION_LABEL_LIMIT: int = ComparisonOption.label.type.length or 500
