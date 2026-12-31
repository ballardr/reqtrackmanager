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

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator

from app.models.assessment import CriterionKind, MandatoryResult, ScoreMethod, ScoringMode, ValueBasis, WeightingMethod
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonOption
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
_OptionLabel = Annotated[str, name_of(ComparisonOption.label)]
_CriterionLabel = Annotated[str, name_of(ComparisonCriterion.label)]


ScoringStage = Literal["scoring", "moderation", "agreed"]
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class RecordRefIn(BaseModel):
    """A record of any registered type."""

    type: str = Field(min_length=1, max_length=40)
    id: UUID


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


class ScoringUpdate(BaseModel):
    """How the comparison is scored. The mode and the spread threshold are kept when left out."""

    row_version: int
    scale_min: int = Field(ge=0, le=MAX_SCALE)
    scale_max: int = Field(ge=1, le=MAX_SCALE)
    weighting_method: WeightingMethod
    scoring_mode: ScoringMode | None = None
    spread_threshold: _Score | None = Field(
        default=None, description="The difference between evaluators' scores, in points, from which a cell is marked for discussion.",
    )
    confirm_mode_change: bool = Field(
        default=False,
        description="Confirms that the scores entered so far are kept as agreed scores and withheld until the evaluators' are opened.",
    )


# --- criteria ---------------------------------------------------------------------------------------------------------


class CriterionFields(BaseModel):
    """What a criterion says."""

    description: str | None = None
    score_method: ScoreMethod = ScoreMethod.SCALE
    lowest_meaning: _Meaning | None = None
    highest_meaning: _Meaning | None = None


class CriterionCreate(CriterionFields):
    """A new criterion, added last. The label may be left out when it has a source, whose code and title it then takes. Without
    a kind it is mandatory when a source is an approved requirement or decision, and weighted otherwise."""

    label: _CriterionLabel | None = None
    kind: CriterionKind | None = None
    weight: _Weight | None = None
    sources: list[RecordRefIn] = Field(default=[], max_length=MAX_RECORDS_PER_PART)


class CriterionUpdate(CriterionFields):
    """Every field of a criterion except its weight and place, which are set with the others'. `sources` left out keeps the
    sources; a source the person may not view is always kept."""

    label: _CriterionLabel
    kind: CriterionKind
    sources: list[RecordRefIn] | None = Field(default=None, max_length=MAX_RECORDS_PER_PART)
    discard_scores: bool = Field(
        default=False, description="Delete the scores or judgements that a new kind or scoring method cannot keep.",
    )


class CriterionOut(BaseModel):
    """One criterion."""

    id: UUID
    label: str
    description: str | None
    kind: CriterionKind
    score_method: ScoreMethod
    weight: Decimal
    share: float | None = Field(description="Percentage of the total weight; null for a mandatory criterion.")
    importance_rank: int | None
    position: int
    lowest_meaning: str | None
    highest_meaning: str | None
    weight_basis: ValueBasis
    sources: list[ReferenceOut] = []
    hidden_sources: int = 0


class CriteriaOut(BaseModel):
    """A comparison's criteria in order."""

    row_version: int
    weighting_method: WeightingMethod
    weight_problem: str | None = Field(description="Why the weights give no result yet; null when they do.")
    unconnected_criteria: list[UUID] = Field(description="Weighted criteria the pairwise judgements do not reach yet.")
    items: list[CriterionOut]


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


class CellOut(BaseModel):
    """One option under one criterion. Under a criterion scored in pairs the score is calculated from the judgements."""

    criterion_id: UUID
    score: Decimal | None = None
    result: MandatoryResult | None = None
    is_derived: bool = False
    rationale: str | None = None
    basis: ValueBasis | None = None
    recorded_by_id: UUID | None = None
    recorded_by_name: str | None = None
    recorded_at: datetime | None = None
    needs_reassessment_since: datetime | None = None
    is_provisional: bool = Field(
        default=False, description="No score is agreed: the value is the mean, or the unanimous result, of the evaluators'.",
    )
    evidence: list[ReferenceOut] = []
    hidden_evidence: int = 0


class ResultOut(BaseModel):
    """What the scores say about one option. `total` is on the scale; only a ranked option has a rank."""

    state: Literal["ranked", "incomplete", "ruled_out", "passed"]
    total: Decimal | None
    rank: int | None
    missing_criterion_ids: list[UUID]
    failed_criterion_ids: list[UUID]


