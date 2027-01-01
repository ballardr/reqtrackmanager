"""
Tests for independent scoring through the HTTP API: evaluators and their assignments, submission, what is sealed and from
whom, opening and reopening, moderation and agreed scores, withdrawn evaluators, changes made while people score, the change
of mode, the moderation setting, group deletion, the bundle, and the statements a larger panel costs.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import io
import re
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.models.project import Project
from app.models.requirement import BaselineItem
from app.modules.decisions.comparisons import part_export
from app.modules.decisions.comparisons.enums import ModerationBy
from app.modules.decisions.comparisons.models import OptionsComparison, OrganizationComparisonSettings
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import Matrix, statements
from app.modules.decisions.tests.test_comparison_references import _rename_requirement
from tests.conftest import auth_headers, create_org_group, create_org_user, create_project_group

#: Values no response may hold while they are sealed.
SECRET_SCORE, SECRET_REASON = 4.321, "The supplier is near insolvency"
SETTINGS = "/api/v1/projects/{}/modules/decisions/comparison-settings"
INDEPENDENT: dict[str, Any] = {"scoring_mode": "independent"}


class Panel(Matrix):
    """A `Matrix` with the endpoints of independent scoring. A person is a `(user id, token)` pair."""

    def panel(self, *people: tuple[str, str], options: int = 2, criteria: int = 2) -> tuple[str, list[str], list[str], list[str]]:
        """A comparison these people score independently: `(id, options, criteria, evaluators)`."""
        record = self.create()["id"]
        rows = [self.option(record, f"Option {n}") for n in range(options)]
        columns = [self.criterion(record, f"Criterion {n}") for n in range(criteria)]
        self.ok(self.scoring(record, **INDEPENDENT))
        return record, rows, columns, [self.evaluator(record, user_id) for user_id, _ in people]

    def add(self, record: str, principal_id: str, kind: str = "user", *, token: str | None = None, **values: Any):
        """The response to adding an evaluator."""
        return self.call("POST", record, "/evaluators", {"evaluator": {"type": kind, "id": principal_id}, **values}, token=token)

    def evaluator(self, record: str, principal_id: str, kind: str = "user", **values: Any) -> str:
        return self.ok(self.add(record, principal_id, kind, **values))["evaluator_ids"][0]

    def give(self, record: str, evaluator: str, token: str, cells: dict[tuple[str, str], float | str | None], **shared: Any):
        """The response to an evaluator's own scores, as `score` writes agreed ones."""
        return self.call("PUT", record, f"/evaluators/{evaluator}/scores", {"scores": [
            {"option_id": o, "criterion_id": c, ("result" if isinstance(value, str) else "score"): value, **shared}
            for (o, c), value in cells.items()
        ]}, token=token)

    def submit(self, record: str, evaluator: str, token: str):
        return self.call("POST", record, f"/evaluators/{evaluator}/submit", token=token)

    def open(self, record: str, reason: str | None = None, *, token: str | None = None):
        return self.call(
            "POST", record, "/scoring/open", {"row_version": self.get(record)["row_version"], "reason": reason}, token=token,
        )

    def listed(self, record: str, *, token: str | None = None) -> dict[str, dict[str, Any]]:
        return {e["id"]: e for e in self.read(record, "/evaluators", token=token)["items"]}

    def cells(self, record: str, *, token: str | None = None, **query: Any) -> dict[tuple[str, str], dict[str, Any]]:
        return {(c["option_id"], c["criterion_id"]): c for c in self.read(record, "/moderation", token=token, **query)["items"]}

    def agree(self, record: str, cells: dict[tuple[str, str], float | str | None], *, token: str | None = None, **shared: Any):
        """The response to agreed scores by this person."""
        return self.call("PUT", record, "/scores", {"scores": [
            {"option_id": o, "criterion_id": c, ("result" if isinstance(value, str) else "score"): value, **shared}
            for (o, c), value in cells.items()
        ]}, token=token)

    def settings(self, *, organisation: bool = False, **values: Any):
        base = f"{self.org_modules}/comparison-settings" if organisation else SETTINGS.format(self.project["id"])
        return self.client.put(base, json=values, headers=self.headers)


@pytest.fixture
def world(client, admin_token) -> Panel:
    return Panel(client, admin_token, f"Panel {uuid.uuid4().hex[:8]}")


def _grid(options: list[str], criteria: list[str], value: float) -> dict[tuple[str, str], float | str | None]:
    return {(o, c): value for o in options for c in criteria}


def _scored(world: Panel, *values: float, criteria: int = 1) -> tuple[str, list[str], list[str], list[str], list[tuple[str, str]]]:
    """A comparison whose evaluators gave every cell one value each and submitted, opened: with the evaluators and people."""
    people = [world.person(f"e{n}") for n in range(len(values))]
    record, options, columns, evaluators = world.panel(*people, criteria=criteria)
    for evaluator, (_, token), value in zip(evaluators, people, values, strict=True):
        world.ok(world.give(record, evaluator, token, _grid(options, columns, value)))
        world.ok(world.submit(record, evaluator, token))
    world.ok(world.open(record))
    return record, options, columns, evaluators, people


# --- sealed scores ----------------------------------------------------------------------------------------------------


