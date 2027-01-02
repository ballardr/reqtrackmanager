"""
Module: modules.decisions.comparisons.parts

Every change to the parts of a comparison: its scoring settings, evaluation criteria, weights, options and the order of each.
Scores and judgements are written by `scoring`.

Responsibilities:
- `Work`: one person's change to one comparison, already checked for the right to edit and the lock.
- Settings, criteria, weights, options, orders: validate, write, keep the links in step and record one audit event.
- `refresh_weights`: keeps the stored weights of a ranked or pairwise weighting equal to what they are derived from.
- `check_proposal`: refuses an AI client's own view where it may not stand.
- `judged_standing`: whose judgement weights calculated from pairwise answers are.
- `note_weight_change`: marks that weights changed after scoring started.
- `scoring_started`: whether a change may meet scores.

Design decisions:
- Nothing here commits.
- An option and a criterion are always looked up through their comparison, because the tables do not say that the two ends of
  a score belong together.
- A ranked or pairwise weight is stored as a percentage beside the entered ones, so changing to direct weights starts from
  the derived values, and a small weight keeps its digits.
- A change that would leave a score with no meaning (a scale it falls outside, a type that holds another sort of value) is
  refused with the cells named, or needs the person to ask for the scores to be deleted.
- While evaluators' scores are sealed, a change is treated as if they had scored everything, so neither its refusal nor what it
  records says whether they have.
- A criterion that the comparison's type enforces is not deleted, and what is enforced of it does not change, by any route.
- Scores given on a scale that changes are kept or converted as the person decides: either may be right, and neither shows from the
  outcome alone. A change that alters no score asks nothing.
- An option or criterion added while evaluators score returns the submissions it leaves incomplete.
- The importance of a criterion (its weight, and that it is mandatory with its minimum) carries whose judgement it is, as one
  value. A weight nobody gave has none, so an AI client may propose one.
- An audit event holds names, scores and weights, and never a description, a rationale or the title of a named record.
- The ceilings are the server's (`assessment_max_items`, `assessment_max_criteria`, `pairwise_max_items`) and are read at
  each change, so raising one takes effect at once. A comparison that is over a lowered ceiling stays readable.

Dependencies: `edits`, `matrix`, `references`, `submissions`, `services.assessment`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, get_args

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.config import get_settings
from app.models.assessment import CriterionType, ScoreMethod, ValueBasis, WeightingMethod
from app.models.enums import ArtefactType
from app.models.file import FileAsset
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import edits, enforced, matrix, submissions
from app.modules.decisions.comparisons.ceilings import criteria_problem, pairs_problem
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonFile,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonReference,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import (
    CriterionCreate,
    CriterionFields,
    CriterionUpdate,
    ExistingScores,
    OptionCreate,
    OptionFields,
    OptionsFromRecords,
    OptionUpdate,
    RecordRefIn,
    ScoringUpdate,
    WeightsUpdate,
)
from app.modules.decisions.comparisons.references import CRITERION_LABEL_LIMIT, Names, Role, release_references, set_references
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, DECISION_ARTEFACT_TYPE
from app.modules.registry import ArtefactSummary, RecordRef
from app.schemas.assessment import NumberScoring
from app.services.assessment import (
    AssessmentError,
    Scale,
    basis_of,
    criterion_problem,
    has_value,
    is_provisional,
    on_scale,
    proposal_refusal,
    rank_order_weights,
    stored_score,
    unconfirmed,
    weight_shares,
)
from app.services.audit import log_event
from app.services.files import delete_file
from app.services.lifecycles import approved_states_in

#: The most characters of each Markdown field of a part.
PART_MARKDOWN = {"description": 50_000, "text_value": 50_000, "rationale": 50_000, "importance_rationale": 50_000}
#: The record types whose approved records bind the project, so a criterion made from one is a mandatory Pass or Fail unless said otherwise.
_BINDING_TYPES = frozenset({ArtefactType.REQUIREMENT.value, DECISION_ARTEFACT_TYPE})
#: The most cells a refusal names, and the most characters of a name an audit event keeps.
_NAMED_CELLS = 5
_AUDIT_NAME = 80


def _refuse(code: int, message: str) -> HTTPException:
    return HTTPException(code, message)


def unprocessable(message: str) -> HTTPException:
    """A 422 with a sentence for the person."""
    return _refuse(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def conflict(message: str) -> HTTPException:
    """A 409 with a sentence for the person."""
    return _refuse(status.HTTP_409_CONFLICT, message)


def needs_confirmation(message: str, field: str) -> HTTPException:
    """A 409 that the same request passes once `field` is true, so a screen can ask the person instead of only refusing."""
    return HTTPException(status.HTTP_409_CONFLICT, {"message": message, "confirm_with": field})


def needs_choice(message: str) -> HTTPException:
    """A 409 that the same request passes once `existing_scores` says what becomes of the scores."""
    return HTTPException(
        status.HTTP_409_CONFLICT, {"message": message, "confirm_with": "existing_scores", "choices": list(get_args(ExistingScores))},
    )


def audit_name(label: str) -> str:
    """A part's name as an audit event keeps it: the code alone when the name is a record's code and title, because the event
    outlives the record and the title may name a person."""
    code = leading_code(label)
    if code is not None:
        return code
    return label if len(label) <= _AUDIT_NAME else f"{label[:_AUDIT_NAME - 1]}…"


@dataclass
class Work:
    """One person's change to a comparison whose row is locked, that is still being worked on and that they may edit.

    Attributes:
        db: Active session; nothing is committed.
        project / comparison: The comparison and its project.
        actor: The person.
        via_ai: The request came from an AI client.
        notices: What the person should know about the change.
    """

    db: Session
    project: Project
    comparison: OptionsComparison
    actor: User
    via_ai: bool = False
    notices: list[str] = field(default_factory=list)
    _names: Names | None = None

    @property
    def names(self) -> Names:
        """The person's view of the records, read when first needed."""
        if self._names is None:
            self._names = Names(self.db, self.project, self.actor.id)
        return self._names

    def record(self, action: str, detail: dict[str, Any]) -> None:
        """Counts the change in the comparison's version and records its audit event."""
        self.comparison.row_version += 1
        self.note(action, detail)

    def note(self, action: str, detail: dict[str, Any]) -> None:
        """Records an audit event without changing the comparison's version: for what an evaluator does, which must not show.
        An AI client's request is marked as one."""
        log_event(
            self.db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=self.comparison.id, action=action, actor_id=self.actor.id,
            project_id=self.project.id, detail={**detail, "via": "mcp"} if self.via_ai else detail,
        )
        self.db.flush()

    def basis(self, stated: ValueBasis | None) -> ValueBasis:
        """The basis of a value this request records, given what it states."""
        return basis_of(stated, via_ai_client=self.via_ai)

    def proposes(self, stated: ValueBasis | None) -> bool:
        """Whether a value is an AI client's own view."""
        return self.basis(stated) is ValueBasis.PROPOSED

    def stamp(self, stated: ValueBasis | None) -> dict[str, Any]:
        """The basis columns of a value recorded in this change."""
        return {
            "basis": self.basis(stated), "recorded_by_id": self.actor.id, "recorded_at": datetime.now(UTC),
            "confirmed_by_id": None, "confirmed_at": None,
        }

    def references(self, role: Role, wanted: dict[uuid.UUID, Sequence[RecordRefIn]]) -> bool:
        """`set_references` for this change; returns whether anything changed."""
        changed, notices = set_references(self.db, self.project, self.comparison, self.actor.id, self.names, role, wanted)
        self.notices += notices
        return changed


