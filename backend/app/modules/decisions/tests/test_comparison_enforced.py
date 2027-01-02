"""
Tests for the evaluation criteria a comparison type enforces, through the HTTP API: that every way to make or change a comparison
keeps them, what stays open to the comparison, that a conclusion waits for them, what a later change of the type does, and how an
organisation's rule holds under a project's own template.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import csv
import io
import uuid
from decimal import Decimal
from typing import Any

import pytest

from app.modules.decisions.comparisons.type_templates import TemplateCriterion, combine_templates, on_default_scale
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import statements
from app.modules.decisions.tests.test_comparison_templates import Templates
from tests.conftest import auth_headers

LOCATION = {"label": "Data location", "criterion_type": "pass_fail", "is_enforced": True}
SECURITY = {"label": "Security", "is_mandatory": True, "minimum_score": "3", "weight": "2", "is_enforced": True}
PRICE = {"label": "Price", "weight": "3"}
TYPE_NAME = "Site selection"


class Enforced(Templates):
    """A `Templates` with one type whose template enforces criteria."""

    def rule(self, *criteria: dict[str, Any], **settings: Any) -> str:
        """The type with a template of `criteria`. Returns its id in the organisation."""
        return self.org_type(TYPE_NAME, template={**settings, "criteria": list(criteria)})

    def rows(self, record_id: str, *, project_id: str | None = None) -> dict[str, dict[str, Any]]:
        """The comparison's criteria by name."""
        url = self.url(f"/{record_id}/criteria", project_id=project_id)
        return {c["label"]: c for c in self.ok(self.client.get(url, headers=self.headers))["items"]}

    def gaps(self, record_id: str) -> list[str]:
        """The names of what is missing or differs."""
        found = [g["label"] for g in self.read(record_id, "/criteria")["enforced_gaps"]]
        assert [g["label"] for g in self.read(record_id, "/conclusion-check")["enforced_gaps"]] == found
        return found

    def apply(self, record_id: str, **body: Any):
        """The response to applying the enforced criteria."""
        return self.versioned("POST", record_id, "/apply-enforced-criteria", **body)

    def begun(self, **values: Any) -> str:
        """A comparison of the type, in progress."""
        record = self.start(TYPE_NAME, **values)["id"]
        self.ok(self.move(record, "start"))
        return record


@pytest.fixture
def world(client, admin_token) -> Enforced:
    return Enforced(client, admin_token, f"Enforced {uuid.uuid4().hex[:8]}")


# --- every way in -----------------------------------------------------------------------------------------------------


def test_a_comparison_created_with_or_without_the_template_has_the_enforced_criteria(world):
    world.rule(LOCATION, PRICE, SECURITY)
    whole = world.rows(world.start(TYPE_NAME)["id"])
    assert [(name, c["enforced_by_type"]) for name, c in whole.items()] == [
        ("Data location", TYPE_NAME), ("Price", None), ("Security", TYPE_NAME),
    ]
    bare = world.start(TYPE_NAME, apply_template=False)
    rows = world.rows(bare["id"])
    assert list(rows) == ["Data location", "Security"] and world.gaps(bare["id"]) == []
    assert (float(rows["Security"]["minimum_score"]), float(rows["Security"]["weight"])) == (3, 2)
    assert bare["row_version"] == 1
    assert [(e.action, (e.detail or {}).get("criteria")) for e in world.events(bare["id"])] == [
        ("created", None), ("enforced_criteria_added", ["Data location", "Security"]),
    ]


def test_an_agent_cannot_create_without_them_or_take_them_away(world):
    world.rule(LOCATION)
    made = world.ok(world.client.post(
        world.url(), json={"title": "Which?", "comparison_type_id": world.types()[TYPE_NAME], "apply_template": False},
        headers={**world.headers, "X-Reqtrack-Client": "mcp-server"},
    ))
    [row] = world.rows(made["id"]).values()
    assert row["basis"] == "entered" and not row["is_proposed"], "the organisation's rule is no proposal"
    assert world.ai("DELETE", made["id"], f"/criteria/{row['id']}").status_code == 409


