"""
Module: modules.decisions.comparisons.reading

The parts of a comparison as one reader sees them: a page of options with their scores, the criteria, the compact score grid,
pairwise answers and the result.

Responsibilities:
- `options_page`, `criteria_out`, `score_grid`, `judgements_out`, `ranking_out`.

Design decisions:
- Every score and answer is read through `matrix`, whose one rule withholds evaluators' scores; a text or number entered once is
  shown all the same. A single evaluator's are read
  by `evaluation_reading` and never appear here; a cell with no agreed score shows their mean, marked as provisional.
- A page reads the text, evidence and named records of its own options only, in a number of statements that does not depend on
  how many it holds. Its totals and ranks count every option.
- A value shows whose judgement it is, and whether an AI client proposed it and nobody has confirmed it.
- What a part names is shown through `references`, so a record the reader may not view is only counted.

Dependencies: `matrix`, `references`, `scoring.reassessment_count`, `services.principals`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, false, func, select
from sqlalchemy.orm import Session

from app.models.assessment import CriterionType, ScoringMode, ValueBasisMixin
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import enforced, matrix, scoring
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonFile,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import (
    CellOut,
    ConflictOut,
    CriteriaOut,
    CriterionOut,
    GridCriterion,
    JudgementOut,
    JudgementsOut,
    OptionOut,
    OptionsPage,
    PairRef,
    RankedOption,
    RankingOut,
    ReferenceOut,
    ResultOut,
    ScoreGrid,
    SensitivityOut,
)
from app.modules.decisions.comparisons.references import Names, Role, read
from app.services.assessment import CellInput, ItemResult, is_provisional
from app.services.principals import label_of, principal_labels, principal_ref
from app.services.sensitivity import CriterionSensitivity

OptionOrder = Literal["position", "rank"]

#: What the score grid holds for a text or a number, which no calculation reads.
GIVEN = "given"
#: What a reader sees of a record they may not view.
HIDDEN = ReferenceOut(is_readable=False)


def _ids(keys: Collection[str]) -> list[uuid.UUID]:
    return [uuid.UUID(key) for key in keys]


def _result(result: ItemResult) -> ResultOut:
    return ResultOut(
        state=result.state, total=result.total, rank=result.rank, missing_criterion_ids=_ids(result.missing),
        failed_criterion_ids=_ids(result.failed),
    )


def people(db: Session, user_ids: Collection[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Display names of the people who recorded something."""
    ids = {user_id for user_id in user_ids if user_id is not None}
    labels = principal_labels(db, [principal_ref("user", user_id) for user_id in sorted(ids, key=str)]) if ids else {}
    return {user_id: found.label for user_id in ids if (found := label_of(labels, "user", user_id)) is not None}


def recorders(rows: Iterable[ValueBasisMixin]) -> set[uuid.UUID | None]:
    """Everyone who recorded or confirmed one of the values, for `people`."""
    return {user_id for row in rows for user_id in (row.recorded_by_id, row.confirmed_by_id)}


def standing(row: ValueBasisMixin, names: Mapping[uuid.UUID, str]) -> dict[str, Any]:
    """The `BasisOut` fields of a stored value."""
    return {
        "basis": row.basis, "is_proposed": is_provisional(row.basis, row.confirmed_at), "recorded_by_id": row.recorded_by_id,
        "recorded_by_name": names.get(row.recorded_by_id) if row.recorded_by_id else None, "recorded_at": row.recorded_at,
        "confirmed_by_id": row.confirmed_by_id, "confirmed_by_name": names.get(row.confirmed_by_id) if row.confirmed_by_id else None,
        "confirmed_at": row.confirmed_at,
    }