def check_proposal(
    work: Work, stated: ValueBasis | None, subject: str, *, rationale: str | None, holds_judgement: bool, has_value: bool = True,
) -> None:
    """Refuses an AI client's own view where a person's judgement stands, or without a rationale. Anything else passes.

    Args:
        work: The change.
        stated: The basis the request states for the value.
        subject: The value, as the start of a sentence.
        rationale: The rationale the value would have.
        holds_judgement: Whether a person's judgement is there already.
        has_value: False when the request takes the value away, which needs no rationale.

    Raises:
        HTTPException: 409 for a person's judgement; 422 without a rationale.
    """
    if not work.proposes(stated):
        return
    why = proposal_refusal(rationale=rationale if has_value else "none needed", holds_judgement=holds_judgement)
    if why is not None:
        raise (conflict if holds_judgement else unprocessable)(f"{subject} cannot be proposed, because {why}.")


def said_basis(work: Work, basis: ValueBasis) -> dict[str, str]:
    """The basis of a value as an audit event holds it: only an AI client's values state one."""
    return {"basis": basis.value} if work.via_ai else {}


def text_or_none(value: str | None) -> str | None:
    """The text as it was written, or `None` for a blank one."""
    return value if value and value.strip() else None


# --- looking up parts -------------------------------------------------------------------------------------------------


def option_or_404(db: Session, comparison_id: uuid.UUID, option_id: uuid.UUID) -> ComparisonOption:
    """An option of this comparison.

    Raises:
        HTTPException: 404.
    """
    option = db.scalar(select(ComparisonOption).where(
        ComparisonOption.id == option_id, ComparisonOption.comparison_id == comparison_id,
    ))
    if option is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Option not found.")
    return option


def criterion_or_404(db: Session, comparison_id: uuid.UUID, criterion_id: uuid.UUID) -> ComparisonCriterion:
    """A criterion of this comparison.

    Raises:
        HTTPException: 404.
    """
    criterion = db.scalar(select(ComparisonCriterion).where(
        ComparisonCriterion.id == criterion_id, ComparisonCriterion.comparison_id == comparison_id,
    ))
    if criterion is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
    return criterion


def options_by_id(db: Session, comparison_id: uuid.UUID, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, ComparisonOption]:
    """The given options, all of them of this comparison.

    Raises:
        HTTPException: 404 when one is not.
    """
    found = {o.id: o for o in db.scalars(select(ComparisonOption).where(  # query-order-ok: a map
        ComparisonOption.comparison_id == comparison_id, ComparisonOption.id.in_(ids),
    ))}
    if len(found) != len(set(ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Option not found.")
    return found


# --- ceilings and scoring state ---------------------------------------------------------------------------------------


def recommended_options(db: Session, comparison_id: uuid.UUID) -> list[ComparisonOption]:
    """The options the comparison recommends, in their own order."""
    return list(db.scalars(
        select(ComparisonOption).where(ComparisonOption.comparison_id == comparison_id, ComparisonOption.is_recommended.is_(True))
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ))


def _within(problem: str | None) -> None:
    """Refuses a change for the reason a ceiling gives.

    Raises:
        HTTPException: 422.
    """
    if problem is not None:
        raise unprocessable(problem)


def check_option_count(count: int, *, in_pairs: bool) -> None:
    """Refuses more options than the server allows.

    Args:
        count: The options the comparison would have.
        in_pairs: Whether a criterion compares them in pairs, which has a lower ceiling of its own.

    Raises:
        HTTPException: 422 naming the ceiling.
    """
    ceiling = get_settings().assessment_max_items
    if count > ceiling:
        raise unprocessable(f"A comparison may hold at most {ceiling:,} options on this server.")
    if in_pairs:
        _within(pairs_problem(count, "options"))


def check_criterion_count(criteria: int, weighted: int, method: WeightingMethod) -> None:
    """Refuses more criteria than the server allows.

    Raises:
        HTTPException: 422 naming the ceiling.
    """
    _within(criteria_problem(criteria, weighted, method))


def option_count(db: Session, comparison_id: uuid.UUID) -> int:
    """How many options the comparison has."""
    return db.scalar(select(func.count()).select_from(ComparisonOption).where(ComparisonOption.comparison_id == comparison_id)) or 0


def _value_count(db: Session, criterion: ComparisonCriterion, *, evaluators_only: bool) -> int:
    """How many values and pairwise answers exist under the criterion, whoever gave them or the evaluators' only."""
    tables: tuple[tuple[Any, list[Any]], ...] = ((ComparisonScore, [has_value(ComparisonScore)]), (ComparisonOptionJudgement, []))
    return sum(
        db.scalar(select(func.count()).select_from(table).where(
            table.criterion_id == criterion.id, *conditions, *([table.evaluator_id.is_not(None)] if evaluators_only else []),
        )) or 0
        for table, conditions in tables
    )


def scoring_started(db: Session, comparison: OptionsComparison) -> bool:
    """Whether any option has been scored or judged. A text is no score, and a number only where it adds to the total. While
    evaluators' scores are sealed it is whether anyone could have scored: there is an evaluator or an agreed score."""
    if matrix.is_withheld(comparison):
        evaluated = exists().where(ComparisonEvaluator.comparison_id == comparison.id)
        return bool(db.scalar(select(evaluated))) or matrix.has_agreed_values(db, comparison.id)
    ids = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison.id)
    return bool(db.scalar(select(or_(
        exists().where(
            ComparisonScore.criterion_id.in_(ids), or_(ComparisonScore.score.is_not(None), ComparisonScore.result.is_not(None)),
        ),
        exists().where(
            ComparisonScore.criterion_id.in_(ids.where(ComparisonCriterion.is_weighted.is_(True))), ComparisonScore.number_value.is_not(None),
        ),
        exists().where(ComparisonOptionJudgement.criterion_id.in_(ids)),
    ))))


def has_values(db: Session, comparison: OptionsComparison) -> bool:
    """Whether any cell has a value of any kind, or while evaluators' scores are sealed whether one may have."""
    ids = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison.id)
    return scoring_started(db, comparison) or bool(db.scalar(select(
        exists().where(ComparisonScore.criterion_id.in_(ids), ComparisonScore.evaluator_id.is_(None), has_value(ComparisonScore))
    )))


