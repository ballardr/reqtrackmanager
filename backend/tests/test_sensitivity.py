"""How far a criterion's weight can move before the result changes (`services.sensitivity`): a worked example, the direct
check of every threshold by recalculating beside it, and the cases shared with the browser. No database."""

from __future__ import annotations

import importlib.util
import json
import random
from pathlib import Path

import pytest

from app.services.sensitivity import CriterionSensitivity, sensitivity

ROOT = Path(__file__).resolve().parents[1]


def _totals(shares: dict[str, float], scores: dict[str, dict[str, float]], moved: str, share: float) -> dict[str, float]:
    """The totals with one criterion at `share` per cent and the rest in proportion."""
    rest = sum(value for key, value in shares.items() if key != moved)
    weights = {key: share if key == moved else value * (100 - share) / rest for key, value in shares.items()}
    return {item: sum(weights[key] * row[key] for key in shares) / 100 for item, row in scores.items()}


def _ahead(totals: dict[str, float], leading: set[str]) -> bool:
    return min(totals[i] for i in leading) >= max(value for i, value in totals.items() if i not in leading)


def test_a_worked_example():
    # At 25% cost a has 4.25 and b 1.75; they are level where 2t + 5(1 - t) = 4t + (1 - t), so at t = 2/3.
    [cost, quality] = sensitivity({"cost": 25, "quality": 75}, {"a": {"cost": 2, "quality": 5}, "b": {"cost": 4, "quality": 1}}, ["a"])
    assert cost == CriterionSensitivity("cost", 25, None, None, 66.666667, "b", 41.666667)
    assert quality == CriterionSensitivity("quality", 75, 33.333333, "b", None, None, -41.666667)


def test_nothing_alters_a_result_that_is_best_throughout():
    found = sensitivity({"x": 50, "y": 50}, {"a": {"x": 5, "y": 5}, "b": {"x": 4, "y": 5}}, ["a"])
    assert [s.change for s in found] == [None, None]


def test_a_set_that_is_not_ahead_or_not_ranked_has_no_lead_to_lose():
    scores = {"a": {"x": 5.0}, "b": {"x": 4.0}}
    assert sensitivity({"x": 100}, scores, ["b"]) is None
    assert sensitivity({"x": 100}, scores, ["c"]) is None
    assert sensitivity({"x": 100}, scores, []) is None


@pytest.mark.parametrize("seed", range(40))
def test_each_threshold_is_where_the_result_changes(seed):
    rng = random.Random(seed)
    keys = [f"c{n}" for n in range(rng.randint(2, 6))]
    raw = [rng.randint(1, 20) for _ in keys]
    shares = {key: 100 * value / sum(raw) for key, value in zip(keys, raw, strict=True)}
    scores = {f"o{n}": {key: float(rng.randint(1, 5)) for key in keys} for n in range(rng.randint(3, 25))}
    now = _totals(shares, scores, keys[0], shares[keys[0]])
    order = sorted(scores, key=lambda item: -now[item])
    leading = set(order[: rng.randint(1, len(order) - 1)])
    found = sensitivity(shares, scores, leading)
    assert found is not None
    for entry in found:
        for threshold, step, end in ((entry.lower, -0.001, 0.0), (entry.upper, 0.001, 100.0)):
            if threshold is None:
                assert _ahead({k: v + (1e-6 if k in leading else 0) for k, v in _totals(shares, scores, entry.criterion, end).items()}, leading)
                continue
            inner = (threshold + shares[entry.criterion]) / 2
            eased = {k: v + (1e-6 if k in leading else 0) for k, v in _totals(shares, scores, entry.criterion, inner).items()}
            assert _ahead(eased, leading)
            if 0 < threshold + step < 100:
                assert not _ahead(_totals(shares, scores, entry.criterion, threshold + step), leading)


def test_the_browser_cases_are_what_the_server_calculates():
    spec = importlib.util.spec_from_file_location("generate_assessment_cases", ROOT / "scripts" / "generate_assessment_cases.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.TARGET.read_text(encoding="utf-8") == module.render(), "Run python scripts/generate_assessment_cases.py."
    cases = {case["name"]: case["expected"] for case in json.loads(module.render())}
    assert {s["change"] for s in cases["no change alters the result"]["first"]} == {None}
    assert cases["a mandatory failure with the highest total"]["results"][0]["state"] == "ruled_out"
