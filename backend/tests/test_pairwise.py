"""The pairwise comparison engine (`services.pairwise`): published worked examples, partial and unconnected sets, the choice
of the next question, conflicts, the ceiling, and percentages that total exactly 100. No database."""

from __future__ import annotations

import importlib.util
import math
import random
from decimal import Decimal
from itertools import combinations
from pathlib import Path

import pytest

from app.services.pairwise import DEFAULT_MAX_ITEMS, Judgement, PairwiseError, evaluate, to_percentages


def _judge(*judgements: tuple[str, str, int]) -> list[Judgement]:
    return [Judgement(*j) for j in judgements]


def _geometric(count: int) -> tuple[list[str], dict[str, int]]:
    """Items in a shuffled order and their place in the true order."""
    items = [f"item-{n}" for n in range(count)]
    order = items[:]
    random.Random(count).shuffle(order)
    return items, {item: place for place, item in enumerate(order)}


def _answer(first: str, second: str, place: dict[str, int], spread: int) -> Judgement:
    """An answer from the true order, stronger the further apart the items are."""
    better, worse = sorted((first, second), key=place.__getitem__)
    return Judgement(better, worse, min(9, 1 + math.ceil((place[worse] - place[better]) / spread)))


@pytest.mark.parametrize("items, judgements, weights, ratio", [
    # Choosing a leader (four criteria): .547 .127 .270 .056, consistency ratio .044.
    (["experience", "education", "charisma", "age"],
     [("experience", "education", 4), ("experience", "charisma", 3), ("experience", "age", 7), ("charisma", "education", 3),
      ("education", "age", 3), ("charisma", "age", 5)],
     [0.547, 0.127, 0.270, 0.056], 0.044),
    # The three-item matrix 1, 3, 5 / 1, 3 / 1: .637 .258 .105, consistency ratio .033.
    (["a", "b", "c"], [("a", "b", 3), ("b", "c", 3), ("a", "c", 5)], [0.637, 0.258, 0.105], 0.033),
])
def test_published_examples(items, judgements, weights, ratio):
    result = evaluate(items, _judge(*judgements))
    assert result.weights is not None
    assert [result.weights[i] for i in items] == pytest.approx(weights, abs=0.001)
    assert result.consistency_ratio == pytest.approx(ratio, abs=0.001)
    assert result.next_question is None and result.settled and not result.conflicts


def test_one_and_two_items():
    one = evaluate(["a"], [])
    assert one.weights == {"a": 1.0} and one.total == 0 and one.settled and one.next_question is None
    two = evaluate(["a", "b"], _judge(("b", "a", 4)))
    assert two.weights == pytest.approx({"a": 0.2, "b": 0.8}) and two.order == ["b", "a"]
    assert two.consistency_ratio is None


@pytest.mark.parametrize("count", [3, 7, 15, 40])
def test_a_complete_set_equals_the_geometric_means_of_its_rows(count):
    items = [f"item-{n}" for n in range(count)]
    chance = random.Random(count)
    matrix = {(i, i): 1.0 for i in items}
    judgements = []
    for a, b in combinations(items, 2):
        better, worse = (a, b) if chance.random() < 0.5 else (b, a)
        strength = chance.randint(1, 9)
        judgements.append(Judgement(better, worse, strength))
        matrix[better, worse], matrix[worse, better] = strength, 1 / strength
    means = {i: math.prod(matrix[i, j] for j in items) ** (1 / count) for i in items}
    result = evaluate(items, judgements)
    assert result.weights == pytest.approx({i: m / sum(means.values()) for i, m in means.items()})
    assert (result.consistency_ratio is not None) == (count <= 15)


def test_the_ceiling_is_the_callers_and_its_refusal_names_the_setting():
    items = [f"item-{n}" for n in range(DEFAULT_MAX_ITEMS)]
    chain = [Judgement(a, b, 1 + n % 3) for n, (a, b) in enumerate(zip(items, items[1:], strict=False))]
    result = evaluate(items, chain)
    assert result.weights is not None and result.order == [*items] and sum(result.weights.values()) == pytest.approx(1)
    with pytest.raises(PairwiseError, match=r"at most 200 items .*PAIRWISE_MAX_ITEMS.*201 were given"):
        evaluate([*items, "one more"], chain)
    with pytest.raises(PairwiseError, match="at most 3 items"):
        evaluate(items[:4], [], max_items=3)
    assert evaluate([*items, "one more"], [], max_items=201).total == 201 * 200 // 2


