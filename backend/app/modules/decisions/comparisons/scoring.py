"""
Module: modules.decisions.comparisons.scoring

Writes the scores and the pairwise answers of a comparison, agreed ones and an evaluator's own, and marks and confirms those
that need reassessment.

Responsibilities:
- `write_scores`: any number of cells in one request, with their rationale and evidence.
- `write_weight_judgements`, `write_option_judgements`: pairwise answers about criteria and about options.
- `confirm`: clears the mark of values that still stand.
- `artefact_dependents`, `on_artefact_changed`: marks the values that rest on a record when it changes.

Design decisions:
- A cell keeps what the request leaves out, so a rationale can be corrected without repeating the score.
- Giving a value again, even the same one, is an answer to the mark, so it clears it; correcting a rationale is not.
- A cell with no value, rationale or evidence is deleted, so a stored row always says something.
- Values are marked in every state, concluded and approved included, because a Decision may rest on them. Confirming changes
  no content, so it is allowed in those states too and does not change the comparison's version.
- An audit event names cells, scores and strengths. It says that a rationale changed and never holds it.
- Agreed scores cannot be written while evaluators score independently and their scores are withheld.
- An evaluator's write changes neither the comparison's version nor anything another person reads, and its audit event says that
  scores were entered and by which evaluator, never where or what.
- An agreed value needs a rationale when the evaluators differ by the threshold or more, or it lies outside what they gave,
  so a reader sees why the panel settled on it. The mean is offered and never stored by itself.
- An agreed value rests on the evaluators' values, so it is marked for reassessment when one of them changes.

Dependencies: `parts` (`Work`, lookups), `evaluators`, `matrix`, `references`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import and_, exists, func, or_, select, tuple_, update
from sqlalchemy.orm import Session, aliased

from app.models.assessment import CriterionKind, ScoringMode, WeightingMethod
from app.modules.decisions.comparisons import edits, evaluators, matrix, submissions
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonReference,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import CellRef, JudgementsUpdate, ScoreEntry
from app.modules.decisions.comparisons.parts import (
    PART_MARKDOWN,
    Work,
    audit_name,
    conflict,
    note_weight_change,
    options_by_id,
    refresh_weights,
    text_or_none,
    unprocessable,
)
from app.modules.decisions.comparisons.references import Role, comparisons_of
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactChange, RecordRef
from app.services.assessment import stored_score
from app.services.audit import log_event

#: States in which a mark may be cleared: those being worked on, and those a Decision may rest on.
_CONFIRMABLE = edits.WORKING_STATUSES | {ComparisonStatus.CONCLUDED, ComparisonStatus.APPROVED}


def _require_open(comparison: OptionsComparison) -> None:
    if matrix.is_withheld(comparison):
        raise conflict("Evaluators are scoring this comparison independently, so an agreed score cannot be entered yet.")


def _value_text(score: Decimal | None, result: Any) -> str | None:
    """A cell's value as an audit event says it."""
    if result is not None:
        return result.value
    return None if score is None else f"{score.normalize():f}"


def _check_value(comparison: OptionsComparison, criterion: ComparisonCriterion, entry: ScoreEntry, *, agrees: bool) -> None:
    """Refuses a value the criterion cannot hold.

    Args:
        comparison: The comparison.
        criterion: The criterion.
        entry: The value.
        agrees: Whether it is agreed from evaluators' scores, in which case a criterion scored in pairs takes a score too.

    Raises:
        HTTPException: 422.
    """
    name = audit_name(criterion.label)
    if matrix.scored_in_pairs(criterion) and not (agrees and entry.result is None):
        raise unprocessable(f'The options are compared in pairs under "{name}", so its scores are calculated from the judgements.')
    if criterion.kind is CriterionKind.MANDATORY:
        if entry.score is not None:
            raise unprocessable(f'"{name}" is mandatory: it takes pass, fail or not assessed, not a score.')
    elif entry.result is not None:
        raise unprocessable(f'"{name}" is weighted: it takes a score, not a result.')
    elif entry.score is not None and not comparison.scale_min <= entry.score <= comparison.scale_max:
        raise unprocessable(f'The score under "{name}" must be from {comparison.scale_min} to {comparison.scale_max}.')


