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
from app.schemas.assessment import NumberScoring  # noqa: E402
from app.services.assessment import CellInput, CriterionInput, counted_scores, points, rank_items, weight_shares  # noqa: E402
from app.services.sensitivity import CriterionSensitivity, sensitivity  # noqa: E402

TARGET = ROOT.parent / "frontend" / "src" / "utils" / "assessmentCases.json"

#: A score, a number, a pass or fail, a text, or no value.
Value = float | str | None


def _scale(
    key: str, weight: float | None, minimum: float | None = None, *, own: tuple[int, int] | None = None, in_pairs: bool = False,
) -> CriterionInput:
    """A criterion with scores, mandatory when it has a minimum, on its own scale when it has one."""
    return CriterionInput(
        key, CriterionType.SCALE, None if weight is None else Decimal(str(weight)), minimum is not None,
        None if minimum is None else Decimal(str(minimum)), own, in_pairs,
    )


def _rule(
    key: str, weight: float | None = None, *, mandatory: bool = True, own: tuple[int, int] | None = None, passes: float | None = None,
    fails: float | None = None,
) -> CriterionInput:
    """A Pass or Fail criterion, and what a pass and a fail count as where that is not the highest and the lowest score."""
    return CriterionInput(
        key, CriterionType.PASS_FAIL, None if weight is None else Decimal(str(weight)), mandatory, scale=own,
        pass_score=None if passes is None else Decimal(str(passes)), fail_score=None if fails is None else Decimal(str(fails)),
    )


def _fact(key: str, criterion_type: CriterionType, *, mandatory: bool = False) -> CriterionInput:
    """A Text or Number criterion, which has no weight."""
    return CriterionInput(key, criterion_type, None, mandatory)


def _number(key: str, weight: float, *, own: tuple[int, int] | None = None, **scoring: object) -> CriterionInput:
    """A Number criterion whose number becomes a score, by the settings in `scoring`."""
    return CriterionInput(
        key, CriterionType.NUMBER, Decimal(str(weight)), scale=own, number_scoring=NumberScoring.model_validate(scoring),
    )