def _reads(world: Panel, record: str, options: list[str], criteria: list[str], evaluators: list[str]) -> list[str]:
    """Every GET address of the API that is below the comparison, or names a record of any type, filled in."""
    project = world.project["id"]
    ids = {
        "project_id": project, "comparison_id": record, "option_id": options[0], "criterion_id": criteria[-1],
        "evaluator_id": evaluators[0], "artefact_type": TYPE, "artefact_id": record, "record_type": TYPE, "record_id": record,
        "version_number": "1",
    }
    found = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if "GET" not in getattr(route, "methods", ()) or not path.startswith("/api/v1/projects/{project_id}"):
            continue
        names = set(re.findall(r"\{(\w+)\}", path))
        if names <= set(ids) and ("/comparisons" in path or names & {"artefact_type", "record_type"}):
            found.append(path.format(**ids))
    assert any(path.endswith("/activity") for path in found) and any(path.endswith("/scores") for path in found)
    return [*found, f"/api/v1/projects/{project}/modules/decisions/comparisons/{record}/options?order=rank"]


def test_while_sealed_nobody_else_learns_that_or_what_an_evaluator_scored(world):
    first, second, moderator = world.person("first"), world.person("second"), world.person("moderator", "comparison_lead")
    _, reader = world.person("reader")
    record, options, criteria, evaluators = world.panel(first, second)
    pairs = world.criterion(record, "Look", score_method="pairwise")
    [evidence] = world.records("requirement")
    world.ok(world.edit(record, moderator={"type": "user", "id": moderator[0]}))
    others = {"owner and administrator": world.token, "evaluator": second[1], "moderator": moderator[1], "reader": reader}
    addresses = _reads(world, record, options, [*criteria, pairs], evaluators)

    def everything() -> dict[tuple[str, str], tuple[int, str]]:
        found = {}
        for who, token in others.items():
            for address in addresses:
                resp = world.client.get(address, headers=auth_headers(token))
                # A spreadsheet or document holds the time it was made.
                body = re.sub(r'"generated_at":"[^"]*"', "", resp.text) if "json" in resp.headers.get("content-type", "") else ""
                assert SECRET_REASON not in resp.text and str(SECRET_SCORE) not in resp.text, (who, address)
                if not address.endswith("/activity"):
                    found[who, address] = (resp.status_code, body)
        return found

    before = everything()
    world.ok(world.give(record, evaluators[0], first[1], {(options[0], criteria[0]): SECRET_SCORE}, rationale=SECRET_REASON, evidence=[evidence]))
    world.ok(world.call("PUT", record, f"/evaluators/{evaluators[0]}/criteria/{pairs}/judgements", {
        "judgements": [{"preferred_id": options[0], "other_id": options[1], "strength": 7, "rationale": SECRET_REASON}],
    }, token=first[1]))
    world.ok(world.ai("PUT", record, f"/evaluators/{evaluators[0]}/scores", {"scores": [
        {"option_id": options[1], "criterion_id": criteria[0], "score": SECRET_SCORE, "rationale": SECRET_REASON},
    ]}, token=first[1]))
    after = everything()
    for path in (f"orgs/{world.org['id']}/audit-log", f"orgs/{world.org['id']}/audit-log/export", f"projects/{world.project['id']}/changes",
                 f"projects/{world.project['id']}/changes/export", f"orgs/{world.org['id']}/export"):
        resp = world.client.get(f"/api/v1/{path}", headers=world.headers)
        assert resp.status_code == 200 and SECRET_REASON not in resp.text and str(SECRET_SCORE) not in resp.text, path
    assert [key for key in before if before[key] != after[key]] == []

    mine = f"/evaluators/{evaluators[0]}"
    for path in (f"{mine}/scores", f"{mine}/criteria/{pairs}/judgements", f"{mine}/criteria/{pairs}/judgements/question", f"{mine}/proposals"):
        assert {world.call("GET", record, path, token=token).status_code for token in others.values()} == {403}
    assert {world.call("GET", record, "/moderation", token=token).status_code for token in others.values()} == {409}
    entered = [e for e in world.events(record) if e.action == "evaluator_scores_entered"]
    by = {"evaluator": {"type": "user", "id": first[0]}}
    assert [e.detail for e in entered] == [by, by, {**by, "via": "mcp"}]
    own = world.read(record, f"/evaluators/{evaluators[0]}/scores", token=first[1])
    assert float(own["items"][0]["cells"][0]["score"]) == SECRET_SCORE and own["is_editable"]
    assert own["items"][0]["cells"][0]["evidence"][0]["record_id"] == evidence["id"]


def test_the_bundle_and_a_baseline_hold_no_sealed_score(world):
    person = world.person("first")
    record, options, criteria, [evaluator] = world.panel(person)
    world.ok(world.give(record, evaluator, person[1], {(options[0], criteria[0]): SECRET_SCORE}, rationale=SECRET_REASON))
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as packed:
        text = "".join(packed.read(name).decode("utf-8", "ignore") for name in packed.namelist())
    assert "scores_withheld" in text and str(SECRET_SCORE) not in text and SECRET_REASON not in text
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/baselines", json={"label": "Sealed", "item_types": [TYPE]}, headers=world.headers,
    ))
    with SessionLocal() as db:
        snapshot = str(db.scalars(select(BaselineItem.snapshot).where(BaselineItem.item_id == uuid.UUID(record))).one())
    assert str(SECRET_SCORE) not in snapshot and SECRET_REASON not in snapshot and person[0] not in snapshot


