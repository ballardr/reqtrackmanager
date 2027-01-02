"""
Tests for the options, evaluation criteria, weights, scores and result of a comparison through its HTTP API: worked totals,
the three weighting methods, criteria scored on the scale and in pairs, option states, sensitivity, the ceilings, the refusals
that protect given scores, the lock, isolation, audit events and the cost of a large matrix.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest

from app.config import get_settings
from app.database import SessionLocal
from app.models.assessment import ScoreMethod, ScoringMode
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonOption, ComparisonScore, OptionsComparison
from app.modules.decisions.tests.comparison_helpers import RULE, SCALE, Matrix, statements
from tests.conftest import create_project


@pytest.fixture
def world(client, admin_token) -> Matrix:
    return Matrix(client, admin_token, f"Matrix {uuid.uuid4().hex[:8]}")


def _worked(world: Matrix) -> tuple[str, dict[str, str], dict[str, str]]:
    """Three options under three criteria weighted 40, 35 and 25, every cell scored: `(id, options, criteria)` by name."""
    record = world.create()["id"]
    criteria = {name: world.criterion(record, name, weight=w) for name, w in (("Cost", 40), ("Quality", 35), ("Speed", 25))}
    options = {name: world.option(record, name) for name in ("North", "East", "South")}
    table = {"North": (5, 3, 4), "East": (3, 5, 4), "South": (2, 2, 5)}
    world.ok(world.score(record, {
        (options[o], criteria[c]): value for o, row in table.items() for c, value in zip(criteria, row, strict=True)
    }))
    return record, options, criteria


# --- totals and states ------------------------------------------------------------------------------------------------


def test_the_worked_example_has_the_expected_totals_ranks_and_order(world):
    record, _, _ = _worked(world)
    assert world.results(record) == {"North": ("ranked", 4.05, 1), "East": ("ranked", 3.95, 2), "South": ("ranked", 2.75, 3)}
    page = world.read(record, "/options", order="rank", limit=2)
    assert [o["label"] for o in page["items"]] == ["North", "East"] and page["total_count"] == 3
    assert page["items"][0]["result"]["rank"] == 1 and len(page["items"][0]["cells"]) == 3


def test_equal_totals_share_a_rank(world):
    record = world.create()["id"]
    criterion = world.criterion(record, "Fit", weight=1)
    options = [world.option(record, name) for name in ("A", "B", "C")]
    world.ok(world.score(record, dict(zip([(o, criterion) for o in options], (4, 4, 2), strict=True))))
    assert [r[2] for r in world.results(record).values()] == [1, 1, 3]


def test_a_missing_score_is_incomplete_and_never_zero(world):
    record, options, criteria = _worked(world)
    world.ok(world.score(record, {(options["North"], criteria["Speed"]): None}))
    results = world.results(record)
    assert results["North"] == ("incomplete", None, None) and results["East"][2] == 1
    [north] = [o for o in world.ranking(record)["options"] if o["label"] == "North"]
    assert north["missing_criterion_ids"] == [criteria["Speed"]]


def test_a_failed_mandatory_criterion_rules_out_the_highest_total(world):
    record, options, _ = _worked(world)
    rule = world.criterion(record, "Certified", criterion_type="pass_fail")
    world.ok(world.score(record, {(options["North"], rule): "fail", (options["East"], rule): "pass", (options["South"], rule): "pass"}))
    results = world.results(record)
    assert results["North"][0] == "ruled_out" and results["North"][2] is None
    assert (results["East"][2], results["South"][2]) == (1, 2)
    assert world.shares(record)["Certified"] is None


def test_only_mandatory_criteria_give_states_and_no_rank(world):
    record = world.create()["id"]
    rule = world.criterion(record, "Certified", criterion_type="pass_fail")
    good, bad, open_one = (world.option(record, name) for name in ("Good", "Bad", "Open"))
    world.ok(world.score(record, {(good, rule): "pass", (bad, rule): "fail", (open_one, rule): "not_assessed"}))
    assert world.results(record) == {
        "Good": ("passed", None, None), "Bad": ("ruled_out", None, None), "Open": ("incomplete", None, None),
    }


# --- weights ----------------------------------------------------------------------------------------------------------


def _set_weights(world: Matrix, record: str, field: str, values: dict[str, Any]):
    return world.versioned("PUT", record, "/weights", weights=[{"criterion_id": c, field: v} for c, v in values.items()])


def test_direct_weights_are_shares_of_their_total(world):
    record, _, criteria = _worked(world)
    world.ok(_set_weights(world, record, "weight", {criteria["Cost"]: 1, criteria["Quality"]: 1, criteria["Speed"]: 2}))
    assert world.shares(record) == {"Cost": 25.0, "Quality": 25.0, "Speed": 50.0}
    refused = _set_weights(world, record, "weight", dict.fromkeys(criteria.values(), 0))
    assert refused.status_code == 422 and world.shares(record)["Speed"] == 50.0


def test_ranked_weights_follow_the_order_and_ties_share_their_places(world):
    record, _, criteria = _worked(world)
    world.ok(world.scoring(record, weighting_method="ranked"))
    assert world.shares(record) == {"Cost": 61.11, "Quality": 27.78, "Speed": 11.11}
    world.ok(_set_weights(world, record, "importance_rank", {criteria["Cost"]: 2, criteria["Quality"]: 1, criteria["Speed"]: 1}))
    assert world.shares(record) == {"Cost": 11.11, "Quality": 44.44, "Speed": 44.44}
    assert _set_weights(world, record, "weight", {criteria["Cost"]: 5}).status_code == 422
    # Direct weights start from the calculated ones.
    world.ok(world.scoring(record, weighting_method="direct"))
    assert world.shares(record) == {"Cost": 11.11, "Quality": 44.44, "Speed": 44.44}


def test_pairwise_weights_need_every_criterion_connected(world):
    record, _, criteria = _worked(world)
    world.ok(world.scoring(record, weighting_method="pairwise"))
    ranking = world.ranking(record)
    assert ranking["weight_problem"] and {o["state"] for o in ranking["options"]} == {"incomplete"}
    assert _set_weights(world, record, "weight", {criteria["Cost"]: 5}).status_code == 409
    cost, quality, speed = criteria.values()
    world.ok(world.judge(record, "/weight-judgements", (cost, quality, 2)))
    assert world.read(record, "/weight-judgements")["unconnected"] == [speed]
    world.ok(world.judge(record, "/weight-judgements", (cost, speed, 4)))
    assert world.shares(record) == {"Cost": 57.14, "Quality": 28.57, "Speed": 14.29}
    assert world.ranking(record)["weight_problem"] is None and world.results(record)["North"][2] == 1
    stored = {c["label"]: round(float(c["weight"]), 2) for c in world.read(record, "/criteria")["items"]}
    assert stored == world.shares(record)
    world.ok(world.judge(record, "/weight-judgements", remove=((speed, cost),)))
    assert world.ranking(record)["weight_problem"]


def test_a_weight_change_is_noted_only_after_the_first_score(world):
    record = world.create()["id"]
    criterion, other = (world.criterion(record, name) for name in ("Cost", "Quality"))
    world.ok(_set_weights(world, record, "weight", {criterion: 3}))
    assert world.ranking(record)["weights_changed_at"] is None
    world.ok(world.score(record, {(world.option(record, "North"), criterion): 4}))
    assert world.ranking(record)["weights_changed_at"] is None
    world.ok(_set_weights(world, record, "weight", {other: 3}))
    ranking = world.ranking(record)
    assert ranking["weights_changed_at"] and ranking["weights_changed_by_name"]


# --- criteria scored in pairs -----------------------------------------------------------------------------------------


def test_pairwise_and_scale_criteria_mix_in_one_total_and_a_new_option_needs_only_its_own_connection(world):
    record = world.create()["id"]
    look = world.criterion(record, "Appearance", weight=1, score_method="pairwise")
    cost = world.criterion(record, "Cost", weight=1)
    a, b, c = (world.option(record, name) for name in ("A", "B", "C"))
    path = f"/criteria/{look}/judgements"
    world.ok(world.judge(record, path, (a, b, 2), (b, c, 2)))
    world.ok(world.score(record, {(a, cost): 1, (b, cost): 5, (c, cost): 3}))
    # The best option takes the top of the scale and the others their proportion of it: 5, 2.5 and 1.25.
    assert world.results(record) == {"B": ("ranked", 3.75, 1), "A": ("ranked", 3.0, 2), "C": ("ranked", 2.125, 3)}

    d = world.option(record, "D")
    world.ok(world.score(record, {(d, cost): 5}))
    results = world.results(record)
    assert results["D"] == ("incomplete", None, None) and results["B"] == ("ranked", 3.75, 1)
    assert world.ranking(record)["unconnected_options"] == {look: [d]}
    world.ok(world.judge(record, path, (d, a, 1)))
    assert world.results(record)["D"] == ("ranked", 5.0, 1)
    [cell] = [x for x in world.read(record, "/options")["items"][3]["cells"] if x["criterion_id"] == look]
    assert cell["is_derived"] is True and float(cell["score"]) == 5
    assert world.score(record, {(d, look): 4}).status_code == 422


def test_pairwise_answers_are_checked(world):
    record = world.create()["id"]
    look, cost = world.criterion(record, "Look", score_method="pairwise"), world.criterion(record, "Cost")
    a, b = world.option(record, "A"), world.option(record, "B")
    path = f"/criteria/{look}/judgements"
    assert world.judge(record, path, (a, a, 1)).status_code == 422
    assert world.judge(record, path, (a, b, 2), (b, a, 3)).status_code == 422
    assert world.judge(record, path, (a, b, 10)).status_code == 422
    assert world.judge(record, path, (a, str(uuid.uuid4()), 2)).status_code == 404
    assert world.judge(record, f"/criteria/{cost}/judgements", (a, b, 2)).status_code == 409
    assert world.judge(record, "/weight-judgements", (look, cost, 2)).status_code == 409
    world.ok(world.judge(record, path, (a, b, 2)))
    world.ok(world.judge(record, path, (b, a, 3)))
    [answer] = world.read(record, path)["judgements"]
    assert (answer["preferred_id"], answer["strength"]) == (b, 3)


# --- sensitivity ------------------------------------------------------------------------------------------------------


def test_sensitivity_names_the_smallest_change_and_the_option_that_overtakes(world):
    record, options, criteria = _worked(world)
    found = {s["criterion_id"]: s for s in world.ranking(record)["first_ranked"]}
    # North leads East by 0.1. With the others in proportion they are level when the share of Cost is 36.84 %.
    cost = found[criteria["Cost"]]
    assert cost["lower"] == pytest.approx(36.842, abs=0.01) and cost["lower_option_id"] == options["East"]
    assert cost["upper"] is None and cost["change"] == pytest.approx(-3.158, abs=0.01)
    assert world.ranking(record)["recommended"] is None


def test_no_weight_alters_the_result_of_an_option_that_leads_everywhere(world):
    record, options, criteria = _worked(world)
    world.ok(world.score(record, {(options["North"], c): 5 for c in criteria.values()} | {(options["East"], criteria["Quality"]): 4}
                         | {(options["South"], criteria["Speed"]): 4}))
    assert all(s["change"] is None for s in world.ranking(record)["first_ranked"])


# --- refusals that protect the scores ---------------------------------------------------------------------------------


def test_a_value_the_criterion_cannot_hold_is_refused_and_nothing_is_written(world):
    record, options, criteria = _worked(world)
    rule = world.criterion(record, "Certified", criterion_type="pass_fail")
    north = options["North"]
    before = world.read(record, "/scores")["values"]
    for cells in ({(north, criteria["Cost"]): 6}, {(north, criteria["Cost"]): 0}, {(north, criteria["Cost"]): "pass"}, {(north, rule): 3}):
        assert world.score(record, {(north, criteria["Speed"]): 1, **cells}).status_code == 422, cells
    assert world.read(record, "/scores")["values"] == before


def test_a_scale_that_would_strand_a_score_is_refused_with_the_cells_named(world):
    record, _, _ = _worked(world)
    refused = world.scoring(record, scale_max=4, existing_scores="keep")
    assert refused.status_code == 422
    assert "North under Cost (5)" in refused.text and "East under Quality (5)" in refused.text and "South under Speed (5)" in refused.text
    assert world.scoring(record, scale_min=5, scale_max=5).status_code == 422
    world.ok(world.scoring(record, scale_max=10, existing_scores="keep"))
    assert world.get(record)["scale_max"] == 10


def test_a_new_type_or_method_needs_consent_to_delete_the_scores(world):
    record, _, criteria = _worked(world)
    body = {"label": "Cost", **RULE}
    refused = world.call("PUT", record, f"/criteria/{criteria['Cost']}", body)
    assert refused.status_code == 409 and refused.json()["detail"]["confirm_with"] == "discard_scores"
    world.ok(world.call("PUT", record, f"/criteria/{criteria['Cost']}", {**body, "discard_scores": True}))
    assert {r[0] for r in world.results(record).values()} == {"incomplete"}
    assert world.ranking(record)["weights_changed_at"]


def test_a_rationale_is_edited_without_the_score_and_an_empty_cell_is_not_kept(world):
    record, options, criteria = _worked(world)
    cell = {"option_id": options["North"], "criterion_id": criteria["Cost"]}
    world.ok(world.call("PUT", record, "/scores", {"scores": [{**cell, "rationale": "Quoted **in writing**."}]}))
    [shown] = [c for c in world.read(record, "/options")["items"][0]["cells"] if c["criterion_id"] == criteria["Cost"]]
    assert float(shown["score"]) == 5 and shown["rationale"] == "Quoted **in writing**." and shown["recorded_by_name"]
    world.ok(world.call("PUT", record, "/scores", {"scores": [{**cell, "score": None, "rationale": None}]}))
    with SessionLocal() as db:
        assert db.query(ComparisonScore).filter_by(option_id=options["North"], criterion_id=criteria["Cost"]).count() == 0


def test_an_option_needs_only_a_name_and_takes_a_web_address_only(world):
    record = world.create()["id"]
    world.option(record, "Do nothing")
    world.option(record, "Buy", supplier="Acme", external_reference="Q-17", url="https://example.com/quote")
    for url in ("javascript:alert(1)", "ftp://example.com/a", "data:text/html,x"):
        assert world.call("POST", record, "/options", {"label": "Bad", "url": url}).status_code == 422, url
    assert world.call("POST", record, "/options", {}).status_code == 422
    items = world.read(record, "/options")["items"]
    assert [(o["label"], o["supplier"], o["url"]) for o in items] == [
        ("Do nothing", None, None), ("Buy", "Acme", "https://example.com/quote"),
    ]


def test_parts_are_reordered_and_removed_with_what_they_hold(world):
    record, options, criteria = _worked(world)
    order = list(reversed(options.values()))
    world.ok(world.versioned("PUT", record, "/options/order", ids=order))
    assert [o["id"] for o in world.read(record, "/options")["items"]] == order
    assert world.versioned("PUT", record, "/options/order", ids=order[:2]).status_code == 409
    assert world.call("PUT", record, "/criteria/order", {"row_version": 1, "ids": list(criteria.values())}).status_code == 409
    world.ok(world.call("DELETE", record, f"/criteria/{criteria['Cost']}"))
    world.ok(world.call("DELETE", record, f"/options/{options['South']}"))
    grid = world.read(record, "/scores")
    assert grid["values"] == [[5.0, 4.0], [3.0, 4.0]] and len(grid["criteria"]) == 2


# --- ceilings ---------------------------------------------------------------------------------------------------------


def test_the_ceilings_apply_to_each_way_of_adding_and_follow_the_setting(world, monkeypatch):
    world.enable("context_strategy")
    record = world.create()["id"]
    settings = get_settings()
    monkeypatch.setattr(settings, "assessment_max_items", 2)
    monkeypatch.setattr(settings, "assessment_max_criteria", 1)
    world.criterion(record, "Cost")
    assert "at most 1 evaluation criteria" in world.call("POST", record, "/criteria", {"label": "Quality"}).text
    world.option(record, "A")
    records = world.records("pain_point", 2)
    refused = world.call("POST", record, "/options/from-records", {"records": records})
    assert refused.status_code == 422 and "at most 2 options" in refused.text
    world.option(record, "B")
    assert world.call("POST", record, "/options", {"label": "C"}).status_code == 422
    monkeypatch.setattr(settings, "assessment_max_items", 4)
    assert len(world.ok(world.call("POST", record, "/options/from-records", {"records": records}))["option_ids"]) == 2
    # A comparison over a lowered ceiling stays readable.
    monkeypatch.setattr(settings, "assessment_max_items", 1)
    assert world.read(record, "/options")["total_count"] == 4


def test_options_compared_in_pairs_have_their_own_ceiling(world, monkeypatch):
    record = world.create()["id"]
    monkeypatch.setattr(get_settings(), "pairwise_max_items", 2)
    for name in ("A", "B"):
        world.option(record, name)
    look = world.criterion(record, "Look", score_method="pairwise")
    assert world.call("POST", record, "/options", {"label": "C"}).status_code == 422
    world.ok(world.call("PUT", record, f"/criteria/{look}", {"label": "Look", **SCALE, "score_method": "scale"}))
    world.option(record, "C")
    assert world.call("POST", record, "/criteria", {"label": "Feel", "score_method": "pairwise"}).status_code == 422


# --- who and when -----------------------------------------------------------------------------------------------------


def test_every_write_is_refused_once_the_comparison_is_concluded(world):
    record, options, criteria = _worked(world)
    look = world.criterion(record, "Look", score_method="pairwise")
    for action in ("start", "conclude"):
        world.ok(world.move(record, action))
    version = world.get(record)["row_version"]
    a, b = options["North"], options["East"]
    cost = criteria["Cost"]
    writes: list[tuple[str, str, Any]] = [
        ("PUT", "/scoring", {"row_version": version, "scale_min": 1, "scale_max": 9, "weighting_method": "direct"}),
        ("POST", "/criteria", {"label": "New"}), ("PUT", f"/criteria/{cost}", {"label": "New", **SCALE}),
        ("DELETE", f"/criteria/{cost}", None), ("PUT", "/criteria/order", {"row_version": version, "ids": [*criteria.values(), look]}),
        ("PUT", "/weights", {"row_version": version, "weights": [{"criterion_id": cost, "weight": 9}]}),
        ("PUT", "/weight-judgements", {"judgements": []}), ("POST", "/options", {"label": "New"}),
        ("POST", "/options/from-records", {"records": [{"type": "risk", "id": str(uuid.uuid4())}]}),
        ("PUT", f"/options/{a}", {"label": "New"}), ("DELETE", f"/options/{a}", None),
        ("PUT", "/options/order", {"row_version": version, "ids": list(options.values())}),
        ("PUT", "/scores", {"scores": [{"option_id": a, "criterion_id": cost, "score": 1}]}),
        ("PUT", f"/criteria/{look}/judgements", {"judgements": [{"preferred_id": a, "other_id": b, "strength": 2}]}),
    ]
    for method, path, body in writes:
        assert world.call(method, record, path, body).status_code == 409, (method, path)
    file = world.client.post(world.url(f"/{record}/options/{a}/files"), files={"file": ("a.txt", b"a", "text/plain")}, headers=world.headers)
    assert file.status_code == 409
    assert world.get(record)["row_version"] == version


def test_only_an_editor_writes_and_only_a_reader_of_the_project_reads(world, client, admin_token):
    record, options, criteria = _worked(world)
    _, reader = world.person("reader")
    _, lead = world.person("lead", "comparison_lead")
    body = {"scores": [{"option_id": options["North"], "criterion_id": criteria["Cost"], "score": 1}]}
    assert world.read(record, "/ranking", token=reader)["options"]
    assert world.call("PUT", record, "/scores", body, token=reader).status_code == 403
    assert world.call("POST", record, "/scores/confirm", {}, token=reader).status_code == 403
    world.ok(world.call("PUT", record, "/scores", body, token=lead))
    stranger = Matrix(client, admin_token, f"Elsewhere {uuid.uuid4().hex[:8]}")
    for path in ("/options", "/criteria", "/scores", "/ranking", "/weight-judgements"):
        assert world.call("GET", record, path, token=stranger.token).status_code in (403, 404), path
        # The comparison is not found through a project it does not belong to either.
        other = client.get(stranger.url(f"/{record}{path}"), headers=stranger.headers)
        assert other.status_code == 404, path


def test_a_part_of_another_comparison_is_never_accepted(world):
    record, options, criteria = _worked(world)
    other, other_options, other_criteria = _worked(world)
    assert world.score(record, {(other_options["North"], criteria["Cost"]): 1}).status_code == 404
    assert world.score(record, {(options["North"], other_criteria["Cost"]): 1}).status_code == 404
    assert world.call("DELETE", record, f"/options/{other_options['North']}").status_code == 404
    assert world.call("DELETE", record, f"/criteria/{other_criteria['Cost']}").status_code == 404
    assert _set_weights(world, record, "weight", {other_criteria["Cost"]: 2}).status_code == 404
    assert world.results(other)["North"] == ("ranked", 4.05, 1)


def test_an_options_file_is_read_only_through_its_comparison(world, client, admin_token):
    record, options, _ = _worked(world)
    path = world.url(f"/{record}/options/{options['North']}/files")
    asset = world.ok(client.post(path, files={"file": ("quote.txt", b"quote", "text/plain")}, headers=world.headers))
    assert [f["id"] for f in world.ok(client.get(path, headers=world.headers))] == [asset["id"]]
    assert world.ok(client.get(world.url(f"/{record}/files"), headers=world.headers)) == []
    assert world.read(record, "/options")["items"][0]["file_count"] == 1
    assert client.get(f"/api/v1/files/{asset['id']}", headers=world.headers).status_code == 200
    # A person of the same organisation who is not in the project may not read it.
    outsider_project = create_project(client, world.token, world.org["id"], f"Other {uuid.uuid4().hex[:6]}")
    email = f"outsider-{uuid.uuid4().hex[:8]}@example.com"
    world.member(email, project_id=outsider_project["id"])
    from tests.conftest import auth_headers, login

    outsider = auth_headers(login(client, email, "Password123!"))
    assert client.get(f"/api/v1/files/{asset['id']}", headers=outsider).status_code in (403, 404)
    world.ok(world.call("DELETE", record, f"/options/{options['North']}"))
    assert client.get(f"/api/v1/files/{asset['id']}", headers=world.headers).status_code == 404


def test_audit_events_hold_labels_and_values_and_never_a_rationale(world):
    record, options, criteria = _worked(world)
    secret = "The supplier is in dispute"
    world.ok(world.score(record, {(options["North"], criteria["Cost"]): 2}, rationale=secret))
    world.ok(world.call("PUT", record, f"/criteria/{criteria['Cost']}", {"label": "Cost", **SCALE, "description": secret}))
    world.ok(world.call("PUT", record, f"/options/{options['North']}", {"label": "North", "description": secret}))
    events = world.events(record)
    assert secret not in str([e.detail for e in events])
    [change] = [e for e in events if e.action == "scores_changed"][-1].detail["changes"]
    assert change == {"option": "North", "criterion": "Cost", "from": "5", "to": "2", "rationale_changed": True}
    assert {e.action for e in events} >= {"criterion_added", "option_added", "criterion_updated", "option_updated"}


def test_withheld_scores_give_no_result_and_accept_no_agreed_score(world):
    record, options, criteria = _worked(world)
    with SessionLocal() as db:
        db.get_one(OptionsComparison, uuid.UUID(record)).scoring_mode = ScoringMode.INDEPENDENT
        db.commit()
    ranking, grid, page = (world.read(record, p) for p in ("/ranking", "/scores", "/options"))
    assert ranking["scores_withheld"] and ranking["options"] == [] and {value for row in grid["values"] for value in row} == {None}
    assert all(o["cells"] == [] and o["result"] is None for o in page["items"])
    assert world.score(record, {(options["North"], criteria["Cost"]): 1}).status_code == 409
    refused = world.scoring(record, scale_max=4, existing_scores="keep")
    assert refused.status_code == 422 and "North" not in refused.text


# --- scale ------------------------------------------------------------------------------------------------------------


def _fill(record: str, options: int, criteria: int) -> list[float]:
    """Writes a complete matrix straight to the database; returns each option's expected total."""
    with SessionLocal() as db:
        comparison_id = uuid.UUID(record)
        wanted = [
            ComparisonCriterion(
                id=uuid.uuid4(), comparison_id=comparison_id, label=f"C{n}", position=n, weight=Decimal(n + 1),
                score_method=ScoreMethod.SCALE,
            )
            for n in range(criteria)
        ]
        listed = [ComparisonOption(id=uuid.uuid4(), comparison_id=comparison_id, label=f"O{n}", position=n) for n in range(options)]
        db.add_all([*wanted, *listed])
        db.flush()

        def value(o: int, c: int) -> int:
            return 1 + (o * 7 + c * 3 + o * c) % 5

        db.bulk_insert_mappings(ComparisonScore.__mapper__, [
            {"id": uuid.uuid4(), "option_id": option.id, "criterion_id": criterion.id, "score": value(o, c)}
            for o, option in enumerate(listed) for c, criterion in enumerate(wanted)
        ])
        db.commit()
    whole = sum(range(1, criteria + 1))
    return [sum((c + 1) * value(o, c) for c in range(criteria)) / whole for o in range(options)]