def note_weight_change(work: Work, *, started: bool | None = None) -> None:
    """Marks the comparison when scoring has started, so a reader sees that the weights changed afterwards.

    Args:
        work: The change.
        started: `scoring_started` as it was before the change, where the change deletes scores.
    """
    if scoring_started(work.db, work.comparison) if started is None else started:
        work.comparison.weights_changed_at = datetime.now(UTC)
        work.comparison.weights_changed_by_id = work.actor.id


def refresh_weights(work: Work, criteria: Sequence[ComparisonCriterion]) -> None:
    """Derives the stored weights again where they come from an order or from pairwise answers.

    Weights whose answers do not connect every criterion keep their last values, which no result uses until they do.
    """
    weighted = [c for c in criteria if c.is_weighted]
    method = work.comparison.weighting_method
    if not weighted or method is WeightingMethod.DIRECT:
        return
    if method is WeightingMethod.RANKED:
        last = max((c.importance_rank or 0 for c in weighted), default=0) + 1
        for criterion in weighted:
            if criterion.importance_rank is None:
                criterion.importance_rank = last
        derived = {key: float(w) for key, w in rank_order_weights({str(c.id): c.importance_rank or last for c in weighted}).items()}
    else:
        keys = [str(c.id) for c in weighted]
        result = matrix.judged(keys, matrix.weight_judgements(work.db, [c.id for c in weighted]).judgements)
        if result is None or result.weights is None:
            return
        derived = result.weights
    for criterion in weighted:
        criterion.weight = (Decimal(str(derived[str(criterion.id)])) * 100).quantize(Decimal("0.000001"))
    work.db.flush()


# --- whose judgement the importance of a criterion is ------------------------------------------------------------------


def _holds_importance(criterion: ComparisonCriterion) -> bool:
    """Whether a person has judged the criterion's importance. A weight nobody gave is not a judgement."""
    stated = criterion.recorded_at is not None or criterion.is_mandatory
    return stated and not is_provisional(criterion.basis, criterion.confirmed_at)


def _state_importance(work: Work, criterion: ComparisonCriterion, stated: ValueBasis | None) -> None:
    """Records whose judgement the criterion's new importance is. The caller has checked a proposal."""
    for key, value in work.stamp(stated).items():
        setattr(criterion, key, value)


def _importance(criterion_label: str) -> str:
    """The importance of a criterion as a refusal names it."""
    return f'The importance of "{audit_name(criterion_label)}"'


_STANDING = ("basis", "recorded_by_id", "recorded_at", "confirmed_by_id", "confirmed_at")


def standing_of(row: Any) -> dict[str, Any]:
    """The basis columns of a stored value."""
    return {key: getattr(row, key) for key in _STANDING}


def takes_judged_standing(criterion: ComparisonCriterion) -> bool:
    """Whether a criterion takes the standing of weights calculated from pairwise answers. One that an AI client proposed as
    mandatory stays proposed until a person confirms it."""
    return criterion.is_weighted and not (criterion.is_mandatory and is_provisional(criterion.basis, criterion.confirmed_at))


def judged_standing(db: Session, criteria: Sequence[ComparisonCriterion]) -> dict[str, Any] | None:
    """The basis columns of weights calculated from pairwise answers: those of the last answer, or of the last proposal nobody has
    confirmed when there is one, because the weights rest on it.

    Args:
        db: Active session (read only).
        criteria: The criteria with a weight.

    Returns:
        `None` when the answers do not connect the criteria, so the stored weights do not come from them.
    """
    ids = [c.id for c in criteria]
    result = matrix.judged([str(i) for i in ids], matrix.weight_judgements(db, ids).judgements)
    table = ComparisonWeightJudgement
    last = None if result is None or result.weights is None else db.scalar(
        select(table).where(table.preferred_id.in_(ids), table.other_id.in_(ids))
        .order_by(unconfirmed(table).desc(), table.recorded_at.desc().nulls_last(), table.id).limit(1)
    )
    return None if last is None else standing_of(last)


# --- settings ---------------------------------------------------------------------------------------------------------


def _words(scale: Scale) -> str:
    return f"{scale[0]} to {scale[1]}"


def _require_inside(work: Work, criteria: Sequence[ComparisonCriterion], scale: Scale) -> None:
    """Refuses to keep the scores under the criteria where one lies outside the new scale. While evaluators' scores are sealed a
    narrower scale is refused without looking at them.

    Raises:
        HTTPException: 422 naming the scores.
    """
    low, high = scale
    refused = f"The scores cannot be kept on a scale of {_words(scale)}, because"
    if matrix.is_withheld(work.comparison):
        if any(low > matrix.scale_of(work.comparison, c)[0] or high < matrix.scale_of(work.comparison, c)[1] for c in criteria):
            raise unprocessable(f"{refused} scores may have been given on the present one. Convert them instead.")
        return
    outside = and_(
        ComparisonScore.criterion_id.in_([c.id for c in criteria]), or_(ComparisonScore.score < low, ComparisonScore.score > high),
    )
    found = work.db.scalar(select(func.count()).select_from(ComparisonScore).where(outside)) or 0
    if not found:
        return
    cells = work.db.execute(
        select(ComparisonOption.label, ComparisonCriterion.label, ComparisonScore.score)
        .join(ComparisonOption, ComparisonOption.id == ComparisonScore.option_id)
        .join(ComparisonCriterion, ComparisonCriterion.id == ComparisonScore.criterion_id)
        .where(outside).order_by(ComparisonOption.position, ComparisonCriterion.position, ComparisonScore.id).limit(_NAMED_CELLS)
    ).all()
    named = "; ".join(f"{audit_name(option)} under {audit_name(criterion)} ({score.normalize():f})" for option, criterion, score in cells)
    more = f"; and {found - len(cells)} more" if found > len(cells) else ""
    raise unprocessable(f"{refused} these scores are outside it: {named}{more}. Convert them instead.")


def _scored(work: Work, criteria: Sequence[ComparisonCriterion]) -> bool:
    """Whether a score was entered under one of the Scale criteria, or while evaluators' scores are sealed whether one may have
    been."""
    ids = [c.id for c in criteria if c.criterion_type is CriterionType.SCALE]
    if not ids:
        return False
    if matrix.is_withheld(work.comparison):
        return scoring_started(work.db, work.comparison)
    return bool(work.db.scalar(select(exists().where(ComparisonScore.criterion_id.in_(ids), ComparisonScore.score.is_not(None)))))


