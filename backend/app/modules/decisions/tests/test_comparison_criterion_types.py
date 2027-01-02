"""
Tests for the types of evaluation criterion through the HTTP API: what each holds and takes, what makes one mandatory and what rules
an option out, what a change of a criterion does to the values it has, and who gives and reads a text or number while evaluators'
scores are sealed.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.modules.decisions.tests.comparison_helpers import RULE, SCALE
from app.modules.decisions.tests.test_comparison_evaluators import Panel

TEXT: dict[str, Any] = {"criterion_type": "text"}
NUMBER: dict[str, Any] = {"criterion_type": "number", "unit": "EUR per year"}


@pytest.fixture
def world(client, admin_token) -> Panel:
    return Panel(client, admin_token, f"Types {uuid.uuid4().hex[:8]}")


def _text(value: str | None) -> dict[str, Any]:
    return {"text_value": value}


def _number(value: float | None) -> dict[str, Any]:
    return {"number_value": value}


def _cell(world: Panel, record: str, option: str, criterion: str, *, token: str | None = None) -> dict[str, Any]:
    """A cell as the matrix shows it, empty when there is none."""
    found = next(o for o in world.read(record, "/options", token=token)["items"] if o["id"] == option)
    return next((c for c in found["cells"] if c["criterion_id"] == criterion), {})


# --- what each type holds ---------------------------------------------------------------------------------------------


def test_every_type_stores_its_own_value_and_no_other(world):
    record = world.create()["id"]
    option = world.option(record, "North")
    criteria = {
        "score": world.criterion(record, "Fit"), "result": world.criterion(record, "Certified", criterion_type="pass_fail"),
        "text_value": world.criterion(record, "Remarks", **TEXT), "number_value": world.criterion(record, "Price", **NUMBER),
    }
    values: dict[str, Any] = {"score": 4, "result": "pass", "text_value": "Ready in **May**.", "number_value": -1250.5}
    for field, criterion in criteria.items():
        for other, value in values.items():
            if other != field:
                assert world.score(record, {(option, criterion): {other: value}}).status_code == 422, (field, other)
    world.ok(world.score(record, {(option, criteria[field]): {field: value} for field, value in values.items()}))
    for field, criterion in criteria.items():
        cell = _cell(world, record, option, criterion)
        held = {key: cell[key] for key in values if cell[key] is not None}
        assert list(held) == [field] and str(held[field]).startswith(str(values[field])), field
    assert world.read(record, "/scores")["values"] == [[4.0, "pass", "given", -1250.5]]
    assert world.results(record) == {"North": ("ranked", 4.0, 1)}
    event = world.events(record)[-1]
    assert "May" not in str(event.detail) and "-1250.5" in str(event.detail)


def test_a_cleared_text_or_number_leaves_no_value(world):
    record = world.create()["id"]
    option = world.option(record, "North")
    remarks = world.criterion(record, "Remarks", is_mandatory=True, **TEXT)
    price = world.criterion(record, "Price", is_mandatory=True, **NUMBER)
    world.ok(world.score(record, {(option, remarks): _text("Good"), (option, price): _number(0)}))
    assert world.results(record) == {"North": ("passed", None, None)}
    world.ok(world.score(record, {(option, remarks): _text("  "), (option, price): _number(None)}))
    [found] = world.ranking(record)["options"]
    assert found["state"] == "incomplete" and found["missing_criterion_ids"] == [remarks, price] and not found["failed_criterion_ids"]


def test_a_new_criterion_takes_the_settings_usual_for_its_type(world):
    record = world.create()["id"]
    for criterion_type in ("scale", "pass_fail", "text", "number"):
        world.criterion(record, criterion_type, criterion_type=criterion_type)
    assert [(c["label"], c["is_mandatory"], c["is_weighted"], c["share"]) for c in world.read(record, "/criteria")["items"]] == [
        ("scale", False, True, 100), ("pass_fail", True, False, None), ("text", False, False, None), ("number", False, False, None),
    ]


@pytest.mark.parametrize(("values", "said"), [
    ({"is_mandatory": True}, "minimum score"), ({"is_mandatory": True, "minimum_score": 6}, "from 1 to 5"), ({"minimum_score": 3}, "mandatory"),
    ({**TEXT, "is_weighted": True}, "for information"),
    ({**NUMBER, "is_weighted": True}, "turns the number into a score"),
    ({**TEXT, "score_method": "pairwise"}, "in pairs"), ({**TEXT, "unit": "EUR"}, "unit"),
    ({"given_by_evaluators": True}, "Text or Number"), ({"criterion_type": "pass_fail", "minimum_score": 3}, "mandatory Scale"),
    ({**NUMBER, "weight": 3}, "weight"),
])
def test_settings_that_contradict_each_other_are_refused_with_the_reason(world, values, said):
    record = world.create()["id"]
    refused = world.call("POST", record, "/criteria", {"label": "New", **values})
    assert refused.status_code == 422 and said in refused.text
    assert world.read(record, "/criteria")["items"] == []


# --- mandatory, minimum and weight ------------------------------------------------------------------------------------


def test_a_minimum_rules_out_only_what_is_below_it(world):
    record = world.create()["id"]
    cost = world.criterion(record, "Cost", is_mandatory=True, minimum_score=3)
    options = {name: world.option(record, name) for name in ("Below", "At", "Above", "Open")}
    world.ok(world.score(record, {(options["Below"], cost): 2.999, (options["At"], cost): 3, (options["Above"], cost): 3.001}))
    assert world.results(record) == {
        "Below": ("ruled_out", 2.999, None), "At": ("ranked", 3.0, 2), "Above": ("ranked", 3.001, 1), "Open": ("incomplete", None, None),
    }
    found = {o["label"]: o for o in world.ranking(record)["options"]}
    assert found["Below"]["failed_criterion_ids"] == [cost] and found["Open"]["missing_criterion_ids"] == [cost]


def test_a_weight_on_a_mandatory_pass_or_fail_leaves_the_order_as_it_is(world):
    record = world.create()["id"]
    rule, cost = world.criterion(record, "Certified", criterion_type="pass_fail"), world.criterion(record, "Cost")
    options = {name: world.option(record, name) for name in ("North", "East", "South")}
    world.ok(world.score(record, {
        (options["North"], rule): "pass", (options["East"], rule): "pass", (options["South"], rule): "fail",
        (options["North"], cost): 3, (options["East"], cost): 4, (options["South"], cost): 5,
    }))
    before = {name: (state, rank) for name, (state, _, rank) in world.results(record).items()}
    world.ok(world.change(record, rule, is_weighted=True))
    after = world.results(record)
    assert {name: (state, rank) for name, (state, _, rank) in after.items()} == before == {
        "North": ("ranked", 2), "East": ("ranked", 1), "South": ("ruled_out", None),
    }
    assert after["North"][1] == 4 and world.shares(record) == {"Certified": 50.0, "Cost": 50.0}


def test_a_minimum_follows_the_scale_and_is_relative_for_options_compared_in_pairs(world):
    record = world.create()["id"]
    cost = world.criterion(record, "Cost", is_mandatory=True, minimum_score=4)
    assert world.scoring(record, scale_max=3).status_code == 409
    refused = world.scoring(record, scale_max=3, existing_scores="keep")
    assert refused.status_code == 422 and "Cost" in refused.text
    added = world.ok(world.call("POST", record, "/criteria", {
        "label": "Look", "score_method": "pairwise", "is_mandatory": True, "minimum_score": 2,
    }))
    assert any("relative to the best option" in notice for notice in added["notices"])
    look = added["criterion_id"]
    a, b = world.option(record, "A"), world.option(record, "B")
    world.ok(world.score(record, {(a, cost): 5, (b, cost): 4}))
    world.ok(world.judge(record, f"/criteria/{look}/judgements", (a, b, 2)))
    assert world.results(record)["B"][0] == "ranked"
    world.ok(world.judge(record, f"/criteria/{look}/judgements", (a, b, 5)))
    assert world.results(record) == {"A": ("ranked", 5.0, 1), "B": ("ruled_out", 2.5, None)}


def test_a_changed_rule_keeps_the_values_and_is_audited_with_what_it_was(world):
    record = world.create()["id"]
    cost, remarks = world.criterion(record, "Cost"), world.criterion(record, "Remarks", **TEXT)
    option = world.option(record, "North")
    world.ok(world.score(record, {(option, cost): 2, (option, remarks): _text("Good")}))
    world.ok(world.change(record, remarks, is_mandatory=True))
    world.ok(world.change(record, cost, is_mandatory=True, minimum_score=3))
    event = world.events(record)[-1]
    assert event.action == "criterion_updated"
    assert (event.detail["before"]["is_mandatory"], event.detail["after"]["is_mandatory"]) == (False, True)
    assert "3" in str(event.detail["after"]["minimum_score"]) and "scores_deleted" not in event.detail
    assert world.results(record)["North"] == ("ruled_out", 2.0, None) and world.ranking(record)["weights_changed_at"]


def test_a_new_type_deletes_the_values_only_when_asked_to(world):
    record = world.create()["id"]
    remarks, option = world.criterion(record, "Remarks", **TEXT), world.option(record, "North")
    world.ok(world.change(record, remarks, criterion_type="number"))
    world.ok(world.score(record, {(option, remarks): _number(7)}))
    refused = world.change(record, remarks, **SCALE)
    assert refused.status_code == 409 and refused.json()["detail"]["confirm_with"] == "discard_scores" and "1 value" in refused.text
    world.ok(world.change(record, remarks, unit="months"))
    assert float(_cell(world, record, option, remarks)["number_value"]) == 7
    world.ok(world.change(record, remarks, **RULE, unit=None, discard_scores=True))
    assert world.read(record, "/scores")["values"] == [[None]]


# --- who gives a text or number ---------------------------------------------------------------------------------------


def _independent(world: Panel) -> tuple[str, list[str], dict[str, str], list[str], list[tuple[str, str]], tuple[str, str]]:
    """Two evaluators of a score, a text and number each of them gives, and a text entered once; with the people and a moderator."""
    people = [world.person("first"), world.person("second")]
    record, options, _, evaluators = world.panel(*people, criteria=0)
    criteria = {
        "fit": world.criterion(record, "Fit"), "view": world.criterion(record, "View", given_by_evaluators=True, **TEXT),
        "price": world.criterion(record, "Price", given_by_evaluators=True, is_mandatory=True, **NUMBER),
        "address": world.criterion(record, "Address", **TEXT),
    }
    moderator = world.person("moderator")
    world.ok(world.edit(record, moderator={"type": "user", "id": moderator[0]}))
    return record, options, criteria, evaluators, people, moderator


def test_what_is_entered_once_stays_open_while_scores_are_sealed(world):
    record, options, criteria, evaluators, people, moderator = _independent(world)
    fact = {(options[0], criteria["address"]): _text("Pier **4**")}
    world.ok(world.score(record, fact))
    for name, value in (("fit", 3), ("view", _text("Good")), ("price", _number(3))):
        assert world.score(record, {(options[0], criteria[name]): value}).status_code == 409, name
    assert world.score(record, fact, token=moderator[1]).status_code == 403
    assert world.give(record, evaluators[0], people[0][1], fact).status_code in (403, 404, 422)
    world.ok(world.give(record, evaluators[0], people[0][1], {
        (options[0], criteria["fit"]): 4, (options[0], criteria["view"]): _text("An opinionated view"),
        (options[0], criteria["price"]): _number(777.25),
    }))
    for token in (world.token, people[1][1], moderator[1]):
        page = world.read(record, "/options", token=token)
        assert [c["criterion_id"] for c in page["items"][0]["cells"]] == [criteria["address"]] and page["items"][0]["result"] is None
        assert page["items"][0]["cells"][0]["text_value"] == "Pier **4**"
        for path in ("/options", "/scores", "/ranking", "/moderation", "/evaluators"):
            shown = world.call("GET", record, path, token=token).text
            assert "opinionated" not in shown and "777.25" not in shown, path
    audited = str([event.detail for event in world.events(record)])
    assert "opinionated" not in audited and "777.25" not in audited and "Pier" not in audited


def test_an_evaluator_submits_without_an_optional_text_and_never_without_a_mandatory_number(world):
    record, options, criteria, evaluators, people, _ = _independent(world)
    token = people[0][1]
    world.ok(world.give(record, evaluators[0], token, {(o, criteria["fit"]): 4 for o in options}))
    refused = world.submit(record, evaluators[0], token)
    assert refused.status_code == 422 and "Price" in refused.text and "View" not in refused.text and "Address" not in refused.text
    world.ok(world.give(record, evaluators[0], token, {(o, criteria["price"]): _number(10) for o in options}))
    world.ok(world.submit(record, evaluators[0], token))


def test_the_panel_agrees_numbers_and_texts_and_neither_is_made_up(world):
    record, options, criteria, evaluators, people, moderator = _independent(world)
    first, second = options
    given: tuple[tuple[Any, Any, str | None], ...] = ((10, 20, "Quiet"), (10, 30, "Loud"))
    for evaluator, (_, token), (one, two, view) in zip(evaluators, people, given, strict=True):
        world.ok(world.give(record, evaluator, token, {
            **{(o, criteria["fit"]): 4 for o in options}, (first, criteria["price"]): _number(one), (second, criteria["price"]): _number(two),
            (first, criteria["view"]): _text(view),
        }))
        world.ok(world.submit(record, evaluator, token))
    world.ok(world.open(record, token=moderator[1]))
    cells = world.cells(record)
    same, differ, views, silent = (cells[key] for key in (
        (first, criteria["price"]), (second, criteria["price"]), (first, criteria["view"]), (second, criteria["view"]),
    ))
    assert float(same["unanimous_number"]) == 10 and not same["is_marked"] and same["needs_agreement"]
    assert differ["unanimous_number"] is None and differ["is_marked"] and differ["needs_agreement"]
    assert not views["is_marked"] and views["needs_agreement"] and {v["text_value"] for v in views["values"]} == {"Quiet", "Loud"}
    assert not silent["needs_agreement"] and (first, criteria["address"]) not in cells
    assert {name: r[0] for name, r in world.results(record).items()} == {"Option 0": "ranked", "Option 1": "incomplete"}
    assert world.agree(record, {(second, criteria["price"]): _number(25)}).status_code == 422
    world.ok(world.agree(record, {(second, criteria["price"]): _number(25)}, rationale="As quoted.", token=moderator[1]))
    world.ok(world.agree(record, {(first, criteria["price"]): _number(10), **{(o, criteria["fit"]): 4 for o in options}}))
    assert world.ranking(record)["scoring_stage"] == "moderation"
    world.ok(world.agree(record, {(first, criteria["view"]): _text("Quiet inside, loud outside.")}))
    assert world.ranking(record)["scoring_stage"] == "agreed" and world.results(record)["Option 1"][0] == "ranked"


def test_giving_a_text_once_instead_deletes_what_evaluators_gave_and_the_reverse_keeps_it(world):
    record, options, criteria, evaluators, people, _ = _independent(world)
    world.ok(world.score(record, {(options[0], criteria["address"]): _text("Pier 4")}))
    kept = world.ok(world.change(record, criteria["address"], given_by_evaluators=True))
    assert any("withheld" in notice for notice in kept["notices"])
    assert world.read(record, "/options")["items"][0]["cells"] == []
    world.ok(world.give(record, evaluators[0], people[0][1], {(options[0], criteria["address"]): _text("Pier 5")}))
    assert world.change(record, criteria["address"], given_by_evaluators=False).status_code == 409
    world.ok(world.change(record, criteria["address"], given_by_evaluators=False, discard_scores=True))
    assert _cell(world, record, options[0], criteria["address"])["text_value"] == "Pier 4"


def test_a_text_or_number_an_ai_client_gives_is_proposed_until_confirmed(world):
    record = world.create()["id"]
    option, price = world.option(record, "North"), world.criterion(record, "Price", is_mandatory=True, **NUMBER)
    cell = {"option_id": option, "criterion_id": price, "number_value": 9}
    assert world.ai("PUT", record, "/scores", {"scores": [cell]}).status_code == 422
    world.ok(world.ai("PUT", record, "/scores", {"scores": [{**cell, "rationale": "The published price list"}]}))
    [proposal] = [p for p in world.read(record, "/proposals")["items"] if p["kind"] == "score"]
    assert (proposal["criterion_type"], float(proposal["number_value"]), proposal["unit"]) == ("number", 9, "EUR per year")
    assert world.ranking(record)["is_provisional"] and world.results(record)["North"][0] == "passed"
    world.ok(world.score(record, {(option, price): _number(9)}))
    assert not world.ranking(record)["is_provisional"]
    assert world.ai("PUT", record, "/scores", {"scores": [{**cell, "number_value": 1, "rationale": "Another"}]}).status_code == 409
