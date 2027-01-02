"""
Tests for the template of a comparison type through the HTTP API: what it may hold, who may change it, what a new comparison
takes from it, that the copy is independent, how a project follows, replaces or removes the organisation's, applying it to a
comparison without criteria, and how it travels.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.modules.decisions.comparisons.models import ComparisonTypeDefinition
from app.modules.decisions.comparisons.type_templates import DEFAULT_TEMPLATES, clean_template, stored
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE as TYPE
from app.modules.decisions.tests.comparison_helpers import statements
from app.modules.decisions.tests.test_comparison_evaluators import Panel
from tests.conftest import auth_headers, create_project

TENDER = {
    "scale_min": 0, "scale_max": 10, "weighting_method": "direct", "scoring_mode": "agreed", "spread_threshold": "3",
    "criteria": [
        {"label": "Insured", "criterion_type": "pass_fail", "description": "Holds **public liability** cover."},
        {"label": "Price", "weight": "60", "scale_min": 1, "scale_max": 7, "lowest_meaning": "Highest price", "highest_meaning": "Lowest price"},
        {"label": "Method", "weight": "40", "score_method": "pairwise", "is_mandatory": True, "minimum_score": "4"},
        {"label": "Warranty", "criterion_type": "number", "unit": "months", "given_by_evaluators": True},
    ],
}
SETTINGS = ("scale_min", "scale_max", "weighting_method", "scoring_mode", "spread_threshold")


class Templates(Panel):
    """A `Panel` with the comparison type lists of its organisation and projects."""

    def types_url(self, project_id: str | None = None) -> str:
        return f"/api/v1/projects/{project_id or self.project['id']}/modules/decisions/comparison-types"

    @property
    def org_types_url(self) -> str:
        return f"{self.org_modules}/comparison-types"

    def org_type(self, name: str = "Site selection", **values: Any) -> str:
        """A new organisation type."""
        return self.ok(self.client.post(self.org_types_url, json={"name": name, **values}, headers=self.headers))["id"]

    def set_org(self, type_id: str, template: Any, *, token: str | None = None):
        """The response to replacing an organisation type's template."""
        return self.client.patch(
            f"{self.org_types_url}/{type_id}", json={"template": template}, headers=auth_headers(token or self.token),
        )

    def set_project(self, type_id: str, template: Any, *, project_id: str | None = None, token: str | None = None):
        """The response to replacing a type's template in a project."""
        return self.client.put(
            f"{self.types_url(project_id)}/{type_id}", json={"template": template}, headers=auth_headers(token or self.token),
        )

    def entry(self, name: str = "Site selection", *, project_id: str | None = None) -> dict[str, Any]:
        """A type of the project's list."""
        rows = self.ok(self.client.get(self.types_url(project_id), headers=self.headers))
        return next(row for row in rows if row["name"] == name)

    def start(self, name: str = "Site selection", **values: Any) -> dict[str, Any]:
        """A comparison created as the screens create one, with the template."""
        return self.create(type_name=name, **{"apply_template": True, **values})

    def labels(self, record: dict[str, Any], *, project_id: str | None = None) -> list[str]:
        """The names of the comparison's criteria in order."""
        url = self.url(f"/{record['id']}/criteria", project_id=project_id)
        return [c["label"] for c in self.ok(self.client.get(url, headers=self.headers))["items"]]

    def child(self) -> str:
        return create_project(
            self.client, self.token, self.org["id"], f"Child {uuid.uuid4().hex[:6]}", parent_project_id=self.project["id"],
        )["id"]


@pytest.fixture
def world(client, admin_token) -> Templates:
    return Templates(client, admin_token, f"Templates {uuid.uuid4().hex[:8]}")


def _only(label: str) -> dict[str, Any]:
    """A template with one criterion."""
    return {"criteria": [{"label": label}]}


# --- what a new comparison takes --------------------------------------------------------------------------------------