def _rescale(
    work: Work, criteria: Sequence[ComparisonCriterion], scale: Scale, choice: ExistingScores | None, *, settings: bool = False,
) -> ExistingScores | None:
    """Keeps or converts the scores under criteria that get another scale. The criteria still have the present one.

    Args:
        work: The change.
        criteria: The criteria.
        scale: The new scale.
        choice: What the person decided.
        settings: Whether the criteria name scores of their own that the change affects, such as a minimum.

    Returns:
        What was done; `None` when there was nothing to decide.

    Raises:
        HTTPException: 409 when the person has to decide; 422 when a score that is to be kept lies outside the new scale.
    """
    scored = _scored(work, criteria)
    if not scored and not settings:
        return None
    if choice is None:
        sealed = matrix.is_withheld(work.comparison)
        what = "Scores may have been given on the present scale" if scored and sealed else (
            "Scores were given on the present scale" if scored else "The criteria state scores on the present scale"
        )
        raise needs_choice(f"{what}. Keep them as they are, or convert each to the same place on the scale of {_words(scale)}.")
    scales = [criterion for criterion in criteria if criterion.criterion_type is CriterionType.SCALE]
    if choice == "keep":
        _require_inside(work, scales, scale)
        if scored:
            work.notices.append(
                f"The scores are kept as they are. The same score has another place on a scale of {_words(scale)}, so totals may change."
            )
        return choice
    for criterion in scales if scored else []:
        present = matrix.scale_of(work.comparison, criterion)
        low, high = (0, 0) if matrix.scored_in_pairs(criterion) else (present[0], scale[0])
        # Multiplied before it is divided, so that the only rounding is the last one.
        place = (ComparisonScore.score - low) * (scale[1] - high) / (present[1] - low) + high
        work.db.execute(
            update(ComparisonScore).where(ComparisonScore.criterion_id == criterion.id, ComparisonScore.score.is_not(None))
            .values(score=func.round(place, 3)).execution_options(synchronize_session="fetch")
        )
    if scored:
        work.notices.append(f"The scores were converted to the same place on the scale of {_words(scale)}.")
    return choice


def _settings_on(criterion: ComparisonCriterion, scale: Scale, other: Scale) -> dict[str, Any]:
    """The scores that the criterion's settings name, at the same place on another scale."""
    def moved(value: Decimal) -> Decimal:
        return stored_score(on_scale(value, scale, other, in_pairs=matrix.scored_in_pairs(criterion)))

    scoring = matrix.number_scoring_of(criterion)
    found: dict[str, Any] = {
        name: moved(value) for name in ("minimum_score", "pass_score", "fail_score") if (value := getattr(criterion, name)) is not None
    }
    return found if scoring is None else {**found, "number_scoring": scoring.with_scores(moved).stored()}


def _named_scores(criterion: ComparisonCriterion, *, minimum: bool) -> list[Decimal]:
    """The scores that the criterion's settings name, its minimum only where `minimum`."""
    scoring = matrix.number_scoring_of(criterion)
    named = [criterion.minimum_score if minimum else None, criterion.pass_score, criterion.fail_score]
    return [score for score in named if score is not None] + list(scoring.scores() if scoring else ())


def set_scale(work: Work, scale: Scale, *, convert: bool) -> list[dict[str, str]]:
    """Sets the default scale and what the settings of the criteria that follow it say. The caller has dealt with the scores.

    Args:
        work: The change.
        scale: The new default scale.
        convert: Whether the scores that the settings name keep their place instead of their value. An enforced minimum always does.

    Returns:
        The minimum scores that changed, for the audit event.

    Raises:
        HTTPException: 422 when a score that is to be kept lies outside the new scale.
    """
    comparison = work.comparison
    present = comparison.scale_min, comparison.scale_max
    if scale == present:
        return []
    fixed = _fixed_minimums(work)
    following = [c for c in matrix.criteria_of(work.db, comparison.id) if matrix.own_scale(c) is None]
    if not convert:
        beyond = [
            audit_name(c.label) for c in following
            if any(not scale[0] <= score <= scale[1] for score in _named_scores(c, minimum=c.id not in fixed))
        ]
        if beyond:
            more = f"; and {len(beyond) - _NAMED_CELLS} more" if len(beyond) > _NAMED_CELLS else ""
            raise unprocessable(
                f"The scores cannot be kept on a scale of {_words(scale)}, because these criteria state a score outside it: "
                f"{'; '.join(beyond[:_NAMED_CELLS])}{more}. Convert them instead."
            )
    before = {c.id: c.minimum_score for c in following}
    for criterion in following if convert else []:
        for name, value in _settings_on(criterion, present, scale).items():
            setattr(criterion, name, value)
    comparison.scale_min, comparison.scale_max = scale
    if fixed:
        # Read from the rule and not from the present minimum, which was rounded.
        rules = _enforced(work).rules
        for criterion in following:
            if criterion.id in fixed and criterion.id in rules:
                criterion.minimum_score = rules[criterion.id].minimum_score
    work.db.flush()
    changes = []
    for criterion in following:
        earlier, now = before[criterion.id], criterion.minimum_score
        if earlier is None or now is None or earlier == now:
            continue
        change = {"from": f"{earlier.normalize():f}", "to": f"{now.normalize():f}"}
        changes.append({"criterion": audit_name(criterion.label), **change})
        work.notices.append(
            f'The {"enforced " if criterion.id in fixed else ""}minimum score of "{audit_name(criterion.label)}" is now {change["to"]}, '
            "the same place on the new scale."
        )
    return changes


def _fixed_minimums(work: Work) -> set[uuid.UUID]:
    """The criteria whose minimum score the comparison's type enforces and that fulfil the rule."""
    held = _enforced(work)
    return set(held.rules.keys() - held.differing.keys())


def _change_scale(work: Work, scale: Scale, choice: ExistingScores | None) -> dict[str, Any]:
    """Gives the comparison another default scale, and keeps or converts what was said on the present one.

    Returns:
        The part of the audit detail that says what became of scores and minimums.

    Raises:
        HTTPException: As `_rescale` and `set_scale`.
    """
    fixed = _fixed_minimums(work)
    following = [c for c in matrix.criteria_of(work.db, work.comparison.id) if matrix.own_scale(c) is None]
    named = any(_named_scores(c, minimum=c.id not in fixed) for c in following)
    done = _rescale(work, following, scale, choice, settings=named)
    minimums = set_scale(work, scale, convert=done == "convert")
    return {**({"existing_scores": done} if done else {}), **({"minimum_scores": minimums} if minimums else {})}


