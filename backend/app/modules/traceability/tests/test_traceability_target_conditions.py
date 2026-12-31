"""Tests for the registered conditions a rule puts on the record at the other end of a link (`RuleTargetCondition`), through
the Engagement's four: that a Decision is approved only after an engagement that covers a persona, what covers a persona,
includes a stakeholder group, is facilitated by a person or group and has taken place (at the boundary hours of the caller's
day), who may be named by a project's and a profile's rule, the names shown after a rename and a deletion, the group deletion
guard, what a rule needs, the project, organisation and policy file round trips, and that the statement count does not grow
with the engagements."""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.database import SessionLocal
from app.models.project import Project
from app.modules import registry
from app.modules.registry import ModuleDefinition
from app.modules.seams import RuleTargetCondition
from app.modules.stakeholders.tests.test_engagement_api import _add_to_group, _group
from app.modules.stakeholders.tests.test_persona_api import _create_org_persona, _create_project_persona
from app.modules.stakeholders.tests.test_stakeholder_api import _create_project_stakeholder
from app.modules.traceability import policy_wording, rule_evaluation, rule_needs, rule_references, rule_tree, rules
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_traceability_rules import (
    ORG,
    _add_profile_rule,
    _add_rule,
    _body,
    _leaf,
    _project_url,
    _rules,
    _world,
)
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from tests.conftest import auth_headers, create_org_group, create_project_group
from tests.db_helpers import must_get

TODAY = datetime.now(UTC).date()
COVERS, GROUP, FACILITATED, HELD = (
    "engagement_covers_persona", "engagement_includes_group", "engagement_facilitated_by", "engagement_has_taken_place",
)


def _ref(kind: str, record_id) -> dict:
    return {"type": kind, "id": str(record_id)}


def _cond(key: str, *references: dict) -> dict:
    return {"key": key, **({"references": list(references)} if references else {})}


def _needs(*conditions: dict, **extra) -> dict:
    """A rule: every Decision has an Engagement that meets the conditions."""
    leaf = {
        "op": "link", "link_types": {"mode": "any"}, "min": 1,
        "targets": [{"artefact_type": "engagement", "conditions": list(conditions)}],
    }
    return _body("Decisions follow an engagement", source="decision", requires=leaf, **{"level": "required", **extra})