def test_a_changed_record_does_not_reveal_that_a_sealed_score_names_it(world):
    person = world.person("first")
    record, options, criteria, [evaluator] = world.panel(person)
    [evidence] = world.records("requirement")
    world.ok(world.give(record, evaluator, person[1], {(options[0], criteria[0]): 3}, evidence=[evidence]))
    seen = len(world.events(record))
    _rename_requirement(world, evidence, "Changed")
    assert len(world.events(record)) == seen and world.ranking(record)["needs_reassessment"] == 0
    [cell] = world.read(record, f"/evaluators/{evaluator}/scores", token=person[1])["items"][0]["cells"][:1]
    assert cell["needs_reassessment_since"]


def test_a_refusal_while_sealed_is_the_same_whether_or_not_anyone_scored(world):
    person = world.person("first")
    record, options, criteria, [evaluator] = world.panel(person)

    def refusals() -> list[tuple[int, str]]:
        kind = {"label": "Criterion 0", "kind": "mandatory"}
        return [(r.status_code, r.text) for r in (
            world.scoring(record, scale_max=4), world.call("PUT", record, f"/criteria/{criteria[0]}", kind),
            world.agree(record, {(options[0], criteria[0]): 3}), world.move(record, "conclude"),
        )]

    world.ok(world.move(record, "start"))
    before = refusals()
    world.ok(world.give(record, evaluator, person[1], _grid(options, criteria, 5)))
    assert refusals() == before and {code for code, _ in before} == {409, 422}
    world.ok(world.scoring(record, scale_max=10))


# --- evaluators and assignment ----------------------------------------------------------------------------------------


def test_a_group_is_added_as_one_evaluator_or_as_each_of_its_members(world, client):
    (one, one_token), (two, two_token) = world.person("one"), world.person("two")
    group = create_org_group(client, world.token, world.org["id"], "Panel", users=[one, two])
    record, options, criteria, _ = world.panel()
    together = world.evaluator(record, group, "org_group")
    world.ok(world.give(record, together, one_token, _grid(options, criteria, 4)))
    shared = world.read(record, f"/evaluators/{together}/scores", token=two_token)
    assert {float(c["score"]) for row in shared["items"] for c in row["cells"]} == {4.0}
    world.ok(world.submit(record, together, two_token))

    apart = world.panel()[0]
    added = world.ok(world.add(apart, group, "org_group", each_member=True))
    assert len(added["evaluator_ids"]) == 2
    late, _ = world.person("late")
    world.ok(client.post(f"/api/v1/orgs/{world.org['id']}/groups/{group}/members", json={"user_id": late}, headers=world.headers))
    assert {e["evaluator"]["id"] for e in world.listed(apart).values()} == {one, two}
    again = world.ok(world.add(apart, group, "org_group", each_member=True))
    assert len(again["evaluator_ids"]) == 1 and "Listed already" in again["notices"][0]
    twice = world.ok(world.add(apart, group, "org_group"))
    assert any("count twice" in n for n in twice["notices"])


def test_a_project_group_can_evaluate_and_an_outsider_is_pointed_out(world, client):
    member, token = world.person("member")
    group = create_project_group(client, world.token, world.project["id"], "Reviewers", users=[member])
    record, options, criteria, _ = world.panel()
    evaluator = world.evaluator(record, group, "project_group")
    world.ok(world.give(record, evaluator, token, {(options[0], criteria[0]): 2}))
    outside = create_org_user(client, world.token, world.org["id"], f"outside-{uuid.uuid4().hex[:6]}@example.com")
    assert any("no role in the project" in n for n in world.ok(world.add(record, outside))["notices"])


def test_who_may_be_added_and_by_whom(world, monkeypatch):
    (one, one_token), (two, _) = world.person("one"), world.person("two")
    record, _, criteria, _ = world.panel()
    assert world.add(record, one, token=one_token).status_code == 403
    assert world.add(record, str(uuid.uuid4())).status_code == 400
    assert world.add(record, one, each_member=True).status_code == 422
    assert world.add(record, one, criterion_ids=[str(uuid.uuid4())]).status_code == 404
    world.evaluator(record, one)
    assert world.add(record, one).status_code == 409
    monkeypatch.setattr(get_settings(), "assessment_max_evaluators", 1)
    assert "at most 1 evaluators" in world.add(record, two, criterion_ids=criteria[:1]).text


def test_an_evaluator_scores_only_the_criteria_assigned_to_them(world):
    person = world.person("cost")
    record, options, criteria, _ = world.panel()
    evaluator = world.evaluator(record, person[0], criterion_ids=[criteria[0]])
    assert world.give(record, evaluator, person[1], {(options[0], criteria[1]): 3}).status_code == 403
    world.ok(world.give(record, evaluator, person[1], _grid(options, criteria[:1], 3)))
    page = world.read(record, f"/evaluators/{evaluator}/scores", token=person[1])
    assert [c["criterion_id"] for c in page["items"][0]["cells"]] == [criteria[0]]
    world.ok(world.submit(record, evaluator, person[1]))
    added = world.ok(world.call("PUT", record, f"/evaluators/{evaluator}", {"criterion_ids": criteria}))
    assert "submit their scores again" in added["notices"][0] and world.listed(record)[evaluator]["submitted_at"] is None
    taken = world.ok(world.call("PUT", record, f"/evaluators/{evaluator}", {"criterion_ids": [criteria[1]]}))
    assert "is deleted" in taken["notices"][0]
    world.ok(world.call("PUT", record, f"/evaluators/{evaluator}", {"criterion_ids": []}))
    assert world.listed(record, token=person[1])[evaluator]["missing"] == dict.fromkeys(criteria, 2)
    assert world.listed(record)[evaluator]["missing"] is None


