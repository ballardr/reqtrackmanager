"""The calculations of a structured assessment (`services.assessment`): weight shares, weights from an order, totals, states
and ranks, the evaluators' spread, the sealed-score condition and the basis of a value. No database."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.models.assessment import CriterionKind, MandatoryResult, ScoringMode, ValueBasis
from app.modules.decisions.comparisons.models import ComparisonScore
from app.services.assessment import (
    AssessmentError,
    CellInput,
    CriterionInput,
    basis_of,
    is_provisional,
    pairwise_scores,
    proposal_refusal,
    rank_items,
    rank_order_weights,
    readable_scores,
    scores_sealed,
    summarise,
    unanimous_result,
    unconfirmed,
    weight_shares,
)

_PASS, _FAIL, _OPEN = MandatoryResult.PASS, MandatoryResult.FAIL, MandatoryResult.NOT_ASSESSED


def _weighted(**weights: int) -> list[CriterionInput]:
    return [CriterionInput(key, CriterionKind.WEIGHTED, Decimal(weight)) for key, weight in weights.items()]


def _cells(**rows: dict[str, int]) -> dict[tuple[str, str], CellInput]:
    return {(item, key): CellInput(score=Decimal(score)) for item, row in rows.items() for key, score in row.items()}


def test_the_total_is_the_weighted_mean_on_the_scale():
    criteria = _weighted(cost=50, fit=30, risk=20)
    results = rank_items(
        ["a", "b", "c"], criteria,
        _cells(a={"cost": 4, "fit": 3, "risk": 5}, b={"cost": 5, "fit": 5, "risk": 5}, c={"cost": 1, "fit": 1, "risk": 1}),
        scale_max=5,
    )
    assert [(r.key, r.total, r.rank, r.state) for r in results] == [
        ("a", Decimal("3.9"), 2, "ranked"), ("b", Decimal(5), 1, "ranked"), ("c", Decimal(1), 3, "ranked"),
    ]


def test_equal_totals_share_a_rank_and_the_next_one_is_skipped():
    # Thirds do not divide exactly, so equal totals are recognised only after rounding.
    criteria = _weighted(one=1, two=1, three=1)
    results = rank_items(
        ["a", "b", "c"], criteria,
        _cells(a={"one": 5, "two": 1, "three": 3}, b={"one": 1, "two": 3, "three": 5}, c={"one": 1, "two": 1, "three": 1}),
        scale_max=5,
    )
    assert [r.rank for r in results] == [1, 1, 3]


def test_a_missing_score_is_incomplete_and_never_zero():
    results = rank_items(["a", "b"], _weighted(cost=1, fit=1), _cells(a={"cost": 5}, b={"cost": 1, "fit": 1}), scale_max=5)
    assert (results[0].state, results[0].total, results[0].rank, results[0].missing) == ("incomplete", None, None, ("fit",))
    assert (results[1].state, results[1].rank) == ("ranked", 1)


def test_a_failed_mandatory_criterion_rules_out_the_highest_total():
    criteria = [CriterionInput("secure", CriterionKind.MANDATORY), *_weighted(cost=1)]
    cells = _cells(best={"cost": 5}, other={"cost": 2}, unknown={"cost": 4})
    cells |= {("best", "secure"): CellInput(result=_FAIL), ("other", "secure"): CellInput(result=_PASS),
              ("unknown", "secure"): CellInput(result=_OPEN)}
    best, other, unknown = rank_items(["best", "other", "unknown"], criteria, cells, scale_max=5)
    assert (best.state, best.total, best.rank, best.failed) == ("ruled_out", Decimal(5), None, ("secure",))
    assert (other.state, other.rank) == ("ranked", 1)
    assert (unknown.state, unknown.rank, unknown.missing) == ("incomplete", None, ("secure",))


def test_only_mandatory_criteria_give_no_rank():
    criteria = [CriterionInput("secure", CriterionKind.MANDATORY)]
    results = rank_items(
        ["a", "b", "c"], criteria,
        {("a", "secure"): CellInput(result=_PASS), ("b", "secure"): CellInput(result=_FAIL)}, scale_max=5,
    )
    assert [(r.state, r.rank, r.total) for r in results] == [
        ("passed", None, None), ("ruled_out", None, None), ("incomplete", None, None),
    ]


def test_weights_that_cannot_be_used_are_refused():
    assert weight_shares({}) == {}
    assert weight_shares({"a": Decimal(3), "b": Decimal(1), "c": Decimal(0)}) == {"a": 75, "b": 25, "c": 0}
    with pytest.raises(AssessmentError, match="above zero"):
        weight_shares({"a": Decimal(0)})
    with pytest.raises(AssessmentError, match="negative"):
        weight_shares({"a": Decimal(-1), "b": Decimal(2)})


def test_rank_order_weights_follow_the_centroid_formula():
    weights = rank_order_weights({"a": 1, "b": 2, "c": 3})
    assert [round(weights[key], 4) for key in "abc"] == [Decimal("0.6111"), Decimal("0.2778"), Decimal("0.1111")]
    assert round(sum(weights.values()), 12) == 1
    assert rank_order_weights({}) == {}


def test_tied_criteria_share_the_mean_of_their_places_and_gaps_are_ignored():
    tied = rank_order_weights({"a": 1, "b": 1, "c": 3})
    assert tied["a"] == tied["b"] and round(tied["a"], 4) == Decimal("0.4444")
    assert rank_order_weights({"a": 10, "b": 10, "c": 90}) == tied


def test_pairwise_scores_give_the_best_item_the_full_score():
    assert pairwise_scores({"a": 0.5, "b": 0.25, "c": 0.125}, scale_max=5) == {
        "a": Decimal(5), "b": Decimal("2.5"), "c": Decimal("1.25"),
    }
    assert pairwise_scores({}, scale_max=5) == {}


@pytest.mark.parametrize(("scores", "threshold", "marked"), [
    ([2, 3], 2, False), ([2, 4], 2, True), ([1, 4], 2, True), ([3, 3], 0, False), ([3], 0, False),
])
def test_a_spread_is_marked_from_its_threshold(scores, threshold, marked):
    summary = summarise([Decimal(s) for s in scores], threshold=Decimal(threshold))
    assert summary is not None and summary.marked is marked
    assert (summary.lowest, summary.highest, summary.spread) == (min(scores), max(scores), max(scores) - min(scores))


def test_no_scores_have_no_summary_and_a_result_is_offered_only_when_unanimous():
    assert summarise([], threshold=Decimal(2)) is None
    assert unanimous_result([_PASS, _PASS]) is _PASS
    assert unanimous_result([_PASS, _FAIL]) is None
    assert unanimous_result([_OPEN]) is None
    assert unanimous_result([]) is None


def test_scores_are_sealed_only_while_independent_and_unopened():
    now = datetime.now(UTC)
    assert scores_sealed(ScoringMode.INDEPENDENT, None)
    assert not scores_sealed(ScoringMode.INDEPENDENT, now)
    assert not scores_sealed(ScoringMode.AGREED, None)


def test_a_sealed_read_names_only_the_readers_own_evaluators():
    def sql(sealed: bool, own: list, *, others: bool = True) -> str:
        condition = readable_scores(ComparisonScore.evaluator_id, sealed=sealed, own_evaluator_ids=own, reads_others=others)
        return str(condition.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))

    mine = uuid4()
    assert str(mine) in sql(True, [mine]) and "NULL" not in sql(True, [mine])
    assert "1 != 1" in sql(True, [])
    assert sql(False, []) == "true"
    assert "IS NULL" in sql(False, [mine], others=False) and str(mine) in sql(False, [mine], others=False)


def test_an_ai_client_cannot_state_that_a_person_entered_a_value():
    assert basis_of(ValueBasis.PROPOSED, via_ai_client=False) is ValueBasis.ENTERED
    assert basis_of(None, via_ai_client=True) is ValueBasis.PROPOSED
    assert basis_of(ValueBasis.ENTERED, via_ai_client=True) is ValueBasis.PROPOSED
    assert basis_of(ValueBasis.ANSWERED, via_ai_client=True) is ValueBasis.ANSWERED


def test_a_proposal_is_provisional_until_confirmed():
    assert is_provisional(ValueBasis.PROPOSED, None)
    assert not is_provisional(ValueBasis.PROPOSED, datetime.now(UTC))
    assert not is_provisional(ValueBasis.ANSWERED, None)


def test_a_proposal_gives_a_reason_and_never_replaces_a_persons_judgement():
    assert proposal_refusal(rationale="Two benchmarks", holds_judgement=False) is None
    for blank in (None, "", "  \n"):
        assert "needs a rationale" in (proposal_refusal(rationale=blank, holds_judgement=False) or "")
    for rationale in (None, "Two benchmarks"):
        assert "a person's judgement" in (proposal_refusal(rationale=rationale, holds_judgement=True) or "")


def test_the_condition_for_unconfirmed_values_is_the_same_rule():
    said = str(unconfirmed(ComparisonScore).compile(dialect=postgresql.dialect()))
    assert "comparison_scores.basis = " in said and "comparison_scores.confirmed_at IS NULL" in said


def test_the_largest_assessment_is_calculated_in_reasonable_time():
    items = [f"item-{n}" for n in range(1500)]
    criteria = _weighted(**{f"c{n}": n + 1 for n in range(100)})
    cells = {(item, c.key): CellInput(score=Decimal((i * 7 + j * 3) % 5 + 1)) for i, item in enumerate(items) for j, c in enumerate(criteria)}
    started = time.process_time()
    results = rank_items(items, criteria, cells, scale_max=5)
    elapsed = time.process_time() - started
    assert min(r.rank for r in results if r.rank is not None) == 1
    assert elapsed < 10
