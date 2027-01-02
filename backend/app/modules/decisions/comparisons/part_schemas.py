"""
Module: modules.decisions.comparisons.part_schemas

Request and response models of the parts of an options comparison: its scoring settings, options, evaluation criteria,
weights, scores and pairwise judgements, its evaluators and the moderation of their scores, and the result calculated from
them.

Design decisions:
- Every write answers with the comparison's new `row_version`, which the next move or edit of the comparison quotes. A write
  that replaces a whole set (settings, weights, an order) quotes it too; one that touches single parts does not, so two
  people can score different cells at once.
- An evaluator's own writes do not change the comparison's version, because a version that moves while scores are sealed says
  that somebody has scored.
- A field left out of an edit that a person may not be able to read back (the records a part names) is kept, not cleared.
- Shares and thresholds are percentages of the total weight.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StringConstraints, field_validator

from app.models.assessment import AssessmentResult, CriterionType, ScoreMethod, ScoringMode, ValueBasis, WeightingMethod
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonOption
from app.schemas.assessment import NumberScoring
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.services.external_references import check_web_url

#: The most cells, judgements or weights one request may write, which also bounds its audit event.
MAX_VALUES_PER_REQUEST = 1000
#: The most records one criterion or score may name.
MAX_RECORDS_PER_PART = 100
#: The highest scale a comparison may use; scores are stored with three decimal places.
MAX_SCALE = 10_000

_Meaning = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
_Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
_Url = Annotated[str, StringConstraints(strip_whitespace=True, max_length=900), AfterValidator(check_web_url)]
_Weight = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=6)]
_Score = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=3)]
_Number = Annotated[Decimal, Field(max_digits=18, decimal_places=6)]
_ScaleEnd = Annotated[int, Field(ge=0, le=MAX_SCALE)]
_Unit = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
_OptionLabel = Annotated[str, name_of(ComparisonOption.label)]
_CriterionLabel = Annotated[str, name_of(ComparisonCriterion.label)]


ScoringStage = Literal["scoring", "moderation", "agreed"]
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class RecordRefIn(BaseModel):
    """A record of any registered type."""

    type: str = Field(min_length=1, max_length=40)
    id: UUID


_BASIS = (
    "Whose judgement this is, when an AI client records it: `answered` for a person's answer, `proposed` for the client's own "
    "view, which needs a rationale and stays provisional until a person confirms it. Left out it is `proposed`. A value "
    "recorded in the application is always the person's own."
)
_Basis = Annotated[ValueBasis | None, Field(description=_BASIS)]


class BasisOut(BaseModel):
    """Whose judgement a value is. For an AI client the person who recorded it is the owner of its token."""

    basis: ValueBasis | None = None
    is_proposed: bool = Field(default=False, description="Proposed by an AI client and not confirmed by a person.")
    recorded_by_id: UUID | None = None
    recorded_by_name: str | None = None
    recorded_at: datetime | None = None
    confirmed_by_id: UUID | None = None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None = None


class ReferenceOut(BaseModel):
    """A record a part names. With `is_readable` false the reader is told only that there is one."""

    is_readable: bool
    is_deleted: bool = False
    record_type: str | None = None
    record_type_label: str | None = None
    record_id: UUID | None = None
    unique_code: str | None = None
    title: str | None = None
    status: str | None = None
    is_ended: bool = False
    project_id: UUID | None = None
    project_code: str | None = None
    organization_id: UUID | None = None
    organization_code: str | None = None
    is_linked: bool | None = None
    in_both_roles: bool = Field(default=False, description="The record is an option and the source of a criterion of this comparison.")


class PartsChanged(BaseModel):
    """What every write answers: the comparison's new version and what the person should know."""

    row_version: int
    notices: list[str] = []


# --- settings ---------------------------------------------------------------------------------------------------------