class OptionOut(BaseModel):
    """One option with its scores. `result` is null while evaluators' scores are withheld."""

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
    items: list[OptionOut]


# --- scores and judgements --------------------------------------------------------------------------------------------


class ScoreEntry(BaseModel):
    """One cell. A field left out is kept. `score` belongs to a weighted criterion scored on the scale and `result` to a
    mandatory one; null clears it. Evidence the person may not view is always kept."""

    option_id: UUID
    criterion_id: UUID
    score: _Score | None = None
    result: MandatoryResult | None = None
    rationale: str | None = None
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


class ScoreGrid(BaseModel):
    """Every score without its text, for recalculating a result while weights are edited. `values` has one row per option and
    one column per criterion: a number, `pass`, `fail`, `not_assessed`, or null."""

    row_version: int
    scale_min: int
    scale_max: int
    scores_withheld: bool
    is_provisional: bool
    option_ids: list[UUID]
    option_labels: list[str]
    recommended_option_ids: list[UUID]
    criterion_ids: list[UUID]
    criterion_kinds: list[CriterionKind]
    weights: list[float]
    values: list[list[float | str | None]]


class JudgementIn(BaseModel):
    """Which of two items matters more, or is better, and how many times as much: 1 (equal) to 9 (extremely more)."""

    preferred_id: UUID
    other_id: UUID
    strength: int = Field(ge=1, le=9)
    rationale: str | None = None


class PairRef(BaseModel):
    """A pair of items, in either order."""

    first_id: UUID
    second_id: UUID


class JudgementsUpdate(BaseModel):
    """Answers to add or change, one per pair, and pairs whose answer is withdrawn. Every other answer is kept."""

    judgements: list[JudgementIn] = Field(default=[], max_length=MAX_VALUES_PER_REQUEST)
    remove: list[PairRef] = Field(default=[], max_length=MAX_VALUES_PER_REQUEST)


class JudgementOut(JudgementIn):
    """One stored answer."""

    basis: ValueBasis
    recorded_by_id: UUID | None
    recorded_at: datetime | None
    needs_reassessment_since: datetime | None = None


class ConflictOut(BaseModel):
    """An answer that disagrees with the rest, and the strength the rest imply."""

    preferred_id: UUID
    other_id: UUID
    strength: int
    implied: float


class JudgementsOut(BaseModel):
    """A set of pairwise answers and what they say.

    `shares` are percentages for criteria weights; for options they are the scores on the scale. Items the answers do not
    connect yet are `unconnected` and have none.
    """

    row_version: int
    scores_withheld: bool = False
    items: list[UUID]
    judgements: list[JudgementOut]
    judged_pairs: int
    total_pairs: int
    shares: dict[UUID, float]
    unconnected: list[UUID]
    consistency_ratio: float | None
    conflicts: list[ConflictOut]
    close_pairs: list[PairRef]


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
    """What one evaluator gave a cell."""

    evaluator_id: UUID
    score: Decimal | None = None
    result: MandatoryResult | None = None
    rationale: str | None = None
    is_counted: bool = Field(description="False for a withdrawn evaluator, whose values are left out of the mean and the spread.")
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
    kind: CriterionKind
    lowest: Decimal | None = None
    highest: Decimal | None = None
    mean: Decimal | None = None
    spread: Decimal | None = None
    unanimous_result: MandatoryResult | None = None
    is_marked: bool = Field(description="The scores differ by the spread threshold or more, or the results are not the same.")
    is_agreed: bool
    agreed_score: Decimal | None = None
    agreed_result: MandatoryResult | None = None
    agreed_rationale: str | None = None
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
    is_provisional: bool = Field(description="A cell without an agreed score uses the evaluators' mean.")
    unagreed_cells: int
    rescored_after_opening: bool
    weight_problem: str | None
    unconnected_criteria: list[UUID]
    unconnected_options: dict[UUID, list[UUID]] = Field(description="By criterion scored in pairs: options its judgements do not reach.")
    options: list[RankedOption]
    first_ranked: list[SensitivityOut] | None
    recommended: list[SensitivityOut] | None
    needs_reassessment: int = Field(description="Values given before a record they rest on changed.")
    weights_changed_at: datetime | None = Field(description="When a weight, kind or method last changed after scoring started.")
    weights_changed_by_id: UUID | None
    weights_changed_by_name: str | None
