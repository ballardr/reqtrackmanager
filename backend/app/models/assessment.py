"""
Module: models.assessment

Column mixins and value sets for a structured assessment: items scored against evaluation criteria, by one or several
evaluators, on a scale or by pairwise comparison.

Responsibilities:
- The value sets a stored assessment uses (type of criterion, scoring and weighting method, scoring mode, result, basis of a
  value).
- One mixin per part: the settings, a criterion, a score, a pairwise judgement, an evaluator and a reference to a record.
- The check constraints that belong to each part.

Design decisions:
- Each module keeps its own tables and declares its own keys to its record, items, criteria and evaluators, so this module
  names none of them. `services.assessment` holds the calculations over the same parts.
- The type of a criterion says what a cell holds. That it is mandatory, and that it has a weight, are settings of the criterion
  and not types, so one criterion can rule an item out and add to its total.
- A cell holds one value: a score, a result, a text or a number, as the criterion's type says.
- A criterion may have a scale of its own. Without one it follows the assessment's default scale, and it goes on following it
  when that changes, so the two are told apart by empty columns and not by equal values.
- How a number becomes a score is one JSON value (`schemas.assessment.NumberScoring`), because its parameters differ by method
  and are always read and written together.
- A value carries its basis: entered by a person, a person's answer an AI client relayed, or the AI client's own proposal.
  A proposal stays provisional until a person confirms it, so who recorded and who confirmed are kept apart.
- `record_id` of a reference has no foreign key, because it may point at any registered record type; the label is kept
  so that a reference still reads when its record is gone.

Dependencies: `models.base`, `models.principal`.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import str_enum
from app.models.principal import principal_id_column, principal_type_column

DEFAULT_SCALE_MIN = 1
DEFAULT_SCALE_MAX = 5
#: The difference between the highest and lowest evaluator score, in points, from which a cell is marked as a spread.
DEFAULT_SPREAD_THRESHOLD = Decimal(2)


class CriterionType(str, enum.Enum):
    """What a cell under a criterion holds.

    SCALE: a score on the criterion's scale, entered or derived from comparing the items in pairs.
    PASS_FAIL: `AssessmentResult`. Where the criterion has a weight, a pass and a fail each count as a score.
    TEXT: a text in Markdown, which never enters a total.
    NUMBER: a number with the criterion's unit. Where the criterion has a weight, `NumberScoringMethod` makes it a score.
    """

    SCALE = "scale"
    PASS_FAIL = "pass_fail"
    TEXT = "text"
    NUMBER = "number"


#: The types whose values are judgements. The others state facts about an item.
JUDGED_TYPES = frozenset({CriterionType.SCALE, CriterionType.PASS_FAIL})
#: The column of `AssessmentScoreMixin` that holds the value of each type.
VALUE_COLUMN = {
    CriterionType.SCALE: "score", CriterionType.PASS_FAIL: "result", CriterionType.TEXT: "text_value",
    CriterionType.NUMBER: "number_value",
}


class ScoreMethod(str, enum.Enum):
    """How the items are scored under one criterion: each on the scale, or against each other in pairs."""

    SCALE = "scale"
    PAIRWISE = "pairwise"


class NumberScoringMethod(str, enum.Enum):
    """How a number becomes a score: by the range it falls in, in proportion between two numbers, or by its place among the
    items."""

    RANGES = "ranges"
    PROPORTION = "proportion"
    ORDER = "order"


class WeightingMethod(str, enum.Enum):
    """Where the criteria weights come from: entered, the order of importance, or pairwise judgements."""

    DIRECT = "direct"
    RANKED = "ranked"
    PAIRWISE = "pairwise"


class ScoringMode(str, enum.Enum):
    """`agreed`: one score per cell, entered directly. `independent`: evaluators score separately before one is agreed."""

    AGREED = "agreed"
    INDEPENDENT = "independent"


class AssessmentResult(str, enum.Enum):
    """The result of an item under a Pass or Fail criterion."""

    PASS = "pass"
    FAIL = "fail"
    NOT_ASSESSED = "not_assessed"


class ValueBasis(str, enum.Enum):
    """Whose judgement a value is.

    ENTERED: a person entered it in the application.
    ANSWERED: a person's answer that an AI client recorded.
    PROPOSED: the AI client's own view; provisional until a person confirms it.
    """

    ENTERED = "entered"
    ANSWERED = "answered"
    PROPOSED = "proposed"


def assessment_settings_constraint(name: str) -> CheckConstraint:
    """The check of a table with `AssessmentSettingsMixin`: a scale of at least two points that starts at zero or above,
    and a spread threshold that is not negative.

    Args:
        name: The constraint's name.
    """
    return CheckConstraint("scale_min >= 0 AND scale_max > scale_min AND spread_threshold >= 0", name=name)


def criterion_constraint(name: str) -> CheckConstraint:
    """The check of a table with `EvaluationCriterionMixin`: a weight is never negative and never belongs to a text, a minimum
    score is what makes a Scale criterion mandatory, a scale of its own has both ends, a number has a way to become a score exactly
    where it has a weight, and the scores of a pass and a fail belong to a Pass or Fail criterion with a weight.

    Args:
        name: The constraint's name.
    """
    return CheckConstraint(
        "weight >= 0 AND (NOT is_weighted OR criterion_type <> 'text') "
        "AND (minimum_score IS NOT NULL) = (is_mandatory AND criterion_type = 'scale') "
        "AND num_nonnulls(scale_min, scale_max) IN (0, 2) AND (scale_min IS NULL OR (scale_min >= 0 AND scale_max > scale_min)) "
        "AND (scale_min IS NULL OR is_weighted OR criterion_type = 'scale') "
        "AND (number_scoring IS NOT NULL) = (is_weighted AND criterion_type = 'number') "
        "AND (num_nonnulls(pass_score, fail_score) = 0 OR (is_weighted AND criterion_type = 'pass_fail'))",
        name=name,
    )


def score_constraint(name: str) -> CheckConstraint:
    """The check of a table with `AssessmentScoreMixin`: one value at most.

    Args:
        name: The constraint's name.
    """
    return CheckConstraint("num_nonnulls(score, result, text_value, number_value) <= 1", name=name)


def judgement_constraint(name: str) -> CheckConstraint:
    """The check of a table with `PairwiseJudgementMixin` whose items are the columns `preferred_id` and `other_id`: two
    different items and a strength on the nine-point scale.

    Args:
        name: The constraint's name.
    """
    return CheckConstraint("preferred_id <> other_id AND strength BETWEEN 1 AND 9", name=name)


class AssessmentSettingsMixin:
    """How an assessment is scored.

    Attributes:
        scale_min / scale_max: The ends of the default scale, which the total is given on and a criterion without a scale of its own
            uses. A higher score is always better.
        weighting_method: `WeightingMethod`.
        scoring_mode: `ScoringMode`.
        spread_threshold: The difference between evaluators' scores, in points of the default scale, from which a cell is marked.
    """

    scale_min: Mapped[int] = mapped_column(Integer, default=DEFAULT_SCALE_MIN)
    scale_max: Mapped[int] = mapped_column(Integer, default=DEFAULT_SCALE_MAX)
    weighting_method: Mapped[WeightingMethod] = mapped_column(
        str_enum(WeightingMethod, 20), default=WeightingMethod.DIRECT
    )
    scoring_mode: Mapped[ScoringMode] = mapped_column(str_enum(ScoringMode, 20), default=ScoringMode.AGREED)
    spread_threshold: Mapped[Decimal] = mapped_column(Numeric(8, 3), default=DEFAULT_SPREAD_THRESHOLD)


class EvaluationCriterionMixin:
    """What items are assessed against.

    Attributes:
        label: Short name.
        description: What the criterion means, in Markdown.
        criterion_type: `CriterionType`.
        is_mandatory: Whether an item has to meet it. A score below `minimum_score` or a fail rules the item out; under a Text or
            Number criterion the item is incomplete until the value is given.
        minimum_score: The lowest score that meets a mandatory Scale criterion; empty for every other one.
        is_weighted: Whether it adds to the total; a Text criterion cannot.
        scale_min / scale_max: The ends of its own scale; both empty while it follows the assessment's default scale.
        pass_score / fail_score: What a pass and a fail count as under a Pass or Fail criterion with a weight; empty for the highest
            and the lowest score of its scale.
        number_scoring: How a number becomes a score, for a Number criterion with a weight (`schemas.assessment.NumberScoring`).
        score_method: `ScoreMethod`; read for a Scale criterion only.
        given_by_evaluators: For a Text or Number criterion of an independent assessment, whether each evaluator gives the value.
            Otherwise it is entered once by whoever edits the assessment and never sealed.
        unit: The unit of a Number criterion.
        weight: Any non-negative number, read where `is_weighted`; shown as its share of the total. For a ranked or pairwise
            weighting it holds the derived value, which direct entry then starts from.
        importance_rank: The place in the order of importance, for a ranked weighting; criteria may share a place.
        position: The order the criteria are listed in.
        lowest_meaning / highest_meaning: What the lowest and highest scores mean ("5 = lowest cost").
    """

    label: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    criterion_type: Mapped[CriterionType] = mapped_column(str_enum(CriterionType, 20), default=CriterionType.SCALE)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    minimum_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    is_weighted: Mapped[bool] = mapped_column(Boolean, default=True)
    scale_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scale_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pass_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    fail_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    number_scoring: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    given_by_evaluators: Mapped[bool] = mapped_column(Boolean, default=False)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    score_method: Mapped[ScoreMethod] = mapped_column(str_enum(ScoreMethod, 20), default=ScoreMethod.SCALE)
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(1))
    importance_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    lowest_meaning: Mapped[str | None] = mapped_column(String(500), nullable=True)
    highest_meaning: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ValueBasisMixin:
    """Whose judgement a stored value is, and who recorded and confirmed it.

    Attributes:
        basis: `ValueBasis`.
        recorded_by_id: Who recorded the value; for an AI client, the owner of its token.
        recorded_at: When (UTC).
        confirmed_by_id / confirmed_at: Who confirmed a proposal and when (UTC); empty for the other bases.
    """

    basis: Mapped[ValueBasis] = mapped_column(str_enum(ValueBasis, 20), default=ValueBasis.ENTERED)
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CriterionImportanceMixin(ValueBasisMixin):
    """The basis of a criterion's importance: its weight, or that it is mandatory. A criterion whose weight nobody has
    given and that is not mandatory has the basis `ENTERED` and no `recorded_at`.

    Attributes:
        importance_rationale: Why, in Markdown.
    """

    importance_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReassessmentMixin:
    """A value that rests on a record.

    Attributes:
        needs_reassessment_since: When a record the value depends on changed after it was given (UTC); empty while the value
            stands.
    """

    needs_reassessment_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssessmentScoreMixin(ReassessmentMixin, ValueBasisMixin):
    """The score of one item under one criterion. The module's table names the item, the criterion and the evaluator (empty
    for the agreed score) and makes the three unique together, with nulls treated as equal.

    Attributes:
        score: The score, for a Scale criterion.
        result: `AssessmentResult`, for a Pass or Fail criterion.
        text_value: The text in Markdown, for a Text criterion.
        number_value: The number, for a Number criterion.
        rationale: Why, in Markdown.
    """

    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    result: Mapped[AssessmentResult | None] = mapped_column(str_enum(AssessmentResult, 20), nullable=True)
    text_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    number_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class PairwiseJudgementMixin(ValueBasisMixin):
    """One answer of a pairwise comparison (`services.pairwise.Judgement`). The module's table names the two items as
    `preferred_id` and `other_id` and allows one judgement for each pair.

    Attributes:
        strength: How many times as much the preferred item matters, 1 (equal) to 9.
        rationale: Why, in Markdown.
    """

    strength: Mapped[int] = mapped_column(Integer)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class AssessmentEvaluatorMixin:
    """A person or a group that scores separately in an independent assessment. A group is one evaluator: any of its
    effective members enters its scores.

    Attributes:
        evaluator_type / evaluator_id: The principal (no foreign key; see `models.principal`).
        all_criteria: Whether every criterion is scored, or only the assigned ones.
        submitted_at / submitted_by_id: When (UTC) and by whom the scores were submitted, which locks them.
        withdrawn_at / withdrawn_reason: When (UTC) and why the evaluator was taken out; their scores are kept and left out
            of the mean and the spread.
    """

    evaluator_type: Mapped[str] = principal_type_column()
    evaluator_id: Mapped[uuid.UUID] = principal_id_column()
    all_criteria: Mapped[bool] = mapped_column(Boolean, default=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class RecordReferenceMixin:
    """A record named by a part of an assessment.

    Attributes:
        record_type: A registered artefact type.
        record_id: The record (no foreign key; see the module docstring), or `None` once it is deleted for good.
        label: The record's code and title when it was named. The module cuts it to the code when the record is deleted for
            good, because that may be the erasure of a person.
        link_id: The link the reference created, or `None` when a link already existed; only a link created here is
            removed with its last reference.
    """

    record_type: Mapped[str] = mapped_column(String(40))
    record_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    label: Mapped[str] = mapped_column(String(500))
    link_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("artefact_links.id", ondelete="SET NULL"), nullable=True
    )