#: What becomes of scores given on another scale.
ExistingScores = Literal["keep", "convert"]
_EXISTING_SCORES = (
    "What becomes of the scores when a scale changes: `keep` leaves a 4 as a 4, `convert` moves each to the same place on the new scale. "
    "Without it a change that affects scores is refused with 409 and `confirm_with` naming this field; the person decides."
)
_ExistingScores = Annotated[ExistingScores | None, Field(description=_EXISTING_SCORES)]


class ScoringUpdate(BaseModel):
    """How the comparison is scored. The mode and the spread threshold are kept when left out. The scale is the default one: the
    total is given on it, and a criterion without a scale of its own uses it."""

    row_version: int
    scale_min: _ScaleEnd
    scale_max: int = Field(ge=1, le=MAX_SCALE)
    existing_scores: _ExistingScores = None
    weighting_method: WeightingMethod
    scoring_mode: ScoringMode | None = None
    spread_threshold: _Score | None = Field(
        default=None, description=(
            "The difference between evaluators' scores, in points of the default scale, from which a cell is marked for discussion. "
            "On a criterion's own scale the same part of that scale counts."
        ),
    )
    confirm_mode_change: bool = Field(
        default=False,
        description="Confirms that the scores entered so far are kept as agreed scores and withheld until the evaluators' are opened.",
    )


class TemplateApplied(PartsChanged):
    """A comparison that took its type's template."""

    criteria_added: int


class EnforcedApply(BaseModel):
    """Brings the criteria that the comparison's type enforces into it."""

    row_version: int
    discard_scores: bool = Field(default=False, description="Delete the values that a criterion cannot keep with the type that is enforced.")
    existing_scores: _ExistingScores = None


class EnforcedApplied(PartsChanged):
    """How many enforced criteria were added, and how many were changed to what is enforced."""

    criteria_added: int
    criteria_changed: int


class EnforcedGap(BaseModel):
    """A criterion the comparison's type enforces and the comparison does not have as enforced. It stops a conclusion."""

    criterion_id: UUID | None = Field(description="The criterion that differs; null for one that is missing.")
    label: str
    text: str


# --- criteria ---------------------------------------------------------------------------------------------------------


_TYPE = (
    "What a cell holds: `scale` (a score), `pass_fail`, `text` (Markdown) or `number`. A text is for information and never "
    "enters the total; a number does where the criterion is weighted and has `number_scoring`."
)
_MANDATORY = (
    "An option has to meet the criterion. A score below `minimum_score` or a fail rules the option out; an option without a mandatory "
    "text or number is incomplete."
)
_WEIGHTED = (
    "The criterion adds to the total, by the place of its score between the ends of its scale. A `text` cannot. A pass counts as the "
    "highest score and a fail as the lowest unless `pass_score` and `fail_score` say otherwise; a `number` needs `number_scoring`."
)


class CriterionFields(BaseModel):
    """What a criterion says."""

    description: str | None = None
    score_method: ScoreMethod = Field(default=ScoreMethod.SCALE, description="How a `scale` criterion is scored; `scale` for any other type.")
    minimum_score: _Score | None = Field(default=None, description="The lowest score that meets a mandatory `scale` criterion, which needs one.")
    given_by_evaluators: bool = Field(
        default=False,
        description=(
            "For `text` and `number` where evaluators score independently: each evaluator gives the value, sealed like a score. "
            "Otherwise it is entered once by whoever edits the comparison, and everyone reads it at any time."
        ),
    )
    unit: _Unit | None = Field(default=None, description="The unit of a `number` criterion, such as `EUR per year`.")
    scale_min: _ScaleEnd | None = Field(
        default=None, description="The lowest score of the criterion's own scale. Null, with `scale_max`, to follow the comparison's default scale.",
    )
    scale_max: _ScaleEnd | None = Field(default=None, description="The highest score of the criterion's own scale.")
    pass_score: _Score | None = Field(default=None, description="What a pass counts as under a weighted `pass_fail`; null for the highest score.")
    fail_score: _Score | None = Field(default=None, description="What a fail counts as under a weighted `pass_fail`; null for the lowest score.")
    number_scoring: NumberScoring | None = Field(
        default=None, description="How a number becomes a score. Required for a weighted `number` criterion and null for any other.",
    )
    lowest_meaning: _Meaning | None = None
    highest_meaning: _Meaning | None = None