def test_a_new_comparison_takes_the_settings_and_criteria_of_its_type(world):
    world.org_type(template=TENDER)
    record = world.start()
    assert {k: record[k] for k in SETTINGS if k != "spread_threshold"} == {k: TENDER[k] for k in SETTINGS if k != "spread_threshold"}
    assert float(record["spread_threshold"]) == 3
    insured, price, method, warranty = world.read(record["id"], "/criteria")["items"]
    assert (insured["label"], insured["criterion_type"], insured["is_mandatory"], insured["share"]) == ("Insured", "pass_fail", True, None)
    assert insured["description"] == "Holds **public liability** cover."
    assert (price["share"], price["lowest_meaning"], price["highest_meaning"]) == (60, "Highest price", "Lowest price")
    assert (price["scale_min"], price["scale_max"], method["scale_min"], method["scale_max"]) == (1, 7, None, None)
    assert (method["share"], method["score_method"], method["is_mandatory"], float(method["minimum_score"])) == (40, "pairwise", True, 4)
    assert (warranty["criterion_type"], warranty["unit"], warranty["given_by_evaluators"], warranty["share"]) == ("number", "months", True, None)
    [created, applied] = world.events(record["id"])
    assert (created.action, applied.action) == ("created", "template_applied")
    assert applied.detail["criteria"] == ["Insured", "Price", "Method", "Warranty"] and "liability" not in str(applied.detail)


def test_the_template_can_be_left_out(world):
    world.org_type(template=TENDER)
    record = world.start(apply_template=False)
    assert world.labels(record) == [] and (record["scale_min"], record["scale_max"]) == (1, 5)


def test_a_type_without_a_template_gives_an_empty_comparison(world):
    world.org_type()
    record = world.start()
    assert world.labels(record) == [] and [e.action for e in world.events(record["id"])] == ["created"]


def test_ranked_weights_follow_the_places_and_pairwise_ones_wait_for_answers(world):
    ranked = world.org_type("Ranked", template={"weighting_method": "ranked", "criteria": [
        {"label": "Second", "importance_rank": 2}, {"label": "First", "importance_rank": 1},
    ]})
    assert world.shares(world.start("Ranked")["id"]) == {"Second": 25, "First": 75}
    world.ok(world.set_org(ranked, {"weighting_method": "pairwise", "criteria": [{"label": "A"}, {"label": "B"}]}))
    found = world.read(world.start("Ranked")["id"], "/criteria")
    assert found["weighting_method"] == "pairwise" and found["unconnected_criteria"]
    assert [c["basis"] for c in found["items"]] == [None, None]


def test_later_changes_of_the_template_or_the_comparison_stay_apart(world):
    type_id = world.org_type(template=TENDER)
    record = world.start()
    world.ok(world.set_org(type_id, _only("Location")))
    assert world.labels(record) == ["Insured", "Price", "Method", "Warranty"]
    price = next(c for c in world.read(record["id"], "/criteria")["items"] if c["label"] == "Price")
    world.ok(world.call("DELETE", record["id"], f"/criteria/{price['id']}"))
    assert world.labels(world.start()) == ["Location"]
    world.ok(world.set_org(type_id, None))
    assert world.labels(world.start()) == [] and world.labels(record) == ["Insured", "Method", "Warranty"]


def test_a_weight_of_the_template_is_a_judgement_and_a_missing_one_is_not(world):
    world.org_type(template={"criteria": [{"label": "Given", "weight": "2"}, {"label": "Open"}]})
    record = world.start()["id"]
    given, open_ = world.read(record, "/criteria")["items"]
    assert (given["basis"], given["recorded_by_id"]) == ("entered", None) and given["recorded_at"]
    assert (open_["basis"], open_["recorded_at"]) == (None, None)

    def propose(criterion: dict[str, Any]):
        version = world.get(record)["row_version"]
        return world.ai("PUT", record, "/weights", {"row_version": version, "weights": [
            {"criterion_id": criterion["id"], "weight": 5, "rationale": "Two published benchmarks"},
        ]})

    assert propose(given).status_code == 409
    world.ok(propose(open_))