def _require_assigned(db: Session, evaluator: ComparisonEvaluator, criteria: Collection[ComparisonCriterion], ids: Collection[uuid.UUID]) -> None:
    """Refuses a criterion the evaluator does not score.

    Raises:
        HTTPException: 403.
    """
    allowed = {c.id for c in submissions.assigned(db, [evaluator], list(criteria))[evaluator.id]}
    if not set(ids) <= allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This evaluation criterion is not assigned to this evaluator.")


def _moderates(comparison: OptionsComparison) -> bool:
    """Whether an agreed value is agreed from evaluators' open scores."""
    return comparison.scoring_mode is ScoringMode.INDEPENDENT


def _unreasoned(summary: matrix.CellSummary | None, value: matrix.CellInput) -> str | None:
    """Why an agreed value needs a rationale, or `None` when it does not."""
    if summary is None:
        return None
    if summary.scores is not None:
        if summary.scores.marked:
            return "the evaluators' scores differ by the spread threshold or more"
        if value.score is not None and not summary.scores.lowest <= stored_score(value.score) <= summary.scores.highest:
            return "the score is outside the range the evaluators gave"
        return None
    if summary.marked:
        return "the evaluators' results are not the same"
    return "the result is not the one the evaluators gave" if value.result not in summary.results else None


def write_scores(work: Work, entries: Sequence[ScoreEntry], evaluator: ComparisonEvaluator | None = None) -> None:
    """Writes agreed scores, or one evaluator's.

    Args:
        work: The change.
        entries: One per cell.
        evaluator: Whose scores they are; `None` for agreed ones. The caller has checked that the person is the evaluator.

    Raises:
        HTTPException: 404 for an option or criterion of another comparison, or evidence the person may not view; 403 for a
            criterion not assigned to the evaluator; 409 for an agreed score while scores are withheld, or an evaluator's that
            can no longer be changed; 422 for a value the criterion cannot hold, a cell named twice, too long a rationale, or
            an agreed value that needs one.
    """
    db, comparison = work.db, work.comparison
    if evaluator is None:
        _require_open(comparison)
    else:
        evaluators.require_scoring(evaluator, comparison)
    agrees = evaluator is None and _moderates(comparison)
    cells = [(e.option_id, e.criterion_id) for e in entries]
    if len(set(cells)) != len(cells):
        raise unprocessable("A cell is named more than once.")
    criteria = {c.id: c for c in matrix.criteria_of(db, comparison.id)}
    options = options_by_id(db, comparison.id, {e.option_id for e in entries})
    for entry in entries:
        criterion = criteria.get(entry.criterion_id)
        if criterion is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
        _check_value(comparison, criterion, entry, agrees=agrees)
        edits.check_markdown({"rationale": entry.rationale}, PART_MARKDOWN)
    if evaluator is not None:
        _require_assigned(db, evaluator, criteria.values(), {e.criterion_id for e in entries})
    whose = ComparisonScore.evaluator_id.is_(None) if evaluator is None else ComparisonScore.evaluator_id == evaluator.id
    held = {(row.option_id, row.criterion_id): row for row in db.scalars(select(ComparisonScore).where(  # query-order-ok: a map
        tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(cells), whose,
    ))}

    changes: list[dict[str, Any]] = []
    evidence: dict[uuid.UUID, Any] = {}
    touched: list[ComparisonScore] = []
    moved: dict[uuid.UUID, set[uuid.UUID]] = {}
    stamp = work.stamp()
    for entry in entries:
        given = entry.model_fields_set
        row = held.get((entry.option_id, entry.criterion_id))
        before = None if row is None else _value_text(row.score, row.result)
        if row is None:
            row = ComparisonScore(
                id=uuid.uuid4(), option_id=entry.option_id, criterion_id=entry.criterion_id,
                evaluator_id=evaluator.id if evaluator else None, **stamp,
            )
        value_given = bool({"score", "result"} & given)
        stands = value_given and row.needs_reassessment_since is not None
        if value_given:
            row.score, row.result = entry.score, entry.result
            row.needs_reassessment_since = None
            for key, value in stamp.items():
                setattr(row, key, value)
        after = _value_text(row.score, row.result)
        rationale = text_or_none(entry.rationale)
        reworded = "rationale" in given and rationale != row.rationale
        if reworded:
            row.rationale = rationale
        if entry.evidence is not None:
            evidence[row.id] = entry.evidence
        if before != after:
            moved.setdefault(entry.criterion_id, set()).add(entry.option_id)
        if before != after or reworded or stands:
            changes.append({
                "option": audit_name(options[entry.option_id].label), "criterion": audit_name(criteria[entry.criterion_id].label),
                "from": before, "to": after, **({"rationale_changed": True} if reworded else {}),
                **({"reassessed": True} if stands else {}),
            })
        db.add(row)
        touched.append(row)
    db.flush()
    if agrees:
        _require_rationales(work, criteria, {o.id: o.label for o in options.values()}, touched)
    named = work.references(Role.EVIDENCE, evidence)
    _drop_empty(db, touched)
    if evaluator is not None:
        for criterion_id, option_ids in moved.items():
            evaluators.mark_agreed(db, criterion_id, option_ids)
        work.note("evaluator_scores_entered", {"evaluator": submissions.said(evaluator)})
    elif changes or named:
        work.record("scores_changed", {"count": len(changes), "changes": changes, **({"evidence_changed": True} if named else {})})