def update_scoring(work: Work, payload: ScoringUpdate) -> None:
    """Changes the scale, the weighting method, the scoring mode and the spread threshold.

    Changing to ranked weights starts from the order of the present weights, and changing to direct ones from their values.

    Raises:
        HTTPException: 422 for a scale without two points, one that leaves a score or a minimum that is to be kept outside it, or more
            criteria than one pairwise set may hold; 409 when a new scale needs `existing_scores`, and for a change of mode as
            `evaluators.change_mode`.
    """
    # `evaluators` builds on this module.
    from app.modules.decisions.comparisons.evaluators import change_mode

    comparison = work.comparison
    mode = payload.scoring_mode or comparison.scoring_mode
    threshold = comparison.spread_threshold if payload.spread_threshold is None else payload.spread_threshold
    before = {
        "scale_min": comparison.scale_min, "scale_max": comparison.scale_max, "weighting_method": comparison.weighting_method.value,
        "scoring_mode": comparison.scoring_mode.value, "spread_threshold": f"{comparison.spread_threshold.normalize():f}",
    }
    after = {
        "scale_min": payload.scale_min, "scale_max": payload.scale_max, "weighting_method": payload.weighting_method.value,
        "scoring_mode": mode.value, "spread_threshold": f"{threshold.normalize():f}",
    }
    if before == after:
        return
    if payload.scale_max <= payload.scale_min:
        raise unprocessable("The highest score must be greater than the lowest.")
    scale = payload.scale_min, payload.scale_max
    rescaled = scale != (comparison.scale_min, comparison.scale_max)
    said = _change_scale(work, scale, payload.existing_scores) if rescaled else {}
    if said.get("existing_scores") == "keep" and scoring_started(work.db, comparison):
        note_weight_change(work, started=True)
    comparison.spread_threshold = threshold
    if mode is not comparison.scoring_mode:
        change_mode(work, mode, confirmed=payload.confirm_mode_change)
    if payload.weighting_method is not comparison.weighting_method:
        criteria = matrix.criteria_of(work.db, comparison.id)
        weighted = [c for c in criteria if c.is_weighted]
        check_criterion_count(0, len(weighted), payload.weighting_method)
        standing = judged_standing(work.db, weighted) if comparison.weighting_method is WeightingMethod.PAIRWISE else None
        if standing is not None:
            for criterion in filter(takes_judged_standing, weighted):
                for key, value in standing.items():
                    setattr(criterion, key, value)
        comparison.weighting_method = payload.weighting_method
        if payload.weighting_method is WeightingMethod.RANKED:
            places = {w: place for place, w in enumerate(sorted({c.weight for c in weighted}, reverse=True), 1)}
            for criterion in weighted:
                criterion.importance_rank = places[criterion.weight]
        refresh_weights(work, criteria)
        note_weight_change(work)
    work.record("scoring_changed", {"before": before, "after": after, **said})


# --- criteria ---------------------------------------------------------------------------------------------------------


def _weight_text(criterion: ComparisonCriterion) -> str:
    return f"{criterion.weight.normalize():f}"


def _binding(work: Work, sources: Collection[tuple[RecordRef, ArtefactSummary]]) -> bool:
    """Whether a source is an approved requirement or an approved decision."""
    for (artefact_type, _), summary in sources:
        if artefact_type in _BINDING_TYPES:
            approved = approved_states_in(work.db, summary.project_id or work.project.id, artefact_type)
            if approved is not None and summary.status in approved:
                return True
    return False


def _check_usable(criteria: Iterable[ComparisonCriterion]) -> None:
    """Refuses weights that are all zero.

    Raises:
        HTTPException: 422.
    """
    try:
        weight_shares({str(c.id): c.weight for c in criteria if c.is_weighted})
    except AssessmentError as exc:
        raise unprocessable(str(exc)) from exc


#: What decides the result besides a criterion's type, and so whose judgement is kept.
_IMPORTANCE = frozenset({"is_mandatory", "minimum_score", "is_weighted"})
#: What decides how much a value counts as.
_COUNTING = frozenset({"scale_min", "scale_max", "pass_score", "fail_score", "number_scoring"})


def _own_settings(payload: CriterionFields) -> dict[str, Any]:
    """The columns of a criterion that a request sets as they are, whatever its type."""
    scoring = payload.number_scoring
    return {
        "score_method": payload.score_method, "minimum_score": payload.minimum_score, "given_by_evaluators": payload.given_by_evaluators,
        "unit": text_or_none(payload.unit), "scale_min": payload.scale_min, "scale_max": payload.scale_max,
        "pass_score": payload.pass_score, "fail_score": payload.fail_score, "number_scoring": None if scoring is None else scoring.stored(),
    }


def _check_settings(work: Work, settings: dict[str, Any]) -> None:
    """Refuses settings a criterion cannot have together, or that compare more options in pairs than the server allows.

    Args:
        work: The change.
        settings: The criterion's columns, under their names.

    Raises:
        HTTPException: 422.
    """
    problem = criterion_problem(
        settings["criterion_type"], score_method=settings["score_method"], is_mandatory=settings["is_mandatory"],
        minimum=settings["minimum_score"], is_weighted=settings["is_weighted"], given_by_evaluators=settings["given_by_evaluators"],
        unit=settings["unit"], own_scale=(settings["scale_min"], settings["scale_max"]), pass_score=settings["pass_score"],
        fail_score=settings["fail_score"],
        number_scoring=None if settings["number_scoring"] is None else NumberScoring.model_validate(settings["number_scoring"]),
        default_scale=(work.comparison.scale_min, work.comparison.scale_max),
    )
    if problem is not None:
        raise unprocessable(problem)
    if settings["score_method"] is ScoreMethod.PAIRWISE:
        _within(pairs_problem(option_count(work.db, work.comparison.id), "options"))


def _said_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Settings of a criterion as an audit event holds them."""
    return {
        key: f"{value.normalize():f}" if isinstance(value, Decimal) else getattr(value, "value", value) for key, value in settings.items()
    }


def _warn_relative_minimum(work: Work, criterion: ComparisonCriterion) -> None:
    """Tells the person what a minimum means where the scores are relative to the best option."""
    if criterion.minimum_score is not None and matrix.scored_in_pairs(criterion):
        work.notices.append(
            f'The scores under "{audit_name(criterion.label)}" are relative to the best option, so adding, deleting or judging an '
            "option can change which options reach the minimum score."
        )


def _enforced(work: Work) -> enforced.Standing:
    """What the comparison's type enforces, measured against its criteria as they are."""
    return enforced.standing(work.db, work.project, work.comparison, matrix.criteria_of(work.db, work.comparison.id))


