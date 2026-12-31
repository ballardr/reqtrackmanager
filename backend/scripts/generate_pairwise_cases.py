"""
Module: generate_pairwise_cases

Writes `frontend/src/utils/pairwiseCases.json`: sets of pairwise judgements with the result the server's engine
(`services.pairwise`) gives, which the browser's copy of the engine must reproduce
(`frontend/src/utils/pairwise.stories.tsx`).

`backend/tests/test_pairwise.py` fails while the file differs from what this script would write, so a change of the
engine is always followed into the browser. Run it from `backend/` with `python scripts/generate_pairwise_cases.py`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.pairwise import Judgement, PairwiseResult, evaluate, to_percentages  # noqa: E402

TARGET = ROOT.parent / "frontend" / "src" / "utils" / "pairwiseCases.json"

_LEADER = [
    ("experience", "education", 4), ("experience", "charisma", 3), ("experience", "age", 7), ("charisma", "education", 3),
    ("education", "age", 3), ("charisma", "age", 5),
]
#: Fifteen items asked about in turn by the engine, each answered from one fixed order.
_FIFTEEN = [f"item-{n}" for n in range(15)]
_FIFTEEN_ORDER = [_FIFTEEN[(n * 7 + 3) % 15] for n in range(15)]


def _interview(items: list[str], order: list[str], answers: int) -> list[tuple[str, str, int]]:
    """Answers the engine's questions from a known order, stronger the further apart the two items are."""
    given: list[tuple[str, str, int]] = []
    for _ in range(answers):
        question = evaluate(items, [Judgement(*g) for g in given]).next_question
        if question is None:
            break
        first, second = sorted((question.first, question.second), key=order.index)
        given.append((first, second, min(9, 1 + (order.index(second) - order.index(first) + 1) // 2)))
    return given


CASES: list[tuple[str, list[str], list[tuple[str, str, int]]]] = [
    ("one item", ["a"], []),
    ("two items, not compared", ["a", "b"], []),
    ("two items", ["a", "b"], [("b", "a", 4)]),
    ("published example, four items", ["experience", "education", "charisma", "age"], _LEADER),
    ("published example, three items", ["a", "b", "c"], [("a", "b", 3), ("b", "c", 3), ("a", "c", 5)]),
    ("all equal", ["a", "b", "c"], [("a", "b", 1), ("c", "b", 1), ("a", "c", 1)]),
    ("a circle", ["a", "b", "c"], [("a", "b", 3), ("b", "c", 3), ("c", "a", 3)]),
    ("two groups", ["a", "b", "c", "d", "e"], [("a", "b", 2), ("b", "c", 2), ("e", "d", 5)]),
    ("a chain", ["a", "b", "c", "d"], [("c", "a", 2), ("a", "d", 3), ("d", "b", 9)]),
    ("a star with close neighbours", ["a", "b", "c", "d"], [("a", "b", 3), ("a", "c", 4), ("a", "d", 3)]),
    ("a conflict in a partial set", ["a", "b", "c", "d"], [("a", "b", 5), ("b", "c", 5), ("c", "a", 2), ("c", "d", 2)]),
    ("an equal answer in conflict", ["a", "b", "c", "d"],
     [("b", "a", 1), ("a", "c", 9), ("c", "b", 2), ("a", "d", 9), ("b", "d", 3), ("c", "d", 1)]),
    ("fifteen items, first answers", _FIFTEEN, _interview(_FIFTEEN, _FIFTEEN_ORDER, 14)),
    ("fifteen items, more answers", _FIFTEEN, _interview(_FIFTEEN, _FIFTEEN_ORDER, 40)),
    ("fifteen items, complete", _FIFTEEN, _interview(_FIFTEEN, _FIFTEEN_ORDER, 105)),
]


def _expected(result: PairwiseResult) -> dict:
    """The result under the browser engine's names, its numbers rounded to ten places."""
    question = result.next_question
    return {
        "weights": None if result.weights is None else {k: round(v, 10) for k, v in result.weights.items()},
        "percentages": None if result.weights is None else to_percentages(result.weights),
        "order": result.order, "missing": result.missing, "judged": result.judged, "total": result.total,
        "consistencyRatio": None if result.consistency_ratio is None else round(result.consistency_ratio, 10),
        "conflicts": [
            {"judgement": _judgement(c.judgement.preferred, c.judgement.other, c.judgement.strength), "implied": round(c.implied, 10)}
            for c in result.conflicts
        ],
        "close": [list(pair) for pair in result.close], "settled": result.settled,
        "nextQuestion": None if question is None else {"first": question.first, "second": question.second, "reason": question.reason},
    }


def _judgement(preferred: str, other: str, strength: int) -> dict:
    return {"preferred": preferred, "other": other, "strength": strength}


def render() -> str:
    """The text of the cases file.

    Returns:
        One JSON case per line, so a change of one case is one line of a diff.
    """
    lines = [
        json.dumps({
            "name": name, "items": items, "judgements": [_judgement(*j) for j in judgements],
            "expected": _expected(evaluate(items, [Judgement(*j) for j in judgements])),
        })
        for name, items, judgements in CASES
    ]
    return "[\n  " + ",\n  ".join(lines) + "\n]\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(f"Wrote {TARGET}")