def _require_rationales(
    work: Work, criteria: Mapping[uuid.UUID, ComparisonCriterion], labels: Mapping[uuid.UUID, str], rows: Sequence[ComparisonScore],
) -> None:
    """Refuses agreed values that need a rationale and have none.

    Raises:
        HTTPException: 422 naming the first cell and why.
    """
    valued = [row for row in rows if (row.score is not None or row.result is not None) and row.rationale is None]
    if not valued:
        return
    in_pairs = [c for c in {row.criterion_id for row in valued} if matrix.scored_in_pairs(criteria[c])]
    found = matrix.summaries(
        work.db, work.comparison, _option_keys(work) if in_pairs else (), in_pairs,
        cells=({row.option_id for row in valued}, {row.criterion_id for row in valued}),
    )
    for row in valued:
        why = _unreasoned(found.get((str(row.option_id), str(row.criterion_id))), matrix.CellInput(row.score, row.result))
        if why is not None:
            option, criterion = audit_name(labels[row.option_id]), audit_name(criteria[row.criterion_id].label)
            raise unprocessable(f'Give a rationale for "{option}" under "{criterion}", because {why}.')


def _option_keys(work: Work) -> list[str]:
    """Every option of the comparison, in order, as the calculations name them."""
    return [str(option_id) for option_id in work.db.scalars(
        select(ComparisonOption.id).where(ComparisonOption.comparison_id == work.comparison.id)
        .order_by(ComparisonOption.position, ComparisonOption.id)
    )]


def _drop_empty(db: Session, rows: Sequence[ComparisonScore]) -> None:
    """Deletes the cells that hold no value, rationale or evidence."""
    empty = [row for row in rows if row.score is None and row.result is None and row.rationale is None]
    if not empty:
        return
    with_evidence = set(db.scalars(  # query-order-ok: a set
        select(ComparisonReference.score_id).where(ComparisonReference.score_id.in_([row.id for row in empty]))
    ))
    for row in empty:
        if row.id not in with_evidence:
            db.delete(row)
    db.flush()


# --- pairwise answers -------------------------------------------------------------------------------------------------


def _pair(first: uuid.UUID, second: uuid.UUID) -> frozenset[uuid.UUID]:
    return frozenset((first, second))