class Reviews:
    """A project with Stakeholders, Decisions and Traceability on, and one Decision."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.world = _world(client, admin_token, name)
        for key in ("stakeholders", "decisions"):
            self.world.enable(key)
        self.token, self.org_id = self.world.token, self.world.org["id"]
        self.project = self.world.project()
        self.pid = self.project["id"]
        self.headers = auth_headers(self.token)
        self.base = f"/api/v1/projects/{self.pid}/modules/stakeholders"
        self.decision = self.world.decision(self.project)

    def engage(self, *, link: bool = True, **extra) -> str:
        """Logs an engagement and links it from the Decision."""
        made = self.client.post(f"{self.base}/engagements", headers=self.headers, json={
            "title": "Review", "channel": "workshop", "engagement_date": TODAY.isoformat(), **extra,
        })
        assert made.status_code == 201, made.text
        if link:
            self.world.link(("decision", self.decision), ("engagement", uuid.UUID(made.json()["id"])))
        return made.json()["id"]

    def met(self, *conditions: dict, today: str | None = None) -> bool:
        """Whether the Decision meets a rule asking for an engagement with `conditions`."""
        rule = _add_rule(self.client, self.token, self.pid, {**_needs(*conditions), "name": uuid.uuid4().hex})
        resp = self.client.get(
            _project_url(self.pid, f"/{rule['id']}/evaluation"), headers={**self.headers, **({"X-Client-Date": today} if today else {})},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["problems"] == [] and resp.json()["in_scope"] == 1
        return resp.json()["satisfied"] == 1


def test_a_decision_is_approved_only_after_an_engagement_that_covers_the_persona(client, admin_token):
    r = Reviews(client, admin_token, "Cond Approve Org")
    persona = _create_project_persona(client, r.token, r.pid, name="Clinician")
    _add_rule(client, r.token, r.pid, _needs(
        _cond(COVERS, _ref("persona", persona["id"])), _cond(HELD), refuse_move=True, refuse_move_states=["approved"],
    ))
    url = f"/api/v1/projects/{r.pid}/modules/decisions/{r.decision}"
    submitted = client.post(f"{url}/submit-for-review", headers=r.headers)
    assert submitted.status_code == 200, submitted.text

    planned = r.engage(persona_ids=[persona["id"]], engagement_date=(TODAY + timedelta(days=7)).isoformat())
    refused = client.post(f"{url}/approve", json={}, headers=r.headers)
    assert refused.status_code == 409, refused.text
    assert "that covers persona Clinician and has taken place" in json.dumps(refused.json())

    held = client.put(
        f"{r.base}/engagements/{planned}", json={"engagement_date": TODAY.isoformat()}, headers=r.headers,
    )
    assert held.status_code == 200, held.text
    approved = client.post(f"{url}/approve", json={}, headers=r.headers)
    assert approved.status_code == 200, approved.text


def test_a_persona_is_covered_when_recorded_or_represented_by_a_participant(client, admin_token):
    r = Reviews(client, admin_token, "Cond Persona Org")
    clinician, nurse, auditor = (_create_project_persona(client, r.token, r.pid, name=n) for n in ("Clinician", "Nurse", "Auditor"))
    speaker = _create_project_stakeholder(client, r.token, r.pid, name="Sam")
    represents = client.post(
        f"{r.base}/stakeholders/{speaker['id']}/personas", json={"persona_id": nurse["id"]}, headers=r.headers,
    )
    assert represents.status_code == 201, represents.text
    r.engage(persona_ids=[clinician["id"]], stakeholder_ids=[speaker["id"]])

    def covers(*personas: dict) -> bool:
        return r.met(_cond(COVERS, *(_ref("persona", p["id"]) for p in personas)))

    assert (covers(clinician), covers(nurse), covers(auditor), covers(auditor, nurse)) == (True, True, False, True)


def test_an_anonymous_participant_represents_a_persona_while_the_research_extras_are_on(client, admin_token):
    r = Reviews(client, admin_token, "Cond Anonymous Org")
    persona = _create_project_persona(client, r.token, r.pid, name="Visitor")

    def extras(enabled: bool) -> None:
        resp = client.put(
            f"/api/v1/orgs/{r.org_id}/modules/stakeholders/subcomponents/research_extras", json={"enabled": enabled}, headers=r.headers,
        )
        assert resp.status_code == 200, resp.text

    extras(True)
    r.engage(anonymous_participants=[{"label": "P1", "persona_id": persona["id"]}])
    assert r.met(_cond(COVERS, _ref("persona", persona["id"])))
    extras(False)
    assert not r.met(_cond(COVERS, _ref("persona", persona["id"])))


def test_a_group_is_included_as_audience_or_through_a_member_of_it_or_a_group_beneath_it(client, admin_token):
    r = Reviews(client, admin_token, "Cond Group Org")
    client_group = _group(client, r.token, r.pid, "Client")
    acme = _group(client, r.token, r.pid, "Acme", parent=client_group["id"])
    supplier, board = _group(client, r.token, r.pid, "Supplier"), _group(client, r.token, r.pid, "Board")
    member = _create_project_stakeholder(client, r.token, r.pid, name="Ana")
    _add_to_group(client, r.token, r.pid, acme["id"], member["id"])
    r.engage(stakeholder_ids=[member["id"]], group_ids=[board["id"]])

    def includes(group: dict) -> bool:
        return r.met(_cond(GROUP, _ref("stakeholder_group", group["id"])))

    assert [includes(g) for g in (client_group, acme, board, supplier)] == [True, True, True, False]


def test_a_facilitator_is_a_user_or_a_group_as_recorded(client, admin_token):
    r = Reviews(client, admin_token, "Cond Facilitator Org")
    user = r.world.user_id
    review = create_org_group(client, r.token, r.org_id, "Review board", users=(user,))
    team = create_project_group(client, r.token, r.pid, "Team", users=(user,))
    r.engage(facilitators=[_ref("org_group", review)])
    assert r.met(_cond(FACILITATED, _ref("org_group", review)))
    assert r.met(_cond(FACILITATED, _ref("project_group", team), _ref("org_group", review)))
    assert not r.met(_cond(FACILITATED, _ref("project_group", team)))
    assert not r.met(_cond(FACILITATED, _ref("user", user)))


@pytest.mark.parametrize(("days", "client_day", "expected"), [
    (0, 0, True), (1, 0, False), (-30, 0, True),
    # 09:00 at UTC+10: the caller's day is a day ahead of the server's.
    (1, 1, True),
    # 23:00 at UTC-8: the caller's day is a day behind the server's.
    (0, -1, False), (-1, -1, True),
])
def test_an_engagement_has_taken_place_by_the_callers_day(client, admin_token, days, client_day, expected):
    r = Reviews(client, admin_token, f"Cond Date Org {days} {client_day}")
    r.engage(engagement_date=(TODAY + timedelta(days=days)).isoformat())
    assert r.met(_cond(HELD), today=(TODAY + timedelta(days=client_day)).isoformat()) is expected


def test_one_engagement_must_meet_every_condition(client, admin_token):
    r = Reviews(client, admin_token, "Cond Every Org")
    persona = _create_project_persona(client, r.token, r.pid, name="Clinician")
    r.engage(persona_ids=[persona["id"]], engagement_date=(TODAY + timedelta(days=3)).isoformat())
    r.engage()
    wanted = (_cond(COVERS, _ref("persona", persona["id"])), _cond(HELD))
    assert not r.met(*wanted)
    r.engage(persona_ids=[persona["id"]])
    assert r.met(*wanted)


def test_the_status_says_which_condition_a_linked_engagement_does_not_meet(client, admin_token):
    r = Reviews(client, admin_token, "Cond Reason Org")
    persona = _create_project_persona(client, r.token, r.pid, name="Clinician")
    _add_rule(client, r.token, r.pid, _needs(_cond(COVERS, _ref("persona", persona["id"]))))
    r.engage()
    status = client.get(
        f"/api/v1/projects/{r.pid}/modules/traceability/status/decision/{r.decision}", headers=r.headers,
    )
    assert status.status_code == 200, status.text
    leaf = status.json()["rules"][0]["leaves"][0]
    assert leaf["label"] == "Links to Engagement that covers persona Clinician"
    assert [b["reason"] for b in leaf["blocking"]] == ["does not cover persona Clinician"]


# --- what may be named ----------------------------------------------------------------------------


def test_a_rule_names_only_what_its_owner_can_use(client, admin_token):
    r = Reviews(client, admin_token, "Cond Owner Org")
    other = Reviews(client, admin_token, "Cond Other Org")
    mine = _create_project_persona(client, r.token, r.pid, name="Mine")
    shared = _create_org_persona(client, r.token, r.org_id, name="Shared")
    foreign = _create_org_persona(client, other.token, other.org_id, name="Foreign")
    sibling = _create_project_persona(client, r.token, r.world.project("Q")["id"], name="Sibling")
    profile = _create(client, r.token, r.org_id, "Regulated")

    def rule(persona: dict) -> dict:
        return {**_needs(_cond(COVERS, _ref("persona", persona["id"]))), "name": uuid.uuid4().hex}

    for persona, project_status, profile_status in (
        (mine, 201, 422), (shared, 201, 201), (foreign, 422, 422), (sibling, 422, 422), ({"id": uuid.uuid4()}, 422, 422),
    ):
        _add_rule(client, r.token, r.pid, rule(persona), status=project_status)
        _add_profile_rule(client, r.token, r.org_id, profile["id"], rule(persona), status=profile_status)

    team = create_project_group(client, r.token, r.pid, "Team")
    foreign_group = create_org_group(client, other.token, other.org_id, "Foreign board")
    for reference, project_status, profile_status in (
        (_ref("project_group", team), 201, 422), (_ref("org_group", foreign_group), 422, 422),
    ):
        body = _needs(_cond(FACILITATED, reference))
        _add_rule(client, r.token, r.pid, {**body, "name": uuid.uuid4().hex}, status=project_status)
        _add_profile_rule(client, r.token, r.org_id, profile["id"], {**body, "name": uuid.uuid4().hex}, status=profile_status)


@pytest.mark.parametrize("condition", [
    {"key": "unknown"}, {"key": COVERS}, {"key": COVERS, "references": []},
    {"key": HELD, "references": [{"type": "persona", "id": str(uuid.uuid4())}]},
    {"key": COVERS, "references": [{"type": "stakeholder_group", "id": str(uuid.uuid4())}]},
])
def test_a_condition_that_is_not_registered_or_names_the_wrong_thing_is_refused(client, admin_token, condition):
    r = Reviews(client, admin_token, f"Cond Shape Org {uuid.uuid4().hex[:6]}")
    _add_rule(client, r.token, r.pid, _needs(condition), status=422)


def test_a_condition_belongs_to_its_record_type_and_never_to_a_matrix_column(client, admin_token):
    r = Reviews(client, admin_token, "Cond Type Org")
    _add_rule(client, r.token, r.pid, _body("Wrong type", requires={
        "op": "link", "targets": [{"artefact_type": "requirement", "conditions": [_cond(HELD)]}],
    }), status=422)
    with pytest.raises(rule_tree.RuleTreeError, match="matrix column"):
        rule_tree.parse_targets([{"artefact_type": "engagement", "conditions": [_cond(HELD)]}], "", None, conditions=False)
    with pytest.raises(rule_tree.RuleTreeError, match="given twice"):
        rule_tree.parse_targets([{"artefact_type": "engagement", "conditions": [_cond(HELD), _cond(HELD)]}], "", None)


def test_the_options_offer_the_conditions_and_what_the_owner_may_name(client, admin_token):
    r = Reviews(client, admin_token, "Cond Options Org")
    _create_project_persona(client, r.token, r.pid, name="Mine")
    _create_org_persona(client, r.token, r.org_id, name="Shared")
    parent = _group(client, r.token, r.pid, "Client")
    _group(client, r.token, r.pid, "Acme", parent=parent["id"])
    project = client.get(_project_url(r.pid, "/options"), headers=r.headers).json()
    organisation = client.get(ORG.format(org=r.org_id) + "/rules/options", headers=r.headers).json()
    assert (project["organization_id"], project["project_id"], organisation["project_id"]) == (r.org_id, r.pid, None)

    def labels(options: dict, key: str) -> list[str] | None:
        found = next(c for c in options["target_conditions"] if c["key"] == key)
        assert found["artefact_types"] == ["engagement"]
        return None if found["choices"] is None else [c["label"] for c in found["choices"]]

    assert labels(project, COVERS) == ["Mine", "Shared"] and labels(organisation, COVERS) == ["Shared"]
    assert labels(project, GROUP) == ["Client", "Client > Acme"]
    assert labels(project, FACILITATED) is None and labels(project, HELD) is None


# --- renames and deletions ------------------------------------------------------------------------


def test_a_rename_changes_the_name_shown_and_not_the_rule_and_a_deletion_is_reported(client, admin_token):
    r = Reviews(client, admin_token, "Cond Rename Org")
    group = _group(client, r.token, r.pid, "Client")
    _add_rule(client, r.token, r.pid, _needs(_cond(GROUP, _ref("stakeholder_group", group["id"]))))
    r.engage(group_ids=[group["id"]])

    def named() -> dict:
        return _rules(client, r.token, r.pid)[0]["requires"]["targets"][0]["conditions"][0]["references"][0]

    assert named() == {"type": "stakeholder_group", "id": group["id"], "label": "Client", "exists": True}
    renamed = client.patch(f"{r.base}/stakeholder-groups/{group['id']}", json={"name": "Customer"}, headers=r.headers)
    assert renamed.status_code == 200, renamed.text
    assert named()["label"] == "Customer"

    deleted = client.delete(f"{r.base}/stakeholder-groups/{group['id']}", headers=r.headers)
    assert deleted.status_code in (200, 204), deleted.text
    rule = _rules(client, r.token, r.pid)[0]
    assert named()["exists"] is False
    assert rule["problems"] == ["The condition 'Includes stakeholder group' names a record that no longer exists."]


def test_a_group_a_rule_names_is_not_deleted(client, admin_token):
    r = Reviews(client, admin_token, "Cond Delete Org")
    review = create_org_group(client, r.token, r.org_id, "Review board")
    team = create_project_group(client, r.token, r.pid, "Team")
    rule = _add_rule(client, r.token, r.pid, _needs(_cond(FACILITATED, _ref("org_group", review), _ref("project_group", team))))
    urls = (f"/api/v1/orgs/{r.org_id}/groups/{review}", f"/api/v1/projects/{r.pid}/groups/{team}")
    for url in urls:
        refused = client.delete(url, headers=r.headers)
        assert refused.status_code in (400, 409) and "Decisions follow an engagement" in refused.text, refused.text
    assert client.delete(_project_url(r.pid, f"/{rule['id']}"), headers=r.headers).status_code == 204
    for url in urls:
        assert client.delete(url, headers=r.headers).status_code in (200, 204)


def test_a_rule_whose_condition_is_no_longer_registered_is_reported_and_not_evaluated(client, admin_token, monkeypatch):
    r = Reviews(client, admin_token, "Cond Gone Org")
    rule = _add_rule(client, r.token, r.pid, _needs(_cond(HELD)))
    monkeypatch.setattr(registry, "get_rule_target_conditions", lambda: {})
    with SessionLocal() as db:
        row = must_get(db, GovernanceTraceabilityRule, uuid.UUID(rule["id"]))
        result = rules.evaluate(db, must_get(db, Project, uuid.UUID(r.pid)), row, view=None)
    assert result.in_scope == () and "not available" in result.problems[0]


def test_a_module_declares_each_condition_once():
    condition = RuleTargetCondition(
        key="twice", label="Twice", help="Help.", phrase="is twice", unmet="is not twice", artefact_types=("x",),
        matches=lambda *_args: set(),
    )
    with pytest.raises(ValueError, match="duplicate rule target condition key"):
        ModuleDefinition(
            key="fake", name="Fake", description="Fixture.", version="0.0.1", default_enabled=True, implemented=False,
            get_router=lambda: None, rule_target_conditions=(condition, condition),
        )


def test_a_rule_needs_the_record_types_its_conditions_name():
    rule = GovernanceTraceabilityRule(
        source_type="decision", source_subtype=None, applies_when=None, level="required",
        requires=_needs(_cond(COVERS, _ref("persona", uuid.uuid4())), _cond(FACILITATED, _ref("user", uuid.uuid4())))["requires"],
    )
    assert rule_needs.needs_of(rule).required == {("decision", None), ("engagement", None), ("persona", None)}


# --- files ----------------------------------------------------------------------------------------


def _import(r: Reviews, content: bytes, name: str) -> tuple[str, list[str]]:
    made = r.client.post(
        "/api/v1/projects/import", data={"organization_id": r.org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=r.headers,
    )
    assert made.status_code in (200, 201), made.text
    body = made.json()
    return (body.get("project") or body)["id"], body.get("warnings") or []


def test_a_projects_rule_travels_by_name_in_its_bundle(client, admin_token):
    r = Reviews(client, admin_token, "Cond Bundle Org")
    mine = _create_project_persona(client, r.token, r.pid, name="Clinician")
    _create_org_persona(client, r.token, r.org_id, name="Clinician")
    parent = _group(client, r.token, r.pid, "Client")
    acme = _group(client, r.token, r.pid, "Acme", parent=parent["id"])
    review = create_org_group(client, r.token, r.org_id, "Review board")
    _add_rule(client, r.token, r.pid, _needs(
        _cond(COVERS, _ref("persona", mine["id"])), _cond(GROUP, _ref("stakeholder_group", acme["id"])),
        _cond(FACILITATED, _ref("org_group", review), _ref("user", r.world.user_id)), _cond(HELD),
    ))
    exported = client.get(f"/api/v1/projects/{r.pid}/export", headers=r.headers)
    assert exported.status_code == 200, exported.text
    text = zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json").decode()
    rule = json.loads(text)["governance_traceability_rules"][0]
    conditions = rule["requires"]["targets"][0]["conditions"]
    assert conditions[0]["references"] == [{"type": "persona", "name": "Clinician", "owner": "project"}]
    assert conditions[1]["references"][0]["name"] == "Client > Acme"
    assert "covers persona Clinician" in policy_wording.describe_rule(rule)

    new_id, warnings = _import(r, exported.content, "Copy")
    assert not [w for w in warnings if "traceability rule" in w]
    copied = _rules(client, r.token, new_id)[0]["requires"]["targets"][0]["conditions"]
    shown = {c["key"]: [(x["type"], x["label"]) for x in c.get("references", [])] for c in copied}
    assert shown[COVERS] == [("persona", "Clinician")] and shown[GROUP] == [("stakeholder_group", "Client > Acme")]
    assert [kind for kind, _label in shown[FACILITATED]] == ["org_group", "user"] and shown[HELD] == []
    persona = client.get(
        f"/api/v1/projects/{new_id}/modules/stakeholders/personas/{copied[0]['references'][0]['id']}", headers=r.headers,
    )
    assert persona.status_code == 200 and persona.json()["project_id"] == new_id


def test_an_import_reports_what_a_condition_cannot_find(client, admin_token):
    r = Reviews(client, admin_token, "Cond Missing Org")
    _create_project_persona(client, r.token, r.pid, name="Here")

    def entry(name: str, *personas: str) -> dict:
        doc = _needs(_cond(COVERS, *({"type": "persona", "name": p, "owner": "organisation"} for p in personas)))
        return {**doc, "name": name}

    warnings: list[str] = []
    with SessionLocal() as db:
        project = must_get(db, Project, uuid.UUID(r.pid))
        rules.import_project_rows(db, project, [entry("Lost", "Gone"), entry("Part", "Here", "Gone")], warnings.append)
        db.commit()
        stored = rules.own_rules(db, project.id)
        assert [rule.name for rule in stored] == ["Part"]
        assert len(rule_references.stored_references(rule.requires for rule in stored)) == 1
    assert len(warnings) == 2 and "was not imported" in warnings[0] and "without 'Gone'" in warnings[1]


def test_a_profiles_rule_travels_in_the_organisation_bundle(client, admin_token):
    r = Reviews(client, admin_token, "Cond Org Bundle Org")
    shared = _create_org_persona(client, r.token, r.org_id, name="Shared")
    profile = _create(client, r.token, r.org_id, "Regulated")
    _add_profile_rule(client, r.token, r.org_id, profile["id"], _needs(_cond(COVERS, _ref("persona", shared["id"]))))
    exported = client.get(f"/api/v1/orgs/{r.org_id}/export", headers=r.headers)
    assert exported.status_code == 200, exported.text
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Cond Org Bundle Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    assert not [w for w in imported.json()["warnings"] if "traceability rule" in w]


# --- cost -----------------------------------------------------------------------------------------


def test_the_statement_count_does_not_grow_with_the_engagements(client, admin_token):
    r = Reviews(client, admin_token, "Cond Cost Org")
    persona = _create_project_persona(client, r.token, r.pid, name="Clinician")
    group = _group(client, r.token, r.pid, "Client")
    member = _create_project_stakeholder(client, r.token, r.pid, name="Ana")
    _add_to_group(client, r.token, r.pid, group["id"], member["id"])
    requires = rule_tree.parse_requires(_needs(
        _cond(COVERS, _ref("persona", persona["id"])), _cond(GROUP, _ref("stakeholder_group", group["id"])),
        _cond(FACILITATED, _ref("user", r.world.user_id)), _cond(HELD),
    )["requires"])

    def cost() -> int:
        with SessionLocal() as db, _Statements() as statements:
            found = rule_evaluation.evaluate_rule(
                db, uuid.UUID(r.pid), source_type="decision", source_subtype=None, applies_when=None, requires=requires,
            )
        assert found.in_scope[0].leaves[0].count > 0
        return statements.count

    values: dict[str, Any] = {
        "persona_ids": [persona["id"]], "stakeholder_ids": [member["id"]], "facilitators": [_ref("user", r.world.user_id)],
    }
    r.engage(**values)
    few = cost()
    for _ in range(6):
        r.engage(**values)
    assert cost() == few


def test_a_rule_without_a_condition_costs_nothing_more(client, admin_token, monkeypatch):
    r = Reviews(client, admin_token, "Cond Plain Org")
    r.engage()
    requires = rule_tree.parse_requires(_leaf("engagement"))

    def cost() -> int:
        with SessionLocal() as db, _Statements() as statements:
            rule_evaluation.evaluate_rule(
                db, uuid.UUID(r.pid), source_type="decision", source_subtype=None, applies_when=None, requires=requires,
            )
        return statements.count

    before = cost()
    monkeypatch.setattr(rule_references, "names_of", lambda *_args: {})
    assert cost() == before