def test_an_agent_creates_with_and_without_the_template(world):
    world.org_type(template=TENDER)
    headers = {**world.headers, "X-Reqtrack-Client": "mcp-server"}
    body = {"title": "Which site?", "comparison_type_id": world.types()["Site selection"]}
    filled = world.ok(world.client.post(world.url(), json=body, headers=headers))
    assert world.labels(filled) == ["Insured", "Price", "Method", "Warranty"]
    assert world.events(filled["id"])[-1].detail["via"] == "mcp"
    assert world.read(filled["id"], "/ranking")["proposed_values"] == 0, "the organisation's own criteria are no proposals"
    bare = world.ok(world.client.post(world.url(), json={**body, "apply_template": False}, headers=headers))
    assert world.labels(bare) == []


def test_independent_scoring_starts_sealed_and_can_be_changed(world):
    world.org_type(template={"scoring_mode": "independent", **_only("Price")})
    record = world.start()["id"]
    option, [price] = world.option(record, "North"), [c["id"] for c in world.read(record, "/criteria")["items"]]
    assert world.score(record, {(option, price): 3}).status_code == 409
    world.ok(world.scoring(record, scoring_mode="agreed"))
    world.ok(world.score(record, {(option, price): 3}))


# --- what a template may hold -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("template", [
    {"scale_min": 5, "scale_max": 5},
    {"criteria": [{"label": " "}]},
    {"criteria": [{"label": "A", "weight": "-1"}]},
    {"criteria": [{"label": "A", "weight": "0"}, {"label": "B", "weight": "0"}]},
    {"criteria": [{"label": "A", "criterion_type": "pass_fail", "weight": "1"}]},
    {"criteria": [{"label": "A", "criterion_type": "pass_fail", "score_method": "pairwise"}]},
    {"criteria": [{"label": "A", "is_mandatory": True}]},
    {"criteria": [{"label": "A", "is_mandatory": True, "minimum_score": "6"}]},
    {"criteria": [{"label": "A", "minimum_score": "2"}]},
    {"criteria": [{"label": "A", "criterion_type": "text", "is_weighted": True}]},
    {"criteria": [{"label": "A", "unit": "EUR"}]},
    {"criteria": [{"label": "A", "scale_min": 1}]},
    {"criteria": [{"label": "A", "scale_min": 7, "scale_max": 1}]},
    {"criteria": [{"label": "A", "criterion_type": "number", "is_weighted": True}]},
    {"criteria": [{"label": "A", "importance_rank": 1}]},
    {"weighting_method": "ranked", "criteria": [{"label": "A", "weight": "1"}]},
    {"weighting_method": "pairwise", "criteria": [{"label": "A", "weight": "1"}]},
    {"criteria": [{"label": "A", "description": "x" * 10_001}]},
    "not a template",
])
def test_an_unusable_template_is_refused(world, template):
    type_id = world.org_type()
    assert world.set_org(type_id, template).status_code == 422
    assert world.set_project(type_id, template).status_code == 422
    assert world.entry()["template"] is None


def test_the_ceiling_on_criteria_holds_for_a_template_and_when_it_is_applied(world, monkeypatch):
    type_id = world.org_type(template=TENDER)
    monkeypatch.setattr(get_settings(), "assessment_max_criteria", 2)
    for refused in (world.set_org(type_id, TENDER), world.set_project(type_id, TENDER)):
        assert refused.status_code == 400 and "at most 2 evaluation criteria" in refused.text
    made = world.post(type_name="Site selection", apply_template=True)
    assert made.status_code == 422 and "at most 2 evaluation criteria" in made.text
    world.create(type_name="Site selection")


