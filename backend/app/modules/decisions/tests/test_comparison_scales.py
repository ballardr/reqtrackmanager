"""
Tests for the scale of a criterion and for what its values count as, through the HTTP API: a criterion on its own scale or on the
default one, the scores kept or converted when a scale changes, the difference to discuss on each scale, numbers and results that
become scores, and the same settings in a template, an enforced criterion, a copy and a version.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import statements
from app.modules.decisions.tests.test_comparison_enforced import TYPE_NAME, Enforced

TEN = {"scale_min": 1, "scale_max": 10}
FOLLOWS = {"scale_min": None, "scale_max": None}
RANGES = {"method": "ranges", "ranges": [{"up_to": 10, "score": 4}, {"up_to": 100, "score": 2}, {"score": 1}]}
LOWEST_BEST = {"method": "order", "best": "lowest", "top": 3, "middle": 2, "bottom": 1}
PRICE: dict[str, Any] = {"criterion_type": "number", "unit": "EUR", "is_weighted": True}
#: What a criterion says about scales and scores.
COUNTING = ("scale_min", "scale_max", "pass_score", "fail_score", "number_scoring")


@pytest.fixture
def world(client, admin_token) -> Enforced:
    return Enforced(client, admin_token, f"Scales {uuid.uuid4().hex[:8]}")


def _number(value: float) -> dict[str, Any]:
    return {"number_value": value}


def _values(world: Enforced, record: str) -> list[list[Any]]:
    return world.read(record, "/scores")["values"]


def _two_scales(world: Enforced) -> tuple[str, dict[str, str], dict[str, str]]:
    """A comparison of three options on the default scale of 1 to 5 under Cost and on 1 to 10 under Quality."""
    record = world.create()["id"]
    criteria = {"Cost": world.criterion(record, "Cost"), "Quality": world.criterion(record, "Quality", **TEN)}
    options = {name: world.option(record, name) for name in ("North", "East", "South")}
    world.ok(world.score(record, {
        (options["North"], criteria["Cost"]): 3, (options["North"], criteria["Quality"]): 10, (options["East"], criteria["Cost"]): 5,
        (options["East"], criteria["Quality"]): 5.5, (options["South"], criteria["Cost"]): 2, (options["South"], criteria["Quality"]): 1,
    }))
    return record, options, criteria


# --- two scales in one comparison -------------------------------------------------------------------------------------


def test_equal_places_on_two_scales_add_the_same(world):
    record, options, criteria = _two_scales(world)
    assert world.results(record) == {"North": ("ranked", 4.0, 1), "East": ("ranked", 4.0, 1), "South": ("ranked", 1.5, 3)}
    assert world.shares(record) == {"Cost": 50.0, "Quality": 50.0}, "a longer scale adds no importance"
    refused = world.score(record, {(options["North"], criteria["Cost"]): 6})
    assert refused.status_code == 422 and "from 1 to 5" in refused.text
    refused = world.score(record, {(options["North"], criteria["Quality"]): 0})
    assert refused.status_code == 422 and "from 1 to 10" in refused.text


def test_a_minimum_is_stated_on_the_scale_of_its_criterion(world):
    record, _, criteria = _two_scales(world)
    refused = world.change(record, criteria["Cost"], is_mandatory=True, minimum_score=6)
    assert refused.status_code == 422 and "from 1 to 5" in refused.text
    world.ok(world.change(record, criteria["Quality"], is_mandatory=True, minimum_score=5.5))
    world.ok(world.change(record, criteria["Cost"], is_mandatory=True, minimum_score=5))
    assert {name: state for name, (state, _, _) in world.results(record).items()} == {
        "North": "ruled_out", "East": "ranked", "South": "ruled_out",
    }


def test_sensitivity_rests_on_the_scores_as_they_count(world):
    record, options, criteria = _two_scales(world)
    world.ok(world.score(record, {(options["North"], criteria["Cost"]): 4}))
    [cost, _] = world.ranking(record)["first_ranked"]
    # North counts 4 and 5, East 5 and 3: level where the share of Cost is two thirds.
    assert round(cost["upper"], 3) == 66.667 and cost["upper_option_id"] == options["East"]


def test_scores_from_pairs_change_how_they_are_written_and_not_the_result(world):
    record = world.create()["id"]
    look, cost = world.criterion(record, "Look", score_method="pairwise"), world.criterion(record, "Cost")
    a, b = world.option(record, "A"), world.option(record, "B")
    world.ok(world.score(record, {(a, cost): 2, (b, cost): 4}))
    world.ok(world.judge(record, f"/criteria/{look}/judgements", (a, b, 2)))
    before = world.results(record)
    assert before["B"][1] == 3.25
    world.ok(world.change(record, look, scale_min=0, scale_max=100))
    assert world.results(record) == before and [row[0] for row in _values(world, record)] == [100.0, 50.0]
    assert sorted(world.read(record, f"/criteria/{look}/judgements")["shares"].values()) == [50.0, 100.0]


# --- a scale that changes ---------------------------------------------------------------------------------------------


def test_a_person_decides_whether_scores_are_kept_or_converted(world):
    record, options, criteria = _two_scales(world)
    asked = world.change(record, criteria["Cost"], **TEN)
    assert asked.status_code == 409
    assert (asked.json()["detail"]["confirm_with"], asked.json()["detail"]["choices"]) == ("existing_scores", ["keep", "convert"])
    assert [row[0] for row in _values(world, record)] == [3, 5, 2], "asking changes nothing"

    before = world.results(record)
    world.ok(world.change(record, criteria["Cost"], **TEN, existing_scores="convert"))
    assert [row[0] for row in _values(world, record)] == [5.5, 10, 3.25] and world.results(record) == before
    event = world.events(record)[-1]
    assert event.detail["existing_scores"] == "convert"
    assert (event.detail["before"]["scale_max"], event.detail["after"]["scale_max"]) == (None, 10)

    refused = world.change(record, criteria["Cost"], **FOLLOWS, existing_scores="keep")
    assert refused.status_code == 422 and "East under Cost (10)" in refused.text and "South" not in refused.text
    world.ok(world.change(record, criteria["Cost"], **FOLLOWS, existing_scores="convert"))
    assert [row[0] for row in _values(world, record)] == [3, 5, 2] and world.results(record) == before

    kept = world.ok(world.change(record, criteria["Cost"], **TEN, existing_scores="keep"))
    assert any("another place" in notice for notice in kept["notices"])
    assert [row[0] for row in _values(world, record)] == [3, 5, 2] and world.results(record)["East"] == ("ranked", 2.8889, 2)
    assert world.ranking(record)["weights_changed_at"]


def test_a_change_of_scale_without_scores_asks_nothing(world):
    record = world.create()["id"]
    world.option(record, "North")
    cost = world.criterion(record, "Cost")
    world.ok(world.change(record, cost, **TEN))
    world.ok(world.scoring(record, scale_min=0, scale_max=3))
    assert "existing_scores" not in world.events(record)[-1].detail


def test_naming_the_scale_a_criterion_follows_already_asks_nothing(world):
    record, _, criteria = _two_scales(world)
    world.ok(world.change(record, criteria["Cost"], scale_min=1, scale_max=5))
    world.ok(world.scoring(record, scale_min=0, scale_max=100))
    assert [row[0] for row in _values(world, record)] == [3, 5, 2], "it has its own scale and no longer follows the default one"
    assert world.results(record)["North"][1] == 75.0


def test_a_new_default_scale_reaches_only_what_follows_it(world):
    record, options, criteria = _two_scales(world)
    world.ok(world.change(record, criteria["Cost"], is_mandatory=True, minimum_score=2))
    local = world.criterion(record, "Local", criterion_type="pass_fail", is_mandatory=False, is_weighted=True, pass_score=4, fail_score=2)
    price = world.criterion(record, "Price", **PRICE, number_scoring=LOWEST_BEST)
    world.ok(world.score(record, {
        **{(o, local): "pass" for o in options.values()}, **{(o, price): _number(n) for n, o in enumerate(options.values())},
    }))
    before = {name: (state, rank) for name, (state, _, rank) in world.results(record).items()}
    assert world.scoring(record, scale_max=9).status_code == 409
    changed = world.ok(world.scoring(record, scale_max=9, existing_scores="convert"))
    assert any('"Cost" is now 3' in notice for notice in changed["notices"])
    assert [row[:2] for row in _values(world, record)] == [[5, 10], [9, 5.5], [3, 1]]
    rows = world.rows(record)
    assert (float(rows["Cost"]["minimum_score"]), float(rows["Local"]["pass_score"]), float(rows["Local"]["fail_score"])) == (3, 7, 3)
    assert rows["Price"]["number_scoring"] | {"ranges": None, "lowest_at": None, "highest_at": None} == {
        "method": "order", "best": "lowest", "top": "5", "middle": "3", "bottom": "1", "ranges": None, "lowest_at": None, "highest_at": None,
    }
    assert {name: (state, rank) for name, (state, _, rank) in world.results(record).items()} == before
    refused = world.scoring(record, scale_max=6, existing_scores="keep")
    assert refused.status_code == 422 and "East under Cost (9)" in refused.text


def test_settings_that_name_a_score_are_asked_about_without_any_score(world):
    record = world.create()["id"]
    world.criterion(record, "Cost", is_mandatory=True, minimum_score=4)
    assert world.scoring(record, **TEN).status_code == 409
    refused = world.scoring(record, scale_max=3, existing_scores="keep")
    assert refused.status_code == 422 and "Cost" in refused.text
    world.ok(world.scoring(record, **TEN, existing_scores="convert"))
    assert float(world.rows(record)["Cost"]["minimum_score"]) == 7.75


# --- independent scoring ----------------------------------------------------------------------------------------------


def test_the_difference_to_discuss_is_the_same_part_of_every_scale(world):
    people = [world.person("first"), world.person("second")]
    record, [option], _, evaluators = world.panel(*people, options=1, criteria=0)
    default, ten, short = world.criterion(record, "Default"), world.criterion(record, "Ten", **TEN), world.criterion(
        record, "Short", scale_min=0, scale_max=2,
    )
    # A difference of 2 on 1 to 5 is half of it: 4.5 on 1 to 10 and 1 on 0 to 2.
    for evaluator, (_, token), scores in zip(evaluators, people, ((1, 1, 0), (3, 5.499, 1)), strict=True):
        world.ok(world.give(record, evaluator, token, dict(zip(((option, c) for c in (default, ten, short)), scores, strict=True))))
        world.ok(world.submit(record, evaluator, token))
    world.ok(world.open(record))
    cells = world.cells(record)
    assert [cells[option, c]["is_marked"] for c in (default, ten, short)] == [True, False, True]
    assert (cells[option, ten]["scale_min"], cells[option, ten]["scale_max"], cells[option, default]["scale_max"]) == (1, 10, 5)
    assert "rationale" in world.agree(record, {(option, short): 1}).text
    world.ok(world.agree(record, {(option, ten): 2}))
    world.ok(world.change(record, short, scale_min=0, scale_max=4, existing_scores="convert"))
    assert (float(world.cells(record)[option, short]["lowest"]), float(world.cells(record)[option, short]["highest"])) == (0, 2)


def test_a_scale_changed_while_sealed_discloses_no_score(world):
    person = world.person("first")
    record, options, criteria, [evaluator] = world.panel(person)

    def answers() -> list[tuple[int, str]]:
        found = [world.change(record, criteria[0], scale_min=1, scale_max=4, **extra) for extra in ({}, {"existing_scores": "keep"})]
        return [(r.status_code, r.text) for r in found]

    before = answers()
    world.ok(world.give(record, evaluator, person[1], {(o, c): 5 for o in options for c in criteria}))
    assert answers() == before and [code for code, _ in before] == [409, 422] and "may have been given" in before[0][1]
    world.ok(world.change(record, criteria[0], scale_min=1, scale_max=4, existing_scores="convert"))
    assert "5" not in str(world.events(record)[-1].detail)
    page = world.read(record, f"/evaluators/{evaluator}/scores", token=person[1])
    assert [[float(c["score"]) for c in row["cells"]] for row in page["items"]] == [[4, 5], [4, 5]]


def test_a_weighted_number_is_owed_by_every_evaluator(world):
    person = world.person("first")
    record, options, _, [evaluator] = world.panel(person, criteria=0)
    price = world.criterion(record, "Price", **PRICE, number_scoring=LOWEST_BEST, given_by_evaluators=True)
    assert world.submit(record, evaluator, person[1]).status_code == 422
    world.ok(world.give(record, evaluator, person[1], {(o, price): _number(n) for n, o in enumerate(options)}))
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(world.open(record))
    assert world.results(record) == {"Option 0": ("ranked", 3.0, 1), "Option 1": ("ranked", 1.0, 2)}


# --- numbers and results as scores ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("settings", "expected"), [
    ({"number_scoring": RANGES}, [4, 4, 2, 1]),
    ({"number_scoring": {"method": "proportion", "lowest_at": 110, "highest_at": 10}}, [5, 5, 4.6, 1]),
    ({"number_scoring": LOWEST_BEST}, [3, 2, 2, 1]),
    ({"number_scoring": {**LOWEST_BEST, "best": "highest", "top": 4}}, [1, 2, 2, 4]),
    ({"number_scoring": {"method": "proportion", "lowest_at": 110, "highest_at": 10}, "scale_min": 0, "scale_max": 100}, [5, 5, 4.6, 1]),
])
def test_a_number_counts_by_range_in_proportion_or_by_its_order(world, settings, expected):
    record = world.create()["id"]
    price = world.criterion(record, "Price", **PRICE, **settings)
    options = [world.option(record, name) for name in "ABCD"]
    world.ok(world.score(record, {(o, price): _number(n) for o, n in zip(options, (-5, 10, 20, 500), strict=True)}))
    assert [total for _, (_, total, _) in sorted(world.results(record).items())] == expected
    shown = [float(o["cells"][0]["points"]) for o in world.read(record, "/options")["items"]]
    assert shown == (expected if "scale_min" not in settings else [100, 100, 90, 0])


def test_an_option_that_is_ruled_out_still_holds_the_best_number(world):
    record = world.create()["id"]
    rule, price = world.criterion(record, "Certified", criterion_type="pass_fail"), world.criterion(
        record, "Price", **PRICE, number_scoring=LOWEST_BEST,
    )
    options = [world.option(record, name) for name in "ABC"]
    world.ok(world.score(record, {
        (options[0], rule): "fail", (options[1], rule): "pass", (options[2], rule): "pass",
        **{(o, price): _number(n) for n, o in enumerate(options)},
    }))
    assert world.results(record) == {"A": ("ruled_out", 3.0, None), "B": ("ranked", 2.0, 1), "C": ("ranked", 1.0, 2)}
    assert world.read(record, "/ranking")["ruled_out_extremes"] == {price: [options[0]]}
    # An option that is not ruled out has the same number, so the best number is not the other one's alone.
    world.ok(world.score(record, {(options[1], price): _number(0)}))
    assert world.read(record, "/ranking")["ruled_out_extremes"] == {}


def test_a_number_without_a_weight_stays_information(world):
    record, options, criteria = _two_scales(world)
    price = world.criterion(record, "Price", criterion_type="number")
    before = world.results(record)
    world.ok(world.score(record, {(options["North"], price): _number(7)}))
    assert world.results(record) == before and world.shares(record)["Price"] is None
    world.ok(world.change(record, price, is_weighted=True, number_scoring=RANGES))
    assert world.results(record)["North"] == ("ranked", 4.0, 1) and world.results(record)["East"][0] == "incomplete"
    assert world.ranking(record)["weights_changed_at"]
    assert world.change(record, price, is_weighted=False).status_code == 422, "nothing would turn into a score"
    world.ok(world.change(record, price, is_weighted=False, number_scoring=None))
    assert world.results(record) == before


def test_what_a_pass_and_a_fail_count_as_can_be_set(world):
    record = world.create()["id"]
    local = world.criterion(record, "Local", criterion_type="pass_fail", is_mandatory=False, is_weighted=True)
    a, b = world.option(record, "A"), world.option(record, "B")
    world.ok(world.score(record, {(a, local): "pass", (b, local): "fail"}))
    assert [total for _, total, _ in world.results(record).values()] == [5, 1]
    world.ok(world.change(record, local, pass_score=4, fail_score=2))
    assert [total for _, total, _ in world.results(record).values()] == [4, 2]
    event = world.events(record)[-1]
    assert event.detail["after"] == {"fail_score": "2", "pass_score": "4"} and world.ranking(record)["weights_changed_at"]
    assert world.change(record, local, pass_score=2).status_code == 422


def test_how_an_ai_client_scores_a_number_is_proposed(world):
    record = world.create()["id"]
    price = world.criterion(record, "Price", **PRICE, number_scoring=LOWEST_BEST, weight=3)
    now = world.rows(record)["Price"]
    body = {key: now[key] for key in ("label", "criterion_type", "is_mandatory", "is_weighted", "unit")}
    changed = {**body, "number_scoring": {**LOWEST_BEST, "top": 5}, "importance_rationale": "More spread"}
    assert world.ai("PUT", record, f"/criteria/{price}", changed).status_code == 409, "a person has judged it"
    made = world.ok(world.ai("POST", record, "/criteria", {
        "label": "Duration", **PRICE, "unit": "weeks", "number_scoring": RANGES, "importance_rationale": "Short is better",
    }))
    [proposal] = world.read(record, "/proposals")["items"]
    assert proposal["criterion_id"] == made["criterion_id"] and proposal["number_scoring"]["method"] == "ranges"


# --- templates, enforced criteria, copies and versions ----------------------------------------------------------------


def _counting(world: Enforced, record: str) -> dict[str, tuple[Any, ...]]:
    return {name: tuple(row[key] for key in COUNTING) for name, row in world.rows(record).items()}


def test_a_template_a_copy_and_a_version_keep_scales_and_scoring(world):
    world.org_type(template={"criteria": [
        {"label": "Quality", **TEN}, {"label": "Price", **PRICE, "number_scoring": RANGES, "weight": "2"},
        {"label": "Local", "criterion_type": "pass_fail", "is_weighted": True, "is_mandatory": False, "pass_score": "4"},
    ]})
    record = world.start()["id"]
    expected = _counting(world, record)
    assert expected["Quality"][:2] == (1, 10) and expected["Price"][4]["ranges"][0] == {"up_to": "10", "score": "4"}
    assert float(expected["Local"][2]) == 4 and expected["Local"][3] is None
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))
    assert _counting(world, world.ok(world.client.get(world.url(), headers=world.headers))[-1]["id"]) == expected

    options = [world.option(record, name) for name in "AB"]
    ids = [row["id"] for row in world.rows(record).values()]
    values: tuple[Any, ...] = (7, _number(50), "pass")
    world.ok(world.score(record, {(o, c): value for o in options for c, value in zip(ids, values, strict=True)}))
    world.ok(world.move(record, "start"))
    world.ok(world.move(record, "conclude"))
    version = world.read(record, "/versions/1")
    assert {c["label"]: tuple(c[key] for key in COUNTING) for c in version["criteria"]["items"]} == expected
    kept = world.read(record, "/versions/1/options")["items"][0]["cells"]
    assert [None if c["points"] is None else float(c["points"]) for c in kept] == [None, 2, None]


def test_an_enforced_scale_is_fixed_and_applied(world):
    rule = {"label": "Security", "is_mandatory": True, "minimum_score": "6", "is_enforced": True, **TEN}
    type_id = world.rule({"label": "Price"}, {"label": "Open", "is_enforced": True})
    record = world.begun()
    option, opened = world.option(record, "North"), world.rows(record)["Open"]["id"]
    refused = world.change(record, opened, **TEN)
    assert refused.status_code == 409 and "scale cannot be changed" in refused.text, "that it follows the default scale is fixed too"
    world.ok(world.change(record, world.rows(record)["Price"]["id"], label="Security", is_mandatory=True, minimum_score=3))
    security = world.rows(record)["Security"]["id"]
    world.ok(world.score(record, {(option, security): 3}))

    world.ok(world.set_org(type_id, {"criteria": [rule, {"label": "Open", "is_enforced": True}]}))
    [gap] = world.read(record, "/criteria")["enforced_gaps"]
    assert gap["text"] == '"Security" has to be Scale, mandatory, at least 6, from 1 to 10.'
    asked = world.apply(record)
    assert asked.status_code == 409 and asked.json()["detail"]["confirm_with"] == "existing_scores"
    world.ok(world.apply(record, existing_scores="convert"))
    assert world.gaps(record) == [] and _values(world, record)[0][0] == 5.5
    world.ok(world.scoring(record, scale_min=0, scale_max=100))
    assert world.gaps(record) == [] and float(world.rows(record)["Security"]["minimum_score"]) == 6, "its own scale needs no conversion"


def test_how_an_enforced_number_or_result_counts_stays_open(world):
    world.rule(
        {"label": "Price", **PRICE, "number_scoring": RANGES, "is_enforced": True},
        {"label": "Local", "criterion_type": "pass_fail", "is_weighted": True, "is_enforced": True},
    )
    record = world.begun()
    rows = world.rows(record)
    world.ok(world.change(record, rows["Price"]["id"], number_scoring=LOWEST_BEST, scale_min=0, scale_max=3))
    world.ok(world.change(record, rows["Local"]["id"], pass_score=4))
    assert world.gaps(record) == []


def test_a_project_with_another_default_scale_keeps_the_place_of_what_the_organisation_enforces(world):
    type_id = world.rule(
        {"label": "Price", **PRICE, "number_scoring": LOWEST_BEST, "is_enforced": True}, {"label": "Own", "is_enforced": True, **TEN},
    )
    world.ok(world.set_project(type_id, {"scale_min": 1, "scale_max": 9, "criteria": [{"label": "own", "scale_min": 0, "scale_max": 3}]}))
    own, price = world.entry(TYPE_NAME)["template"]["criteria"]
    assert (own["scale_min"], own["scale_max"]) == (1, 10)
    assert [price["number_scoring"][key] for key in ("top", "middle", "bottom")] == ["5", "3", "1"]


# --- cost -------------------------------------------------------------------------------------------------------------


def test_converting_does_not_run_a_statement_for_each_score(world):
    counts = []
    for size in (2, 12):
        record = world.create()["id"]
        cost = world.criterion(record, "Cost")
        options = [world.option(record, f"Option {n}") for n in range(size)]
        world.ok(world.score(record, {(o, cost): 3 for o in options}))
        with statements() as seen:
            world.ok(world.change(record, cost, **TEN, existing_scores="convert"))
        counts.append(len(seen))
    assert counts[0] == counts[1]