def test_a_new_type_brings_its_criteria_and_changes_none(world):
    world.rule(LOCATION, SECURITY)
    record = world.create(type_name="Product selection")["id"]
    world.criterion(record, "security")
    world.ok(world.edit(record, comparison_type_id=world.types()[TYPE_NAME]))
    rows = world.rows(record)
    assert list(rows) == ["security", "Data location"], "the name is compared without its case"
    assert rows["security"]["is_mandatory"] is False and world.gaps(record) == ["Security"]
    assert world.ok(world.apply(record))["criteria_changed"] == 1
    security = world.rows(record)["security"]
    assert (security["is_mandatory"], float(security["minimum_score"]), security["enforced_by_type"]) == (True, 3, TYPE_NAME)
    world.ok(world.edit(record, comparison_type_id=world.types()["Product selection"]))
    freed = world.rows(record)
    assert {c["enforced_by_type"] for c in freed.values()} == {None}
    world.ok(world.call("DELETE", record, f"/criteria/{freed['Data location']['id']}"))


def _load(world: Enforced, *rows: list[str]) -> None:
    text = io.StringIO()
    csv.writer(text).writerows([["code", "title", "type"], *rows])
    world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/import", params={"dry_run": "false"},
        files={"file": ("comparisons.csv", text.getvalue().encode(), "text/csv")}, headers=world.headers,
    ))


def test_an_imported_row_has_them_whether_it_creates_or_changes_the_type(world):
    world.rule(LOCATION, PRICE)
    kept = world.create(type_name="Product selection", title="Kept")
    _load(world, ["", "New", TYPE_NAME], [kept["unique_code"], "Kept", TYPE_NAME])
    found = {c["title"]: c["id"] for c in world.ok(world.client.get(world.url(), headers=world.headers))}
    assert list(world.rows(found["New"])) == ["Data location", "Price"]
    assert list(world.rows(found["Kept"])) == ["Data location"]


def test_a_copy_has_what_is_enforced_now(world):
    type_id = world.rule(PRICE)
    record = world.start(TYPE_NAME)["id"]
    world.ok(world.set_org(type_id, {"criteria": [{**PRICE, "is_mandatory": True, "minimum_score": "2", "is_enforced": True}, LOCATION]}))
    copied = world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))["id"]
    rows = world.rows(copied)
    assert list(rows) == ["Price", "Data location"] and float(rows["Price"]["minimum_score"]) == 2 and world.gaps(copied) == []
    assert world.gaps(record) == ["Data location", "Price"], "the source is left as it is"


# --- what is fixed and what is open -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("change", "named"), [
    ({"label": "Something else"}, "name"),
    ({"criterion_type": "pass_fail", "minimum_score": None}, "type and minimum score"),
    ({"is_mandatory": False, "minimum_score": None}, "mandatory setting and minimum score"),
    ({"minimum_score": 2}, "minimum score"),
])
def test_what_is_enforced_cannot_be_changed(world, change, named):
    world.rule(SECURITY)
    record = world.start(TYPE_NAME)["id"]
    security = world.rows(record)["Security"]
    refused = world.change(record, security["id"], **change)
    assert refused.status_code == 409 and f"its {named} cannot be changed" in refused.text and TYPE_NAME in refused.text
    assert world.rows(record)["Security"] == security


def test_an_enforced_criterion_cannot_be_deleted_and_the_rest_of_it_stays_open(world):
    world.rule(SECURITY, PRICE)
    record = world.start(TYPE_NAME)["id"]
    security, price = world.rows(record).values()
    refused = world.call("DELETE", record, f"/criteria/{security['id']}")
    assert refused.status_code == 409 and "cannot be deleted" in refused.text
    world.ok(world.change(
        record, security["id"], label="SECURITY", description="What **audits** found.", lowest_meaning="Open", score_method="pairwise",
        is_weighted=False,
    ))
    world.ok(world.change(record, security["id"], is_weighted=True))
    world.ok(world.versioned("PUT", record, "/weights", weights=[{"criterion_id": security["id"], "weight": 9}]))
    world.ok(world.versioned("PUT", record, "/criteria/order", ids=[price["id"], security["id"]]))
    world.ok(world.call("DELETE", record, f"/criteria/{price['id']}"))
    row = world.rows(record)["SECURITY"]
    assert (float(row["weight"]), row["lowest_meaning"], row["score_method"]) == (9, "Open", "pairwise") and world.gaps(record) == []


