"""
Module: modules.decisions.comparisons.proposals

The values of a comparison that an AI client proposed, for a person to confirm or discard.

Responsibilities:
- `shared`, `own`: the proposals everyone who works on the comparison shares, and those made for one evaluator.
- `page`: a page of them with their rationale and evidence.
- `confirm`, `discard`: settles some or all of them.

Design decisions:
- Only a person in the application confirms. An AI client may discard, because that leaves no judgement of a person's behind it.
- A request quotes the time of the latest proposal the person read. One recorded or changed later is left alone, so nobody confirms
  a value they have not seen, and no version is needed, which an evaluator's work must not change.
- Confirming needs the right to give the value: to edit the comparison, or to moderate for an agreed value under a criterion that
  evaluators score. A person
  who has one of the two settles what it covers.
- Confirming changes no value and clears the mark for reassessment, because the person has just looked at it.
- The importance of a criterion is confirmed or changed and never discarded, because every criterion has one.
- While evaluators' scores are withheld a proposed agreed score is neither listed nor settled. A proposed text or number that is
  entered once is.
- Nothing here commits.

Dependencies: `matrix`, `parts`, `scoring`, `evaluators`, `reading`, `references`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, delete, func, not_, or_, select, update
from sqlalchemy.orm import Session

from app.models.assessment import ScoringMode, WeightingMethod
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import evaluators, matrix, service, submissions
from app.modules.decisions.comparisons.matrix import entered_once
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import ProposalKind, ProposalOut, ProposalsChosen, ProposalsPage
from app.modules.decisions.comparisons.parts import Work, note_weight_change, refresh_weights
from app.modules.decisions.comparisons.reading import people, recorders, standing
from app.modules.decisions.comparisons.references import Names, References, Role, read
from app.modules.decisions.comparisons.scoring import require_person
from app.services.assessment import has_value, unconfirmed


@dataclass(frozen=True)
class Source:
    """One kind of proposal and where it is stored.

    Attributes:
        kind: `ProposalKind`.
        table: The table.
        where: The conditions of the proposals.
        order: The order they are listed in.
    """

    kind: ProposalKind
    table: Any
    where: tuple[ColumnElement[bool], ...]
    order: tuple[Any, ...]


def _given(comparison: OptionsComparison, *whose: Any) -> list[Source]:
    """The proposed scores and answers about options that meet `whose`, which takes a table."""
    score, answer = ComparisonScore, ComparisonOptionJudgement
    criteria = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison.id)
    option_place = select(ComparisonOption.position).where(ComparisonOption.id == score.option_id).scalar_subquery()
    criterion_place = select(ComparisonCriterion.position).where(ComparisonCriterion.id == score.criterion_id).scalar_subquery()
    return [
        Source(
            "score", score,
            (score.criterion_id.in_(criteria), has_value(score), unconfirmed(score), *whose[0]),
            (option_place, criterion_place, score.id),
        ),
        Source(
            "option_judgement", answer, (answer.criterion_id.in_(criteria), unconfirmed(answer), *whose[1]), (answer.created_at, answer.id),
        ),
    ]


def _about_weights(comparison: OptionsComparison) -> list[Source]:
    """The proposed importance of criteria and answers about them that the result uses."""
    criterion, answer = ComparisonCriterion, ComparisonWeightJudgement
    in_pairs = comparison.weighting_method is WeightingMethod.PAIRWISE
    found = [Source(
        "importance", criterion,
        (
            criterion.comparison_id == comparison.id, unconfirmed(criterion),
            *([criterion.is_mandatory.is_(True)] if in_pairs else []),
        ),
        (criterion.position, criterion.id),
    )]
    if in_pairs:
        weighted = select(criterion.id).where(criterion.comparison_id == comparison.id, criterion.is_weighted.is_(True))
        found.append(Source(
            "weight_judgement", answer, (answer.preferred_id.in_(weighted), answer.other_id.in_(weighted), unconfirmed(answer)),
            (answer.created_at, answer.id),
        ))
    return found


def shared(comparison: OptionsComparison) -> list[Source]:
    """The proposals everyone who works on the comparison shares; agreed scores only while they are not withheld."""
    return [
        *_about_weights(comparison),
        *_given(comparison, matrix.agreed(ComparisonScore, comparison), matrix.agreed(ComparisonOptionJudgement, comparison)),
    ]


def own(comparison: OptionsComparison, evaluator: ComparisonEvaluator, readable: Mapping[Any, ColumnElement[bool]] | None = None) -> list[Source]:
    """The proposals made for one evaluator.

    Args:
        comparison: The comparison.
        evaluator: The evaluator.
        readable: The condition of the rows of each table the reader may see; not needed by the evaluator.
    """
    return _given(comparison, *(
        (table.evaluator_id == evaluator.id, *([readable[table]] if readable else []))
        for table in (ComparisonScore, ComparisonOptionJudgement)
    ))


def settleable(work: Work) -> list[Source]:
    """The shared proposals the person may confirm or discard.

    Raises:
        HTTPException: 403 when they may neither edit the comparison nor agree its scores.
    """
    edits_it = service.may_edit(work.db, work.actor, work.project, work.comparison)
    independent = work.comparison.scoring_mode is ScoringMode.INDEPENDENT
    if independent and not edits_it:
        service.require_moderate(work.db, work.actor, work.project, work.comparison)
    elif not independent:
        service.require_edit(work.db, work.actor, work.project, work.comparison)
    agrees = not independent or service.may_moderate(work.db, work.actor, work.project, work.comparison)
    once = entered_once(ComparisonScore, work.comparison)
    found: list[Source] = []
    for source in shared(work.comparison):
        if source.kind in ("importance", "weight_judgement"):
            found += [source] if edits_it else []
        elif agrees and (edits_it or source.kind != "score"):
            found.append(source)
        elif source.kind == "score":
            found.append(replace(source, where=(*source.where, not_(once) if agrees else once)))
    return found


# --- reading ----------------------------------------------------------------------------------------------------------


def _count(db: Session, source: Source) -> int:
    return db.scalar(select(func.count()).select_from(source.table).where(*source.where)) or 0


def page(
    db: Session, project: Project, comparison: OptionsComparison, sources: Sequence[Source], reader: User, *, limit: int, offset: int,
) -> ProposalsPage:
    """A page of proposals: first those about the criteria, then scores and answers.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        sources: The proposals to list.
        reader: Who reads them, for the evidence they may view.
        limit / offset: The page.
    """
    total, latest = 0, None
    shown: list[tuple[ProposalKind, Any]] = []
    for source in sources:
        count, newest = db.execute(
            select(func.count(), func.max(source.table.recorded_at)).select_from(source.table).where(*source.where)
        ).one()
        skip, room = max(0, offset - total), limit - len(shown)
        if skip < count and room > 0:
            shown += [(source.kind, row) for row in db.scalars(
                select(source.table).where(*source.where).order_by(*source.order).offset(skip).limit(room)
            )]
        total += count
        latest = max((at for at in (latest, newest) if at is not None), default=None)
    criteria = {c.id: c for c in matrix.criteria_of(db, comparison.id)} if shown else {}
    options = _option_labels(db, shown)
    scores = [row.id for kind, row in shown if kind == "score"]
    evidence = read(db, project, comparison, Names(db, project, reader.id), Role.EVIDENCE, scores) if scores else References()
    names = people(db, recorders(row for _, row in shown))
    return ProposalsPage(
        row_version=comparison.row_version, total_count=total,
        # A value that came without its time, from a template, is covered by any time.
        recorded_until=(latest or datetime.now(UTC)) if total else None,
        items=[
            ProposalOut(
                id=row.id, kind=kind, **standing(row, names), **_what(kind, row, criteria, options),
                evidence=evidence.by_owner.get(row.id, []), hidden_evidence=evidence.hidden.get(row.id, 0),
            )
            for kind, row in shown
        ],
    )


def _option_labels(db: Session, shown: Sequence[tuple[ProposalKind, Any]]) -> dict[uuid.UUID, str]:
    """The names of the options the listed values are about."""
    ids = {row.option_id for kind, row in shown if kind == "score"}
    ids |= {i for kind, row in shown if kind == "option_judgement" for i in (row.preferred_id, row.other_id)}
    return {
        option_id: label for option_id, label in db.execute(  # query-order-ok: a map
            select(ComparisonOption.id, ComparisonOption.label).where(ComparisonOption.id.in_(ids))
        ).tuples()
    } if ids else {}


def _what(kind: ProposalKind, row: Any, criteria: Mapping[uuid.UUID, ComparisonCriterion], options: Mapping[uuid.UUID, str]) -> dict[str, Any]:
    """The fields of a proposal that depend on its kind."""
    if kind == "importance":
        return {
            "criterion_id": row.id, "criterion_label": row.label, "criterion_type": row.criterion_type, "is_mandatory": row.is_mandatory,
            "minimum_score": row.minimum_score, "rationale": row.importance_rationale, "unit": row.unit,
            "number_scoring": matrix.number_scoring_of(row),
            "weight": row.weight if row.is_weighted else None, "importance_rank": row.importance_rank if row.is_weighted else None,
        }
    found: dict[str, Any] = {"rationale": row.rationale}
    if kind != "weight_judgement":
        criterion = criteria[row.criterion_id]
        found |= {
            "criterion_id": criterion.id, "criterion_label": criterion.label, "criterion_type": criterion.criterion_type,
            "needs_reassessment_since": row.needs_reassessment_since,
        }
    if kind == "score":
        return {
            **found, "option_id": row.option_id, "option_label": options[row.option_id], "score": row.score, "result": row.result,
            "text_value": row.text_value, "number_value": row.number_value, "unit": criteria[row.criterion_id].unit,
        }
    labels = options if kind == "option_judgement" else {key: c.label for key, c in criteria.items()}
    return {
        **found, "preferred_id": row.preferred_id, "preferred_label": labels[row.preferred_id], "other_id": row.other_id,
        "other_label": labels[row.other_id], "strength": row.strength,
    }


# --- settling ---------------------------------------------------------------------------------------------------------


def _chosen(source: Source, payload: ProposalsChosen) -> list[ColumnElement[bool]]:
    """The conditions of the proposals a request means."""
    recorded = source.table.recorded_at
    return [
        *source.where, or_(recorded.is_(None), recorded <= payload.recorded_until),
        *([source.table.id.in_(payload.ids)] if payload.ids is not None else []),
    ]


def _finish(
    work: Work, sources: Sequence[Source], payload: ProposalsChosen, counts: dict[str, int], action: str,
    evaluator: ComparisonEvaluator | None,
) -> tuple[int, int]:
    """Records the change and returns how many proposals it settled and how many are left."""
    resolved = sum(counts.values())
    if payload.ids is not None and resolved < len(set(payload.ids)):
        work.notices.append(
            "Some of the values named were changed or settled after they were read, or cannot be settled here. They were left as they are."
        )
    if evaluator is not None:
        if resolved:
            # The same event as for any other work of the evaluator, which says nothing about their scores.
            work.note("evaluator_scores_entered", {"evaluator": submissions.said(evaluator)})
    elif resolved:
        work.record(action, {"count": resolved, "values": {kind: count for kind, count in counts.items() if count}})
    return resolved, sum(_count(work.db, source) for source in sources)


def confirm(
    work: Work, sources: Sequence[Source], payload: ProposalsChosen, evaluator: ComparisonEvaluator | None = None,
) -> tuple[int, int]:
    """Makes proposals the person's own judgement. The caller has checked that they may.

    Args:
        work: The change.
        sources: The proposals they may settle.
        payload: Which of them.
        evaluator: The evaluator whose proposals they are, or `None` for the shared ones.

    Returns:
        `(how many were confirmed, how many are left)`.

    Raises:
        HTTPException: 403 for an AI client.
    """
    require_person(work)
    counts: dict[str, int] = {}
    for source in sources:
        table = source.table
        values: dict[str, Any] = {"confirmed_by_id": work.actor.id, "confirmed_at": datetime.now(UTC)}
        if hasattr(table, "needs_reassessment_since"):
            values["needs_reassessment_since"] = None
        rows = work.db.execute(
            update(table).where(*_chosen(source, payload)).values(**values)
            .returning(*([table.criterion_id] if evaluator is not None else [table.id])).execution_options(synchronize_session=False)
        ).scalars().all()
        counts[source.kind] = len(rows)
        if evaluator is not None and rows:
            _mark_agreed(work, set(rows))
    return _finish(work, sources, payload, counts, "proposals_confirmed", evaluator)


def _mark_agreed(work: Work, criterion_ids: Collection[uuid.UUID]) -> None:
    """Marks the agreed values under the criteria, because a mean they rest on moved."""
    options = submissions.option_ids(work.db, work.comparison.id)
    for criterion_id in sorted(criterion_ids, key=str):
        evaluators.mark_agreed(work.db, criterion_id, options)


def discard(
    work: Work, sources: Sequence[Source], payload: ProposalsChosen, evaluator: ComparisonEvaluator | None = None,
) -> tuple[int, int]:
    """Deletes proposed scores and answers with their rationale and evidence. The caller has checked that the person may.

    Args:
        work: The change.
        sources: The proposals they may settle.
        payload: Which of them.
        evaluator: The evaluator whose proposals they are, or `None` for the shared ones.

    Returns:
        `(how many were discarded, how many are left)`.
    """
    counts: dict[str, int] = {}
    for source in sources:
        if source.kind == "importance":
            kept = _count(work.db, source) if payload.ids is None else 0
            if kept:
                work.notices.append(
                    "The proposed importance of criteria is kept, because every criterion has one. Confirm it or change it."
                )
            continue
        counts[source.kind] = len(work.db.execute(
            delete(source.table).where(*_chosen(source, payload)).returning(source.table.id)
            .execution_options(synchronize_session=False)
        ).all())
    if counts.get("weight_judgement"):
        refresh_weights(work, matrix.criteria_of(work.db, work.comparison.id))
        note_weight_change(work)
    return _finish(work, sources, payload, counts, "proposals_discarded", evaluator)