def options_page(
    db: Session, project: Project, comparison: OptionsComparison, reader: User, *, limit: int, offset: int, order: OptionOrder,
    search: str | None,
) -> OptionsPage:
    """One page of options with their scores and what they name.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        reader: Who reads it.
        limit / offset: The page.
        order: The options' own order, or the result's.
        search: Keeps options whose name contains it, ignoring case.
    """
    grid = matrix.load(db, comparison)
    listed = grid.ranked_order() if order == "rank" and not grid.withheld else grid.options
    if search and search.strip():
        needle = search.strip().lower()
        listed = [option for option in listed if needle in option.label.lower()]
    shown = [option.id for option in listed[offset:offset + limit]]
    page = OptionsPage(
        row_version=comparison.row_version, total_count=len(listed), scores_withheld=grid.withheld,
        is_provisional=grid.is_provisional, proposed_values=grid.proposed_values, items=[],
    )
    if not shown:
        return page

    page.items = option_rows(db, project, comparison, Names(db, project, reader.id), grid, shown)
    return page


def option_rows(
    db: Session, project: Project, comparison: OptionsComparison, names: Names, grid: matrix.Matrix, shown: Sequence[uuid.UUID],
) -> list[OptionOut]:
    """Options with their scores and what they name, in a number of statements that does not depend on how many there are.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        names: The reader's view of the named records.
        grid: The comparison's matrix.
        shown: The options, in the order to return them.
    """
    # query-order-ok: a map
    options = {o.id: o for o in db.scalars(select(ComparisonOption).where(ComparisonOption.id.in_(shown)))}
    records = read(db, project, comparison, names, Role.OPTION, shown, ratings=True)
    files = {
        option_id: count for option_id, count in db.execute(  # query-order-ok: a map
            select(ComparisonFile.option_id, func.count()).where(ComparisonFile.option_id.in_(shown)).group_by(ComparisonFile.option_id)
        ).tuples()
    }
    # query-order-ok: a map
    scores = {(s.option_id, s.criterion_id): s for s in db.scalars(select(ComparisonScore).where(
        ComparisonScore.option_id.in_(shown), *matrix.counted(ComparisonScore, comparison),
    ))}
    evidence = read(db, project, comparison, names, Role.EVIDENCE, [s.id for s in scores.values()])
    named = people(db, recorders(scores.values()))
    marked = _marked_answers(db, comparison, grid.criteria, shown)

    def cell(option_id: uuid.UUID, criterion: ComparisonCriterion) -> CellOut:
        key = (str(option_id), str(criterion.id))
        used = grid.cells.get(key, CellInput())
        provisional = (
            grid.stage is not None and key in grid.cells and key not in grid.agreed and matrix.given_by_evaluators(criterion)
        )
        score = scores.get((option_id, criterion.id))
        in_pairs = matrix.scored_in_pairs(criterion)
        since = marked.get((option_id, criterion.id)) if in_pairs else None
        points = grid.points.get(key) if criterion.criterion_type is CriterionType.NUMBER else None
        if score is None:
            return CellOut(
                criterion_id=criterion.id, score=used.score, result=used.result, number_value=used.number, points=points, is_derived=in_pairs,
                is_provisional=provisional, is_proposed=key in grid.proposed_cells, needs_reassessment_since=since,
            )
        return CellOut(
            criterion_id=criterion.id, score=used.score, result=used.result, text_value=score.text_value, number_value=used.number,
            points=points, is_provisional=provisional, rationale=score.rationale, **standing(score, named),
            needs_reassessment_since=score.needs_reassessment_since or since,
            evidence=evidence.by_owner.get(score.id, []), hidden_evidence=evidence.hidden.get(score.id, 0),
        )

    items: list[OptionOut] = []
    for option_id in shown:
        option = options[option_id]
        record = next(iter(records.by_owner.get(option_id, [])), None)
        result = grid.results.get(str(option_id))
        items.append(OptionOut(
            id=option_id, label=option.label, description=option.description, position=option.position, supplier=option.supplier,
            external_reference=option.external_reference, url=option.url, is_recommended=option.is_recommended,
            record=record or (HIDDEN if option_id in records.hidden else None),
            record_rating=records.ratings.get((record.record_type, record.record_id))
            if record is not None and record.record_type is not None and record.record_id is not None else None,
            file_count=files.get(option_id, 0), result=_result(result) if result else None,
            cells=[
                cell(option_id, criterion) for criterion in grid.criteria
                if not grid.withheld or not matrix.given_by_evaluators(criterion)
            ],
        ))
    return items