def test_of_two_criteria_with_the_name_the_one_that_fulfils_the_rule_is_kept(world):
    world.rule(SECURITY)
    record = world.start(TYPE_NAME)["id"]
    other = world.criterion(record, "Security")
    rows = {c["id"]: c["enforced_by_type"] for c in world.read(record, "/criteria")["items"]}
    assert rows.pop(other) is None and list(rows.values()) == [TYPE_NAME]
    world.ok(world.call("DELETE", record, f"/criteria/{other}"))


def test_a_minimum_keeps_its_place_on_another_scale(world):
    world.rule(SECURITY)
    record = world.start(TYPE_NAME)["id"]
    own = world.criterion(record, "Own", is_mandatory=True, minimum_score=2)
    answer = world.ok(world.scoring(record, scale_min=1, scale_max=10, existing_scores="keep"))
    assert "is now 5.5" in answer["notices"][0]
    rows = world.rows(record)
    assert (float(rows["Security"]["minimum_score"]), float(rows["Own"]["minimum_score"])) == (5.5, 2) and world.gaps(record) == []
    assert world.events(record)[-1].detail["minimum_scores"] == [{"criterion": "Security", "from": "3", "to": "5.5"}]
    assert world.change(record, rows["Security"]["id"], minimum_score=3).status_code == 409
    refused = world.scoring(record, scale_min=3, scale_max=4, existing_scores="keep")
    assert refused.status_code == 422 and "Own" in refused.text and "Security" not in refused.text
    world.ok(world.call("DELETE", record, f"/criteria/{own}"))
    world.ok(world.scoring(record, scale_min=0, scale_max=1))
    assert float(world.rows(record)["Security"]["minimum_score"]) == 0.5
    world.ok(world.scoring(record, scale_min=1, scale_max=5))
    assert float(world.rows(record)["Security"]["minimum_score"]) == 3


@pytest.mark.parametrize(("minimum", "scale", "other", "expected"), [
    ("3", (1, 5), (1, 5), "3"), ("3", (1, 5), (1, 10), "5.5"), ("5", (1, 5), (0, 10), "10"), ("2", (1, 4), (0, 1), "0.333"),
])
def test_a_minimum_where_the_default_scale_is_another_one(minimum, scale, other, expected):
    rule = TemplateCriterion(label="Security", is_mandatory=True, minimum_score=Decimal(minimum))
    assert str(on_default_scale(rule, scale, other).minimum_score) == expected
    own = rule.model_copy(update={"scale_min": 1, "scale_max": 6})
    assert on_default_scale(own, scale, other) == own


# --- concluding -------------------------------------------------------------------------------------------------------


def test_a_criterion_enforced_later_is_asked_for_at_the_conclusion(world):
    type_id = world.rule(PRICE)
    record = world.begun()
    before = world.get(record)["row_version"]
    world.ok(world.set_org(type_id, {"criteria": [PRICE, LOCATION]}))
    assert list(world.rows(record)) == ["Price"] and world.get(record)["row_version"] == before, "nothing is added by itself"
    refused = world.move(record, "conclude")
    assert refused.status_code == 409 and '"Data location" (Pass or Fail, mandatory) is missing' in refused.json()["detail"]
    assert world.gaps(record) == ["Data location"] and world.get(record)["status"] == "in_progress"
    answer = world.ok(world.apply(record))
    assert (answer["criteria_added"], answer["criteria_changed"]) == (1, 0)
    assert world.ok(world.apply(record))["row_version"] == answer["row_version"], "a second time changes nothing"
    world.ok(world.move(record, "conclude"))