def test_only_the_evaluator_writes_their_scores(world):
    first, second = world.person("first"), world.person("second")
    record, options, criteria, [mine, _] = world.panel(first, second)
    for token in (second[1], world.token):
        assert world.give(record, mine, token, {(options[0], criteria[0]): 1}).status_code == 403
        assert world.submit(record, mine, token).status_code == 403


def test_an_evaluator_is_removed_before_submitting_and_withdrawn_afterwards(world):
    first, second = world.person("first"), world.person("second")
    record, options, criteria, [mine, theirs] = world.panel(first, second)
    world.ok(world.give(record, mine, first[1], {(options[0], criteria[0]): 3}))
    world.ok(world.call("DELETE", record, f"/evaluators/{mine}"))
    world.ok(world.give(record, theirs, second[1], _grid(options, criteria, 3)))
    world.ok(world.submit(record, theirs, second[1]))
    assert world.call("DELETE", record, f"/evaluators/{theirs}").status_code == 409
    world.ok(world.call("POST", record, f"/evaluators/{theirs}/withdraw", {"reason": "Left the project"}))
    assert world.add(record, second[0]).status_code == 409
    assert world.give(record, theirs, second[1], {(options[0], criteria[0]): 1}).status_code == 409
    world.ok(world.call("POST", record, f"/evaluators/{theirs}/reinstate"))
    assert world.listed(record)[theirs]["submitted_at"] is None


# --- submission and opening -------------------------------------------------------------------------------------------


def test_a_submission_needs_every_assigned_score_and_locks_them(world):
    person = world.person("first")
    record, options, [cost, fit], [evaluator] = world.panel(person)
    rule = world.criterion(record, "Certified", kind="mandatory")
    look = world.criterion(record, "Look", score_method="pairwise")
    world.ok(world.give(record, evaluator, person[1], {**_grid(options, [cost], 3), (options[0], fit): 2, (options[0], rule): "pass"}))
    refused = world.submit(record, evaluator, person[1])
    assert refused.status_code == 422
    assert all(said in refused.text for said in ("Criterion 1", "Certified", "Look")) and "Criterion 0" not in refused.text
    world.ok(world.give(record, evaluator, person[1], {(options[1], fit): 2, (options[1], rule): "not_assessed"}))
    world.ok(world.call("PUT", record, f"/evaluators/{evaluator}/criteria/{look}/judgements", {
        "judgements": [{"preferred_id": options[0], "other_id": options[1], "strength": 3}],
    }, token=person[1]))
    version = world.get(record)["row_version"]
    world.ok(world.submit(record, evaluator, person[1]))
    assert world.get(record)["row_version"] == version
    assert world.give(record, evaluator, person[1], {(options[0], cost): 1}).status_code == 409
    assert world.submit(record, evaluator, person[1]).status_code == 409
    world.ok(world.call("POST", record, f"/evaluators/{evaluator}/withdraw-submission", token=person[1]))
    world.ok(world.give(record, evaluator, person[1], {(options[0], cost): 1}))


def test_opening_before_everyone_submitted_needs_a_reason_and_counts_what_was_entered(world):
    first, second = world.person("first"), world.person("second")
    record, options, criteria, [mine, theirs] = world.panel(first, second, criteria=1)
    world.ok(world.give(record, mine, first[1], _grid(options, criteria, 2)))
    world.ok(world.submit(record, mine, first[1]))
    world.ok(world.give(record, theirs, second[1], {(options[0], criteria[0]): 4}))
    refused = world.open(record)
    assert refused.status_code == 422 and "second" in refused.text and "first" not in refused.text
    opened = world.ok(world.open(record, "The deadline has passed"))
    assert "second" in opened["notices"][0]
    cell = world.cells(record)[(options[0], criteria[0])]
    assert float(cell["mean"]) == 3 and [v["is_submitted"] for v in cell["values"]] == [True, False]
    event = world.events(record)[-1]
    assert event.action == "scoring_opened" and event.detail == {
        "evaluators": 2, "outstanding": [{"type": "user", "id": second[0]}], "comment": "The deadline has passed",
    }
    assert world.get(record)["scoring_opened_reason"] == "The deadline has passed"
    assert world.open(record).status_code == 409
    assert world.give(record, theirs, second[1], {(options[1], criteria[0]): 1}).status_code == 409


def test_an_option_or_criterion_added_while_people_score_returns_their_submissions(world):
    first, second = world.person("first"), world.person("second")
    record, options, criteria, [everything] = world.panel(first)
    limited = world.evaluator(record, second[0], criterion_ids=[criteria[0]])
    for evaluator, (_, token), columns in ((everything, first, criteria), (limited, second, criteria[:1])):
        world.ok(world.give(record, evaluator, token, _grid(options, columns, 3)))
        world.ok(world.submit(record, evaluator, token))
    added = world.ok(world.call("POST", record, "/criteria", {"label": "New"}))
    assert "first" in added["notices"][0] and "second" not in added["notices"][0]
    assert [world.listed(record)[e]["submitted_at"] is None for e in (everything, limited)] == [True, False]
    assert world.listed(record, token=first[1])[everything]["missing"] == {added["criterion_id"]: 2}
    late = world.ok(world.call("POST", record, "/options", {"label": "Late"}))
    assert "second" in late["notices"][0] and world.listed(record)[limited]["submitted_at"] is None
    assert world.events(record)[-1].detail["submissions_reopened"] == [{"type": "user", "id": second[0]}]


