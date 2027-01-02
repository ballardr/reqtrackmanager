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
- An audit event names cells, scores and strengths. It says that a text or a rationale changed and never
  holds it.
- Agreed scores cannot be written while evaluators score independently and their scores are withheld. A text or number entered once
  is no evaluator's judgement: whoever edits the comparison writes it at any time, and a moderator as such does not.
- An evaluator's write changes neither the comparison's version nor anything another person reads, and its audit event says that
  scores were entered and by which evaluator, never where or what.
- An agreed value needs a rationale when the evaluators differ by the threshold or more, or it lies outside what they gave,
  so a reader sees why the panel settled on it. The mean is offered and never stored by itself.
- An AI client's own view fills an empty cell or replaces its earlier one, and never what a person gave. A proposal repeated over
  the same value of a person changes nothing and is accepted, so a client may send back what it read.
- A person who gives the value an AI client proposed has confirmed it, so it becomes the person's.
- An evaluator's proposal does not change the mean, so it marks no agreed value.
- An agreed value rests on the evaluators' values, so it is marked for reassessment when one of them changes.

Dependencies: `parts` (`Work`, lookups), `evaluators`, `matrix`, `references`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import and_, exists, func, not_, or_, select, tuple_, update
from sqlalchemy.orm import Session, aliased

from app.models.assessment import VALUE_COLUMN, CriterionType, ScoringMode, WeightingMethod
from app.modules.decisions.comparisons import edits, evaluators, matrix, service, submissions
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
from app.modules.decisions.comparisons.part_schemas import CellRef, JudgementsUpdate, JudgementValue, ScoreEntry
from app.modules.decisions.comparisons.parts import (
    PART_MARKDOWN,
    Work,
    audit_name,
    check_proposal,
    conflict,
    note_weight_change,
    options_by_id,
    refresh_weights,
    said_basis,
    text_or_none,
    unprocessable,
)
from app.modules.decisions.comparisons.references import Role, comparisons_of
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactChange, RecordRef
from app.services.assessment import has_value, is_provisional, stored_score, unconfirmed
from app.services.audit import log_event

#: States in which a mark may be cleared: those being worked on, and those a Decision may rest on.
_CONFIRMABLE = edits.WORKING_STATUSES | {ComparisonStatus.CONCLUDED, ComparisonStatus.APPROVED}


def require_open(comparison: OptionsComparison) -> None:
    """Refuses an agreed value while evaluators' scores are withheld.

    Raises:
        HTTPException: 409.
    """
    if matrix.is_withheld(comparison):
        raise conflict("Evaluators are scoring this comparison independently, so an agreed score cannot be entered yet.")


def require_person(work: Work) -> None:
    """Refuses a confirmation that comes from an AI client.

    Raises:
        HTTPException: 403.
    """
    if work.via_ai:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A person confirms a value in the application. To record what a person told you, write the value with the basis `answered`.",
        )


def require_rights(work: Work, criteria: Iterable[ComparisonCriterion]) -> None:
    """Refuses agreed values the person may not give: under a criterion that evaluators score it takes a moderator, and under every
    other one somebody who may edit the comparison.

    Raises:
        HTTPException: 403.
    """
    listed = list(criteria)
    if _moderates(work.comparison) and any(matrix.given_by_evaluators(c) for c in listed):
        service.require_moderate(work.db, work.actor, work.project, work.comparison)
    if not _moderates(work.comparison) or not all(matrix.given_by_evaluators(c) for c in listed):
        service.require_edit(work.db, work.actor, work.project, work.comparison)


#: A cell's value as the four columns that may hold it, of which one at most is set.
_Value = tuple[Decimal | None, Any, str | None, Decimal | None]
_COLUMNS = ("score", "result", "text_value", "number_value")
_NO_VALUE: _Value = (None, None, None, None)
#: What a cell under each type takes, as a refusal names it.
_TAKES = {
    CriterionType.SCALE: "a score", CriterionType.PASS_FAIL: "pass, fail or not assessed", CriterionType.TEXT: "a text",
    CriterionType.NUMBER: "a number",
}


def _value_of(row: ComparisonScore | ScoreEntry) -> _Value:
    return row.score, row.result, text_or_none(row.text_value), row.number_value