def add_criterion(work: Work, payload: CriterionCreate) -> ComparisonCriterion:
    """Adds a criterion last.

    Raises:
        HTTPException: 404 for a source the person may not view; 422 for no label and no source, weights that are all zero,
            settings the type cannot have, too long a text, too many criteria, or an importance proposed without a rationale.
    """
    edits.check_markdown(payload.model_dump(include={"description", "importance_rationale"}), PART_MARKDOWN)
    refs = [(s.type, s.id) for s in payload.sources]
    seen = work.names.require(refs)
    if payload.label is None and not refs:
        raise unprocessable("A criterion needs a label or a source record.")
    plain = payload.score_method is ScoreMethod.SCALE and payload.minimum_score is None and payload.scale_min is None
    criterion_type = payload.criterion_type or (
        CriterionType.PASS_FAIL if plain and _binding(work, seen.items()) else CriterionType.SCALE
    )
    is_weighted = criterion_type is CriterionType.SCALE if payload.is_weighted is None else payload.is_weighted
    settings = {
        **_own_settings(payload), "criterion_type": criterion_type, "is_weighted": is_weighted,
        "is_mandatory": criterion_type is CriterionType.PASS_FAIL if payload.is_mandatory is None else payload.is_mandatory,
    }
    _check_settings(work, settings)
    criteria = matrix.criteria_of(work.db, work.comparison.id)
    weighted = sum(c.is_weighted for c in criteria) + is_weighted
    check_criterion_count(len(criteria) + 1, weighted, work.comparison.weighting_method)
    if payload.weight is not None:
        if not is_weighted:
            raise unprocessable("A criterion that does not add to the total cannot be given a weight.")
        if work.comparison.weighting_method is not WeightingMethod.DIRECT:
            raise unprocessable("These weights are calculated, so a criterion cannot be given one.")
    criterion = ComparisonCriterion(
        id=uuid.uuid4(), comparison_id=work.comparison.id, label=payload.label or work.names.label(seen[refs[0]])[:CRITERION_LABEL_LIMIT],
        description=text_or_none(payload.description), **settings,
        weight=payload.weight if payload.weight is not None else Decimal(1), position=max((c.position for c in criteria), default=-1) + 1,
        lowest_meaning=text_or_none(payload.lowest_meaning), highest_meaning=text_or_none(payload.highest_meaning),
        basis=ValueBasis.ENTERED, importance_rationale=text_or_none(payload.importance_rationale),
    )
    # A person may leave the weight for later. An AI client that gives none has chosen the starting one.
    chosen = payload.weight is not None or criterion.is_mandatory
    if chosen or (work.via_ai and matrix.importance_counts(work.comparison, criterion)):
        check_proposal(
            work, payload.basis, _importance(criterion.label), rationale=criterion.importance_rationale, holds_judgement=False,
        )
        _state_importance(work, criterion, payload.basis)
    if payload.weight is not None:
        _check_usable([*criteria, criterion])
    work.db.add(criterion)
    work.db.flush()
    refresh_weights(work, [*criteria, criterion])
    if refs:
        work.references(Role.SOURCE, {criterion.id: payload.sources})
    if criterion.is_weighted or criterion.is_mandatory:
        note_weight_change(work)
    _warn_relative_minimum(work, criterion)
    work.record("criterion_added", {
        "criterion": audit_name(criterion.label),
        **_said_settings({key: value for key, value in settings.items() if value is not None or key not in _COUNTING}),
        **({"weight": _weight_text(criterion)} if criterion.is_weighted else {}), "sources": len(refs), **said_basis(work, criterion.basis),
        **submissions.reopen_submissions(work, "A criterion was added", criterion_ids={criterion.id}),
    })
    return criterion


def _drop_values(work: Work, criterion: ComparisonCriterion, *, evaluators_only: bool, confirmed: bool) -> bool:
    """Deletes the values that a change of the criterion cannot keep.

    Args:
        work: The change.
        criterion: The criterion as it was.
        evaluators_only: Only what evaluators gave.
        confirmed: Whether the person asked for it.

    Returns:
        Whether there were any, or while they are sealed whether there may have been.

    Raises:
        HTTPException: 409 when there are any and it was not confirmed.
    """
    db = work.db
    sealed = matrix.is_withheld(work.comparison) and matrix.given_by_evaluators(criterion)
    count = 0 if sealed else _value_count(db, criterion, evaluators_only=evaluators_only)
    valued = scoring_started(db, work.comparison) if sealed else count > 0
    if valued and not confirmed:
        what = "may have values that the change cannot keep" if sealed else (
            "has 1 value that the change cannot keep" if count == 1 else f"has {count:,} values that the change cannot keep"
        )
        them = "it" if count == 1 else "them"
        raise needs_confirmation(
            f'The criterion "{audit_name(criterion.label)}" {what}. Ask for {them} to be deleted to change it.', "discard_scores",
        )
    for table in (ComparisonOptionJudgement, ComparisonScore):
        whose = [table.evaluator_id.is_not(None)] if evaluators_only else []
        db.execute(delete(table).where(table.criterion_id == criterion.id, *whose))
    return valued


def update_criterion(work: Work, criterion: ComparisonCriterion, payload: CriterionUpdate, *, by_type: bool = False) -> None:
    """Edits a criterion.

    Args:
        work: The change.
        criterion: The criterion.
        payload: Its new content.
        by_type: The change is what the comparison's type enforces, so its importance is the organisation's judgement and not that of
            whoever, or whichever client, applies it.

    Raises:
        HTTPException: 409 when a new type or method cannot keep the values already given and the person did not ask for them
            to be deleted, a new scale needs `existing_scores`, an AI client proposes an importance where a person has judged it, or the
            comparison's type enforces what would change; 404 for a source the person may not view; 422 as `add_criterion`.
    """
    edits.check_markdown(payload.model_dump(include={"description", "importance_rationale"}), PART_MARKDOWN)
    db = work.db
    settings: dict[str, Any] = {
        **_own_settings(payload), "criterion_type": payload.criterion_type, "is_mandatory": payload.is_mandatory,
        "is_weighted": payload.is_weighted,
    }
    values = {
        "label": payload.label, "description": text_or_none(payload.description), **settings,
        "lowest_meaning": text_or_none(payload.lowest_meaning), "highest_meaning": text_or_none(payload.highest_meaning),
    }
    if "importance_rationale" in payload.model_fields_set:
        values["importance_rationale"] = text_or_none(payload.importance_rationale)
    changed = sorted(key for key, value in values.items() if getattr(criterion, key) != value)
    reset = set(settings) & set(changed)
    if not by_type and {"label", *enforced.FIXED} & set(changed):
        enforced.require_kept(_enforced(work), criterion, values)
    if reset:
        _check_settings(work, settings)
    counts_otherwise = bool(_COUNTING & reset)
    # How a value is counted is no judgement of the importance, but an AI client's view of it is not to pass as a person's.
    weighs = bool(_IMPORTANCE & reset) or (counts_otherwise and work.via_ai and matrix.importance_counts(work.comparison, criterion))
    if not by_type and (weighs or "importance_rationale" in changed):
        check_proposal(
            work, payload.basis, _importance(criterion.label), holds_judgement=_holds_importance(criterion),
            rationale=values.get("importance_rationale", criterion.importance_rationale),
        )
    detail: dict[str, Any] = {"criterion": audit_name(criterion.label), "fields": changed}
    reworked = bool({"criterion_type", "score_method"} & reset)
    taken_back = criterion.given_by_evaluators and not payload.given_by_evaluators
    decided = criterion.is_mandatory or criterion.is_weighted or payload.is_mandatory or payload.is_weighted
    if reset:
        detail |= {
            "before": _said_settings({key: getattr(criterion, key) for key in sorted(reset)}),
            "after": _said_settings({key: settings[key] for key in sorted(reset)}),
        }
    started = scoring_started(db, work.comparison) if (reworked or weighs or counts_otherwise) and decided else False
    if reworked or taken_back:
        detail["scores_deleted"] = _drop_values(work, criterion, evaluators_only=not reworked, confirmed=payload.discard_scores)
    default = work.comparison.scale_min, work.comparison.scale_max
    scale = default if payload.scale_min is None or payload.scale_max is None else (payload.scale_min, payload.scale_max)
    if not reworked and scale != matrix.scale_of(work.comparison, criterion):
        done = _rescale(work, [criterion], scale, payload.existing_scores)
        detail |= {"existing_scores": done} if done else {}
    was_needed = matrix.needs_value(criterion)
    for key in changed:
        setattr(criterion, key, values[key])
    db.flush()
    if started:
        note_weight_change(work, started=True)
    needed_now = not was_needed and matrix.needs_value(criterion)
    if reworked or "given_by_evaluators" in reset or needed_now:
        detail |= _ask_evaluators(work, criterion, kept="given_by_evaluators" in reset and not reworked)
    if weighs and not matrix.importance_counts(work.comparison, criterion):
        criterion.basis = ValueBasis.ENTERED
        criterion.recorded_by_id = criterion.recorded_at = criterion.confirmed_by_id = criterion.confirmed_at = None
    elif by_type and weighs:
        criterion.basis, criterion.recorded_at = ValueBasis.ENTERED, datetime.now(UTC)
        criterion.recorded_by_id = criterion.confirmed_by_id = criterion.confirmed_at = None
    elif weighs or ("importance_rationale" in changed and work.proposes(payload.basis)):
        _state_importance(work, criterion, payload.basis)
        detail |= said_basis(work, criterion.basis)
    if "is_weighted" in reset:
        criteria = matrix.criteria_of(db, work.comparison.id)
        check_criterion_count(0, sum(c.is_weighted for c in criteria), work.comparison.weighting_method)
        if work.comparison.weighting_method is WeightingMethod.DIRECT:
            _check_usable(criteria)
        refresh_weights(work, criteria)
    if {"minimum_score", "score_method"} & reset:
        _warn_relative_minimum(work, criterion)
    if payload.sources is not None and work.references(Role.SOURCE, {criterion.id: payload.sources}):
        detail["fields"] = [*changed, "sources"]
    if detail["fields"]:
        work.record("criterion_updated", detail)