# --- moderation -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("other", "marked"), [(3.999, False), (4, True), (4.5, True)])
def test_a_cell_is_marked_from_the_spread_threshold(world, other, marked):
    record, options, criteria, _, _ = _scored(world, 2, other)
    cell = world.cells(record)[(options[0], criteria[0])]
    assert cell["is_marked"] is marked and len(world.cells(record, show="marked")) == (2 if marked else 0)
    world.ok(world.scoring(record, spread_threshold=5))
    assert not world.cells(record)[(options[0], criteria[0])]["is_marked"]


def test_the_mean_is_provisional_until_every_cell_is_agreed(world):
    record, options, criteria, _, _ = _scored(world, 3, 4)
    ranking = world.ranking(record)
    assert ranking["is_provisional"] and ranking["scoring_stage"] == "moderation" and ranking["unagreed_cells"] == 2
    assert [float(o["total"]) for o in ranking["options"]] == [3.5, 3.5]
    page = world.read(record, "/options")
    assert page["is_provisional"] and page["items"][0]["cells"][0]["is_provisional"]
    world.ok(world.agree(record, {(options[0], criteria[0]): 4}))
    assert world.results(record) == {"Option 0": ("ranked", 4.0, 1), "Option 1": ("ranked", 3.5, 2)}
    assert list(world.cells(record, show="unagreed")) == [(options[1], criteria[0])]
    world.ok(world.agree(record, {(options[1], criteria[0]): 3}))
    ranking = world.ranking(record)
    assert not ranking["is_provisional"] and ranking["scoring_stage"] == "agreed"
    world.ok(world.agree(record, {(options[1], criteria[0]): None}))
    assert world.ranking(record)["scoring_stage"] == "moderation"


def test_an_agreed_score_needs_a_rationale_outside_the_range_or_where_evaluators_differ(world):
    record, options, criteria, _, _ = _scored(world, 3, 4)
    cell = (options[0], criteria[0])
    outside = world.agree(record, {cell: 5})
    assert outside.status_code == 422 and "outside the range" in outside.text
    world.ok(world.agree(record, {cell: 5}, rationale="The reference site was visited."))
    cleared = world.call("PUT", record, "/scores", {"scores": [{"option_id": cell[0], "criterion_id": cell[1], "rationale": None}]})
    assert cleared.status_code == 422
    world.ok(world.agree(record, {(options[1], criteria[0]): 3}))
    apart, options, criteria, _, _ = _scored(world, 1, 5)
    assert "differ" in world.agree(apart, {(options[0], criteria[0]): 3}).text
    world.ok(world.agree(apart, {(options[0], criteria[0]): 3}, rationale="Agreed after discussion."))


def test_a_mandatory_result_is_offered_only_when_every_evaluator_gave_it(world):
    first, second = world.person("first"), world.person("second")
    record, options, _, [mine, theirs] = world.panel(first, second, criteria=0)
    rule = world.criterion(record, "Certified", kind="mandatory")
    world.ok(world.give(record, mine, first[1], {(options[0], rule): "pass", (options[1], rule): "pass"}))
    world.ok(world.give(record, theirs, second[1], {(options[0], rule): "pass", (options[1], rule): "fail"}))
    world.ok(world.open(record, "Ready"))
    cells = world.cells(record)
    assert cells[(options[0], rule)]["unanimous_result"] == "pass" and not cells[(options[0], rule)]["is_marked"]
    assert cells[(options[1], rule)]["unanimous_result"] is None and cells[(options[1], rule)]["is_marked"]
    assert [r[0] for r in world.results(record).values()] == ["passed", "incomplete"]
    assert world.agree(record, {(options[1], rule): "fail"}).status_code == 422
    world.ok(world.agree(record, {(options[0], rule): "pass"}))
    assert world.agree(record, {(options[0], rule): "fail"}).status_code == 422
    world.ok(world.agree(record, {(options[1], rule): "fail"}, rationale="The certificate has expired."))
    assert world.ranking(record)["scoring_stage"] == "agreed"


def test_evaluators_judge_in_pairs_and_the_panel_agrees_answers_or_scores(world):
    first, second = world.person("first"), world.person("second")
    record, [a, b], _, evaluators = world.panel(first, second, criteria=0)
    look = world.criterion(record, "Look", score_method="pairwise")
    for evaluator, (_, token), strength in zip(evaluators, (first, second), (1, 5), strict=True):
        world.ok(world.call("PUT", record, f"/evaluators/{evaluator}/criteria/{look}/judgements", {
            "judgements": [{"preferred_id": a, "other_id": b, "strength": strength}],
        }, token=token))
        world.ok(world.submit(record, evaluator, token))
    world.ok(world.open(record))
    cell = world.cells(record)[(b, look)]
    assert [float(v["score"]) for v in cell["values"]] == [5, 1] and float(cell["mean"]) == 3 and cell["is_marked"]
    path = f"/criteria/{look}/judgements"
    assert world.judge(record, path, (a, b, 2)).status_code == 422
    assert world.agree(record, {(b, look): 3}).status_code == 422
    world.ok(world.agree(record, {(b, look): 3, (a, look): 5}, rationale="Agreed after a demonstration."))
    assert world.ranking(record)["scoring_stage"] == "agreed" and world.results(record)["Option 1"][1] == 3
    replaced = world.ok(world.call("PUT", record, path, {
        "judgements": [{"preferred_id": a, "other_id": b, "strength": 2, "rationale": "Seen side by side."}],
    }))
    assert "replaced" in replaced["notices"][0] and world.results(record)["Option 1"][1] == 2.5