def _write_judgements(
    work: Work, table: type[ComparisonWeightJudgement] | type[ComparisonOptionJudgement], labels: dict[uuid.UUID, str],
    payload: JudgementsUpdate, fixed: dict[str, Any],
) -> list[dict[str, Any]]:
    """Adds, changes and withdraws answers.

    Args:
        work: The change.
        table: The kind of answer.
        labels: `{item: name}` for every item that may be compared.
        payload: The answers.
        fixed: Column values shared by every answer (the criterion of an answer about options).

    Returns:
        What changed, for the audit event.

    Raises:
        HTTPException: 404 for an item not in `labels`; 422 for an item paired with itself, a pair named twice or too long a
            rationale.
    """
    db = work.db
    pairs = [_pair(j.preferred_id, j.other_id) for j in payload.judgements] + [_pair(p.first_id, p.second_id) for p in payload.remove]
    if any(len(pair) != 2 for pair in pairs):
        raise unprocessable("An item cannot be compared with itself.")
    if len(set(pairs)) != len(pairs):
        raise unprocessable("A pair is named more than once.")
    items = {item for pair in pairs for item in pair}
    if not items <= set(labels):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "An item to compare was not found.")
    conditions = [getattr(table, key).is_(None) if value is None else getattr(table, key) == value for key, value in fixed.items()]
    rows: Iterable[ComparisonWeightJudgement | ComparisonOptionJudgement] = db.scalars(select(table).where(  # query-order-ok: a map
        table.preferred_id.in_(items), table.other_id.in_(items), *conditions,
    ))
    held = {_pair(row.preferred_id, row.other_id): row for row in rows}

    changes: list[dict[str, Any]] = []

    def say(row: ComparisonWeightJudgement | ComparisonOptionJudgement) -> dict[str, Any]:
        return {"preferred": audit_name(labels[row.preferred_id]), "other": audit_name(labels[row.other_id]), "strength": row.strength}

    stamp = work.stamp()
    for judgement in payload.judgements:
        edits.check_markdown({"rationale": judgement.rationale}, PART_MARKDOWN)
        row = held.get(_pair(judgement.preferred_id, judgement.other_id))
        before = None if row is None else say(row)
        if row is None:
            row = table(id=uuid.uuid4(), **fixed)
            db.add(row)
        rationale = text_or_none(judgement.rationale)
        reworded = rationale != row.rationale
        row.preferred_id, row.other_id, row.strength = judgement.preferred_id, judgement.other_id, judgement.strength
        row.rationale = rationale
        for key, value in stamp.items():
            setattr(row, key, value)
        stands = isinstance(row, ComparisonOptionJudgement) and row.needs_reassessment_since is not None
        if isinstance(row, ComparisonOptionJudgement):
            row.needs_reassessment_since = None
        after = say(row)
        if before != after or reworded or stands:
            changes.append({
                "from": before, "to": after, **({"rationale_changed": True} if reworded else {}),
                **({"reassessed": True} if stands else {}),
            })
    for pair in payload.remove:
        row = held.get(_pair(pair.first_id, pair.second_id))
        if row is not None:
            changes.append({"from": say(row), "to": None})
            db.delete(row)
    db.flush()
    return changes


def write_weight_judgements(work: Work, payload: JudgementsUpdate) -> None:
    """Writes answers about which criterion matters more, and derives the weights again.

    Raises:
        HTTPException: 409 when the weights do not come from pairwise answers; otherwise as `_write_judgements`.
    """
    if work.comparison.weighting_method is not WeightingMethod.PAIRWISE:
        raise conflict("The weights do not come from pairwise judgements. Change the weighting method to judge the criteria in pairs.")
    criteria = matrix.criteria_of(work.db, work.comparison.id)
    labels = {c.id: c.label for c in criteria if c.kind is CriterionKind.WEIGHTED}
    changes = _write_judgements(work, ComparisonWeightJudgement, labels, payload, {})
    if changes:
        refresh_weights(work, criteria)
        note_weight_change(work)
        work.record("weight_judgements_changed", {"count": len(changes), "changes": changes})


def write_option_judgements(
    work: Work, criterion: ComparisonCriterion, payload: JudgementsUpdate, evaluator: ComparisonEvaluator | None = None,
) -> None:
    """Writes answers about which option is better under a criterion scored in pairs: agreed ones, or one evaluator's.

    Args:
        work: The change.
        criterion: The criterion.
        payload: The answers.
        evaluator: Whose answers they are; `None` for agreed ones. The caller has checked that the person is the evaluator.

    Raises:
        HTTPException: 409 for a criterion scored another way, agreed answers while scores are withheld, or an evaluator's that
            can no longer be changed; 403 for a criterion not assigned to the evaluator; 422 for agreed answers that need a
            rationale; otherwise as `_write_judgements`.
    """
    db = work.db
    if evaluator is None:
        _require_open(work.comparison)
    else:
        evaluators.require_scoring(evaluator, work.comparison)
        _require_assigned(db, evaluator, [criterion], {criterion.id})
    if not matrix.scored_in_pairs(criterion):
        raise conflict("The options are not compared in pairs under this criterion.")
    labels = {
        option_id: label for option_id, label in db.execute(  # query-order-ok: a map
            select(ComparisonOption.id, ComparisonOption.label).where(ComparisonOption.comparison_id == work.comparison.id)
        ).tuples()
    }
    changes = _write_judgements(
        work, ComparisonOptionJudgement, labels, payload,
        {"criterion_id": criterion.id, "evaluator_id": evaluator.id if evaluator else None},
    )
    if evaluator is not None:
        if changes:
            # One answer moves the score of every option it is compared with.
            evaluators.mark_agreed(db, criterion.id, labels)
        work.note("evaluator_scores_entered", {"evaluator": submissions.said(evaluator)})
    elif changes:
        _replace_agreed_scores(work, criterion)
        if _moderates(work.comparison):
            _require_judgement_rationales(work, criterion, labels)
        work.record("option_judgements_changed", {
            "criterion": audit_name(criterion.label), "count": len(changes), "changes": changes,
        })