def test_a_setting_changed_later_is_applied_by_a_person_before_the_conclusion(world):
    type_id = world.rule(SECURITY)
    record = world.begun()
    option, security = world.option(record, "North"), world.rows(record)["Security"]["id"]
    world.ok(world.score(record, {(option, security): 3}))
    world.ok(world.set_org(type_id, {"criteria": [{**SECURITY, "minimum_score": "4"}]}))
    refused = world.move(record, "conclude")
    assert refused.status_code == 409 and '"Security" has to be Scale, mandatory, at least 4' in refused.json()["detail"]
    assert world.results(record)["North"][0] == "ranked"
    assert world.change(record, security, minimum_score=2).status_code == 409, "only toward what is enforced"
    assert world.ok(world.apply(record))["criteria_changed"] == 1
    assert world.results(record)["North"][0] == "ruled_out" and world.gaps(record) == []
    world.ok(world.move(record, "conclude"))


def test_a_new_type_asks_before_values_are_deleted(world):
    type_id = world.rule(SECURITY, {"label": "Support", "is_enforced": True})
    record = world.begun()
    option = world.option(record, "North")
    ids = {name: c["id"] for name, c in world.rows(record).items()}
    world.ok(world.score(record, {(option, ids["Security"]): 3, (option, ids["Support"]): 4}))
    text = {"criterion_type": "text", "is_enforced": True}
    world.ok(world.set_org(type_id, {"criteria": [{"label": "Security", **text}, {"label": "Support", **text}, LOCATION]}))
    asked = world.apply(record)
    assert asked.status_code == 409 and asked.json()["detail"]["confirm_with"] == "discard_scores"
    assert all(f'"{name}" has 1 value' in asked.json()["detail"]["message"] for name in ("Security", "Support"))
    assert list(world.rows(record)) == ["Security", "Support"], "nothing is applied in part"
    answer = world.ok(world.apply(record, discard_scores=True))
    assert (answer["criteria_added"], answer["criteria_changed"]) == (1, 2)
    rows = world.rows(record)
    assert {rows[name]["criterion_type"] for name in ("Security", "Support")} == {"text"} and world.gaps(record) == []


def test_a_concluded_comparison_keeps_its_marks_whatever_the_type_says_later(world):
    type_id = world.rule(SECURITY)
    record = world.begun()
    world.ok(world.move(record, "conclude"))
    world.ok(world.set_org(type_id, {"criteria": [LOCATION]}))
    assert world.gaps(record) == [] and world.rows(record)["Security"]["enforced_by_type"] == TYPE_NAME
    [stored] = world.read(record, "/versions/1")["criteria"]["items"]
    assert stored["enforced_by_type"] == TYPE_NAME
    world.ok(world.versioned("POST", record, "/approve"))
    assert world.apply(record).status_code == 409
    world.ok(world.versioned("POST", record, "/reopen", reason="The rules changed"))
    assert world.gaps(record) == ["Data location"] and world.rows(record)["Security"]["enforced_by_type"] is None
    assert world.read(record, "/versions/1")["criteria"]["items"][0]["enforced_by_type"] == TYPE_NAME


def test_only_whoever_may_edit_applies_them_on_the_version_they_read(world):
    type_id = world.rule(PRICE)
    record = world.begun()
    world.ok(world.set_org(type_id, {"criteria": [LOCATION]}))
    _, member = world.person("plain")
    version = world.get(record)["row_version"]
    assert world.call("POST", record, "/apply-enforced-criteria", {"row_version": version}, token=member).status_code == 403
    assert world.call("POST", record, "/apply-enforced-criteria", {"row_version": version + 1}).status_code == 409
    assert world.read(record, "/criteria", token=member)["enforced_gaps"], "every reader sees what is missing"


