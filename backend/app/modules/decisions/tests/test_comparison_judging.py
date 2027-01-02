"""
Tests for AI-assisted judging through the HTTP API: whose judgement each value is, what an AI client may propose and where, the
provisional result, confirming and discarding, the next question, evaluators' proposals, and how the basis travels.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import SCALE, statements
from app.modules.decisions.tests.test_comparison_evaluators import Panel

WHY = "Two published benchmarks"
LATER = "2999-01-01T00:00:00+00:00"


@pytest.fixture
def world(client, admin_token) -> Panel:
    return Panel(client, admin_token, f"Judging {uuid.uuid4().hex[:8]}")


def _matrix(world: Panel, options: int = 2, criteria: int = 2, **first: Any) -> tuple[str, list[str], list[str]]:
    """A comparison a person set up, with its options and criteria. `first` describes the first criterion."""
    record = world.create()["id"]
    rows = [world.option(record, f"Option {n}") for n in range(options)]
    columns = [world.criterion(record, f"Criterion {n}", **(first if n == 0 else {})) for n in range(criteria)]
    return record, rows, columns


def _cell(option: str, criterion: str, value: float | str | None, **more: Any) -> dict[str, Any]:
    return {"option_id": option, "criterion_id": criterion, ("result" if isinstance(value, str) else "score"): value, **more}


def _propose(world: Panel, record: str, *cells: dict[str, Any], path: str = "/scores", token: str | None = None):
    """The response to scores an AI client proposes, each with a rationale unless it gives its own."""
    return world.ai("PUT", record, path, {"scores": [{"rationale": WHY, **cell} for cell in cells]}, token=token)


def _answer(preferred: str, other: str, strength: int, **more: Any) -> dict[str, Any]:
    return {"judgements": [{"preferred_id": preferred, "other_id": other, "strength": strength, **more}]}


def _confirm(world: Panel, record: str, *ids: str, path: str = "", token: str | None = None, until: str | None = None, action: str = "confirm"):
    """The response to confirming proposals as they are now, or as they were at `until`."""
    body = {"recorded_until": until or LATER, **({"ids": list(ids)} if ids else {})}
    return world.call("POST", record, f"{path}/proposals/{action}", body, token=token)


def _cells(world: Panel, record: str) -> dict[tuple[str, str], dict[str, Any]]:
    return {(o["id"], c["criterion_id"]): c for o in world.read(record, "/options")["items"] for c in o["cells"]}


def _criteria(world: Panel, record: str) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in world.read(record, "/criteria")["items"]}


# --- whose judgement a value is ---------------------------------------------------------------------------------------


def test_a_value_states_its_basis_and_a_missing_one_over_mcp_is_proposed(world):
    record, (a, b), (cost, fit) = _matrix(world)
    world.ok(world.score(record, {(a, cost): 4}, basis="proposed"))
    world.ok(_propose(world, record, _cell(b, cost, 3)))
    world.ok(_propose(world, record, _cell(a, fit, 2, basis="answered", rationale=None), _cell(b, fit, 2, basis="entered")))
    cells = _cells(world, record)
    assert {key: cells[key]["basis"] for key in cells} == {
        (a, cost): "entered", (b, cost): "proposed", (a, fit): "answered", (b, fit): "proposed",
    }
    assert [cells[key]["is_proposed"] for key in ((a, cost), (b, cost), (a, fit))] == [False, True, False]
    assert cells[b, cost]["recorded_by_name"] and cells[b, cost]["recorded_at"]
    detail = world.events(record)[-1].detail
    assert detail["via"] == "mcp" and [c["basis"] for c in detail["changes"]] == ["answered", "proposed"]


def test_a_proposal_needs_a_rationale_and_an_answer_does_not(world):
    record, (a, b), (cost, fit) = _matrix(world)
    for blank in (None, "  "):
        refused = _propose(world, record, _cell(a, cost, 3, rationale=blank))
        assert refused.status_code == 422 and "needs a rationale" in refused.text and "Option 0" in refused.text
    world.ok(world.scoring(record, weighting_method="pairwise"))
    assert world.ai("PUT", record, "/weight-judgements", _answer(cost, fit, 3)).status_code == 422
    world.ok(world.ai("PUT", record, "/weight-judgements", _answer(cost, fit, 3, basis="answered")))
    assert world.ranking(record)["proposed_values"] == 0
    added = world.ai("POST", record, "/criteria", {"label": "Licence", "criterion_type": "pass_fail"})
    assert added.status_code == 422 and len(_criteria(world, record)) == 2
    assert _cells(world, record)[a, cost]["score"] is None


def test_a_proposal_never_replaces_what_a_person_gave_answered_or_confirmed(world):
    record, (a, b), (cost, fit) = _matrix(world)
    world.ok(world.score(record, {(a, cost): 4}, rationale="Quoted"))
    world.ok(_propose(world, record, _cell(b, cost, 3, basis="answered"), _cell(a, fit, 3)))
    world.ok(_confirm(world, record))
    for option, criterion in ((a, cost), (b, cost), (a, fit)):
        refused = _propose(world, record, _cell(option, criterion, 1), _cell(b, fit, 1))
        assert refused.status_code == 409 and "person's judgement" in refused.text
        assert _propose(world, record, _cell(option, criterion, None)).status_code == 409
    assert _propose(world, record, {"option_id": a, "criterion_id": cost, "rationale": "Reworded"}).status_code == 409
    assert world.read(record, "/scores")["values"] == [[4.0, 3.0], [3.0, None]]
    version = world.get(record)["row_version"]
    world.ok(_propose(world, record, _cell(a, cost, 4, rationale="Quoted")))
    assert world.get(record)["row_version"] == version and _cells(world, record)[a, cost]["basis"] == "entered"
    world.ok(_propose(world, record, _cell(a, cost, 1, basis="answered")))
    assert _cells(world, record)[a, cost]["basis"] == "answered"


def test_an_ai_client_changes_and_takes_back_its_own_proposal(world):
    record, (a, _), (cost, _) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3)))
    first = _cells(world, record)[a, cost]["recorded_at"]
    world.ok(_propose(world, record, {"option_id": a, "criterion_id": cost, "rationale": "A third benchmark"}))
    cell = _cells(world, record)[a, cost]
    assert (float(cell["score"]), cell["rationale"]) == (3.0, "A third benchmark") and cell["recorded_at"] > first
    world.ok(_propose(world, record, _cell(a, cost, None, rationale=None)))
    assert _cells(world, record)[a, cost]["basis"] is None and world.ranking(record)["proposed_values"] == 0


def test_a_person_who_gives_the_proposed_value_has_settled_it(world):
    record, (a, _), (cost, fit) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3)))
    world.ok(world.score(record, {(a, cost): 3}))
    assert not _cells(world, record)[a, cost]["is_proposed"]
    assert world.events(record)[-1].detail["changes"][0]["confirmed"]
    world.ok(world.ai("PUT", record, "/weights", {
        "row_version": world.get(record)["row_version"], "weights": [{"criterion_id": fit, "weight": 3, "rationale": WHY}],
    }))
    assert _criteria(world, record)[fit]["is_proposed"]
    world.ok(world.versioned("PUT", record, "/weights", weights=[{"criterion_id": fit, "weight": 3}]))
    assert not _criteria(world, record)[fit]["is_proposed"] and world.ranking(record)["proposed_values"] == 0


# --- the importance of a criterion ------------------------------------------------------------------------------------


def test_a_weight_nobody_gave_may_be_proposed_and_a_persons_may_not(world):
    record, _, (cost, fit) = _matrix(world, weight=2)
    assert [_criteria(world, record)[c]["basis"] for c in (cost, fit)] == ["entered", None]

    def weigh(criterion: str, **values: Any):
        return world.ai("PUT", record, "/weights", {
            "row_version": world.get(record)["row_version"], "weights": [{"criterion_id": criterion, **values}],
        })

    assert weigh(fit, weight=5).status_code == 422
    assert weigh(cost, weight=5, rationale=WHY).status_code == 409
    world.ok(weigh(cost, weight=2, rationale=None))
    world.ok(weigh(fit, weight=5, rationale=WHY))
    found = _criteria(world, record)
    assert (found[fit]["importance_rationale"], found[fit]["is_proposed"], found[cost]["is_proposed"]) == (WHY, True, False)
    world.ok(weigh(cost, weight=5, basis="answered"))
    assert _criteria(world, record)[cost]["basis"] == "answered"


def test_a_ranked_place_is_proposed_like_a_weight(world):
    record, _, (cost, fit) = _matrix(world)
    world.ok(world.scoring(record, weighting_method="ranked"))
    world.ok(world.ai("PUT", record, "/weights", {"row_version": world.get(record)["row_version"], "weights": [
        {"criterion_id": fit, "importance_rank": 1, "rationale": WHY}, {"criterion_id": cost, "importance_rank": 2, "basis": "answered"},
    ]}))
    assert world.ranking(record)["proposed_values"] == 1 and _criteria(world, record)[fit]["is_proposed"]
    world.ok(_confirm(world, record, fit))
    assert world.shares(record) == {"Criterion 0": 25.0, "Criterion 1": 75.0} and not world.ranking(record)["is_provisional"]


def test_a_criterion_an_ai_client_adds_is_proposed_until_confirmed(world):
    record, (a, b), (cost, _) = _matrix(world)
    rule = world.ok(world.ai("POST", record, "/criteria", {"label": "Licence", "criterion_type": "pass_fail", "importance_rationale": WHY}))
    world.ok(world.ai("POST", record, "/criteria", {"label": "Speed", "importance_rationale": WHY}))
    assert world.ranking(record)["proposed_values"] == 2
    world.ok(world.scoring(record, weighting_method="pairwise"))
    assert world.ranking(record)["proposed_values"] == 1, "weights judged in pairs have their own basis"
    world.ok(world.ai("POST", record, "/criteria", {"label": "Size"}))
    listed = world.read(record, "/proposals")["items"]
    assert [(p["kind"], p["criterion_label"], p["rationale"]) for p in listed] == [("importance", "Licence", WHY)]
    world.ok(_confirm(world, record))
    held = _criteria(world, record)[rule["criterion_id"]]
    assert held["basis"] == "proposed" and not held["is_proposed"] and held["confirmed_by_name"]
    change = {"label": "Licence", **SCALE, "importance_rationale": "Not a rule"}
    assert world.ai("PUT", record, f"/criteria/{rule['criterion_id']}", change).status_code == 409
    world.ok(world.ai("PUT", record, f"/criteria/{cost}", {"label": "Price", **SCALE}))
    world.ok(world.ai("PUT", record, f"/criteria/{rule['criterion_id']}", {**change, "basis": "answered"}))
    assert _criteria(world, record)[rule["criterion_id"]]["basis"] is None


def test_weights_taken_over_from_proposed_answers_stay_proposed(world):
    record, _, (cost, fit) = _matrix(world)
    world.ok(world.scoring(record, weighting_method="pairwise"))
    world.ok(world.ai("PUT", record, "/weight-judgements", _answer(cost, fit, 3, rationale=WHY)))
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))
    copy = world.ok(world.client.get(world.url(), headers=world.headers))[-1]["id"]
    world.ok(world.scoring(record, weighting_method="direct"))
    for held in (record, copy):
        assert world.ranking(held)["proposed_values"] == 2
        world.ok(_confirm(world, held))
        assert world.ranking(held)["proposed_values"] == 0 and world.shares(held) == {"Criterion 0": 75.0, "Criterion 1": 25.0}


# --- the provisional result and settling it ---------------------------------------------------------------------------


def test_proposals_count_in_a_result_labelled_provisional_until_confirmed_singly_or_together(world):
    record, (a, b), (cost, fit) = _matrix(world)
    world.ok(world.score(record, {(a, cost): 5, (b, cost): 1}))
    world.ok(_propose(world, record, _cell(a, fit, 4), _cell(b, fit, 4)))
    ranking = world.ranking(record)
    assert ranking["is_provisional"] and ranking["proposed_values"] == 2 and ranking["options"][0]["rank"] == 1
    for path in ("/scores", "/options"):
        assert world.read(record, path)["proposed_values"] == 2
    page = world.read(record, "/proposals", limit=1)
    assert page["total_count"] == 2 and [p["option_label"] for p in page["items"]] == ["Option 0"]
    assert [p["option_label"] for p in world.read(record, "/proposals", limit=5, offset=1)["items"]] == ["Option 1"]
    one = world.ok(_confirm(world, record, page["items"][0]["id"], until=page["recorded_until"]))
    assert (one["resolved"], one["remaining"]) == (1, 1) and world.ranking(record)["proposed_values"] == 1
    assert world.events(record)[-1].detail == {"count": 1, "values": {"score": 1}}
    rest = world.ok(_confirm(world, record))
    assert (rest["resolved"], rest["remaining"]) == (1, 0) and not world.ranking(record)["is_provisional"]
    assert world.ok(_confirm(world, record))["row_version"] == rest["row_version"]


def test_a_proposal_changed_after_it_was_read_is_not_confirmed(world):
    record, (a, _), (cost, _) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3)))
    read = world.read(record, "/proposals")
    world.ok(_propose(world, record, _cell(a, cost, 1)))
    for ids in ((), (read["items"][0]["id"],)):
        answer = world.ok(_confirm(world, record, *ids, until=read["recorded_until"]))
        assert (answer["resolved"], answer["remaining"]) == (0, 1)
    assert "changed or settled" in answer["notices"][0]
    assert _confirm(world, record, until="2026-01-01T00:00:00").status_code == 422, "a time needs its offset"


def test_only_a_person_in_the_application_who_may_edit_confirms(world):
    record, (a, _), (cost, _) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3)))
    body = {"recorded_until": LATER}
    assert world.ai("POST", record, "/proposals/confirm", body).status_code == 403
    assert world.ai("POST", record, "/scores/confirm", {}).status_code == 403
    _, reader = world.person("reader")
    assert world.call("GET", record, "/proposals", token=reader).status_code == 200
    for action in ("confirm", "discard"):
        assert _confirm(world, record, token=reader, action=action).status_code == 403
    world.ok(world.move(record, "start"))
    world.ok(world.move(record, "conclude"))
    assert _confirm(world, record).status_code == 409
    assert world.ranking(record)["proposed_values"] == 1


def test_discarding_deletes_proposals_and_nothing_a_person_gave(world):
    record, (a, b), (cost, fit) = _matrix(world)
    look = world.criterion(record, "Look", score_method="pairwise")
    [evidence] = world.records("requirement")
    world.ok(world.ai("POST", record, "/criteria", {"label": "Speed", "importance_rationale": WHY}))
    world.ok(world.score(record, {(a, cost): 5}))
    world.ok(_propose(world, record, _cell(b, cost, 3, evidence=[evidence])))
    world.ok(world.ai("PUT", record, f"/criteria/{look}/judgements", _answer(a, b, 3, rationale=WHY)))
    listed = world.read(record, "/proposals")["items"]
    assert [p["kind"] for p in listed] == ["importance", "score", "option_judgement"]
    assert listed[1]["evidence"][0]["record_id"] == evidence["id"]
    assert (listed[2]["preferred_label"], listed[2]["strength"]) == ("Option 0", 3)
    answer = world.ok(world.ai("POST", record, "/proposals/discard", {"recorded_until": LATER}))
    assert (answer["resolved"], answer["remaining"]) == (2, 1) and "every criterion has one" in answer["notices"][0]
    assert world.read(record, "/scores")["values"] == [[5.0, None, None, None], [None] * 4]


def test_discarding_an_answer_about_weights_derives_them_again(world):
    record, _, (cost, fit) = _matrix(world)
    world.ok(world.scoring(record, weighting_method="pairwise"))
    world.ok(world.ai("PUT", record, "/weight-judgements", _answer(cost, fit, 3, rationale=WHY)))
    assert world.ranking(record)["proposed_values"] == 1 and world.ranking(record)["weight_problem"] is None
    world.ok(_confirm(world, record, action="discard"))
    assert world.ranking(record)["weight_problem"] and world.read(record, "/weight-judgements")["judgements"] == []


def test_a_confirmed_proposal_loses_its_mark_for_reassessment_and_confirming_the_mark_leaves_it_proposed(world):
    from app.modules.decisions.tests.test_comparison_references import _rename_requirement

    record, (a, b), (cost, _) = _matrix(world)
    [evidence] = world.records("requirement")
    world.ok(_propose(world, record, _cell(a, cost, 3, evidence=[evidence])))
    _rename_requirement(world, evidence, "Changed")
    world.ok(world.call("POST", record, "/scores/confirm", {}))
    cell = _cells(world, record)[a, cost]
    assert cell["needs_reassessment_since"] is None and cell["is_proposed"]
    _rename_requirement(world, evidence, "Changed again")
    assert world.ranking(record)["needs_reassessment"] == 1
    world.ok(_confirm(world, record))
    assert world.ranking(record)["needs_reassessment"] == 0


# --- judging questions ------------------------------------------------------------------------------------------------


def test_a_question_holds_neither_the_proposal_nor_the_order_and_is_not_affected_by_it(world):
    record, _, criteria = _matrix(world, criteria=4)
    world.ok(world.scoring(record, weighting_method="pairwise"))
    path = "/weight-judgements/question"

    def question() -> dict[str, Any]:
        asked = world.read(record, path)
        assert asked.pop("row_version")
        return asked

    before = question()
    world.ok(world.ai("PUT", record, "/weight-judgements", {"judgements": [
        {"preferred_id": criteria[j], "other_id": criteria[i], "strength": 7, "rationale": WHY} for i in range(4) for j in range(i + 1, 4)
    ]}))
    assert question() == before, "every pair is proposed and a person is still asked"
    assert set(before) == {
        "text", "first", "second", "criterion", "scale", "answered_pairs", "total_pairs", "unconnected_items", "is_settled",
    }
    assert [s["strength"] for s in before["scale"]] == list(range(1, 10)) and before["total_pairs"] == 6
    asked: set[frozenset[str]] = set()
    for count in range(6):
        now = question()
        pair = (now["first"]["id"], now["second"]["id"])
        assert now["answered_pairs"] == count and frozenset(pair) not in asked
        assert criteria.index(pair[0]) < criteria.index(pair[1]), "the listed order, whoever leads"
        assert (now["unconnected_items"] == 0) == (count >= 3)
        asked.add(frozenset(pair))
        answer = world.ok(world.ai("PUT", record, "/weight-judgements", _answer(*pair, 2, basis="answered")))
        assert [(p["preferred_id"], p["strength"]) for p in answer["replaced_proposals"]] == [(pair[1], 7)]
    done = question()
    assert done["first"] is None and done["is_settled"] and world.ranking(record)["proposed_values"] == 0


def test_a_question_about_options_names_the_criterion_and_follows_the_state(world):
    record, (a, b), (cost, look) = _matrix(world, score_method="pairwise")
    asked = world.read(record, f"/criteria/{cost}/judgements/question")
    assert asked["criterion"]["label"] == "Criterion 0" and {asked["first"]["id"], asked["second"]["id"]} == {a, b}
    assert "Option 0" in asked["text"] and "Option 1" in asked["text"]
    assert world.call("GET", record, f"/criteria/{look}/judgements/question").status_code == 409
    assert world.call("GET", record, "/weight-judgements/question").status_code == 409
    world.ok(world.judge(record, f"/criteria/{cost}/judgements", (a, b, 3)))
    assert "Every pair" in world.read(record, f"/criteria/{cost}/judgements/question")["text"]
    world.ok(world.move(record, "start"))
    world.ok(world.move(record, "conclude"))
    assert world.call("GET", record, f"/criteria/{cost}/judgements/question").status_code == 409


def test_an_answer_withdrawn_by_an_ai_client_has_to_be_the_persons_wish(world):
    record, (a, b), (cost, _) = _matrix(world, score_method="pairwise")
    path = f"/criteria/{cost}/judgements"
    world.ok(world.judge(record, path, (a, b, 3)))
    pair = {"first_id": b, "second_id": a}
    assert world.ai("PUT", record, path, {"remove": [pair]}).status_code == 409
    assert world.ai("PUT", record, path, _answer(b, a, 3, rationale=WHY)).status_code == 409
    world.ok(world.ai("PUT", record, path, {"remove": [{**pair, "basis": "answered"}]}))
    world.ok(world.ai("PUT", record, path, _answer(b, a, 3, rationale=WHY)))
    world.ok(world.ai("PUT", record, path, {"remove": [pair]}))
    assert world.read(record, path)["judgements"] == []


# --- evaluators -------------------------------------------------------------------------------------------------------


def test_a_proposal_is_no_evaluators_score_until_that_evaluator_confirms_it(world):
    first, second = world.person("first"), world.person("second")
    record, (a, b), (cost, _), (mine, theirs) = world.panel(first, second, criteria=2)
    look = world.criterion(record, "Look", score_method="pairwise")
    for evaluator in (mine, theirs):
        world.ok(world.call("PUT", record, f"/evaluators/{evaluator}", {"criterion_ids": [cost, look]}))
    base = f"/evaluators/{mine}"
    world.ok(_propose(world, record, _cell(a, cost, 1), _cell(b, cost, 1), path=f"{base}/scores", token=first[1]))
    world.ok(world.ai("PUT", record, f"{base}/criteria/{look}/judgements", _answer(a, b, 9, rationale=WHY), token=first[1]))
    assert world.listed(record, token=first[1])[mine]["missing"] == {cost: 2, look: 2}
    refused = world.submit(record, mine, first[1])
    assert refused.status_code == 422 and "given or confirmed" in refused.text
    judged = world.read(record, f"{base}/criteria/{look}/judgements", token=first[1])
    assert (judged["judged_pairs"], judged["proposed_pairs"], judged["shares"]) == (0, 1, {})
    asked = world.read(record, f"{base}/criteria/{look}/judgements/question", token=first[1])
    assert asked["first"] and asked["answered_pairs"] == 0 and "9" not in asked["text"]

    listed = world.read(record, f"{base}/proposals", token=first[1])
    assert listed["total_count"] == 3 and world.read(record, "/proposals")["total_count"] == 0
    assert _confirm(world, record, path=base, token=second[1]).status_code == 403
    assert world.ai("POST", record, f"{base}/proposals/confirm", {"recorded_until": LATER}, token=first[1]).status_code == 403
    version = world.get(record)["row_version"]
    done = world.ok(_confirm(world, record, path=base, token=first[1], until=listed["recorded_until"]))
    assert done["resolved"] == 3 and world.get(record)["row_version"] == version
    assert world.events(record)[-1].detail == {"evaluator": {"type": "user", "id": first[0]}}
    world.ok(world.submit(record, mine, first[1]))
    assert _confirm(world, record, path=base, token=first[1], action="discard").status_code == 409


def test_a_proposal_left_unconfirmed_when_scores_open_is_shown_and_not_counted(world):
    first, second = world.person("first"), world.person("second")
    record, (a, _), (cost, _), (mine, theirs) = world.panel(first, second)
    world.ok(_propose(world, record, _cell(a, cost, 1), path=f"/evaluators/{mine}/scores", token=first[1]))
    world.ok(world.give(record, theirs, second[1], {(a, cost): 5}))
    world.ok(world.open(record, "The deadline passed"))
    cell = world.cells(record)[a, cost]
    assert float(cell["mean"]) == 5 and float(cell["spread"]) == 0
    assert {v["evaluator_id"]: (v["is_counted"], v["is_proposed"]) for v in cell["values"]} == {mine: (False, True), theirs: (True, False)}


def test_a_proposed_agreed_score_is_not_agreed_until_a_moderator_confirms_it(world):
    person = world.person("first")
    record, (a, _), (cost, _), (mine,) = world.panel(person)
    world.ok(world.give(record, mine, person[1], {(a, cost): 4}))
    world.ok(world.open(record, "The deadline passed"))
    world.ok(_propose(world, record, _cell(a, cost, 2)))
    cell = world.cells(record)[a, cost]
    assert not cell["is_agreed"] and cell["agreed_score"] is None and cell["agreed_rationale"] is None
    assert float(cell["proposed_score"]) == 2 and cell["proposed_rationale"] == WHY
    shown = _cells(world, record)[a, cost]
    assert float(shown["score"]) == 4 and shown["is_provisional"] and shown["rationale"] is None
    assert world.ranking(record)["proposed_values"] == 0 and world.ranking(record)["unagreed_cells"] == 4
    assert world.read(record, "/proposals")["total_count"] == 1
    world.ok(_confirm(world, record))
    cell = world.cells(record)[a, cost]
    assert cell["is_agreed"] and float(cell["agreed_score"]) == 2 and cell["proposed_score"] is None


def test_proposed_answers_do_not_replace_scores_a_panel_agreed(world):
    person = world.person("first")
    record, (a, b), _, _ = world.panel(person)
    look = world.criterion(record, "Look", score_method="pairwise")
    world.ok(world.open(record, "The deadline passed"))
    world.ok(world.agree(record, {(a, look): 4, (b, look): 2}, rationale="Agreed on the day"))
    path = f"/criteria/{look}/judgements"
    refused = world.ai("PUT", record, path, _answer(b, a, 3, rationale=WHY))
    assert refused.status_code == 409 and "agreed by a person" in refused.text
    world.ok(world.ai("PUT", record, path, _answer(b, a, 3, rationale=WHY, basis="answered")))
    assert float(world.cells(record)[a, look]["agreed_score"]) < 2


def test_a_moderator_without_the_right_to_edit_settles_agreed_scores_only(world):
    person, moderator = world.person("first"), world.person("moderator")
    record, (a, _), (cost, _), _ = world.panel(person)
    world.ok(world.edit(record, moderator={"type": "user", "id": moderator[0]}))
    world.ok(world.ai("POST", record, "/criteria", {"label": "Speed", "importance_rationale": WHY}))
    world.ok(world.open(record, "The deadline passed"))
    world.ok(_propose(world, record, _cell(a, cost, 2)))
    done = world.ok(_confirm(world, record, token=moderator[1]))
    assert (done["resolved"], done["remaining"]) == (1, 0)
    assert [p["kind"] for p in world.read(record, "/proposals")["items"]] == ["importance"]


# --- bundle, templates and cost ---------------------------------------------------------------------------------------


def test_a_bundle_keeps_what_is_proposed_and_what_was_confirmed(world):
    from app.modules.decisions.tests.test_comparison_references import _import

    record, (a, b), (cost, fit) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3), _cell(b, cost, 3)))
    world.ok(world.ai("PUT", record, "/weights", {
        "row_version": world.get(record)["row_version"], "weights": [{"criterion_id": fit, "weight": 2, "rationale": WHY}],
    }))
    world.ok(_confirm(world, record, _cells_id(world, record, a)))
    before = world.read(record, "/proposals")
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    world.project = _import(world, bundle.content)["project"]
    copy = world.ok(world.client.get(world.url(), headers=world.headers))[0]["id"]
    after = world.read(copy, "/proposals")
    said = [(p["kind"], p["option_label"], p["criterion_label"], p["rationale"]) for p in before["items"]]
    assert [(p["kind"], p["option_label"], p["criterion_label"], p["rationale"]) for p in after["items"]] == said and len(said) == 2
    kept = [c for c in _cells(world, copy).values() if c["confirmed_at"]]
    assert len(kept) == 1 and not kept[0]["is_proposed"]


def _cells_id(world: Panel, record: str, option: str) -> str:
    """The id of the proposed score of an option."""
    return next(p["id"] for p in world.read(record, "/proposals")["items"] if p["option_id"] == option)


def test_a_template_leaves_a_confirmed_proposal_confirmed(world):
    record, (a, b), (cost, _) = _matrix(world)
    world.ok(_propose(world, record, _cell(a, cost, 3), _cell(b, cost, 3)))
    world.ok(_confirm(world, record, _cells_id(world, record, a)))
    world.ok(world.client.patch(f"/api/v1/projects/{world.project['id']}", json={"is_template": True}, headers=world.headers))
    world.project = world.ok(world.client.post("/api/v1/projects", headers=world.headers, json={
        "organization_id": world.org["id"], "name": f"From template {uuid.uuid4().hex[:6]}", "summary": "",
        "template_project_id": world.project["id"],
    }))
    [copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    page = world.read(copy["id"], "/proposals")
    assert page["total_count"] == 1 and page["items"][0]["option_label"] == "Option 1"
    assert world.ok(_confirm(world, copy["id"], until=page["recorded_until"]))["remaining"] == 0


def test_proposals_cost_no_more_statements_when_there_are_more(world):
    def cost(options: int, criteria: int) -> dict[str, int]:
        record, rows, columns = _matrix(world, options, criteria)
        look = world.criterion(record, "Look", score_method="pairwise")
        world.ok(world.ai("PUT", record, f"/criteria/{look}/judgements", {"judgements": [
            {"preferred_id": rows[0], "other_id": other, "strength": 2, "rationale": WHY} for other in rows[1:]
        ]}))
        found = {}
        with statements() as seen:
            world.ok(_propose(world, record, *(_cell(o, c, 3) for o in rows for c in columns)))
        found["propose"] = len(seen)
        reads = {"list": "/proposals", "rank": "/ranking", "ask": f"/criteria/{look}/judgements/question"}
        for name, path in reads.items():
            with statements() as seen:
                world.read(record, path)
            found[name] = len(seen)
        with statements() as seen:
            world.ok(_confirm(world, record))
        return {**found, "confirm": len(seen)}

    small, large = cost(2, 2), cost(6, 5)
    assert {k: v for k, v in large.items() if v > small[k]} == {}