def _replace_agreed_scores(work: Work, criterion: ComparisonCriterion) -> None:
    """Deletes the scores agreed for a criterion scored in pairs, because agreed answers take their place."""
    replaced = list(work.db.scalars(
        select(ComparisonScore).where(ComparisonScore.criterion_id == criterion.id, ComparisonScore.evaluator_id.is_(None))
        .order_by(ComparisonScore.id)
    ))
    for row in replaced:
        work.db.delete(row)
    if replaced:
        work.db.flush()
        work.notices.append(f'The scores agreed directly under "{audit_name(criterion.label)}" are replaced by those the judgements give.')


def _require_judgement_rationales(work: Work, criterion: ComparisonCriterion, labels: Mapping[uuid.UUID, str]) -> None:
    """Refuses agreed answers that give an option a score that needs a rationale, unless an answer about the option has one.

    Raises:
        HTTPException: 422 naming the first option and why.
    """
    keys = _option_keys(work)
    table = ComparisonOptionJudgement
    rows = list(work.db.scalars(
        select(table).where(table.criterion_id == criterion.id, *matrix.agreed(table, work.comparison)).order_by(table.id)
    ))
    answers = [matrix.Judgement(str(row.preferred_id), str(row.other_id), row.strength) for row in rows]
    reasoned = {str(option_id) for row in rows if row.rationale is not None for option_id in (row.preferred_id, row.other_id)}
    found = matrix.summaries(work.db, work.comparison, keys, [criterion.id], cells=((), ()))
    for key, score in matrix.judged_scores(keys, answers, work.comparison.scale_max)[0].items():
        why = None if key in reasoned else _unreasoned(found.get((key, str(criterion.id))), matrix.CellInput(score))
        if why is not None:
            raise unprocessable(
                f'Give a rationale with a judgement about "{audit_name(labels[uuid.UUID(key)])}" under '
                f'"{audit_name(criterion.label)}", because {why}.'
            )


# --- reassessment -----------------------------------------------------------------------------------------------------


def _marked(table: type[ComparisonScore] | type[ComparisonOptionJudgement], comparison: OptionsComparison) -> list[Any]:
    """The conditions of the values that carry the mark and that the result uses: the agreed ones, and while scores are being
    agreed the evaluators' of each cell, or criterion scored in pairs, with no agreed value."""
    criteria = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison.id)
    used: Any = and_(*matrix.agreed(table, comparison))
    if _moderates(comparison) and not matrix.is_withheld(comparison):
        other = aliased(ComparisonScore)
        same = [other.criterion_id == table.criterion_id, other.evaluator_id.is_(None)]
        if table is ComparisonScore:
            same.append(other.option_id == ComparisonScore.option_id)
        settled = exists().where(*same, or_(other.score.is_not(None), other.result.is_not(None)))
        answer = aliased(ComparisonOptionJudgement)
        judged = exists().where(answer.criterion_id == table.criterion_id, answer.evaluator_id.is_(None))
        used = or_(used, and_(table.evaluator_id.in_(matrix.counted_evaluators(comparison)), ~settled, ~judged))
    return [table.needs_reassessment_since.is_not(None), table.criterion_id.in_(criteria), used]


def reassessment_count(db: Session, comparison: OptionsComparison) -> int:
    """How many scores and answers the result uses were given before a record they rest on changed; none while they are
    withheld."""
    return sum(
        db.scalar(select(func.count()).select_from(table).where(*_marked(table, comparison))) or 0
        for table in (ComparisonScore, ComparisonOptionJudgement)
    )