@pytest.mark.parametrize("count", [2, 5, 15, 60])
def test_the_questions_connect_the_items_in_one_fewer_answers_than_items_and_never_repeat(count):
    items, place = _geometric(count)
    judgements: list[Judgement] = []
    asked = set()
    connected_after = None
    while (question := evaluate(items, judgements).next_question) is not None and len(judgements) < 5 * count:
        pair = frozenset((question.first, question.second))
        assert pair not in asked and len(pair) == 2
        assert items.index(question.first) < items.index(question.second), "a question must not suggest its answer"
        asked.add(pair)
        judgements.append(_answer(question.first, question.second, place, spread=max(1, count // 8)))
        if connected_after is None and evaluate(items, judgements).weights is not None:
            connected_after = len(judgements)
    assert connected_after == count - 1


@pytest.mark.parametrize("count", [6, 10, 15])
def test_a_partial_set_from_a_known_order_recovers_it_once_settled(count):
    items, place = _geometric(count)
    judgements: list[Judgement] = []
    while not (result := evaluate(items, judgements)).settled:
        question = result.next_question
        assert question is not None and question.reason in ("connect", "close")
        judgements.append(_answer(question.first, question.second, place, spread=2))
    assert result.order == sorted(items, key=place.__getitem__)
    assert result.judged < result.total, "the order is settled before every pair is judged"


def test_judgements_that_do_not_connect_every_item_give_no_weights_and_name_the_rest():
    result = evaluate(["a", "b", "c", "d", "e"], _judge(("a", "b", 2), ("b", "c", 2), ("e", "d", 5)))
    assert result.weights is None and result.order == [] and result.missing == ["d", "e"]
    assert not result.settled and result.next_question is not None and result.next_question.reason == "connect"
    assert (result.judged, result.total) == (3, 10)


def test_unjudged_neighbours_that_one_answer_could_reverse_are_close_and_asked_next():
    result = evaluate(["a", "b", "c"], _judge(("a", "b", 3), ("a", "c", 4)))
    assert result.order == ["a", "b", "c"] and result.close == [("b", "c")] and not result.settled
    assert result.next_question is not None
    assert (result.next_question.first, result.next_question.second, result.next_question.reason) == ("b", "c", "close")
    # Judged directly, the pair is no longer open however near the two are.
    assert evaluate(["a", "b", "c"], _judge(("a", "b", 3), ("a", "c", 4), ("b", "c", 1))).close == []


def test_consistent_judgements_have_a_ratio_of_zero_and_no_conflict():
    result = evaluate(["a", "b", "c"], _judge(("a", "b", 2), ("b", "c", 3), ("a", "c", 6)))
    assert result.weights == pytest.approx({"a": 0.6, "b": 0.3, "c": 0.1})
    assert result.consistency_ratio == pytest.approx(0, abs=1e-9) and result.conflicts == []


def test_contradictory_judgements_are_named_with_what_the_rest_implies():
    items = ["a", "b", "c", "d"]
    result = evaluate(items, _judge(("a", "b", 2), ("a", "c", 4), ("d", "a", 7), ("b", "c", 2), ("b", "d", 4), ("c", "d", 2)))
    assert result.consistency_ratio is not None and result.consistency_ratio > 0.10
    worst = result.conflicts[0]
    assert worst.judgement == Judgement("d", "a", 7)
    assert worst.implied < 1, "together the judgements favour a"


def test_a_set_over_the_limit_always_names_a_judgement():
    # Nine items whose judgements each disagree a little: no single one is off by a factor of two.
    chance = random.Random(4)
    items = [f"item-{n}" for n in range(9)]
    for _ in range(300):
        judgements = [
            Judgement(*((a, b) if chance.random() < 0.5 else (b, a)), chance.choice((1, 2, 3))) for a, b in combinations(items, 2)
        ]
        result = evaluate(items, judgements)
        assert result.consistency_ratio is not None
        assert result.consistency_ratio <= 0.10 or result.conflicts


@pytest.mark.parametrize("judgements, message", [
    ([("a", "z", 3)], "not compared: z"),
    ([("a", "a", 3)], "with itself"),
    ([("a", "b", 3), ("b", "a", 2)], "judged twice"),
    ([("a", "b", 0)], "whole number"),
    ([("a", "b", 10)], "whole number"),
    ([("a", "b", 2.5)], "whole number"),
    ([("a", "b", True)], "whole number"),
])
def test_invalid_judgements_are_refused(judgements, message):
    with pytest.raises(PairwiseError, match=message):
        evaluate(["a", "b"], _judge(*judgements))


def test_no_items_and_a_repeated_item_are_refused():
    with pytest.raises(PairwiseError, match="at least one"):
        evaluate([], [])
    with pytest.raises(PairwiseError, match="listed twice"):
        evaluate(["a", "a"], [])


@pytest.mark.parametrize("decimals", [0, 1, 2])
def test_percentages_total_exactly_100_and_lose_no_item(decimals):
    chance = random.Random(decimals)
    for _ in range(300):
        count = chance.randint(1, 20)
        raw = [9 ** (chance.random() * chance.choice((1, 8))) for _ in range(count)]
        given = to_percentages({str(i): r / sum(raw) for i, r in enumerate(raw)}, decimals)
        assert sum(Decimal(str(p)) for p in given.values()) == 100
        assert min(given.values()) >= 10 ** -decimals


def test_equal_weights_share_the_remainder_in_order():
    assert to_percentages({"a": 1 / 3, "b": 1 / 3, "c": 1 / 3}) == {"a": 33.4, "b": 33.3, "c": 33.3}
    assert to_percentages({"a": 0.6, "b": 0.3, "c": 0.1}) == {"a": 60, "b": 30, "c": 10}


def test_the_browser_is_tested_against_the_results_this_engine_gives():
    script = Path(__file__).resolve().parents[1] / "scripts" / "generate_pairwise_cases.py"
    spec = importlib.util.spec_from_file_location("generate_pairwise_cases", script)
    assert spec and spec.loader
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    if not generator.TARGET.exists():
        pytest.skip("frontend sources are not available (backend-only image)")
    assert generator.TARGET.read_text(encoding="utf-8") == generator.render(), (
        "frontend/src/utils/pairwiseCases.json is out of date: run `python scripts/generate_pairwise_cases.py` in backend/, "
        "then make frontend/src/utils/pairwise.ts agree"
    )