def test_a_withdrawn_evaluator_is_left_out_of_the_mean_and_stays_readable(world):
    record, options, criteria, evaluators, people = _scored(world, 1, 3, 4)
    cell = (options[0], criteria[0])
    assert float(world.cells(record)[cell]["mean"]) == 2.667
    world.ok(world.call("POST", record, f"/evaluators/{evaluators[0]}/withdraw", {"reason": "Conflict of interest"}))
    after = world.cells(record)[cell]
    assert (float(after["mean"]), float(after["spread"]), after["is_marked"]) == (3.5, 1, False)
    assert [v["is_counted"] for v in after["values"]] == [False, True, True]
    assert world.call("GET", record, "/moderation", token=people[0][1]).json()["shows_individual"] is False
    world.ok(world.call("POST", record, f"/evaluators/{evaluators[0]}/reinstate"))
    assert float(world.cells(record)[cell]["mean"]) == 2.667


def test_a_reader_outside_the_panel_sees_the_mean_and_spread_and_no_single_score(world):
    record, options, criteria, evaluators, people = _scored(world, 1, 4)
    _, reader = world.person("reader")
    page = world.read(record, "/moderation", token=reader)
    [cell, _] = page["items"]
    assert not page["shows_individual"] and cell["values"] == [] and cell["lowest"] is None and cell["highest"] is None
    assert float(cell["mean"]) == 2.5 and float(cell["spread"]) == 3
    assert world.call("GET", record, f"/evaluators/{evaluators[0]}/scores", token=reader).status_code == 403
    assert len(world.cells(record, token=people[1][1])[(options[0], criteria[0])]["values"]) == 2
    world.ok(world.call("GET", record, f"/evaluators/{evaluators[0]}/scores", token=people[1][1]))


# --- reopening and the change of mode ---------------------------------------------------------------------------------


def test_scoring_is_reopened_with_a_reason_and_the_comparison_is_marked(world):
    record, options, criteria, [mine, theirs], people = _scored(world, 3, 4)
    world.ok(world.agree(record, {(options[0], criteria[0]): 4}))
    assert world.versioned("POST", record, "/scoring/reopen").status_code == 422
    world.ok(world.versioned("POST", record, "/scoring/reopen", reason="New prices", evaluator_ids=[mine]))
    assert world.get(record)["rescored_after_opening"] and world.ranking(record)["scores_withheld"]
    assert world.give(record, theirs, people[1][1], {(options[0], criteria[0]): 1}).status_code == 409
    assert world.call("DELETE", record, f"/evaluators/{mine}").status_code == 409
    assert world.call("PUT", record, f"/evaluators/{mine}", {"criterion_ids": [world.criterion(record, "Other")]}).status_code == 409
    world.ok(world.give(record, mine, people[0][1], {(options[0], criteria[0]): 5}))
    world.ok(world.open(record, "Prices are in"))
    ranking = world.ranking(record)
    assert ranking["rescored_after_opening"] and ranking["needs_reassessment"] == 1
    world.ok(world.agree(record, {(options[0], criteria[0]): 4}))
    assert world.ranking(record)["needs_reassessment"] == 0


def test_agreed_scores_are_kept_and_withheld_when_scoring_becomes_independent(world):
    person = world.person("first")
    record = world.create()["id"]
    option, criterion = world.option(record, "A"), world.criterion(record, "Cost")
    world.ok(world.score(record, {(option, criterion): 2}))
    refused = world.scoring(record, **INDEPENDENT)
    assert refused.status_code == 409 and refused.json()["detail"]["confirm_with"] == "confirm_mode_change"
    assert world.get(record)["scoring_mode"] == "agreed"
    changed = world.ok(world.scoring(record, **INDEPENDENT, confirm_mode_change=True))
    assert "kept as agreed scores" in changed["notices"][0] and world.ranking(record)["options"] == []
    evaluator = world.evaluator(record, person[0])
    world.ok(world.give(record, evaluator, person[1], {(option, criterion): 4}))
    assert world.scoring(record, scoring_mode="agreed").status_code == 409
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(world.open(record))
    cell = world.cells(record)[(option, criterion)]
    assert (float(cell["agreed_score"]), float(cell["mean"])) == (2, 4)


def test_scoring_becomes_direct_only_once_opened_and_keeps_the_evaluators_scores(world):
    record, options, criteria, evaluators, _ = _scored(world, 3, 4)
    world.ok(world.agree(record, {(options[0], criteria[0]): 4}))
    changed = world.ok(world.scoring(record, scoring_mode="agreed"))
    assert "1 cell has no agreed score" in changed["notices"][0]
    assert world.results(record) == {"Option 0": ("ranked", 4.0, 1), "Option 1": ("incomplete", None, None)}
    assert len(world.read(record, f"/evaluators/{evaluators[0]}/scores")["items"]) == 2
    world.ok(world.scoring(record, **INDEPENDENT))
    assert world.ranking(record)["scoring_stage"] == "moderation" and world.results(record)["Option 1"][1] == 3.5


def test_a_sealed_comparison_is_not_concluded_and_an_unagreed_one_is(world):
    record, _, _, _ = world.panel()
    world.ok(world.move(record, "start"))
    assert world.move(record, "conclude").status_code == 409
    world.ok(world.open(record, "Scored in a workshop"))
    world.ok(world.move(record, "conclude"))
    assert world.versioned("POST", record, "/scoring/reopen", reason="Again").status_code == 409