def _ranges(*limits: tuple[float | None, float]) -> list[dict]:
    """Ranges as `(upper limit, score)`."""
    return [{"up_to": None if limit is None else str(limit), "score": str(score)} for limit, score in limits]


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
    ("two scales: equal places add the same", (1, 5), [_scale("cost", 1), _scale("quality", 1, own=(1, 10))],
     {"a": [3, 10], "b": [5, 5.5], "c": [2, 1]}, ["a", "b"]),
    ("a longer scale adds no importance", (1, 5), [_scale("cost", 1, own=(0, 100)), _scale("quality", 1, own=(0, 3))],
     {"a": [100, 0], "b": [0, 3], "c": [40, 1]}, ["a", "b"]),
    ("a minimum on a scale of its own", (1, 5), [_scale("cost", 1, 7, own=(1, 10)), _scale("quality", 1, 3)],
     {"a": [6.999, 5], "b": [7, 3], "c": [10, 2.999]}, ["b"]),
    ("a default scale of one hundred", (0, 100), [_scale("cost", 2, own=(1, 5)), _scale("quality", 1)],
     {"a": [4.333, 20], "b": [2, 95.5]}, ["a"]),
    ("scores from pairs count by their share of the best", (1, 5), [_scale("look", 1, in_pairs=True), _scale("quality", 1)],
     {"a": [5, 2], "b": [2.5, 4], "c": [1.25, 5]}, ["a"]),
    ("the same on a scale of its own", (1, 5), [_scale("look", 1, own=(0, 100), in_pairs=True), _scale("quality", 1)],
     {"a": [100, 2], "b": [50, 4], "c": [25, 5]}, ["a"]),
    ("a pass and a fail with scores of their own", (1, 5), [_rule("local", 1, mandatory=False, passes=4, fails=2), _scale("quality", 1)],
     {"a": ["fail", 5], "b": ["pass", 4], "c": [None, 5]}, ["b"]),
    ("only a fail with a score of its own", (1, 5), [_rule("local", 1, own=(0, 10), fails=5), _scale("quality", 1)],
     {"a": ["fail", 5], "b": ["pass", 1]}, ["b"]),
    ("numbers by range, a limit included", (1, 5),
     [_number("users", 1, method="ranges", ranges=_ranges((10, 4), (100, 2), (None, 1))), _scale("quality", 1)],
     {"a": [0, 2], "b": [10, 2], "c": [10.000001, 2], "d": [100, 5], "e": [5000, 5], "f": [None, 5]}, ["d"]),
    ("numbers by range where more is better", (1, 5),
     [_number("range", 2, own=(0, 3), method="ranges", ranges=_ranges((10, 1), (20, 2), (None, 3)))], {"a": [-5], "b": [15], "c": [21]}, ["c"]),
    ("numbers in proportion where less is better", (1, 5),
     [_number("price", 3, method="proportion", lowest_at="200000", highest_at="50000"), _scale("quality", 2)],
     {"a": [50000, 2], "b": [125000, 4], "c": [30000, 1], "d": [999999, 5]}, ["a"]),
    ("numbers in proportion on a scale of its own", (1, 5),
     [_number("range", 1, own=(0, 10), method="proportion", lowest_at="0", highest_at="300"), _scale("quality", 1)],
     {"a": [100, 3], "b": [200.5, 3], "c": [-1, 5]}, ["b"]),
    ("numbers by their order", (1, 5), [_number("price", 1, method="order", best="lowest", top="3", middle="2", bottom="1"), _scale("quality", 1)],
     {"a": [100, 3], "b": [200, 5], "c": [300, 5], "d": [200, 1]}, ["b"]),
    ("equal best and worst numbers share their score", (1, 5), [_number("range", 1, method="order", best="highest", top="4", middle="2", bottom="1")],
     {"a": [9], "b": [9], "c": [5], "d": [1], "e": [1]}, ["a", "b"]),
    ("one number is the best", (1, 5), [_number("range", 1, method="order", best="highest", top="4", middle="2", bottom="1")],
     {"a": [9], "b": [None]}, ["a"]),
    ("an item that is ruled out holds the best number", (1, 5),
     [_rule("licence"), _number("price", 1, method="order", best="lowest", top="5", middle="3", bottom="1")],
     {"a": ["fail", 10], "b": ["pass", 20], "c": ["pass", 30]}, ["b"]),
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
    counted = counted_scores(list(items), criteria, cells, default_scale=scale)
    own = points(list(items), criteria, cells, default_scale=scale)
    scores = {
        r.key: {c.key: float(counted[(r.key, c.key)]) for c in criteria if c.key in shares} for r in results if r.state == "ranked"
    }
    first = [r.key for r in results if r.rank == 1][:1]
    return {
        "name": name, "scaleMin": scale_min, "scaleMax": scale_max,
        "criteria": [
            {"key": c.key, "type": c.type.value, "weight": None if c.weight is None else float(c.weight), "isMandatory": c.is_mandatory,
             "minimum": None if c.minimum is None else float(c.minimum), "scale": None if c.scale is None else list(c.scale),
             "inPairs": c.in_pairs, "passScore": None if c.pass_score is None else float(c.pass_score),
             "failScore": None if c.fail_score is None else float(c.fail_score),
             "numberScoring": None if c.number_scoring is None else c.number_scoring.model_dump(mode="json")}
            for c in criteria
        ],
        "items": [
            {"key": item, "values": dict(zip([c.key for c in criteria], values, strict=True))} for item, values in items.items()
        ],
        "recommended": recommended,
        "expected": {
            "points": {item: {c.key: round(float(own[(item, c.key)]), 6) for c in criteria if (item, c.key) in own} for item in items},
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