def test_each_default_type_starts_with_one_or_two_criteria(world):
    for name, template in DEFAULT_TEMPLATES.items():
        assert 1 <= len(template.criteria) <= 2
        assert clean_template("template", stored(template)) == stored(template)
        entry = world.entry(name)
        assert entry["source"] == "org" and [c["label"] for c in entry["template"]["criteria"]] == [c.label for c in template.criteria]
    assert world.start("Tender evaluation")["scoring_mode"] == "independent"
    assert world.start("Product selection")["scoring_mode"] == "agreed"


# --- who and where ----------------------------------------------------------------------------------------------------


def test_only_the_right_people_change_a_template_and_it_is_audited(world):
    type_id = world.org_type()
    _, member = world.person("plain")
    _, lead = world.person("lead", "comparison_lead")
    assert world.set_org(type_id, TENDER, token=lead).status_code == 403
    assert world.set_project(type_id, TENDER, token=member).status_code == 403
    row = world.ok(world.set_project(type_id, TENDER, token=lead))
    change = world.events(row["id"])[-1]
    assert (change.action, change.detail["before"]["template"]) == ("updated", None)
    assert [c["label"] for c in change.detail["after"]["template"]["criteria"]] == ["Insured", "Price", "Method", "Warranty"]
    assert world.ok(world.client.get(world.types_url(), headers=auth_headers(member))), "every reader sees what a type starts with"


def test_a_template_of_another_organisation_is_out_of_reach(world, client, admin_token):
    other = Templates(client, admin_token, f"Other {uuid.uuid4().hex[:8]}")
    foreign = other.org_type(template=TENDER)
    assert world.client.patch(f"{world.org_types_url}/{foreign}", json={"template": None}, headers=world.headers).status_code == 404
    assert world.set_project(foreign, TENDER).status_code == 400
    assert other.entry()["template"]["criteria"]


def test_a_project_follows_replaces_empties_and_follows_again(world):
    type_id = world.org_type(template=_only("Organisation"))
    assert world.labels(world.start()) == ["Organisation"] and world.entry()["own_extras"] == []
    world.ok(world.set_project(world.entry()["id"], _only("Project")))
    assert world.entry()["own_extras"] == ["template"]
    assert world.entry()["source"] == "project_override" and world.labels(world.start()) == ["Project"]
    world.ok(world.set_project(world.entry()["id"], {}))
    assert world.labels(world.start()) == [], "a template without criteria gives none"
    assert world.entry()["own_extras"] == ["template"]
    world.ok(world.set_project(world.entry()["id"], None))
    world.ok(world.set_org(type_id, _only("Changed")))
    assert world.entry()["source"] == "org" and world.labels(world.start()) == ["Changed"]
    assert world.entry()["own_extras"] == []


def test_renaming_or_disabling_a_type_keeps_its_template(world):
    type_id = world.org_type(template=TENDER)
    world.ok(world.client.patch(f"{world.org_types_url}/{type_id}", json={"name": "Location"}, headers=world.headers))
    world.ok(world.client.put(f"{world.types_url()}/{type_id}", json={"name": "Place"}, headers=world.headers))
    assert world.labels(world.start("Place")) == ["Insured", "Price", "Method", "Warranty"]


def test_a_hidden_type_gives_its_template_again_once_restored(world):
    type_id = world.org_type(template=TENDER)
    bare = world.create(type_name="Site selection")["id"]
    world.ok(world.client.delete(f"{world.types_url()}/{world.entry()['id']}", headers=world.headers))
    assert world.post(comparison_type_id=type_id, apply_template=True).status_code == 400
    assert world.ok(world.versioned("POST", bare, "/apply-template"))["criteria_added"] == 4, "a comparison keeps the hidden type"
    world.ok(world.client.post(f"{world.types_url()}/restore", json={}, headers=world.headers))
    assert world.labels(world.start()) == ["Insured", "Price", "Method", "Warranty"]