def test_sealed_scoring_returns_the_submissions_a_new_criterion_leaves_incomplete(world):
    type_id = world.rule({"label": "Quality"}, scoring_mode="independent")
    record = world.begun()
    option, quality = world.option(record, "North"), world.rows(record)["Quality"]["id"]
    user_id, token = world.person("evaluator")
    evaluator = world.evaluator(record, user_id)
    world.ok(world.call(
        "PUT", record, f"/evaluators/{evaluator}/scores",
        {"scores": [{"option_id": option, "criterion_id": quality, "score": 4}]}, token=token,
    ))
    world.ok(world.call("POST", record, f"/evaluators/{evaluator}/submit", {}, token=token))
    text = {"label": "Quality", "criterion_type": "text", "is_enforced": True}
    world.ok(world.set_org(type_id, {"scoring_mode": "independent", "criteria": [text, LOCATION]}))
    asked = world.apply(record)
    assert asked.status_code == 409 and "may have values" in asked.text, "a refusal does not say whether anyone has scored"
    world.ok(world.apply(record, discard_scores=True))
    [row] = world.read(record, "/evaluators")["items"]
    assert row["submitted_at"] is None


# --- applying the whole template later --------------------------------------------------------------------------------


def test_the_template_is_still_applied_where_only_enforced_criteria_stand(world):
    world.rule(PRICE, SECURITY, scale_min=0, scale_max=10)
    record = world.start(TYPE_NAME, apply_template=False)["id"]
    world.ok(world.change(record, world.rows(record)["Security"]["id"], description="Kept"))
    answer = world.ok(world.versioned("POST", record, "/apply-template"))
    rows = world.rows(record)
    assert answer["criteria_added"] == 1 and list(rows) == ["Price", "Security"] and rows["Security"]["description"] == "Kept"
    assert world.get(record)["scale_max"] == 10 and float(rows["Security"]["minimum_score"]) == 3 and world.gaps(record) == []


def test_the_template_is_not_applied_over_values(world):
    world.rule(SECURITY, PRICE)
    record = world.start(TYPE_NAME, apply_template=False)["id"]
    option = world.option(record, "North")
    world.ok(world.score(record, {(option, world.rows(record)["Security"]["id"]): 4}))
    refused = world.versioned("POST", record, "/apply-template")
    assert refused.status_code == 409 and "has values" in refused.text


# --- the organisation's rule in a project -----------------------------------------------------------------------------


def test_a_project_template_keeps_what_the_organisation_enforces(world):
    type_id = world.rule({**SECURITY, "description": "The organisation's words"}, PRICE)
    own = {"scale_min": 1, "scale_max": 10, "criteria": [
        {"label": "security", "criterion_type": "scale", "weight": "7", "description": "Ours"}, {"label": "Local rule", "is_enforced": True},
    ]}
    world.ok(world.set_project(type_id, own))
    security, local = world.entry(TYPE_NAME)["template"]["criteria"]
    assert (security["label"], security["description"], security["weight"], security["minimum_score"]) == ("Security", "Ours", "7", "5.5")
    assert (security["is_enforced"], security["enforced_by_organization"]) == (True, True)
    assert (local["is_enforced"], local["enforced_by_organization"]) == (True, False)
    for empty in ({}, {"criteria": [PRICE]}):
        world.ok(world.set_project(type_id, empty))
        assert "Security" in world.labels(world.start(TYPE_NAME))
    child = world.child()
    world.ok(world.client.post(world.types_url(child), json={"name": "Ours"}, headers=world.headers))
    world.ok(world.set_project(world.entry(TYPE_NAME, project_id=child)["id"], {}, project_id=child))
    assert world.labels(world.start(TYPE_NAME, project_id=child), project_id=child) == ["Security"]


