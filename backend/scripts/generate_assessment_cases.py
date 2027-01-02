"""
Module: generate_assessment_cases

Writes `frontend/src/utils/assessmentCases.json`: small assessments with the shares, totals, states, ranks and sensitivity the
server calculates (`services.assessment`, `services.sensitivity`), which the browser's copy of the calculation must
reproduce, because the browser recalculates a result while its weights are being edited.

`backend/tests/test_sensitivity.py` fails while the file differs from what this script would write. Run it from `backend/`
with `python scripts/generate_assessment_cases.py`.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app.modules  # noqa: E402, F401  (the registry and the calculations import each other, so it loads first)
from app.models.assessment import AssessmentResult, CriterionType  # noqa: E402
from app.services.assessment import CellInput, CriterionInput, counted_score, rank_items, weight_shares  # noqa: E402
from app.services.sensitivity import CriterionSensitivity, sensitivity  # noqa: E402

TARGET = ROOT.parent / "frontend" / "src" / "utils" / "assessmentCases.json"

#: A score, a number, a pass or fail, a text, or no value.
Value = float | str | None


def _scale(key: str, weight: float | None, minimum: float | None = None) -> CriterionInput:
    """A criterion with scores, mandatory when it has a minimum."""
    return CriterionInput(
        key, CriterionType.SCALE, None if weight is None else Decimal(str(weight)), minimum is not None,
        None if minimum is None else Decimal(str(minimum)),
    )


def _rule(key: str, weight: float | None = None, *, mandatory: bool = True) -> CriterionInput:
    """A Pass or Fail criterion."""
    return CriterionInput(key, CriterionType.PASS_FAIL, None if weight is None else Decimal(str(weight)), mandatory)


def _fact(key: str, criterion_type: CriterionType, *, mandatory: bool = False) -> CriterionInput:
    """A Text or Number criterion, which has no weight."""
    return CriterionInput(key, criterion_type, None, mandatory)


#: (name, lowest and highest score, criteria, values by item in criteria order, recommended)
CASES: list[tuple[str, tuple[int, int], list[CriterionInput], dict[str, list[Value]], list[str]]] = [
    ("a close lead", (1, 5), [_scale("cost", 50), _scale("quality", 30), _scale("speed", 20)],
     {"a": [4, 3, 5], "b": [3, 5, 3], "c": [2, 2, 2]}, ["a"]),
    ("no change alters the result", (1, 5), [_scale("cost", 1), _scale("quality", 1)], {"a": [5, 5], "b": [4, 4], "c": [1, 5]}, ["a"]),
    ("only an increase alters it", (1, 5), [_scale("cost", 1), _scale("quality", 3)], {"a": [2, 5], "b": [4, 1]}, ["a"]),
    ("a shared first place", (1, 5), [_scale("cost", 1), _scale("quality", 1)], {"a": [4, 2], "b": [2, 4], "c": [1, 1]}, ["a", "b"]),
    ("two recommended", (1, 5), [_scale("cost", 2), _scale("quality", 1), _scale("speed", 1)],
     {"a": [5, 3, 4], "b": [4, 5, 3], "c": [3, 5, 5], "d": [1, 2, 2]}, ["a", "b"]),
    ("recommended behind the leader", (1, 5), [_scale("cost", 2), _scale("quality", 1)], {"a": [5, 3], "b": [4, 3]}, ["b"]),
    ("a mandatory failure with the highest total", (1, 5), [_rule("licence"), _scale("cost", 1), _scale("quality", 1)],
     {"a": ["fail", 5, 5], "b": ["pass", 4, 3], "c": ["pass", 3, 4]}, ["b"]),
    ("missing scores", (1, 5), [_rule("licence"), _scale("cost", 2), _scale("quality", 1)],
     {"a": ["pass", 5, None], "b": ["not_assessed", 4, 3], "c": ["pass", 3, 4], "d": ["pass", 2, 5]}, ["a"]),
    ("only mandatory criteria", (1, 5), [_rule("licence"), _rule("safety")], {"a": ["pass", "pass"], "b": ["pass", "fail"]}, []),
    ("one criterion carries all the weight", (1, 5), [_scale("cost", 1), _scale("quality", 0)], {"a": [4, 1], "b": [3, 5]}, ["a"]),
    ("a wide scale and fractional scores", (1, 100), [_scale("cost", 12.5), _scale("quality", 37.5), _scale("speed", 50)],
     {"a": [80.5, 61.25, 70], "b": [55, 74.5, 68.125], "c": [99, 10, 77.7], "d": [60, 60, 60]}, ["a", "b"]),
    ("one item", (1, 5), [_scale("cost", 1), _scale("quality", 1)], {"a": [3, 3]}, ["a"]),
    ("no items", (1, 5), [_scale("cost", 1)], {}, []),
    ("a minimum below, at and above it", (1, 5), [_scale("cost", 1, 3), _scale("quality", 1)],
     {"a": [2.999, 5], "b": [3, 3], "c": [3.001, 1]}, ["b"]),
    ("a derived score that rounds to the minimum", (1, 5), [_scale("cost", 1, 3), _scale("quality", 1)],
     {"a": [2.999501, 5], "b": [2.999499, 5]}, ["a"]),
    ("a minimum without a weight", (1, 5), [_scale("cost", None, 3), _scale("quality", 1)], {"a": [3, 2], "b": [5, 1], "c": [1, 5]}, ["a"]),
    ("a missing score under a minimum is incomplete", (1, 5), [_scale("cost", 1, 3), _scale("quality", 1, 2)],
     {"a": [None, 5], "b": [None, 1], "c": [4, 4]}, ["c"]),
    ("a weighted pass or fail that is not mandatory", (1, 5), [_rule("local", 1, mandatory=False), _scale("quality", 3)],
     {"a": ["fail", 5], "b": ["pass", 4], "c": ["not_assessed", 5], "d": [None, 5]}, ["b"]),
    ("a weighted pass or fail on a scale from zero", (0, 10), [_rule("local", 2, mandatory=False), _scale("quality", 3)],
     {"a": ["fail", 9], "b": ["pass", 4]}, ["b"]),
    ("a mandatory pass or fail without a weight", (1, 5), [_rule("licence"), _scale("cost", 1), _scale("quality", 2)],
     {"a": ["pass", 5, 2], "b": ["pass", 2, 4], "c": ["fail", 5, 5], "d": ["pass", 1, 1]}, ["b"]),
    ("the same with a weight, in the same order", (1, 5), [_rule("licence", 5), _scale("cost", 1), _scale("quality", 2)],
     {"a": ["pass", 5, 2], "b": ["pass", 2, 4], "c": ["fail", 5, 5], "d": ["pass", 1, 1]}, ["b"]),
    ("texts and numbers never enter the total", (1, 5),
     [_scale("quality", 1), _fact("remarks", CriterionType.TEXT), _fact("price", CriterionType.NUMBER)],
     {"a": [4, "Ready in May", 120000.5], "b": [5, None, None], "c": [3, "", -1]}, ["b"]),
    ("a mandatory text and number have to be there", (1, 5),
     [_scale("quality", 1), _fact("remarks", CriterionType.TEXT, mandatory=True), _fact("price", CriterionType.NUMBER, mandatory=True)],
     {"a": [4, "Ready in May", 0], "b": [5, "", 10], "c": [5, "Unknown", None]}, ["a"]),
    ("an optional scale without a weight is for information", (1, 5), [_scale("quality", 1), _scale("look", None)],
     {"a": [4, None], "b": [3, 5]}, ["a"]),
    ("no criterion gives a result", (1, 5), [_scale("look", None), _fact("remarks", CriterionType.TEXT)], {"a": [4, "Good"]}, []),
    ("mandatory criteria of every type and no weight", (1, 5),
     [_scale("quality", None, 3), _rule("licence"), _fact("remarks", CriterionType.TEXT, mandatory=True)],
     {"a": [3, "pass", "Good"], "b": [2, "pass", "Good"], "c": [5, "pass", None]}, []),
]


def _thresholds(found: list[CriterionSensitivity] | None) -> list[dict] | None:
    """Thresholds under the browser's names."""
    if found is None:
        return None
    return [
        {"criterion": s.criterion, "share": s.share, "lower": s.lower, "lowerItem": s.lower_item, "upper": s.upper,
         "upperItem": s.upper_item, "change": s.change}
        for s in found
    ]