def test_a_child_project_follows_its_parent_until_it_has_its_own(world):
    world.org_type(template=_only("Organisation"))
    child = world.child()
    early = world.create(project_id=child, type_name="Site selection")
    world.ok(world.set_project(world.entry()["id"], _only("Parent")))
    assert world.labels(world.start(project_id=child), project_id=child) == ["Parent"]
    applied = world.client.post(
        world.url(f"/{early['id']}/apply-template", project_id=child), json={"row_version": early["row_version"]}, headers=world.headers,
    )
    assert world.ok(applied)["criteria_added"] == 1
    assert world.labels(early, project_id=child) == ["Parent"], "the list in effect now decides, not the row the record holds"

    world.ok(world.client.post(world.types_url(child), json={"name": "Ours"}, headers=world.headers))
    world.ok(world.set_project(world.entry()["id"], _only("Parent later")))
    assert world.labels(world.start(project_id=child), project_id=child) == ["Parent"], "its own list keeps what it copied"
    world.ok(world.set_project(world.entry(project_id=child)["id"], _only("Child"), project_id=child))
    assert world.labels(world.start(project_id=child), project_id=child) == ["Child"]
    assert world.labels(world.start()) == ["Parent later"]


# --- applying it later ------------------------------------------------------------------------------------------------


def test_a_template_is_applied_after_the_type_changed(world):
    world.org_type(template=TENDER)
    record = world.create()["id"]
    world.option(record, "North")
    world.ok(world.edit(record, comparison_type_id=world.types()["Site selection"]))
    assert world.labels({"id": record}) == [], "changing the type copies nothing"
    answer = world.ok(world.versioned("POST", record, "/apply-template"))
    assert answer["criteria_added"] == 4 and answer["row_version"] == world.get(record)["row_version"]
    assert world.labels({"id": record}) == ["Insured", "Price", "Method", "Warranty"] and world.get(record)["scale_max"] == 10
    assert world.events(record)[-1].action == "template_applied"


def test_a_template_is_applied_only_where_it_replaces_nothing(world):
    world.org_type("Empty")
    world.org_type(template=TENDER)
    record = world.start()["id"]
    again = world.versioned("POST", record, "/apply-template")
    assert again.status_code == 409 and "has evaluation criteria" in again.text
    assert len(world.labels({"id": record})) == 4
    none = world.versioned("POST", world.create(type_name="Empty")["id"], "/apply-template")
    assert none.status_code == 409 and "no template" in none.text
    bare = world.create(type_name="Site selection")["id"]
    assert world.call("POST", bare, "/apply-template", {"row_version": 99}).status_code == 409
    _, member = world.person("plain")
    assert world.call("POST", bare, "/apply-template", {"row_version": 1}, token=member).status_code == 403
    world.ok(world.move(bare, "start"))
    world.ok(world.move(bare, "conclude"))
    assert world.versioned("POST", bare, "/apply-template").status_code == 409


def test_a_template_does_not_open_sealed_scoring(world):
    world.org_type(template=TENDER)
    record = world.create(type_name="Site selection")["id"]
    world.ok(world.scoring(record, scoring_mode="independent"))
    user_id, _ = world.person("evaluator")
    world.evaluator(record, user_id)
    refused = world.versioned("POST", record, "/apply-template")
    assert refused.status_code == 409 and "sealed" in refused.text
    assert world.labels({"id": record}) == [] and world.get(record)["scoring_mode"] == "independent"


# --- other ways in, and travelling ------------------------------------------------------------------------------------


def test_a_copy_takes_the_sources_criteria_and_not_the_templates(world):
    world.org_type(template=TENDER)
    record = world.start()["id"]
    insured = world.read(record, "/criteria")["items"][0]
    world.ok(world.call("DELETE", record, f"/criteria/{insured['id']}"))
    copied = world.ok(world.client.post(
        f"/api/v1/projects/{world.project['id']}/records/{TYPE}/rows/{world.get(record)['unique_code']}/copy", json={}, headers=world.headers,
    ))
    assert world.labels({"id": copied["id"]}) == ["Price", "Method", "Warranty"]