def _marked_answers(
    db: Session, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion], option_ids: Collection[uuid.UUID],
) -> dict[tuple[uuid.UUID, uuid.UUID], datetime]:
    """`{(option, criterion): when}` for options of the page whose pairwise answers carry the mark."""
    in_pairs = [c.id for c in criteria if matrix.scored_in_pairs(c)]
    found: dict[tuple[uuid.UUID, uuid.UUID], datetime] = {}
    if in_pairs:
        table = ComparisonOptionJudgement
        held = set(option_ids)
        for preferred, other, criterion_id, since in db.execute(
            select(table.preferred_id, table.other_id, table.criterion_id, table.needs_reassessment_since)
            .where(table.criterion_id.in_(in_pairs), table.needs_reassessment_since.is_not(None), *matrix.counted(table, comparison))
            .order_by(table.needs_reassessment_since, table.id)
        ):
            for option_id in {preferred, other} & held:
                found.setdefault((option_id, criterion_id), since)
    return found


def criteria_out(
    db: Session, project: Project, comparison: OptionsComparison, names: Names, grid: matrix.Matrix | None = None,
    held: enforced.Standing | None = None,
) -> CriteriaOut:
    """The criteria in order, with their weights as shares and the records they come from, as the reader of `names` may see
    them. `grid` is the comparison's matrix, and `held` what its type enforces, when the caller has read them."""
    criteria = grid.criteria if grid else matrix.criteria_of(db, comparison.id)
    weights = grid.weights if grid else matrix.weights_of(db, comparison, criteria)
    sources = read(db, project, comparison, names, Role.SOURCE, [c.id for c in criteria])
    stated = {c.id for c in criteria if matrix.importance_counts(comparison, c) and (c.recorded_at or c.is_mandatory)}
    named = people(db, recorders(c for c in criteria if c.id in stated))
    if held is None:
        marks, gaps = enforced.marks(db, project, comparison, criteria)
    else:
        marks, gaps = dict.fromkeys(held.rules, held.type_name), held.gaps()
    return CriteriaOut(
        row_version=comparison.row_version, weighting_method=comparison.weighting_method, weight_problem=weights.problem,
        unconnected_criteria=_ids(weights.unconnected), enforced_gaps=gaps,
        items=[
            CriterionOut(
                id=c.id, label=c.label, description=c.description, criterion_type=c.criterion_type, is_mandatory=c.is_mandatory,
                minimum_score=c.minimum_score, is_weighted=c.is_weighted, given_by_evaluators=c.given_by_evaluators, unit=c.unit,
                scale_min=c.scale_min, scale_max=c.scale_max, pass_score=c.pass_score, fail_score=c.fail_score,
                number_scoring=matrix.number_scoring_of(c), score_method=c.score_method, weight=c.weight, share=weights.shares.get(str(c.id)),
                importance_rank=c.importance_rank, position=c.position, lowest_meaning=c.lowest_meaning, highest_meaning=c.highest_meaning,
                importance_rationale=c.importance_rationale, **(standing(c, named) if c.id in stated else {}),
                sources=sources.by_owner.get(c.id, []), hidden_sources=sources.hidden.get(c.id, 0),
                enforced_by_type=marks.get(c.id),
            )
            for c in criteria
        ],
    )