def confirm(work: Work, cells: Sequence[CellRef] | None) -> int:
    """Clears the mark of values that still stand. The caller has checked the right to edit, and not the lock.

    Args:
        work: The change.
        cells: The cells; every marked one when `None`. A cell of a criterion scored in pairs stands for every answer about its
            option.

    Returns:
        How many values lost their mark.

    Raises:
        HTTPException: 409 for a comparison that was withdrawn or abandoned.
    """
    db, comparison = work.db, work.comparison
    if comparison.status not in _CONFIRMABLE:
        raise conflict("This comparison is no longer in use, so its scores need no reassessment.")
    scores, answers = _marked(ComparisonScore, comparison), _marked(ComparisonOptionJudgement, comparison)
    if cells is not None:
        if not cells:
            return 0
        pairs = [(c.option_id, c.criterion_id) for c in cells]
        answer = ComparisonOptionJudgement
        scores.append(tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(pairs))
        answers.append(or_(
            tuple_(answer.preferred_id, answer.criterion_id).in_(pairs), tuple_(answer.other_id, answer.criterion_id).in_(pairs),
        ))
    cleared = 0
    for table, conditions in ((ComparisonScore, scores), (ComparisonOptionJudgement, answers)):
        cleared += len(db.execute(
            update(table).where(*conditions).values(needs_reassessment_since=None).returning(table.id)
            .execution_options(synchronize_session=False)
        ).all())
    if cleared:
        log_event(
            db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="scores_confirmed", actor_id=work.actor.id,
            project_id=work.project.id, detail={"count": cleared},
        )
        db.flush()
    return cleared


def artefact_dependents(db: Session, refs: Collection[RecordRef]) -> set[RecordRef]:
    """`ModuleDefinition.artefact_dependents`: which of `refs` a comparison names."""
    rows = db.execute(  # query-order-ok: a set
        select(ComparisonReference.record_type, ComparisonReference.record_id).distinct()
        .where(ComparisonReference.record_id.in_({record_id for _, record_id in refs}))
    )
    return {(record_type, record_id) for record_type, record_id in rows if record_id is not None} & set(refs)


def on_artefact_changed(db: Session, change: ArtefactChange) -> None:
    """`ModuleDefinition.on_artefact_changed`: marks the values that rest on the changed record.

    An option's record affects every value of the option, a criterion's source every value under the criterion, and evidence the
    score it supports. A value that already carries the mark keeps the time of the first change. Does not commit.
    """
    rows = list(db.scalars(
        select(ComparisonReference)
        .where(ComparisonReference.record_type == change.artefact_type, ComparisonReference.record_id == change.artefact_id)
        .order_by(ComparisonReference.id)
    ))
    if not rows:
        return
    now = datetime.now(UTC)
    options = [row.option_id for row in rows if row.option_id is not None]
    criteria = [row.criterion_id for row in rows if row.criterion_id is not None]
    evidenced = [row.score_id for row in rows if row.score_id is not None]
    score, answer = ComparisonScore, ComparisonOptionJudgement
    marked = {
        criterion_id for criterion_id, in db.execute(
            update(score).where(
                score.needs_reassessment_since.is_(None), or_(score.score.is_not(None), score.result.is_not(None)),
                or_(score.option_id.in_(options), score.criterion_id.in_(criteria), score.id.in_(evidenced)),
            ).values(needs_reassessment_since=now).returning(score.criterion_id).execution_options(synchronize_session=False)
        )
    } | {
        criterion_id for criterion_id, in db.execute(
            update(answer).where(
                answer.needs_reassessment_since.is_(None),
                or_(answer.preferred_id.in_(options), answer.other_id.in_(options), answer.criterion_id.in_(criteria)),
            ).values(needs_reassessment_since=now).returning(answer.criterion_id).execution_options(synchronize_session=False)
        )
    }
    if not marked:
        return
    # The number of values is left out, and a comparison whose scores are sealed records nothing, because either would say that
    # evaluators have scored.
    affected = set(db.scalars(  # query-order-ok: a set
        select(ComparisonCriterion.comparison_id).where(ComparisonCriterion.id.in_(marked))
    ))
    for comparison in sorted({c.id: c for c in comparisons_of(db, rows).values()}.values(), key=lambda c: str(c.id)):
        if comparison.id in affected and not matrix.is_withheld(comparison):
            log_event(
                db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="needs_reassessment",
                actor_id=change.actor_id, project_id=comparison.project_id,
                detail={"record_type": change.artefact_type, "record_id": str(change.artefact_id), "change": change.kind},
            )
    db.flush()