class CriterionCreate(CriterionFields):
    """A new criterion, added last. The label may be left out when it has a source, whose code and title it then takes. Without
    a type it is a mandatory `pass_fail` when a source is an approved requirement or decision, and a `scale` otherwise. Left out,
    `is_weighted` is true for a `scale` only and `is_mandatory` for a `pass_fail` only. `basis` and `importance_rationale` are about
    its weight, or that it is mandatory."""

    label: _CriterionLabel | None = None
    criterion_type: CriterionType | None = Field(default=None, description=_TYPE)
    is_mandatory: bool | None = Field(default=None, description=_MANDATORY)
    is_weighted: bool | None = Field(default=None, description=_WEIGHTED)
    weight: _Weight | None = None
    sources: list[RecordRefIn] = Field(default=[], max_length=MAX_RECORDS_PER_PART)
    basis: _Basis = None
    importance_rationale: str | None = None


class CriterionUpdate(CriterionFields):
    """Every field of a criterion except its weight and place, which are set with the others'. `sources` and
    `importance_rationale` are kept when left out; a source the person may not view is always kept. `basis` is read when
    `is_mandatory`, `minimum_score` or `is_weighted` changes, and from an AI client also when the way a value becomes a score does."""

    label: _CriterionLabel
    criterion_type: CriterionType = Field(description=_TYPE)
    is_mandatory: bool = Field(description=_MANDATORY)
    is_weighted: bool = Field(description=_WEIGHTED)
    sources: list[RecordRefIn] | None = Field(default=None, max_length=MAX_RECORDS_PER_PART)
    discard_scores: bool = Field(
        default=False, description="Delete the values that a new type, scoring method or way of giving the value cannot keep.",
    )
    existing_scores: _ExistingScores = None
    basis: _Basis = None
    importance_rationale: str | None = None


class CriterionOut(BasisOut):
    """One criterion. The basis is that of its weight, or of its being mandatory; null while nobody has given a weight, and where
    the weights come from pairwise judgements, which have their own."""

    id: UUID
    label: str
    description: str | None
    criterion_type: CriterionType
    is_mandatory: bool
    minimum_score: Decimal | None
    is_weighted: bool
    given_by_evaluators: bool
    unit: str | None
    scale_min: int | None = Field(default=None, description="Its own scale; null, with `scale_max`, while it follows the comparison's default scale.")
    scale_max: int | None = None
    pass_score: Decimal | None = None
    fail_score: Decimal | None = None
    number_scoring: NumberScoring | None = None
    score_method: ScoreMethod
    weight: Decimal
    share: float | None = Field(description="Percentage of the total weight; null for a criterion without a weight.")
    importance_rank: int | None
    position: int
    lowest_meaning: str | None
    highest_meaning: str | None
    importance_rationale: str | None
    sources: list[ReferenceOut] = []
    hidden_sources: int = 0
    enforced_by_type: str | None = Field(
        default=None, description=(
            "The comparison type that enforces the criterion: it cannot be deleted, and its name, type, mandatory setting, minimum "
            "score and, for a `scale`, its scale are fixed. Null for any other criterion."
        ),
    )


class CriteriaOut(BaseModel):
    """A comparison's criteria in order."""

    row_version: int
    weighting_method: WeightingMethod
    weight_problem: str | None = Field(description="Why the weights give no result yet; null when they do.")
    unconnected_criteria: list[UUID] = Field(description="Criteria with a weight that the pairwise judgements do not reach yet.")
    items: list[CriterionOut]
    enforced_gaps: list[EnforcedGap] = []