def score_grid(db: Session, comparison: OptionsComparison) -> ScoreGrid:
    """Every score without its text. While scores are withheld `matrix.load` returns only the values entered once."""
    grid = matrix.load(db, comparison)
    keys = [str(c.id) for c in grid.criteria]

    def value(option_id: uuid.UUID, key: str) -> float | str | None:
        cell = grid.cells.get((str(option_id), key))
        if cell is None:
            return None
        if cell.has_text:
            return GIVEN
        if cell.number is not None:
            return float(cell.number)
        return cell.result.value if cell.result is not None else None if cell.score is None else float(cell.score)

    return ScoreGrid(
        row_version=comparison.row_version, scale_min=comparison.scale_min, scale_max=comparison.scale_max,
        scores_withheld=grid.withheld, is_provisional=grid.is_provisional, proposed_values=grid.proposed_values,
        option_ids=[o.id for o in grid.options], option_labels=[o.label for o in grid.options],
        recommended_option_ids=[o.id for o in grid.options if o.is_recommended],
        criteria=[
            GridCriterion(
                id=c.id, criterion_type=c.criterion_type, is_mandatory=c.is_mandatory, is_weighted=c.is_weighted,
                minimum_score=None if c.minimum_score is None else float(c.minimum_score), weight=float(c.weight),
                scale_min=c.scale_min, scale_max=c.scale_max, is_in_pairs=matrix.scored_in_pairs(c), number_scoring=matrix.number_scoring_of(c),
                pass_score=None if c.pass_score is None else float(c.pass_score),
                fail_score=None if c.fail_score is None else float(c.fail_score),
            )
            for c in grid.criteria
        ],
        values=[[value(o.id, key) for key in keys] for o in grid.options],
    )


def judgements_out(
    db: Session, comparison: OptionsComparison, criterion: ComparisonCriterion | None, *, evaluator: ComparisonEvaluator | None = None,
    readable: ColumnElement[bool] | None = None,
) -> JudgementsOut:
    """The pairwise answers about the criteria weights, or about the options under `criterion`, and what they say.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        criterion: The criterion the options are compared under; `None` for the criteria weights.
        evaluator: Whose answers about the options to read; the agreed ones when `None`.
        readable: The condition of the answers the reader may see; required with `evaluator`.
    """
    withheld = criterion is not None and evaluator is None and matrix.is_withheld(comparison)
    rows: list[ComparisonWeightJudgement] | list[ComparisonOptionJudgement]
    if criterion is None:
        items = [c.id for c in matrix.criteria_of(db, comparison.id) if c.is_weighted]
        weight = ComparisonWeightJudgement
        rows = list(db.scalars(
            select(weight).where(weight.preferred_id.in_(items), weight.other_id.in_(items)).order_by(weight.created_at, weight.id)
        ))
    else:
        items = list(db.scalars(
            select(ComparisonOption.id).where(ComparisonOption.comparison_id == comparison.id)
            .order_by(ComparisonOption.position, ComparisonOption.id)
        ))
        table = ComparisonOptionJudgement
        whose = matrix.agreed(table, comparison) if evaluator is None else (
            table.evaluator_id == evaluator.id, false() if readable is None else readable,
        )
        rows = list(db.scalars(
            select(table).where(table.criterion_id == criterion.id, *whose)
            .order_by(table.created_at, table.id)
        ))
    return judgement_set(
        comparison, items, rows, people(db, recorders(rows)), about=criterion, withheld=withheld,
    )