def _ask_evaluators(work: Work, criterion: ComparisonCriterion, *, kept: bool) -> dict[str, Any]:
    """Returns the submissions that lack a value the changed criterion needs, and says what becomes of values entered once.

    Args:
        work: The change.
        criterion: The criterion as it is now.
        kept: Whether values entered before the change are still there.

    Returns:
        The part of the audit detail that names the evaluators.
    """
    if not matrix.is_withheld(work.comparison) or not matrix.given_by_evaluators(criterion):
        return {}
    if kept and _value_count(work.db, criterion, evaluators_only=False):
        work.notices.append("The values entered so far are kept as agreed values and withheld until the evaluators' scores are opened.")
    if not matrix.needs_value(criterion):
        return {}
    return submissions.reopen_submissions(work, "A criterion was changed", criterion_ids={criterion.id})


def remove_criterion(work: Work, criterion: ComparisonCriterion) -> None:
    """Deletes a criterion with its scores and answers, and the links its sources made.

    Raises:
        HTTPException: 409 when the comparison's type enforces it.
    """
    enforced.require_removable(_enforced(work), criterion)
    rows = list(work.db.scalars(
        select(ComparisonReference).where(ComparisonReference.criterion_id == criterion.id).order_by(ComparisonReference.id)
    ))
    if criterion.is_weighted or criterion.is_mandatory:
        note_weight_change(work)
    work.notices += release_references(work.db, work.project, work.comparison, work.actor.id, Role.SOURCE, rows)
    detail = {
        "criterion": audit_name(criterion.label), "criterion_type": criterion.criterion_type.value, "is_mandatory": criterion.is_mandatory,
        **({"weight": _weight_text(criterion)} if criterion.is_weighted else {}),
    }
    work.db.delete(criterion)
    work.db.flush()
    refresh_weights(work, matrix.criteria_of(work.db, work.comparison.id))
    work.record("criterion_removed", detail)


def reorder(work: Work, table: type[ComparisonOption] | type[ComparisonCriterion], ids: Sequence[uuid.UUID]) -> None:
    """Puts every option, or every criterion, in the order of `ids`.

    Raises:
        HTTPException: 409 when `ids` is not exactly the comparison's options or criteria.
    """
    found: Iterable[Any] = work.db.scalars(select(table).where(table.comparison_id == work.comparison.id))  # query-order-ok: a map
    rows = {row.id: row for row in found}
    if len(ids) != len(rows) or set(ids) != set(rows):
        raise conflict("The list has changed since it was read. Reload it and set the order again.")
    if all(rows[row_id].position == place for place, row_id in enumerate(ids)):
        return
    for place, row_id in enumerate(ids):
        rows[row_id].position = place
    work.record("options_reordered" if table is ComparisonOption else "criteria_reordered", {"count": len(ids)})


# --- weights ----------------------------------------------------------------------------------------------------------


def update_weights(work: Work, payload: WeightsUpdate) -> None:
    """Sets weights, or places in the order of importance, of some or all criteria that have one.

    Raises:
        HTTPException: 404 for a criterion of another comparison; 409 when the weights come from pairwise answers, or an AI client
            proposes one where a person has given it; 422 for a criterion without a weight, one named twice, a value the weighting
            method does not use, a proposal without a rationale, or weights that are all zero.

    A weight given again as it is settles one that nobody, or only an AI client, had given.
    """
    method = work.comparison.weighting_method
    if method is WeightingMethod.PAIRWISE:
        raise conflict("These weights come from pairwise judgements. Change the weighting method to set them directly.")
    criteria = matrix.criteria_of(work.db, work.comparison.id)
    by_id = {c.id: c for c in criteria}
    if len({entry.criterion_id for entry in payload.weights}) != len(payload.weights):
        raise unprocessable("A criterion is named more than once.")
    before = {c.id: (_weight_text(c), c.importance_rank) for c in criteria}
    direct = method is WeightingMethod.DIRECT
    stated: dict[uuid.UUID, bool] = {}
    for entry in payload.weights:
        criterion = by_id.get(entry.criterion_id)
        if criterion is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
        if not criterion.is_weighted:
            raise unprocessable(f'"{audit_name(criterion.label)}" has no weight. Edit the criterion first to let it add to the total.')
        if direct and (entry.weight is None or entry.importance_rank is not None):
            raise unprocessable("Each criterion needs a weight, because the weights are entered directly.")
        if not direct and (entry.importance_rank is None or entry.weight is not None):
            raise unprocessable("Each criterion needs a place in the order of importance, because the weights are ranked.")
        edits.check_markdown({"rationale": entry.rationale}, PART_MARKDOWN)
        rationale = text_or_none(entry.rationale) if "rationale" in entry.model_fields_set else criterion.importance_rationale
        reworded = rationale != criterion.importance_rationale
        holds = _holds_importance(criterion)
        same = criterion.weight == entry.weight if direct else criterion.importance_rank == entry.importance_rank
        if same and holds and not reworded:
            continue
        check_proposal(work, entry.basis, _importance(criterion.label), rationale=rationale, holds_judgement=holds)
        if entry.weight is not None:
            criterion.weight = entry.weight
        else:
            criterion.importance_rank = entry.importance_rank
        criterion.importance_rationale = rationale
        _state_importance(work, criterion, entry.basis)
        stated[criterion.id] = reworded
    if direct:
        _check_usable(criteria)
    refresh_weights(work, criteria)
    moved = {c.id for c in criteria if (_weight_text(c), c.importance_rank) != before[c.id]}
    changes = [
        {
            "criterion": audit_name(c.label), "from": before[c.id][0], "to": _weight_text(c),
            **({"rationale_changed": True} if stated.get(c.id) else {}), **(said_basis(work, c.basis) if c.id in stated else {}),
        }
        for c in criteria if c.id in moved or c.id in stated
    ]
    if moved:
        note_weight_change(work)
    if changes:
        work.record("weights_changed", {"weighting_method": method.value, "changes": changes})


