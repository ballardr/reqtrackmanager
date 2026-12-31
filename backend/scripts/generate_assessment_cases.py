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

from app.models.assessment import CriterionKind, MandatoryResult  # noqa: E402
from app.services.assessment import CellInput, CriterionInput, rank_items, weight_shares  # noqa: E402
from app.services.sensitivity import CriterionSensitivity, sensitivity  # noqa: E402

TARGET = ROOT.parent / "frontend" / "src" / "utils" / "assessmentCases.json"

Value = float | str | None

#: (name, highest score, criteria as (key, weight or None for mandatory), scores by item in criteria order, recommended)
CASES: list[tuple[str, int, list[tuple[str, float | None]], dict[str, list[Value]], list[str]]] = [
    ("a close lead", 5, [("cost", 50), ("quality", 30), ("speed", 20)], {"a": [4, 3, 5], "b": [3, 5, 3], "c": [2, 2, 2]}, ["a"]),
    ("no change alters the result", 5, [("cost", 1), ("quality", 1)], {"a": [5, 5], "b": [4, 4], "c": [1, 5]}, ["a"]),
    ("only an increase alters it", 5, [("cost", 1), ("quality", 3)], {"a": [2, 5], "b": [4, 1]}, ["a"]),
    ("a shared first place", 5, [("cost", 1), ("quality", 1)], {"a": [4, 2], "b": [2, 4], "c": [1, 1]}, ["a", "b"]),
    ("two recommended", 5, [("cost", 2), ("quality", 1), ("speed", 1)],
     {"a": [5, 3, 4], "b": [4, 5, 3], "c": [3, 5, 5], "d": [1, 2, 2]}, ["a", "b"]),
    ("recommended behind the leader", 5, [("cost", 2), ("quality", 1)], {"a": [5, 3], "b": [4, 3]}, ["b"]),
    ("a mandatory failure with the highest total", 5, [("licence", None), ("cost", 1), ("quality", 1)],
     {"a": ["fail", 5, 5], "b": ["pass", 4, 3], "c": ["pass", 3, 4]}, ["b"]),
    ("missing scores", 5, [("licence", None), ("cost", 2), ("quality", 1)],
     {"a": ["pass", 5, None], "b": ["not_assessed", 4, 3], "c": ["pass", 3, 4], "d": ["pass", 2, 5]}, ["a"]),
    ("only mandatory criteria", 5, [("licence", None), ("safety", None)], {"a": ["pass", "pass"], "b": ["pass", "fail"]}, []),
    ("one criterion carries all the weight", 5, [("cost", 1), ("quality", 0)], {"a": [4, 1], "b": [3, 5]}, ["a"]),
    ("a wide scale and fractional scores", 100, [("cost", 12.5), ("quality", 37.5), ("speed", 50)],
     {"a": [80.5, 61.25, 70], "b": [55, 74.5, 68.125], "c": [99, 10, 77.7], "d": [60, 60, 60]}, ["a", "b"]),
    ("one item", 5, [("cost", 1), ("quality", 1)], {"a": [3, 3]}, ["a"]),
    ("no items", 5, [("cost", 1)], {}, []),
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


def _case(name: str, scale_max: int, criteria: list[tuple[str, float | None]], items: dict[str, list[Value]], recommended: list[str]) -> dict:
    """One case with its calculated result."""
    inputs = [
        CriterionInput(key, CriterionKind.MANDATORY) if weight is None
        else CriterionInput(key, CriterionKind.WEIGHTED, Decimal(str(weight)))
        for key, weight in criteria
    ]
    cells = {}
    for item, values in items.items():
        for (key, _), value in zip(criteria, values, strict=True):
            if value is not None:
                cells[(item, key)] = CellInput(result=MandatoryResult(value)) if isinstance(value, str) else CellInput(score=Decimal(str(value)))
    results = rank_items(list(items), inputs, cells, scale_max=scale_max)
    shares = {key: float(share) for key, share in weight_shares({c.key: c.weight for c in inputs if c.kind is CriterionKind.WEIGHTED}).items()}
    scores = {r.key: {key: float(cells[(r.key, key)].score or 0) for key in shares} for r in results if r.state == "ranked"}
    first = [r.key for r in results if r.rank == 1][:1]
    return {
        "name": name, "scaleMax": scale_max,
        "criteria": [{"key": c.key, "kind": c.kind.value, "weight": float(c.weight)} for c in inputs],
        "items": [{"key": item, "values": dict(zip([key for key, _ in criteria], values, strict=True))} for item, values in items.items()],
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