# --- two people at once -----------------------------------------------------------------------------------------------


def test_two_evaluators_and_two_members_of_a_group_can_save_at_once(world, client):
    first, second = world.person("first"), world.person("second")
    group = create_org_group(client, world.token, world.org["id"], "Both", users=[first[0], second[0]])
    record, options, criteria, [mine, theirs] = world.panel(first, second)
    together = world.evaluator(record, group, "org_group")
    jobs = [
        (mine, first[1], criteria[0], 1), (theirs, second[1], criteria[0], 2),
        (together, first[1], criteria[0], 3), (together, second[1], criteria[1], 4), (together, second[1], criteria[0], 3),
    ]
    with ThreadPoolExecutor(len(jobs)) as pool:
        answers = list(pool.map(lambda j: world.give(record, j[0], j[1], {(options[0], j[2]): j[3]}).status_code, jobs))
    assert answers == [200] * len(jobs)
    world.ok(world.open(record, "Ready"))
    cells = world.cells(record)
    assert [float(v["score"]) for v in cells[(options[0], criteria[0])]["values"]] == [1, 2, 3]
    assert [float(v["score"]) for v in cells[(options[0], criteria[1])]["values"]] == [4]


# --- who moderates ----------------------------------------------------------------------------------------------------


def test_the_moderation_setting_decides_who_opens_and_agrees(world):
    moderator, owner = world.person("moderator"), world.person("owner")
    record, options, criteria, _ = world.panel(criteria=1)
    _, reader = world.person("reader")
    world.ok(world.edit(record, owner={"type": "user", "id": owner[0]}, moderator={"type": "user", "id": moderator[0]}))
    assert world.open(record, "Go", token=reader).status_code == 403
    world.ok(world.settings(moderation_by="moderator"))
    for token in (owner[1], world.token):
        assert world.open(record, "Go", token=token).status_code == 403
    world.ok(world.open(record, "Go", token=moderator[1]))
    assert world.agree(record, {(options[0], criteria[0]): 3}).status_code == 403
    world.ok(world.agree(record, {(options[0], criteria[0]): 3}, token=moderator[1]))
    world.ok(world.settings(moderation_by=None))
    world.ok(world.agree(record, {(options[1], criteria[0]): 3}, token=owner[1]))
    assert not world.read(record, "/evaluators", token=reader)["may_moderate"]


def test_the_owner_moderates_where_nobody_is_named(world):
    owner = world.person("owner")
    record, _, _, _ = world.panel()
    world.ok(world.edit(record, owner={"type": "user", "id": owner[0]}))
    world.ok(world.settings(moderation_by="moderator"))
    assert world.open(record, "Go").status_code == 403
    world.ok(world.open(record, "Go", token=owner[1]))


def test_a_setting_comes_from_the_project_then_the_organisation_then_the_default(world):
    url = SETTINGS.format(world.project["id"])

    def in_effect() -> tuple[str, str]:
        found = world.ok(world.client.get(url, headers=world.headers))
        return found["moderation_by"], found["moderation_by_source"]

    assert in_effect() == ("editors", "default")
    changed = world.ok(world.settings(organisation=True, moderation_by="moderator"))
    assert changed["own_moderation_by"] == "moderator" and changed["own_concluded_counts_as_approved"] is None
    assert in_effect() == ("moderator", "organization")
    world.ok(world.settings(moderation_by="editors"))
    assert in_effect() == ("editors", "project")
    world.ok(world.settings(concluded_counts_as_approved=True))
    assert in_effect() == ("editors", "project")
    world.ok(world.settings(moderation_by=None))
    assert in_effect() == ("moderator", "organization")
    _, token = world.person("lead", "comparison_lead")
    org_url = f"{world.org_modules}/comparison-settings"
    assert world.client.put(org_url, json={"moderation_by": "editors"}, headers=auth_headers(token)).status_code == 403


# --- groups that are deleted, the bundle and the cost -----------------------------------------------------------------


def test_deleting_a_group_asks_about_unfinished_evaluators_and_keeps_submitted_ones(world, client):
    person = world.person("first")
    group = create_org_group(client, world.token, world.org["id"], "Panel", users=[person[0]])
    record, options, criteria, _ = world.panel()
    evaluator = world.evaluator(record, group, "org_group")
    url = f"/api/v1/orgs/{world.org['id']}/groups/{group}"
    blocked = client.delete(url, headers=world.headers)
    assert blocked.status_code == 409 and "options comparison evaluators" in blocked.text
    world.ok(world.give(record, evaluator, person[1], _grid(options, criteria, 3)))
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(client.delete(url, headers=world.headers))
    assert world.listed(record)[evaluator]["evaluator"]["exists"] is False
    world.ok(world.open(record))
    assert float(world.cells(record)[(options[0], criteria[0])]["mean"]) == 3


def _restore(world: Panel) -> tuple[dict[str, Any], str]:
    """Exports the project and imports it; `world` then points at the copy: `(the import's answer, the new comparison)`."""
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    imported = world.ok(world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=world.headers,
    ))
    world.project = imported["project"]
    [copy] = world.ok(world.client.get(world.url(), headers=world.headers))
    return imported, copy["id"]


def _said(page: dict[str, Any]) -> list[Any]:
    """The moderation page without identifiers."""
    kept = ("option_label", "criterion_label", "mean", "spread", "is_marked", "agreed_score", "agreed_rationale")
    values = ("score", "result", "rationale", "is_counted", "is_submitted")
    return [[*(cell[k] for k in kept), [[v[k] for k in values] for v in cell["values"]]] for cell in page["items"]]