# --- options ----------------------------------------------------------------------------------------------------------


def _in_pairs(db: Session, comparison_id: uuid.UUID) -> bool:
    """Whether a criterion of the comparison compares the options in pairs."""
    return bool(db.scalar(select(exists().where(and_(
        ComparisonCriterion.comparison_id == comparison_id, ComparisonCriterion.criterion_type == CriterionType.SCALE,
        ComparisonCriterion.score_method == ScoreMethod.PAIRWISE,
    )))))


def _room_for(work: Work, adding: int) -> int:
    """The position of the first of `adding` new options.

    Raises:
        HTTPException: 422 when they are too many.
    """
    count, last = work.db.execute(
        select(func.count(), func.max(ComparisonOption.position)).where(ComparisonOption.comparison_id == work.comparison.id)
    ).one()
    check_option_count(count + adding, in_pairs=_in_pairs(work.db, work.comparison.id))
    return 0 if last is None else last + 1


def _option_values(payload: OptionFields) -> dict[str, Any]:
    edits.check_markdown(payload.model_dump(include={"description"}), PART_MARKDOWN)
    return {
        "description": text_or_none(payload.description), "supplier": payload.supplier, "external_reference": payload.external_reference,
        "url": payload.url,
    }


def add_option(work: Work, payload: OptionCreate) -> ComparisonOption:
    """Adds an option last.

    Raises:
        HTTPException: 404 for a record the person may not view; 422 for no label and no record, too long a text or too many
            options.
    """
    values = _option_values(payload)
    if payload.label is None and payload.record is None:
        raise unprocessable("An option needs a label or a record.")
    label = payload.label
    if payload.record is not None:
        ref = (payload.record.type, payload.record.id)
        seen = work.names.require([ref])
        label = label or work.names.label(seen[ref])
    option = ComparisonOption(
        id=uuid.uuid4(), comparison_id=work.comparison.id, label=label, position=_room_for(work, 1), **values,
    )
    work.db.add(option)
    work.db.flush()
    if payload.record is not None:
        work.references(Role.OPTION, {option.id: [payload.record]})
    work.record("option_added", {
        "option": audit_name(option.label), "names_record": payload.record is not None,
        **submissions.reopen_submissions(work, "An option was added"),
    })
    return option


def add_options_from_records(work: Work, payload: OptionsFromRecords) -> tuple[list[ComparisonOption], int]:
    """Adds one option for each record that is not an option already, named by the record's code and title and nothing else,
    because a record's text may quote people.

    Returns:
        `(the options added, how many records were options already)`.

    Raises:
        HTTPException: 404 when any record is hidden from the person or does not exist, in which case none is added; 422 for
            too many options.
    """
    refs = list(dict.fromkeys((r.type, r.id) for r in payload.records))
    ceiling = get_settings().assessment_max_items
    if len(refs) > ceiling:
        raise unprocessable(f"A comparison may hold at most {ceiling:,} options on this server.")
    seen = work.names.require(refs)
    present = {
        (record_type, record_id) for record_type, record_id in work.db.execute(  # query-order-ok: a set
            select(ComparisonReference.record_type, ComparisonReference.record_id)
            .join(ComparisonOption, ComparisonOption.id == ComparisonReference.option_id)
            .where(ComparisonOption.comparison_id == work.comparison.id)
        )
    }
    new = [ref for ref in refs if ref not in present]
    if not new:
        return [], len(refs)
    first = _room_for(work, len(new))
    options = [
        ComparisonOption(id=uuid.uuid4(), comparison_id=work.comparison.id, label=work.names.label(seen[ref]), position=first + n)
        for n, ref in enumerate(new)
    ]
    work.db.add_all(options)
    work.db.flush()
    work.references(Role.OPTION, {
        option.id: [RecordRefIn(type=ref[0], id=ref[1])] for option, ref in zip(options, new, strict=True)
    })
    work.record("options_added", {
        "count": len(new), "record_types": sorted({ref[0] for ref in new}),
        **submissions.reopen_submissions(work, "Options were added"),
    })
    return options, len(refs) - len(new)


def update_option(work: Work, option: ComparisonOption, payload: OptionUpdate) -> None:
    """Edits an option. The record it names is kept unless the request says otherwise.

    Raises:
        HTTPException: 404 for a record the person may not view; 422 for too long a text.
    """
    values = {"label": payload.label, **_option_values(payload)}
    changed = sorted(key for key, value in values.items() if getattr(option, key) != value)
    detail: dict[str, Any] = {"option": audit_name(option.label), "fields": changed}
    for key in changed:
        setattr(option, key, values[key])
    if "record" in payload.model_fields_set and work.references(
        Role.OPTION, {option.id: [] if payload.record is None else [payload.record]}
    ):
        detail["fields"] = [*changed, "record"]
    if detail["fields"]:
        work.record("option_updated", detail)


def remove_option(work: Work, option: ComparisonOption) -> None:
    """Deletes an option with its scores, answers and files, and the link its record made."""
    rows = list(work.db.scalars(
        select(ComparisonReference).where(ComparisonReference.option_id == option.id).order_by(ComparisonReference.id)
    ))
    work.notices += release_references(work.db, work.project, work.comparison, work.actor.id, Role.OPTION, rows)
    assets = list(work.db.scalars(
        select(FileAsset).join(ComparisonFile, ComparisonFile.file_id == FileAsset.id)
        .where(ComparisonFile.option_id == option.id).order_by(FileAsset.created_at, FileAsset.id)
    ))
    label = audit_name(option.label)
    work.db.delete(option)
    work.db.flush()
    for asset in assets:
        delete_file(work.db, asset)
    # Answers about the option may have been what connected the others.
    work.record("option_removed", {
        "option": label, "files": len(assets), **submissions.reopen_submissions(work, "An option was removed", in_pairs_only=True),
    })