def test_a_rule_the_organisation_adds_or_drops_reaches_a_project_with_its_own_template(world):
    type_id = world.rule(PRICE)
    world.ok(world.set_project(type_id, {"criteria": [PRICE]}))
    world.ok(world.set_org(type_id, {"criteria": [LOCATION]}))
    held = world.entry(TYPE_NAME)["template"]
    assert [c["label"] for c in held["criteria"]] == ["Price", "Data location"]
    world.ok(world.set_project(world.entry(TYPE_NAME)["id"], held))
    world.ok(world.set_org(type_id, {"criteria": [{**LOCATION, "is_enforced": False}]}))
    after = {c["label"]: (c["is_enforced"], c["enforced_by_organization"]) for c in world.entry(TYPE_NAME)["template"]["criteria"]}
    assert after == {"Price": (False, False), "Data location": (False, False)}, "what the project stored of it is an ordinary criterion"


def test_combining_gives_a_usable_template_whatever_the_project_has_stored():
    own = {"criteria": [{"label": "A", "weight": "0"}, {"label": "B", "weight": "1"}, {"label": "b", "weight": "0", "is_enforced": True}]}
    found = combine_templates("template", own, {"criteria": [{"label": "B", "criterion_type": "pass_fail", "is_enforced": True}]})
    assert [(c["label"], c["criterion_type"], c["is_enforced"], c["weight"]) for c in found["criteria"]] == [
        ("A", "scale", False, None), ("B", "pass_fail", True, None), ("b", "scale", False, None),
    ]
    assert combine_templates("template", own, None)["criteria"][2]["is_enforced"] is True
    plain = {"criteria": [{"label": "A"}]}
    assert combine_templates("template", plain, plain) is plain


def test_two_enforced_criteria_need_two_names(world):
    type_id = world.org_type(TYPE_NAME)
    refused = world.set_org(type_id, {"criteria": [LOCATION, {**LOCATION, "label": " data location"}]})
    assert refused.status_code == 422 and "same name" in refused.text


def test_enforcing_needs_the_right_to_manage_types_and_is_audited(world):
    type_id = world.rule(PRICE)
    _, lead = world.person("lead", "comparison_lead")
    rule = {"criteria": [{**PRICE, "is_enforced": True}]}
    assert world.set_org(type_id, rule, token=lead).status_code == 403
    _, member = world.person("plain")
    assert world.set_project(type_id, rule, token=member).status_code == 403
    world.ok(world.set_org(type_id, rule))
    change = world.events(type_id)[-1].detail
    assert [change[side]["template"]["criteria"][0]["is_enforced"] for side in ("before", "after")] == [False, True]


# --- travelling, and cost ---------------------------------------------------------------------------------------------


def test_rules_and_marks_travel_with_a_project(world):
    type_id = world.rule(SECURITY)
    world.ok(world.set_project(type_id, {"criteria": [{"label": "Local rule", "is_enforced": True}]}))
    done, open_ = world.begun(title="Done"), world.begun(title="Open")
    world.ok(world.move(done, "conclude"))
    bundle = world.client.get(f"/api/v1/projects/{world.project['id']}/export", headers=world.headers)
    target = world.ok(world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(world.token),
    ))["project"]["id"]
    assert world.entry(TYPE_NAME, project_id=target)["template"] == world.entry(TYPE_NAME)["template"]
    found = {c["title"]: c["id"] for c in world.ok(world.client.get(world.url(project_id=target), headers=world.headers))}
    for title in ("Done", "Open"):
        rows = world.rows(found[title], project_id=target)
        assert {name: c["enforced_by_type"] for name, c in rows.items()} == {"Local rule": TYPE_NAME, "Security": TYPE_NAME}
    assert open_


def test_applying_costs_the_same_for_many_criteria(world):
    def cost(count: int) -> int:
        name = f"Size {count}"
        type_id = world.org_type(name)
        record = world.start(name)["id"]
        world.ok(world.set_org(type_id, {"criteria": [{"label": f"C{n}", "is_enforced": True} for n in range(count)]}))
        version = world.get(record)["row_version"]
        with statements() as seen:
            world.ok(world.call("POST", record, "/apply-enforced-criteria", {"row_version": version}))
            world.read(record, "/criteria")
        return len(seen)

    cost(1)
    assert cost(2) == cost(40)