def test_an_imported_row_takes_the_template_and_an_updated_one_does_not(world):
    world.org_type(template=TENDER)
    kept = world.create(type_name="Site selection", title="Kept")

    def load(*rows: list[str]) -> None:
        text = io.StringIO()
        csv.writer(text).writerows([["code", "title", "type"], *rows])
        world.ok(world.client.post(
            f"/api/v1/projects/{world.project['id']}/records/{TYPE}/import", params={"dry_run": "false"},
            files={"file": ("comparisons.csv", text.getvalue().encode(), "text/csv")}, headers=world.headers,
        ))

    load(["", "New", "Site selection"], [kept["unique_code"], "Kept and renamed", "Site selection"])
    found = {c["title"]: c for c in world.ok(world.client.get(world.url(), headers=world.headers))}
    assert world.labels(found["New"]) == ["Insured", "Price", "Method", "Warranty"]
    assert world.labels(found["Kept and renamed"]) == []


def _bundle(world: Templates, path: str) -> bytes:
    bundle = world.client.get(f"/api/v1/{path}/export", headers=world.headers)
    assert bundle.status_code == 200, bundle.text
    return bundle.content


def test_templates_travel_with_a_project_and_are_not_applied_to_what_it_holds(world):
    world.org_type(template=_only("Organisation"))
    world.ok(world.set_project(world.entry()["id"], TENDER))
    world.ok(world.client.post(world.types_url(), json={"name": "Ours", "template": _only("Own")}, headers=world.headers))
    world.create(type_name="Site selection")
    imported = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org["id"], "name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", _bundle(world, f"projects/{world.project['id']}"), "application/zip")}, headers=world.headers,
    )
    target = world.ok(imported)["project"]["id"]
    for name in ("Site selection", "Ours"):
        assert world.entry(name, project_id=target)["template"] == world.entry(name)["template"]
    [record] = world.ok(world.client.get(world.url(project_id=target), headers=world.headers))
    assert world.labels(record, project_id=target) == []


def test_templates_travel_with_an_organisation(world, admin_token):
    world.org_type(template=TENDER)
    changed = next(
        t["id"] for t in world.ok(world.client.get(world.org_types_url, headers=world.headers)) if t["name"] == "Prioritisation"
    )
    world.ok(world.set_org(changed, _only("Urgency")))
    imported = world.client.post(
        "/api/v1/orgs/import", data={"name": f"Restored {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", _bundle(world, f"orgs/{world.org['id']}"), "application/zip")}, headers=auth_headers(admin_token),
    )
    restored = uuid.UUID(world.ok(imported)["organization"]["id"])
    with SessionLocal() as db:
        kept = {
            org_id: {
                row.name: row.template for row in db.scalars(
                    select(ComparisonTypeDefinition).where(ComparisonTypeDefinition.organization_id == org_id)
                    .order_by(ComparisonTypeDefinition.name)
                )
            }
            for org_id in (uuid.UUID(world.org["id"]), restored)
        }
    assert kept[restored] == kept[uuid.UUID(world.org["id"])]
    site, changed_template = kept[restored]["Site selection"], kept[restored]["Prioritisation"]
    assert site and len(site["criteria"]) == 4
    assert changed_template and changed_template["criteria"][0]["label"] == "Urgency"


def test_creating_costs_the_same_for_a_large_template(world):
    def cost(count: int) -> int:
        world.org_type(f"Size {count}", template={"criteria": [{"label": f"Criterion {n}"} for n in range(count)]})
        body = world.body(type_name=f"Size {count}", apply_template=True)
        with statements() as seen:
            world.ok(world.client.post(world.url(), json=body, headers=world.headers))
        return len(seen)

    cost(1)
    assert cost(2) == cost(60)