class CriterionSaved(PartsChanged):
    """A criterion as stored."""

    criterion_id: UUID


class PartOrder(BaseModel):
    """Every option, or every criterion, of the comparison in its new order."""

    row_version: int
    ids: list[UUID]


class WeightEntry(BaseModel):
    """One criterion's weight (direct weighting) or place in the order of importance, 1 first (ranked weighting)."""

    criterion_id: UUID
    weight: _Weight | None = None
    importance_rank: int | None = Field(default=None, ge=1, le=10_000)
    basis: _Basis = None
    rationale: str | None = Field(default=None, description="Why, in Markdown. Kept when left out.")


class WeightsUpdate(BaseModel):
    """New weights or places. A criterion left out keeps its own."""

    row_version: int
    weights: list[WeightEntry] = Field(min_length=1, max_length=MAX_VALUES_PER_REQUEST)


# --- options ----------------------------------------------------------------------------------------------------------


class OptionFields(BaseModel):
    """What an option says. Nothing but its name is needed: it may be a product, a tender or an approach recorded nowhere."""

    description: str | None = None
    supplier: _Short | None = None
    external_reference: _Short | None = None
    url: _Url | None = None

    @field_validator("supplier", "external_reference", "url", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """A field sent empty is stored as not given."""
        return None if isinstance(value, str) and not value.strip() else value


class OptionCreate(OptionFields):
    """A new option, added last. The label may be left out when it names a record, whose code and title it then takes."""

    label: _OptionLabel | None = None
    record: RecordRefIn | None = None


class OptionUpdate(OptionFields):
    """Every field of an option. `record` left out keeps the record it names; null removes it."""

    label: _OptionLabel
    record: RecordRefIn | None = None


class OptionsFromRecords(BaseModel):
    """Records to add as options, each named by its code and title. A record that is an option already is left out."""

    records: list[RecordRefIn] = Field(min_length=1)


class OptionSaved(PartsChanged):
    """An option as stored."""

    option_id: UUID


class OptionsAdded(PartsChanged):
    """The options made from records."""

    option_ids: list[UUID]
    already_present: int


class CellOut(BasisOut):
    """One option under one criterion. Under a criterion scored in pairs the score is calculated from the judgements, and it is
    proposed when one of them is."""

    criterion_id: UUID
    score: Decimal | None = None
    result: AssessmentResult | None = None
    text_value: str | None = None
    number_value: Decimal | None = None
    points: Decimal | None = Field(default=None, description="What a number scores on the criterion's scale, where it adds to the total.")
    is_derived: bool = False
    rationale: str | None = None
    needs_reassessment_since: datetime | None = None
    is_provisional: bool = Field(
        default=False, description="Nothing is agreed: the value is the mean of the evaluators' scores, or the result or number they all gave.",
    )
    evidence: list[ReferenceOut] = []
    hidden_evidence: int = 0


class ResultOut(BaseModel):
    """What the scores say about one option. `total` is on the comparison's default scale; only a ranked option has a rank."""

    state: Literal["ranked", "incomplete", "ruled_out", "passed"]
    total: Decimal | None
    rank: int | None
    missing_criterion_ids: list[UUID]
    failed_criterion_ids: list[UUID]


class OptionOut(BaseModel):
    """One option with its scores. While evaluators' scores are withheld `result` is null, and `cells` holds only the texts and numbers
    that are entered once."""

    id: UUID
    label: str
    description: str | None
    position: int
    supplier: str | None
    external_reference: str | None
    url: str | None
    is_recommended: bool
    record: ReferenceOut | None
    record_rating: str | None = Field(description="The named record's own rating. It never enters the total.")
    file_count: int
    result: ResultOut | None
    cells: list[CellOut]


class OptionsPage(BaseModel):
    """A page of options. Totals and ranks count every option, not only the page."""

    row_version: int
    total_count: int
    scores_withheld: bool
    is_provisional: bool = False
    proposed_values: int = 0
    items: list[OptionOut]


# --- scores and judgements --------------------------------------------------------------------------------------------


class ScoreEntry(BaseModel):
    """One cell. A field left out is kept. `score` belongs to a Scale criterion, `result` to a Pass or Fail one,
    `text_value` (Markdown) to a Text one and `number_value` to a Number one; null clears it. Evidence the person may not view is always kept."""

    option_id: UUID
    criterion_id: UUID
    score: _Score | None = None
    result: AssessmentResult | None = None
    text_value: str | None = None
    number_value: _Number | None = None
    rationale: str | None = None
    basis: _Basis = None
    evidence: list[RecordRefIn] | None = Field(default=None, max_length=MAX_RECORDS_PER_PART)


class ScoresUpdate(BaseModel):
    """Scores of any number of cells."""

    scores: list[ScoreEntry] = Field(min_length=1, max_length=MAX_VALUES_PER_REQUEST)


class CellRef(BaseModel):
    """One option under one criterion."""

    option_id: UUID
    criterion_id: UUID


class ScoresConfirm(BaseModel):
    """The marked cells whose scores still stand; every marked cell when none is named."""

    cells: list[CellRef] | None = Field(default=None, max_length=MAX_VALUES_PER_REQUEST)


class ScoresConfirmed(PartsChanged):
    """How many values lost their mark."""

    confirmed: int


class GridCriterion(BaseModel):
    """A criterion as the result is calculated from it. `weight` is read only where `is_weighted`."""

    id: UUID
    criterion_type: CriterionType
    is_mandatory: bool
    minimum_score: float | None
    is_weighted: bool
    weight: float
    scale_min: int | None = None
    scale_max: int | None = None
    is_in_pairs: bool = Field(default=False, description="Its scores are proportions to the best option.")
    pass_score: float | None = None
    fail_score: float | None = None
    number_scoring: NumberScoring | None = None


class ScoreGrid(BaseModel):
    """Every score without its text, for recalculating a result while weights are edited. `values` has one row per option and
    one column per criterion: a score or number, `pass`, `fail`, `not_assessed`, `given` for a text, or null. While evaluators' scores
    are withheld it holds only the numbers and texts that are entered once."""

    row_version: int
    scale_min: int
    scale_max: int
    scores_withheld: bool
    is_provisional: bool
    proposed_values: int
    option_ids: list[UUID]
    option_labels: list[str]
    recommended_option_ids: list[UUID]
    criteria: list[GridCriterion]
    values: list[list[float | str | None]]


class JudgementValue(BaseModel):
    """Which of two items matters more, or is better, and how many times as much: 1 (equal) to 9 (extremely more)."""

    preferred_id: UUID
    other_id: UUID
    strength: int = Field(ge=1, le=9)
    rationale: str | None = None


class JudgementIn(JudgementValue):
    """An answer to record."""

    basis: _Basis = None


class PairRef(BaseModel):
    """A pair of items, in either order."""

    first_id: UUID
    second_id: UUID


class PairWithdrawal(PairRef):
    """A pair whose answer is withdrawn."""

    basis: _Basis = None


class JudgementsUpdate(BaseModel):
    """Answers to add or change, one per pair, and pairs whose answer is withdrawn. Every other answer is kept."""

    judgements: list[JudgementIn] = Field(default=[], max_length=MAX_VALUES_PER_REQUEST)
    remove: list[PairWithdrawal] = Field(default=[], max_length=MAX_VALUES_PER_REQUEST)


class JudgementsSaved(PartsChanged):
    """What recording answers changed. An AI client compares `replaced_proposals`, its own earlier view of the pairs just
    answered, with what the person said, after they have said it."""

    replaced_proposals: list[JudgementValue] = []


class JudgementOut(JudgementValue, BasisOut):
    """One stored answer."""

    id: UUID
    needs_reassessment_since: datetime | None = None


class ConflictOut(BaseModel):
    """An answer that disagrees with the rest, and the strength the rest imply."""

    preferred_id: UUID
    other_id: UUID
    strength: int
    implied: float


class JudgementsOut(BaseModel):
    """A set of pairwise answers and what they say.

    `shares` are percentages for criteria weights; for options they are the scores on the criterion's scale. Items the answers do not
    connect yet are `unconnected` and have none. An evaluator's own proposals are listed and change nothing calculated here.
    """

    row_version: int
    scores_withheld: bool = False
    items: list[UUID]
    judgements: list[JudgementOut]
    judged_pairs: int = Field(description="Answers the figures here rest on.")
    proposed_pairs: int = Field(description="Answers an AI client proposed and no person has confirmed.")
    total_pairs: int
    shares: dict[UUID, float]
    unconnected: list[UUID]
    consistency_ratio: float | None
    conflicts: list[ConflictOut]
    close_pairs: list[PairRef]


# --- judging questions ------------------------------------------------------------------------------------------------


class QuestionItem(BaseModel):
    """One of the two items to compare."""

    id: UUID
    label: str
    description: str | None


class StrengthOut(BaseModel):
    """A step of the scale an answer is given on."""

    strength: int
    label: str


class JudgingQuestion(BaseModel):
    """The next pair a person should judge. It is chosen from people's own answers, and says neither what an AI client proposed
    nor how the items stand, because either would steer the answer. `first` and `second` are null when there is nothing to ask."""

    row_version: int
    text: str = Field(description="The question to put to the person, or why there is none.")
    first: QuestionItem | None = None
    second: QuestionItem | None = None
    criterion: QuestionItem | None = Field(default=None, description="The criterion the options are compared under; null when criteria are compared.")
    scale: list[StrengthOut]
    answered_pairs: int = Field(description="Pairs a person has judged.")
    total_pairs: int
    unconnected_items: int = Field(description="Items the people's answers do not reach yet; there is no result until it is 0.")
    is_settled: bool = Field(description="Every item is reached and one more answer is unlikely to change the order, so the person may stop.")


# --- proposals --------------------------------------------------------------------------------------------------------


ProposalKind = Literal["importance", "weight_judgement", "score", "option_judgement"]


class ProposalOut(BasisOut):
    """A value an AI client proposed and nobody has confirmed: the importance of a criterion, a score, or a pairwise answer."""

    id: UUID
    kind: ProposalKind
    criterion_id: UUID | None = Field(default=None, description="Null for an answer about two criteria.")
    criterion_label: str | None = None
    criterion_type: CriterionType | None = None
    is_mandatory: bool | None = Field(default=None, description="For the importance of a criterion, with `minimum_score` and `weight`.")
    minimum_score: Decimal | None = None
    unit: str | None = None
    number_scoring: NumberScoring | None = None
    option_id: UUID | None = None
    option_label: str | None = None
    score: Decimal | None = None
    result: AssessmentResult | None = None
    text_value: str | None = None
    number_value: Decimal | None = None
    weight: Decimal | None = None
    importance_rank: int | None = None
    preferred_id: UUID | None = None
    preferred_label: str | None = None
    other_id: UUID | None = None
    other_label: str | None = None
    strength: int | None = None
    rationale: str | None
    needs_reassessment_since: datetime | None = None
    evidence: list[ReferenceOut] = []
    hidden_evidence: int = 0


class ProposalsPage(BaseModel):
    """A page of proposals. `recorded_until` is quoted when they are confirmed or discarded, so one recorded or changed after this
    was read is left alone."""

    row_version: int
    total_count: int
    recorded_until: datetime | None
    items: list[ProposalOut]


class ProposalsChosen(BaseModel):
    """The proposals to confirm or discard: those named, or every one when none is, as they were at `recorded_until`."""

    recorded_until: AwareDatetime
    ids: list[UUID] | None = Field(default=None, min_length=1, max_length=MAX_VALUES_PER_REQUEST)


class ProposalsResolved(PartsChanged):
    """How many proposals were confirmed or discarded, and how many are left."""

    resolved: int
    remaining: int


# --- evaluators -------------------------------------------------------------------------------------------------------


class Assignment(BaseModel):
    """What an evaluator scores: the criteria named, or every criterion when none is."""

    criterion_ids: list[UUID] = Field(default=[], max_length=MAX_VALUES_PER_REQUEST)

    @property
    def all_criteria(self) -> bool:
        """Whether every criterion is scored, those added later included."""
        return not self.criterion_ids


class EvaluatorAdd(Assignment):
    """A person or group to score separately. A group is one evaluator that any of its members answers for, or, with
    `each_member`, each person who is a member now becomes an evaluator; a later change of the group adds nobody."""

    evaluator: PrincipalRef
    each_member: bool = False


class EvaluatorsAdded(PartsChanged):
    """The evaluators added."""

    evaluator_ids: list[UUID]


class EvaluatorWithdraw(BaseModel):
    """Why an evaluator's scores no longer count."""

    reason: _Reason


class ScoringOpen(BaseModel):
    """Opens the evaluators' scores. The reason is required while an evaluator has not submitted."""

    row_version: int
    reason: _Reason | None = None


class ScoringReopen(BaseModel):
    """Seals the scores again so the evaluators can change them. Those named, or all of them when none is named, have to submit
    again."""

    row_version: int
    reason: _Reason
    evaluator_ids: list[UUID] | None = Field(default=None, max_length=MAX_VALUES_PER_REQUEST)


class EvaluatorOut(BaseModel):
    """One evaluator. While scores are sealed nobody but the evaluator is told how far they have come."""

    id: UUID
    evaluator: PrincipalOut
    all_criteria: bool
    criterion_ids: list[UUID] = Field(description="The criteria scored, in order.")
    is_own: bool = Field(description="The reader is this evaluator, or a member of the group that is.")
    submitted_at: datetime | None
    submitted_by_id: UUID | None
    submitted_by_name: str | None = None
    withdrawn_at: datetime | None
    withdrawn_reason: str | None = Field(default=None, description="Shown to moderators, editors and evaluators.")
    missing: dict[UUID, int] | None = Field(
        default=None, description="Own evaluator only: options still to score, by criterion.",
    )


class EvaluatorsOut(BaseModel):
    """The evaluators of a comparison and where the scoring stands."""

    row_version: int
    scoring_mode: ScoringMode
    scoring_stage: ScoringStage | None
    opened_at: datetime | None
    opened_by_id: UUID | None
    opened_by_name: str | None
    opened_reason: str | None
    rescored_after_opening: bool
    may_moderate: bool
    may_edit: bool
    items: list[EvaluatorOut]


class EvaluatorScoresRow(BaseModel):
    """One option as an evaluator scored it."""

    option_id: UUID
    label: str
    cells: list[CellOut]


class EvaluatorScoresPage(BaseModel):
    """A page of one evaluator's own scores. Criteria that are not assigned have no cell."""

    row_version: int
    evaluator_id: UUID
    is_editable: bool
    total_count: int
    items: list[EvaluatorScoresRow]


class EvaluatorValueOut(BaseModel):
    """What one evaluator gave a cell. Under a criterion scored in pairs it rests on the answers they gave or confirmed."""

    evaluator_id: UUID
    score: Decimal | None = None
    result: AssessmentResult | None = None
    text_value: str | None = None
    number_value: Decimal | None = None
    rationale: str | None = None
    is_counted: bool = Field(description=(
        "False for a withdrawn evaluator and for a proposal the evaluator did not confirm; both are left out of the mean and the spread."
    ))
    is_proposed: bool = False
    is_submitted: bool
    needs_reassessment_since: datetime | None = None
    evidence: list[ReferenceOut] = []
    hidden_evidence: int = 0


class ModerationCell(BaseModel):
    """One option under one criterion: the evaluators' values and the agreed one."""

    option_id: UUID
    option_label: str
    criterion_id: UUID
    criterion_label: str
    criterion_type: CriterionType
    unit: str | None = None
    scale_min: int = Field(description="The scale of the criterion, its own or the default one.")
    scale_max: int
    lowest: Decimal | None = None
    highest: Decimal | None = None
    mean: Decimal | None = None
    spread: Decimal | None = None
    unanimous_result: AssessmentResult | None = None
    unanimous_number: Decimal | None = None
    is_marked: bool = Field(
        description="The scores differ by the spread threshold or more, or the results or numbers are not the same. Never for a text.",
    )
    is_agreed: bool
    needs_agreement: bool = Field(description="No value is agreed and the result waits for one. An optional text or number nobody gave needs none.")
    agreed_score: Decimal | None = None
    agreed_result: AssessmentResult | None = None
    agreed_text: str | None = None
    agreed_number: Decimal | None = None
    agreed_rationale: str | None = None
    proposed_score: Decimal | None = Field(default=None, description="What an AI client proposes to agree; it counts once it is confirmed.")
    proposed_result: AssessmentResult | None = None
    proposed_text: str | None = None
    proposed_number: Decimal | None = None
    proposed_rationale: str | None = None
    values: list[EvaluatorValueOut] = []


class ModerationPage(BaseModel):
    """A page of cells to agree. The range and the single values are shown to moderators, editors and evaluators; other readers
    see the mean, the spread and the agreed scores."""

    row_version: int
    scoring_stage: ScoringStage
    shows_individual: bool
    spread_threshold: Decimal
    cell_count: int
    unagreed_cells: int
    marked_cells: int
    total_count: int
    items: list[ModerationCell]


# --- result -----------------------------------------------------------------------------------------------------------


class RankedOption(ResultOut):
    """One option in the result."""

    option_id: UUID
    label: str
    is_recommended: bool


class SensitivityOut(BaseModel):
    """How far one criterion's share of the weight can move, the others keeping their proportions, before the result changes.
    `change` is the nearer of the two in percentage points, negative for a reduction; null when no change of this weight alters the result."""

    criterion_id: UUID
    share: float
    lower: float | None
    lower_option_id: UUID | None
    upper: float | None
    upper_option_id: UUID | None
    change: float | None


class RankingOut(BaseModel):
    """The result of the comparison: ranked options first, in order, then those without a rank.

    `first_ranked` and `recommended` are null where there is no lead to examine: nothing is ranked, no option is recommended,
    or an option that is not recommended is ahead.
    """

    row_version: int
    scores_withheld: bool
    scoring_stage: ScoringStage | None = Field(description="Where independent scoring stands; null while agreed scores are entered directly.")
    is_provisional: bool = Field(
        description="The result rests on a proposal nobody has confirmed, or uses the evaluators' mean for a cell without an agreed score.",
    )
    proposed_values: int = Field(
        description=(
            "Values of the result that an AI client proposed and nobody has confirmed: scores, pairwise answers, weights, and that a "
            "criterion is mandatory."
        ),
    )
    unagreed_cells: int
    rescored_after_opening: bool
    weight_problem: str | None
    unconnected_criteria: list[UUID]
    unconnected_options: dict[UUID, list[UUID]] = Field(description="By criterion scored in pairs: options its judgements do not reach.")
    ruled_out_extremes: dict[UUID, list[UUID]] = Field(
        default_factory=dict,
        description="By Number criterion scored by order: ruled-out options that alone hold the best or worst number.",
    )
    options: list[RankedOption]
    first_ranked: list[SensitivityOut] | None
    recommended: list[SensitivityOut] | None
    needs_reassessment: int = Field(description="Values given before a record they rest on changed.")
    weights_changed_at: datetime | None = Field(description="When a weight, type, mandatory setting or method last changed after scoring started.")
    weights_changed_by_id: UUID | None
    weights_changed_by_name: str | None = None
