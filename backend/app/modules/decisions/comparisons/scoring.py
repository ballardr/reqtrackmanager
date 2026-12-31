"""
Module: modules.decisions.comparisons.scoring

Writes the agreed scores and the pairwise answers of a comparison, and marks and confirms those that need reassessment.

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

Dependencies: `parts` (`Work`, lookups), `matrix`, `references`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, tuple_, update
from sqlalchemy.orm import Session

from app.models.assessment import CriterionKind, WeightingMethod
from app.modules.decisions.comparisons import edits, matrix
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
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


def _check_value(comparison: OptionsComparison, criterion: ComparisonCriterion, entry: ScoreEntry) -> None:
    """Refuses a value the criterion cannot hold.

    Raises:
        HTTPException: 422.
    """
    name = audit_name(criterion.label)
    if matrix.scored_in_pairs(criterion):
        raise unprocessable(f'The options are compared in pairs under "{name}", so its scores are calculated from the judgements.')
    if criterion.kind is CriterionKind.MANDATORY:
        if entry.score is not None:
            raise unprocessable(f'"{name}" is mandatory: it takes pass, fail or not assessed, not a score.')
    elif entry.result is not None:
        raise unprocessable(f'"{name}" is weighted: it takes a score, not a result.')
    elif entry.score is not None and not comparison.scale_min <= entry.score <= comparison.scale_max:
        raise unprocessable(f'The score under "{name}" must be from {comparison.scale_min} to {comparison.scale_max}.')


def write_scores(work: Work, entries: Sequence[ScoreEntry]) -> None:
    """Writes agreed scores.

    Args:
        work: The change.
        entries: One per cell.

    Raises:
        HTTPException: 404 for an option or criterion of another comparison, or evidence the person may not view; 409 while
            scores are withheld; 422 for a value the criterion cannot hold, a cell named twice or too long a rationale.
    """
    db, comparison = work.db, work.comparison
    _require_open(comparison)
    cells = [(e.option_id, e.criterion_id) for e in entries]
    if len(set(cells)) != len(cells):
        raise unprocessable("A cell is named more than once.")
    criteria = {c.id: c for c in matrix.criteria_of(db, comparison.id)}
    options = options_by_id(db, comparison.id, {e.option_id for e in entries})
    for entry in entries:
        criterion = criteria.get(entry.criterion_id)
        if criterion is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
        _check_value(comparison, criterion, entry)
        edits.check_markdown({"rationale": entry.rationale}, PART_MARKDOWN)
    held = {(row.option_id, row.criterion_id): row for row in db.scalars(select(ComparisonScore).where(  # query-order-ok: a map
        tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(cells), ComparisonScore.evaluator_id.is_(None),
    ))}

    changes: list[dict[str, Any]] = []
    evidence: dict[uuid.UUID, Any] = {}
    touched: list[ComparisonScore] = []
    stamp = work.stamp()
    for entry in entries:
        given = entry.model_fields_set
        row = held.get((entry.option_id, entry.criterion_id))
        before = None if row is None else _value_text(row.score, row.result)
        if row is None:
            row = ComparisonScore(id=uuid.uuid4(), option_id=entry.option_id, criterion_id=entry.criterion_id, **stamp)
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
        if before != after or reworded or stands:
            changes.append({
                "option": audit_name(options[entry.option_id].label), "criterion": audit_name(criteria[entry.criterion_id].label),
                "from": before, "to": after, **({"rationale_changed": True} if reworded else {}),
                **({"reassessed": True} if stands else {}),
            })
        db.add(row)
        touched.append(row)
    db.flush()
    named = work.references(Role.EVIDENCE, evidence)
    _drop_empty(db, touched)
    if changes or named:
        work.record("scores_changed", {"count": len(changes), "changes": changes, **({"evidence_changed": True} if named else {})})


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


def write_option_judgements(work: Work, criterion: ComparisonCriterion, payload: JudgementsUpdate) -> None:
    """Writes agreed answers about which option is better under a criterion scored in pairs.

    Raises:
        HTTPException: 409 for a criterion scored another way or while scores are withheld; otherwise as `_write_judgements`.
    """
    _require_open(work.comparison)
    if not matrix.scored_in_pairs(criterion):
        raise conflict("The options are not compared in pairs under this criterion.")
    labels = {
        option_id: label for option_id, label in work.db.execute(  # query-order-ok: a map
            select(ComparisonOption.id, ComparisonOption.label).where(ComparisonOption.comparison_id == work.comparison.id)
        ).tuples()
    }
    changes = _write_judgements(
        work, ComparisonOptionJudgement, labels, payload, {"criterion_id": criterion.id, "evaluator_id": None},
    )
    if changes:
        work.record("option_judgements_changed", {
            "criterion": audit_name(criterion.label), "count": len(changes), "changes": changes,
        })


# --- reassessment -----------------------------------------------------------------------------------------------------


def _marked(table: type[ComparisonScore] | type[ComparisonOptionJudgement], comparison: OptionsComparison) -> list[Any]:
    """The conditions of the comparison's agreed values that carry the mark."""
    criteria = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison.id)
    return [table.needs_reassessment_since.is_not(None), table.criterion_id.in_(criteria), *matrix.agreed(table, comparison)]


def reassessment_count(db: Session, comparison: OptionsComparison) -> int:
    """How many agreed scores and answers were given before a record they rest on changed; none while they are withheld."""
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
    # The number of values is left out, because it would disclose how far evaluators have scored while scores are withheld.
    affected = set(db.scalars(  # query-order-ok: a set
        select(ComparisonCriterion.comparison_id).where(ComparisonCriterion.id.in_(marked))
    ))
    for comparison in sorted({c.id: c for c in comparisons_of(db, rows).values()}.values(), key=lambda c: str(c.id)):
        if comparison.id in affected:
            log_event(
                db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="needs_reassessment",
                actor_id=change.actor_id, project_id=comparison.project_id,
                detail={"record_type": change.artefact_type, "record_id": str(change.artefact_id), "change": change.kind},
            )
    db.flush()