def test_a_bundle_restores_open_scores_with_their_evaluators(world):
    record, options, [cost], evaluators, people = _scored(world, 2, 5, 4)
    world.ok(world.agree(record, {(options[0], cost): 4}, rationale="Agreed."))
    world.ok(world.call("POST", record, f"/evaluators/{evaluators[1]}/withdraw", {"reason": "Left"}))
    world.ok(world.settings(moderation_by="moderator"))
    before = _said(world.read(record, "/moderation"))
    imported, copy = _restore(world)
    assert not [w for w in imported["warnings"] if "omparison" in w]
    after = world.read(copy, "/moderation")
    assert _said(after) == before and after["shows_individual"]
    listed = list(world.listed(copy).values())
    assert [e["evaluator"]["id"] for e in listed] == [user_id for user_id, _ in people]
    assert listed[1]["withdrawn_reason"] == "Left"
    found = world.ok(world.client.get(SETTINGS.format(world.project["id"]), headers=world.headers))
    assert found["own_moderation_by"] == "moderator"


def test_a_bundle_restores_sealed_evaluators_without_scores_and_says_so(world):
    first, second = world.person("first"), world.person("second")
    record, options, criteria, [mine] = world.panel(first)
    world.evaluator(record, second[0], criterion_ids=[criteria[1]])
    world.ok(world.give(record, mine, first[1], _grid(options, criteria, 3)))
    world.ok(world.submit(record, mine, first[1]))
    imported, copy = _restore(world)
    assert any("withheld" in w for w in imported["warnings"])
    [one, two] = world.listed(copy, token=None).values()
    assert one["submitted_at"] is None and len(one["criterion_ids"]) == 2 and len(two["criterion_ids"]) == 1
    world.ok(world.open(copy, "Look"))
    assert all(cell["values"] == [] for cell in world.cells(copy).values())


def test_a_deleted_groups_scores_travel_as_a_deleted_group(world, client):
    person = world.person("first")
    group = create_org_group(client, world.token, world.org["id"], "Panel", users=[person[0]])
    record, options, criteria, _ = world.panel(criteria=1)
    evaluator = world.evaluator(record, group, "org_group")
    world.ok(world.give(record, evaluator, person[1], _grid(options, criteria, 3)))
    world.ok(world.submit(record, evaluator, person[1]))
    world.ok(world.open(record))
    world.ok(client.delete(f"/api/v1/orgs/{world.org['id']}/groups/{group}", headers=world.headers))
    _, copy = _restore(world)
    [listed] = world.listed(copy).values()
    assert listed["evaluator"]["exists"] is False and float(world.cells(copy)[next(iter(world.cells(copy)))]["mean"]) == 3


def test_an_organisation_bundle_restores_the_comparison_settings(world, client, admin_token):
    world.ok(world.settings(organisation=True, moderation_by="moderator", concluded_counts_as_approved=True))
    bundle = client.get(f"/api/v1/orgs/{world.org['id']}/export", headers=world.headers)
    imported = client.post(
        "/api/v1/orgs/import", data={"name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    restored = uuid.UUID(world.ok(imported)["organization"]["id"])
    with SessionLocal() as db:
        kept = db.scalars(select(OrganizationComparisonSettings).where(OrganizationComparisonSettings.organization_id == restored)).one()
        assert (kept.moderation_by, kept.concluded_counts_as_approved) == (ModerationBy.MODERATOR, True)


def test_a_larger_panel_and_matrix_cost_no_more_statements(world):
    def cost(people: int, options: int, criteria: int) -> dict[str, int]:
        members = [world.person(f"p{n}") for n in range(people)]
        record, rows, columns, evaluators = world.panel(*members, options=options, criteria=criteria)
        look = world.criterion(record, "Look", score_method="pairwise")
        answers = {"judgements": [{"preferred_id": rows[0], "other_id": o, "strength": 2} for o in rows[1:]]}
        for evaluator, (_, token) in zip(evaluators, members, strict=True):
            world.ok(world.give(record, evaluator, token, _grid(rows, columns, 3)))
            world.ok(world.call("PUT", record, f"/evaluators/{evaluator}/criteria/{look}/judgements", answers, token=token))
        world.ok(world.open(record, "Measured"))
        found = {}
        for path in (
            "/evaluators", "/moderation", "/ranking", "/options", "/scores", f"/evaluators/{evaluators[0]}/scores", "/proposals",
        ):
            with statements() as seen:
                world.read(record, path)
            found[path.split("/")[-1] + str(path.count("/"))] = len(seen)
        with statements() as seen:
            world.ok(world.agree(record, _grid(rows, columns, 3)))
        return {**found, "agree": len(seen)}

    small, large = cost(2, 2, 2), cost(5, 6, 5)
    assert {k: v for k, v in large.items() if v > small[k]} == {}


def test_a_template_keeps_the_evaluators_and_none_of_their_scores(world):
    record, _, _, _, _ = _scored(world, 3, 4)
    with SessionLocal() as db:
        comparison = db.get_one(OptionsComparison, uuid.UUID(record))
        [entry] = part_export.export_parts(db, db.get_one(Project, comparison.project_id), [comparison], {}).values()
    entry["scoring_mode"] = "independent"
    part_export.reset_parts(entry)
    assert entry["scores"] == [] and [set(e) for e in entry["evaluators"]] == [{"evaluator"}] * 2