def test_a_large_matrix_is_ranked_across_pages_in_the_statements_of_a_small_one(world):
    small, large = world.create()["id"], world.create()["id"]
    _fill(small, 3, 2)
    totals = _fill(large, 1500, 50)
    paths: tuple[tuple[str, dict[str, Any]], ...] = (
        ("/options", {"limit": 200}), ("/options", {"limit": 200, "order": "rank"}), ("/ranking", {}), ("/scores", {}), ("/criteria", {}),
    )
    for path, query in paths:
        world.read(small, path, **query)
        with statements() as few:
            world.read(small, path, **query)
        with statements() as many:
            world.read(large, path, **query)
        assert len(many) == len(few), (path, query)

    ordered = [o for page in range(8) for o in world.read(large, "/options", order="rank", limit=200, offset=page * 200)["items"]]
    assert len({o["id"] for o in ordered}) == 1500
    for option in ordered:
        expected = totals[option["position"]]
        assert float(option["result"]["total"]) == pytest.approx(expected, abs=0.001)
        assert option["result"]["rank"] == 1 + sum(round(t, 9) > round(expected, 9) for t in totals)


def test_a_bulk_write_costs_the_statements_of_one_cell(world):
    record = world.create()["id"]
    criteria = [world.criterion(record, f"C{n}") for n in range(4)]
    options = [world.option(record, f"O{n}") for n in range(10)]
    world.ok(world.score(record, {(options[0], criteria[0]): 1}))
    with statements() as one:
        world.ok(world.score(record, {(options[0], criteria[0]): 2}))
    with statements() as many:
        world.ok(world.score(record, {(o, c): 3 for o in options for c in criteria}))
    # Inserting the new cells is one statement more than updating the one that exists.
    assert len(many) <= len(one) + 2