def _value_text(value: _Value) -> str | None:
    """A cell's value as an audit event says it: a text only as being there."""
    score, result, text, number = value
    if result is not None:
        return result.value
    if text is not None:
        return "text"
    figure = number if score is None else score
    return None if figure is None else f"{figure.normalize():f}"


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
    if any(getattr(entry, column) is not None for column in _COLUMNS if column != VALUE_COLUMN[criterion.criterion_type]):
        raise unprocessable(f'"{name}" takes {_TAKES[criterion.criterion_type]} and no other value.')
    low, high = matrix.scale_of(comparison, criterion)
    if entry.score is not None and not low <= entry.score <= high:
        raise unprocessable(f'The score under "{name}" must be from {low} to {high}.')


def require_assigned(db: Session, evaluator: ComparisonEvaluator, criteria: Collection[ComparisonCriterion], ids: Collection[uuid.UUID]) -> None:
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
    if summary.results:
        if summary.marked:
            return "the evaluators' results are not the same"
        return "the result is not the one the evaluators gave" if value.result not in summary.results else None
    if summary.numbers_differ:
        return "the evaluators' numbers are not the same"
    return "the number is not the one the evaluators gave" if summary.number is not None and value.number != summary.number else None


def write_scores(work: Work, entries: Sequence[ScoreEntry], evaluator: ComparisonEvaluator | None = None) -> None:
    """Writes agreed scores, or one evaluator's.

    Args:
        work: The change.
        entries: One per cell.
        evaluator: Whose scores they are; `None` for agreed ones. The caller has checked that the person is the evaluator.

    Raises:
        HTTPException: 404 for an option or criterion of another comparison, or evidence the person may not view; 403 as
            `require_rights`, or for a criterion not assigned to the evaluator; 409 for an agreed score while scores are withheld,
            an evaluator's that can no longer be changed, or a proposal where a person's judgement stands; 422 for a
            proposal without a rationale, a value the criterion cannot hold, a cell named twice, too long a
            rationale, or an agreed value that needs one.
    """
    db, comparison = work.db, work.comparison
    if evaluator is not None:
        evaluators.require_scoring(evaluator, comparison)
    cells = [(e.option_id, e.criterion_id) for e in entries]
    if len(set(cells)) != len(cells):
        raise unprocessable("A cell is named more than once.")
    criteria = {c.id: c for c in matrix.criteria_of(db, comparison.id)}
    if not {e.criterion_id for e in entries} <= set(criteria):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
    named_criteria = [criteria[i] for i in dict.fromkeys(e.criterion_id for e in entries)]
    agreed_ids = {
        c.id for c in named_criteria if evaluator is None and _moderates(comparison) and matrix.given_by_evaluators(c)
    }
    if evaluator is None:
        require_rights(work, named_criteria)
        if agreed_ids:
            require_open(comparison)
    options = options_by_id(db, comparison.id, {e.option_id for e in entries})
    for entry in entries:
        _check_value(comparison, criteria[entry.criterion_id], entry, agrees=entry.criterion_id in agreed_ids)
        edits.check_markdown({"rationale": entry.rationale, "text_value": entry.text_value}, PART_MARKDOWN)
    if evaluator is not None:
        require_assigned(db, evaluator, criteria.values(), {e.criterion_id for e in entries})
    whose = ComparisonScore.evaluator_id.is_(None) if evaluator is None else ComparisonScore.evaluator_id == evaluator.id
    held = {(row.option_id, row.criterion_id): row for row in db.scalars(select(ComparisonScore).where(  # query-order-ok: a map
        tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(cells), whose,
    ))}

    changes: list[dict[str, Any]] = []
    evidence: dict[uuid.UUID, Any] = {}
    touched: list[ComparisonScore] = []
    moved: dict[uuid.UUID, set[uuid.UUID]] = {}
    for entry in entries:
        given = entry.model_fields_set
        row = held.get((entry.option_id, entry.criterion_id))
        before = _NO_VALUE if row is None else _value_of(row)
        value_given = bool(set(_COLUMNS) & given)
        wanted = _value_of(entry) if value_given else before
        rationale = text_or_none(entry.rationale) if "rationale" in given or row is None else row.rationale
        was_proposed = row is not None and is_provisional(row.basis, row.confirmed_at)
        proposes = work.proposes(entry.basis)
        unchanged = row is not None and wanted == before and rationale == row.rationale and entry.evidence is None
        if proposes and unchanged and not was_proposed:
            continue
        check_proposal(
            work, entry.basis,
            f'The score of "{audit_name(options[entry.option_id].label)}" under "{audit_name(criteria[entry.criterion_id].label)}"',
            rationale=rationale, holds_judgement=row is not None and not was_proposed, has_value=wanted != _NO_VALUE,
        )
        stamp = work.stamp(entry.basis)
        if row is None:
            row = ComparisonScore(
                id=uuid.uuid4(), option_id=entry.option_id, criterion_id=entry.criterion_id,
                evaluator_id=evaluator.id if evaluator else None, **stamp,
            )
        stands = value_given and row.needs_reassessment_since is not None
        settled = value_given and was_proposed and not proposes and wanted != _NO_VALUE
        reworded = rationale != row.rationale
        row.rationale = rationale
        if value_given:
            row.score, row.result, row.text_value, row.number_value = wanted
            row.needs_reassessment_since = None
        # A reworded proposal is a new one, so a person who confirms what they read does not confirm this.
        if value_given or proposes:
            for key, value in stamp.items():
                setattr(row, key, value)
        after = _value_of(row)
        if entry.evidence is not None:
            evidence[row.id] = entry.evidence
        if (_NO_VALUE if was_proposed else before) != (_NO_VALUE if is_provisional(row.basis, row.confirmed_at) else after):
            moved.setdefault(entry.criterion_id, set()).add(entry.option_id)
        if before != after or reworded or stands or settled:
            changes.append({
                "option": audit_name(options[entry.option_id].label), "criterion": audit_name(criteria[entry.criterion_id].label),
                "from": _value_text(before), "to": _value_text(after), **({"rationale_changed": True} if reworded else {}),
                **({"reassessed": True} if stands else {}), **({"confirmed": True} if settled else {}), **said_basis(work, row.basis),
            })
        db.add(row)
        touched.append(row)
    db.flush()
    if agreed_ids:
        _require_rationales(
            work, criteria, {o.id: o.label for o in options.values()}, [row for row in touched if row.criterion_id in agreed_ids],
        )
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
    valued = [row for row in rows if _value_of(row) != _NO_VALUE and row.rationale is None]
    if not valued:
        return
    about = [criteria[c] for c in {row.criterion_id for row in valued}]
    found = matrix.summaries(
        work.db, work.comparison, _option_keys(work) if any(matrix.scored_in_pairs(c) for c in about) else (), about,
        cells=({row.option_id for row in valued}, {row.criterion_id for row in valued}),
    )
    for row in valued:
        why = _unreasoned(found.get((str(row.option_id), str(row.criterion_id))), matrix.CellInput(row.score, row.result, row.number_value))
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
    empty = [row for row in rows if _value_of(row) == _NO_VALUE and row.rationale is None]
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