def _cell(criterion: CriterionInput, value: Value) -> CellInput:
    """A value as the criterion's type holds it."""
    if criterion.type is CriterionType.TEXT:
        return CellInput(has_text=bool(value))
    if isinstance(value, str):
        return CellInput(result=AssessmentResult(value))
    held = None if value is None else Decimal(str(value))
    return CellInput(number=held) if criterion.type is CriterionType.NUMBER else CellInput(score=held)


def _case(
    name: str, scale: tuple[int, int], criteria: list[CriterionInput], items: dict[str, list[Value]], recommended: list[str],
) -> dict:
    """One case with its calculated result."""
    scale_min, scale_max = scale
    cells = {
        (item, c.key): _cell(c, value) for item, values in items.items() for c, value in zip(criteria, values, strict=True)
    }
    results = rank_items(list(items), criteria, cells, scale_min=scale_min, scale_max=scale_max)
    shares = {key: float(share) for key, share in weight_shares({c.key: c.weight for c in criteria if c.weight is not None}).items()}
    scores = {
        r.key: {
            c.key: float(counted_score(c, cells[(r.key, c.key)], scale_min=scale_min, scale_max=scale_max) or 0)
            for c in criteria if c.key in shares
        }
        for r in results if r.state == "ranked"
    }
    first = [r.key for r in results if r.rank == 1][:1]
    return {
        "name": name, "scaleMin": scale_min, "scaleMax": scale_max,
        "criteria": [
            {"key": c.key, "type": c.type.value, "weight": None if c.weight is None else float(c.weight), "isMandatory": c.is_mandatory,
             "minimum": None if c.minimum is None else float(c.minimum)}
            for c in criteria
        ],
        "items": [
            {"key": item, "values": dict(zip([c.key for c in criteria], values, strict=True))} for item, values in items.items()
        ],
        "recommended": recommended,
        "expected": {
            "shares": {key: round(share, 6) for key, share in shares.items()},
            "results": [
                {"key": r.key, "state": r.state, "total": None if r.total is None else float(r.total), "rank": r.rank,
                 "missing": list(r.missing), "failed": list(r.failed)}
                for r in results
            ],
            "first": _thresholds(sensitivity(shares, scores, first)),
            "recommended": _thresholds(sensitivity(shares, scores, recommended)),
        },
    }


def render() -> str:
    """The text of the cases file.

    Returns:
        One JSON case per line, so a change of one case is one line of a diff.
    """
    return "[\n  " + ",\n  ".join(json.dumps(_case(*case)) for case in CASES) + "\n]\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(f"Wrote {TARGET}")