def judgement_set(
    comparison: OptionsComparison, items: Sequence[uuid.UUID],
    rows: Sequence[ComparisonWeightJudgement] | Sequence[ComparisonOptionJudgement], named: Mapping[uuid.UUID, str], *,
    about: ComparisonCriterion | None, withheld: bool = False,
) -> JudgementsOut:
    """Stored answers and what they say.

    Args:
        comparison: The comparison.
        items: What is compared, in order: the criteria with a weight, or the options.
        rows: The answers of one set.
        named: Display names by user, for `standing`.
        about: The criterion the options are compared under; `None` when the items are criteria.
        withheld: The evaluators' scores are sealed, so nothing is calculated from the answers.
    """
    about_weights = about is None
    keys = [str(item) for item in items]
    # An evaluator's proposal is no answer of theirs until they confirm it, and neither is a proposal to a panel.
    provisional = about_weights or comparison.scoring_mode is not ScoringMode.INDEPENDENT
    used = [r for r in rows if provisional or not is_provisional(r.basis, r.confirmed_at)]
    answers = [matrix.Judgement(str(r.preferred_id), str(r.other_id), r.strength) for r in used]
    result = matrix.judged(keys, answers)
    shares: dict[uuid.UUID, float] = {}
    apart: list[str] = [] if len(keys) < 2 or withheld else keys
    if not withheld and result is not None:
        if about is None:
            shares = {uuid.UUID(key): weight * 100 for key, weight in (result.weights or {}).items()}
            apart = result.missing
        else:
            scores, apart = matrix.judged_scores(keys, answers, matrix.scale_of(comparison, about)[1])
            shares = {uuid.UUID(key): float(score) for key, score in scores.items()}
    return JudgementsOut(
        row_version=comparison.row_version, scores_withheld=withheld, items=list(items),
        judgements=[
            JudgementOut(
                id=r.id, preferred_id=r.preferred_id, other_id=r.other_id, strength=r.strength, rationale=r.rationale,
                **standing(r, named),
                needs_reassessment_since=r.needs_reassessment_since if isinstance(r, ComparisonOptionJudgement) else None,
            )
            for r in rows
        ],
        judged_pairs=len(used), proposed_pairs=sum(is_provisional(r.basis, r.confirmed_at) for r in rows),
        total_pairs=len(items) * (len(items) - 1) // 2, shares=shares, unconnected=_ids(apart),
        consistency_ratio=result.consistency_ratio if result else None,
        conflicts=[
            ConflictOut(
                preferred_id=uuid.UUID(c.judgement.preferred), other_id=uuid.UUID(c.judgement.other), strength=c.judgement.strength,
                implied=c.implied,
            )
            for c in (result.conflicts if result else [])
        ],
        close_pairs=[PairRef(first_id=uuid.UUID(a), second_id=uuid.UUID(b)) for a, b in (result.close if result else [])],
    )


def _sensitivity(found: Sequence[CriterionSensitivity] | None) -> list[SensitivityOut] | None:
    if found is None:
        return None
    return [
        SensitivityOut(
            criterion_id=uuid.UUID(s.criterion), share=s.share, lower=s.lower,
            lower_option_id=uuid.UUID(s.lower_item) if s.lower_item else None, upper=s.upper,
            upper_option_id=uuid.UUID(s.upper_item) if s.upper_item else None, change=s.change,
        )
        for s in found
    ]


def ranking_out(
    db: Session, comparison: OptionsComparison, grid: matrix.Matrix | None = None, to_reassess: int | None = None,
) -> RankingOut:
    """The result over every option, and how far each weight can move before it changes. `grid` is the comparison's matrix, and
    `to_reassess` its `scoring.reassessment_count`, when the caller has read them."""
    grid = grid or matrix.load(db, comparison)
    found = matrix.sensitivities(comparison, grid)
    changed_by = comparison.weights_changed_by_id
    return RankingOut(
        row_version=comparison.row_version, scores_withheld=grid.withheld, scoring_stage=grid.stage,
        is_provisional=grid.is_provisional, proposed_values=grid.proposed_values, unagreed_cells=grid.unagreed,
        rescored_after_opening=comparison.rescored_after_opening, weight_problem=grid.weights.problem,
        unconnected_criteria=_ids(grid.weights.unconnected),
        unconnected_options={uuid.UUID(key): _ids(apart) for key, apart in grid.unconnected.items()},
        ruled_out_extremes={uuid.UUID(key): _ids(held) for key, held in grid.ruled_out_extremes().items()},
        options=[
            RankedOption(
                option_id=o.id, label=o.label, is_recommended=o.is_recommended,
                **_result(grid.results[str(o.id)]).model_dump(),
            )
            for o in (grid.ranked_order() if not grid.withheld else [])
        ],
        first_ranked=_sensitivity(found.first_ranked), recommended=_sensitivity(found.recommended),
        needs_reassessment=scoring.reassessment_count(db, comparison) if to_reassess is None else to_reassess,
        weights_changed_at=comparison.weights_changed_at,
        weights_changed_by_id=changed_by, weights_changed_by_name=people(db, [changed_by]).get(changed_by) if changed_by else None,
    )