@dataclass
class _Written:
    """What a request did to a set of pairwise answers.

    Attributes:
        changes: The changes, for the audit event.
        replaced: The proposals of an AI client that a person's answer took the place of.
        counts: Whether an answer a person gave or confirmed was added, changed or withdrawn.
    """

    changes: list[dict[str, Any]] = field(default_factory=list)
    replaced: list[JudgementValue] = field(default_factory=list)
    counts: bool = False


def _pair(first: uuid.UUID, second: uuid.UUID) -> frozenset[uuid.UUID]:
    return frozenset((first, second))


def _write_judgements(
    work: Work, table: type[ComparisonWeightJudgement] | type[ComparisonOptionJudgement], labels: dict[uuid.UUID, str],
    payload: JudgementsUpdate, fixed: dict[str, Any],
) -> _Written:
    """Adds, changes and withdraws answers.

    Args:
        work: The change.
        table: The kind of answer.
        labels: `{item: name}` for every item that may be compared.
        payload: The answers.
        fixed: Column values shared by every answer (the criterion of an answer about options).

    Raises:
        HTTPException: 404 for an item not in `labels`; 409 for a proposal where a person's answer stands; 422 for an item paired
            with itself, a pair named twice, too long a rationale, or a proposal without one.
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

    done = _Written()

    def say(row: ComparisonWeightJudgement | ComparisonOptionJudgement) -> dict[str, Any]:
        return {"preferred": audit_name(labels[row.preferred_id]), "other": audit_name(labels[row.other_id]), "strength": row.strength}

    def subject(first: uuid.UUID, second: uuid.UUID) -> str:
        return f'The answer about "{audit_name(labels[first])}" and "{audit_name(labels[second])}"'

    for judgement in payload.judgements:
        edits.check_markdown({"rationale": judgement.rationale}, PART_MARKDOWN)
        row = held.get(_pair(judgement.preferred_id, judgement.other_id))
        before = None if row is None else say(row)
        was_proposed = row is not None and is_provisional(row.basis, row.confirmed_at)
        proposes = work.proposes(judgement.basis)
        given = (judgement.preferred_id, judgement.other_id, judgement.strength, text_or_none(judgement.rationale))
        if row is not None and proposes and not was_proposed and given == (row.preferred_id, row.other_id, row.strength, row.rationale):
            continue
        check_proposal(
            work, judgement.basis, subject(judgement.preferred_id, judgement.other_id), rationale=judgement.rationale,
            holds_judgement=row is not None and not was_proposed,
        )
        if row is not None and was_proposed and not proposes:
            done.replaced.append(JudgementValue(
                preferred_id=row.preferred_id, other_id=row.other_id, strength=row.strength, rationale=row.rationale,
            ))
        if row is None:
            row = table(id=uuid.uuid4(), **fixed)
            db.add(row)
        reworded = given[-1] != row.rationale
        row.preferred_id, row.other_id, row.strength, row.rationale = given
        for key, value in work.stamp(judgement.basis).items():
            setattr(row, key, value)
        stands = isinstance(row, ComparisonOptionJudgement) and row.needs_reassessment_since is not None
        if isinstance(row, ComparisonOptionJudgement):
            row.needs_reassessment_since = None
        after = say(row)
        settled = was_proposed and not proposes
        done.counts |= not proposes and (before != after or settled)
        if before != after or reworded or stands or settled:
            done.changes.append({
                "from": before, "to": after, **({"rationale_changed": True} if reworded else {}),
                **({"reassessed": True} if stands else {}), **({"confirmed": True} if settled else {}), **said_basis(work, row.basis),
            })
    for pair in payload.remove:
        row = held.get(_pair(pair.first_id, pair.second_id))
        if row is not None:
            was_proposed = is_provisional(row.basis, row.confirmed_at)
            check_proposal(
                work, pair.basis, subject(pair.first_id, pair.second_id), rationale=None, holds_judgement=not was_proposed, has_value=False,
            )
            done.counts |= not was_proposed
            done.changes.append({"from": say(row), "to": None})
            db.delete(row)
    db.flush()
    return done


def write_weight_judgements(work: Work, payload: JudgementsUpdate) -> list[JudgementValue]:
    """Writes answers about which criterion matters more, and derives the weights again.

    Returns:
        The proposals of an AI client that a person's answer took the place of.

    Raises:
        HTTPException: 409 when the weights do not come from pairwise answers; otherwise as `_write_judgements`.
    """
    if work.comparison.weighting_method is not WeightingMethod.PAIRWISE:
        raise conflict("The weights do not come from pairwise judgements. Change the weighting method to judge the criteria in pairs.")
    criteria = matrix.criteria_of(work.db, work.comparison.id)
    labels = {c.id: c.label for c in criteria if c.is_weighted}
    done = _write_judgements(work, ComparisonWeightJudgement, labels, payload, {})
    if done.changes:
        refresh_weights(work, criteria)
        note_weight_change(work)
        work.record("weight_judgements_changed", {"count": len(done.changes), "changes": done.changes})
    return done.replaced


def write_option_judgements(
    work: Work, criterion: ComparisonCriterion, payload: JudgementsUpdate, evaluator: ComparisonEvaluator | None = None,
) -> list[JudgementValue]:
    """Writes answers about which option is better under a criterion scored in pairs: agreed ones, or one evaluator's.

    Args:
        work: The change.
        criterion: The criterion.
        payload: The answers.
        evaluator: Whose answers they are; `None` for agreed ones. The caller has checked that the person is the evaluator.

    Returns:
        The proposals of an AI client that a person's answer took the place of.

    Raises:
        HTTPException: 409 for a criterion scored another way, a proposal where a person agreed a score directly, agreed
            answers while scores are withheld, or an evaluator's that can no longer be changed; 403 for a criterion not
            assigned to the evaluator; 422 for agreed answers that need a rationale; otherwise as `_write_judgements`.
    """
    db = work.db
    if evaluator is None:
        require_open(work.comparison)
    else:
        evaluators.require_scoring(evaluator, work.comparison)
        require_assigned(db, evaluator, [criterion], {criterion.id})
    if not matrix.scored_in_pairs(criterion):
        raise conflict("The options are not compared in pairs under this criterion.")
    labels = {
        option_id: label for option_id, label in db.execute(  # query-order-ok: a map
            select(ComparisonOption.id, ComparisonOption.label).where(ComparisonOption.comparison_id == work.comparison.id)
        ).tuples()
    }
    done = _write_judgements(
        work, ComparisonOptionJudgement, labels, payload,
        {"criterion_id": criterion.id, "evaluator_id": evaluator.id if evaluator else None},
    )
    if evaluator is not None:
        if done.counts:
            # One answer moves the score of every option it is compared with.
            evaluators.mark_agreed(db, criterion.id, labels)
        work.note("evaluator_scores_entered", {"evaluator": submissions.said(evaluator)})
    elif done.changes:
        _replace_agreed_scores(work, criterion, by_proposal=not done.counts)
        if _moderates(work.comparison):
            _require_judgement_rationales(work, criterion, labels)
        work.record("option_judgements_changed", {
            "criterion": audit_name(criterion.label), "count": len(done.changes), "changes": done.changes,
        })
    return done.replaced


def _replace_agreed_scores(work: Work, criterion: ComparisonCriterion, *, by_proposal: bool) -> None:
    """Deletes the scores agreed for a criterion scored in pairs, because agreed answers take their place.

    Raises:
        HTTPException: 409 when only an AI client's own view would take the place of a score a person agreed.
    """
    replaced = list(work.db.scalars(
        select(ComparisonScore).where(ComparisonScore.criterion_id == criterion.id, ComparisonScore.evaluator_id.is_(None))
        .order_by(ComparisonScore.id)
    ))
    if by_proposal and any(not is_provisional(row.basis, row.confirmed_at) for row in replaced):
        raise conflict(
            f'The scores under "{audit_name(criterion.label)}" were agreed by a person, so answers that replace them cannot be proposed. '
            "Ask the person, and record their answers with the basis `answered`."
        )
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
        select(table).where(table.criterion_id == criterion.id, *matrix.counted(table, work.comparison)).order_by(table.id)
    ))
    answers = [matrix.Judgement(str(row.preferred_id), str(row.other_id), row.strength) for row in rows]
    reasoned = {str(option_id) for row in rows if row.rationale is not None for option_id in (row.preferred_id, row.other_id)}
    found = matrix.summaries(work.db, work.comparison, keys, [criterion], cells=((), ()))
    for key, score in matrix.judged_scores(keys, answers, matrix.scale_of(work.comparison, criterion)[1])[0].items():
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
    used: Any = and_(*matrix.counted(table, comparison))
    if _moderates(comparison) and not matrix.is_withheld(comparison):
        other = aliased(ComparisonScore)
        same = [other.criterion_id == table.criterion_id, other.evaluator_id.is_(None), not_(unconfirmed(other))]
        if table is ComparisonScore:
            same.append(other.option_id == ComparisonScore.option_id)
        settled = exists().where(*same, has_value(other))
        answer = aliased(ComparisonOptionJudgement)
        judged = exists().where(answer.criterion_id == table.criterion_id, answer.evaluator_id.is_(None), not_(unconfirmed(answer)))
        used = or_(used, and_(
            table.evaluator_id.in_(matrix.counted_evaluators(comparison)), not_(unconfirmed(table)), ~settled, ~judged,
        ))
    return [table.needs_reassessment_since.is_not(None), table.criterion_id.in_(criteria), used]


def reassessment_count(db: Session, comparison: OptionsComparison) -> int:
    """How many scores and answers the result uses were given before a record they rest on changed; none while they are
    withheld."""
    return sum(
        db.scalar(select(func.count()).select_from(table).where(*_marked(table, comparison))) or 0
        for table in (ComparisonScore, ComparisonOptionJudgement)
    )


def confirm(work: Work, cells: Sequence[CellRef] | None) -> int:
    """Clears the mark of values that still stand, those the person may give (`require_rights`). The caller has checked that they may
    give some, and not the lock. A proposal stays one.

    Args:
        work: The change.
        cells: The cells; every marked one when `None`. A cell of a criterion scored in pairs stands for every answer about its
            option.

    Returns:
        How many values lost their mark.

    Raises:
        HTTPException: 403 for an AI client, because the mark asks a person to look again; 409 for a comparison that was withdrawn
            or abandoned.
    """
    db, comparison = work.db, work.comparison
    require_person(work)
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
    if _moderates(comparison):
        judged = matrix.judged_criteria(comparison.id)
        for table, conditions in ((ComparisonScore, scores), (ComparisonOptionJudgement, answers)):
            if not service.may_moderate(db, work.actor, work.project, comparison):
                conditions.append(table.criterion_id.not_in(judged))
            if not service.may_edit(db, work.actor, work.project, comparison):
                conditions.append(table.criterion_id.in_(judged))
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
                score.needs_reassessment_since.is_(None), has_value(score),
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
