"""Tests for the organisation's control over what projects define for themselves (`modules.traceability.definition_control`,
`services.project_definitions`): refusal of writes and inactive rows for each kind, exemptions in both directions,
inheritance from a parent that shares, who may change the control, the module hold, the preview, audit and bundles."""

from __future__ import annotations

import io
import json
import uuid as uuid_lib
import zipfile

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.traceability._shared import (
    DEFINITION_CONTROL_ENTITY_TYPE,
    GOVERNANCE_ORG_MANAGER_ROLE,
    LIFECYCLE_POLICIES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_ORG_MANAGER_ROLE,
)
from app.modules.traceability.tests.test_governance_profiles import _choose
from app.modules.traceability.tests.test_governance_required_groups import World
from app.modules.traceability.tests.test_traceability_matrices import _definition, _level
from app.modules.traceability.tests.test_traceability_rules import _body as _rule_body
from tests.conftest import auth_headers, create_org_user, create_project, login

ALL_KINDS = [
    "lifecycle", "stage_workflow", "approval", "review", "link_review", "baseline", "configuration_requirements", "traceability_rule",
    "traceability_matrix",
    "governance_profile",
]
REQ = "requirement"


class Control(World):
    """A world with a parent project and a child of it, and helpers for the control."""

    def __init__(self, client, admin_token, name: str) -> None:
        super().__init__(client, admin_token, name)
        self.parent = create_project(client, self.token, self.org_id, "Programme", can_be_parent=True)
        self.child = create_project(client, self.token, self.org_id, "Delivery", parent_project_id=self.parent["id"])

    def org_url(self, tail: str = "") -> str:
        return f"/api/v1/orgs/{self.org_id}/modules/{TRACEABILITY_MODULE_KEY}/definition-control{tail}"

    @staticmethod
    def body(*not_allowed: str, inherit: bool = False, exemptions=(), allowed=(), general: dict | None = None) -> dict:
        return {
            **({} if general is None else {"general": general}),
            "settings": [
                *({"kind": k, "allowed": False, "inherit": inherit} for k in not_allowed),
                *({"kind": k, "allowed": True} for k in allowed),
            ],
            "exemptions": list(exemptions),
        }

    def save(self, body: dict, status: int = 200, headers=None) -> dict:
        resp = self.client.put(self.org_url(), json=body, headers=headers or self.headers)
        assert resp.status_code == status, resp.text
        return resp.json()

    def disallow(self, *kinds: str, inherit: bool = False, exemptions=(), status: int = 200, headers=None) -> dict:
        resp = self.client.put(
            self.org_url(), json=self.body(*kinds, inherit=inherit, exemptions=exemptions),
            headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def preview(self, *kinds: str, inherit: bool = False, exemptions=()) -> dict:
        resp = self.client.post(
            self.org_url("/preview"), json=self.body(*kinds, inherit=inherit, exemptions=exemptions), headers=self.headers,
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def status(self, project_id: str, headers=None) -> dict[str, dict]:
        resp = self.client.get(f"/api/v1/projects/{project_id}/definition-control", headers=headers or self.headers)
        assert resp.status_code == 200, resp.text
        return {k["kind"]: k for k in resp.json()["kinds"]}

    def share(self, project_id: str, kind: str, shared: bool, status: int = 200, headers=None) -> None:
        resp = self.client.put(
            f"/api/v1/projects/{project_id}/definition-control/{kind}", json={"shared": shared},
            headers=headers or self.headers,
        )
        assert resp.status_code == status, resp.text

    def send(self, method: str, url: str, status: int, **kwargs) -> dict:
        resp = self.client.request(method, url, headers=self.headers, **kwargs)
        assert resp.status_code == status, f"{method} {url}: {resp.status_code} {resp.text}"
        return resp.json() if resp.content else {}

    def get(self, url: str) -> dict:
        return self.send("GET", url, 200)

    @staticmethod
    def module_url(project_id: str, tail: str) -> str:
        return f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}{tail}"

    # --- one write and one read of what applies, per kind ----------------------------------------

    def set_lifecycle(self, project_id: str, states, status: int = 200) -> dict:
        return self.send(
            "PUT", f"/api/v1/projects/{project_id}/lifecycles/{REQ}", status, json={"disabled_states": states},
        )

    def disabled(self, project_id: str) -> list[str]:
        found = self.get(f"/api/v1/projects/{project_id}/lifecycles")["lifecycles"]
        return next(entry for entry in found if entry["artefact_type"] == REQ)["disabled"]

    def set_approval(self, project_id: str, roles, status: int = 200) -> dict:
        body = {"roles": roles, "groups": []} if roles is not None else {"roles": None}
        return self.send("PUT", self.module_url(project_id, f"/approval-policies/{REQ}"), status, json=body)

    def approval(self, project_id: str) -> dict:
        found = self.get(self.module_url(project_id, "/approval-policies"))["types"]
        return next(entry for entry in found if entry["artefact_type"] == REQ)

    def set_review(self, project_id: str, settings, status: int = 200) -> dict:
        return self.send(
            "PUT", self.module_url(project_id, f"/review-policies/{REQ}"), status, json={"settings": settings},
        )

    def review(self, project_id: str) -> dict:
        found = self.get(self.module_url(project_id, "/review-policies"))["types"]
        return next(entry for entry in found if entry["artefact_type"] == REQ)

    def set_baseline(self, project_id: str, settings, status: int = 200) -> dict:
        return self.send("PUT", self.module_url(project_id, "/baseline-policy"), status, json={"settings": settings})

    def checks(self, project_id: str) -> list[str]:
        return [c["key"] for c in self.get(self.module_url(project_id, "/baseline-policy"))["checks"]]

    def add_rule(self, project_id: str, name: str = "Traced", status: int = 201) -> dict:
        return self.send("POST", self.module_url(project_id, "/rules"), status, json=_rule_body(name))

    def rules(self, project_id: str) -> dict[str, bool]:
        return {r["name"]: r["in_effect"] for r in self.get(self.module_url(project_id, "/rules"))["rules"]}

    def add_matrix(self, project_id: str, name: str = "Trace down", status: int = 201) -> dict:
        definition = _definition(_level(subtype="Stakeholder Requirement", direction="incoming"))
        return self.send(
            "POST", self.module_url(project_id, "/matrices"), status, json={"name": name, "definition": definition},
        )

    def matrices(self, project_id: str) -> dict[str, bool]:
        found = self.get(self.module_url(project_id, "/matrices"))["matrices"]
        return {m["name"]: m["in_effect"] for m in found if m["source"] != "built_in"}

    def add_workflow(self, project_id: str, name: str = "Agile", status: int = 201) -> dict:
        body = {"name": name, "phases": [{"name": "Open", "kind": "open"}, {"name": "Done", "kind": "closed"}]}
        return self.send("POST", f"/api/v1/projects/{project_id}/stage-workflows", status, json=body)

    def workflows(self, project_id: str) -> list[str]:
        """The names of the workflows the project may choose."""
        return [w["name"] for w in self.get(f"/api/v1/projects/{project_id}/stage-workflows") if w["offered"]]


REVIEW = {"interval_days": 30}
BASELINE = {"checks": ["traceability:required_approvals"]}


@pytest.fixture
def world(client, admin_token):
    return Control(client, admin_token, f"Definition Control {uuid_lib.uuid4().hex[:8]}")


def _exemption(project_id: str, *kinds: str, allows: bool, include_children: bool = False, inherit: bool = False) -> dict:
    return {
        "project_id": project_id, "allows": allows, "include_children": include_children, "inherit": inherit,
        "kinds": list(kinds), "reason": "Agreed by the review board",
    }


def _detail(event: AuditEvent) -> dict:
    """An audit event's detail, which these events always carry."""
    assert event.detail is not None
    return event.detail


def _events(entity_type: str, organization_id: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_type == entity_type, AuditEvent.organization_id == uuid_lib.UUID(organization_id),
            ).order_by(AuditEvent.created_at)
        ))
    finally:
        db.close()


# --- the setting and each kind ---------------------------------------------------------------------


def test_every_kind_is_allowed_until_the_organisation_says_otherwise(world):
    control = world.get(world.org_url())
    assert [s["kind"] for s in control["settings"]] == ALL_KINDS
    assert all(s["allowed"] and s["can_change"] for s in control["settings"])
    assert control["exemptions"] == []
    found = world.status(world.project["id"])
    assert sorted(found) == sorted(ALL_KINDS)
    assert all(k["allowed"] and k["shared"] and not k["has_own"] for k in found.values())


def test_disallowed_lifecycle_settings_are_kept_refused_and_not_applied(world):
    project_id = world.project["id"]
    world.set_lifecycle(project_id, ["under_review"])
    assert world.disabled(project_id) == ["under_review"]
    world.disallow("lifecycle")
    assert world.disabled(project_id) == []
    refused = world.set_lifecycle(project_id, [], status=409)
    assert "the organisation setting" in refused["detail"]
    world.send("PUT", f"/api/v1/projects/{project_id}/lifecycles/skip", 409, json={"allowed": True})
    entry = world.status(project_id)["lifecycle"]
    assert (entry["allowed"], entry["has_own"], entry["decided_by"]) == (False, True, "the organisation setting")
    world.disallow()
    assert world.disabled(project_id) == ["under_review"]
    # Removing is accepted while disallowed.
    world.disallow("lifecycle")
    world.set_lifecycle(project_id, None)
    assert world.status(project_id)["lifecycle"]["has_own"] is False


def test_disallowed_approval_review_and_baseline_policies_stop_applying(world):
    project_id = world.project["id"]
    world.set_approval(project_id, [{"kind": "project", "key": "stakeholder"}])
    world.set_review(project_id, REVIEW)
    world.set_baseline(project_id, BASELINE)
    world.disallow("approval", "review", "baseline")

    approval = world.approval(project_id)
    assert approval["own"] is not None and approval["effective"] == []
    review = world.review(project_id)
    assert review["own"] is not None and review["effective"]["interval_days"] is None
    assert world.checks(project_id) == []

    world.set_approval(project_id, [], status=409)
    world.set_review(project_id, REVIEW, status=409)
    world.set_baseline(project_id, BASELINE, status=409)
    world.set_approval(project_id, None)
    world.set_review(project_id, None)
    world.set_baseline(project_id, None)
    assert not any(world.status(project_id)[k]["has_own"] for k in ("approval", "review", "baseline"))


def test_disallowed_rules_and_matrices_are_listed_as_not_in_effect_and_can_only_be_deleted(world):
    project_id = world.project["id"]
    rule = world.add_rule(project_id)
    matrix = world.add_matrix(project_id)
    world.disallow("traceability_rule", "traceability_matrix")
    assert world.rules(project_id) == {"Traced": False}
    assert world.matrices(project_id) == {"Trace down": False}
    world.add_rule(project_id, "Another", status=409)
    world.add_matrix(project_id, "Another", status=409)
    rules_url = world.module_url(project_id, f"/rules/{rule['id']}")
    matrix_url = world.module_url(project_id, f"/matrices/{matrix['id']}")
    world.send("PATCH", rules_url, 409, json={"name": "Renamed"})
    world.send("PATCH", matrix_url, 409, json={"name": "Renamed"})
    world.send("GET", matrix_url + "/view", 404)
    hierarchy = world.get(world.module_url(project_id, "/rules/hierarchy"))
    assert hierarchy["edges"] == []
    world.send("DELETE", rules_url, 204)
    world.send("DELETE", matrix_url, 204)
    assert world.rules(project_id) == {}


def test_disallowed_stage_workflows_are_not_offered_and_hidden_defaults_return_when_none_is_left(world):
    project_id = world.project["id"]
    own = world.add_workflow(project_id)
    standard = world.get(f"/api/v1/projects/{project_id}/stage-workflows")[0]
    assert standard["scope"] == "organisation"
    # Hiding an organisation default stays the project's choice.
    world.send("DELETE", f"/api/v1/projects/{project_id}/stage-workflows/{standard['id']}", 204)
    assert world.workflows(project_id) == ["Agile"]

    world.disallow("stage_workflow")
    assert world.workflows(project_id) == ["Standard"]
    listed = world.get(f"/api/v1/projects/{project_id}/stage-workflows")
    assert [(w["name"], w["offered"], w["not_in_effect"]) for w in listed] == [("Standard", True, False), ("Agile", False, True)]
    world.add_workflow(project_id, "Waterfall", status=409)
    world.send(
        "PUT", f"/api/v1/projects/{project_id}/stage-workflows/{own['id']}", 409,
        json={"name": "Agile", "phases": [{"name": "Open", "kind": "open"}]},
    )
    world.send("DELETE", f"/api/v1/projects/{project_id}/stage-workflows/{own['id']}", 204)
    assert world.status(project_id)["stage_workflow"]["has_own"] is False


def test_a_default_profile_can_still_be_opted_out_of(world):
    profile = world.profile(mode="default")
    world.disallow("approval", "traceability_rule")
    _choose(world.client, world.token, world.project["id"], profile["id"], False)


# --- the general rule ------------------------------------------------------------------------------

REFUSE_ALL = {"allowed": False, "inherit": False}


def _applied(control: dict) -> dict[str, tuple[bool, bool, bool]]:
    return {s["kind"]: (s["own"], s["allowed"], s["inherit"]) for s in control["settings"]}


def test_a_kind_with_no_rule_of_its_own_takes_the_general_rule(world):
    project_id = world.project["id"]
    saved = world.save(world.body(general={"allowed": False, "inherit": True}, allowed=["baseline"]))
    assert saved["general"] == {"allowed": False, "inherit": True, "can_change": True}
    applied = _applied(saved)
    assert applied["baseline"] == (True, True, False)
    assert applied["approval"] == (False, False, True)
    # A project's profiles reach nested projects by their own targets, so there is nothing to inherit.
    assert applied["governance_profile"] == (False, False, False)
    world.set_approval(project_id, [], status=409)
    world.set_baseline(project_id, BASELINE)
    allowed = {kind for kind, entry in world.status(project_id).items() if entry["allowed"]}
    assert allowed == {"baseline"}


def test_a_rule_that_repeats_the_general_rule_is_kept_and_outlives_a_change_to_it(world):
    saved = world.save(world.body(allowed=["approval"]))
    assert _applied(saved)["approval"] == (True, True, False)
    saved = world.save(world.body(general=REFUSE_ALL, allowed=["approval"]))
    assert {kind for kind, (_own, allowed, _inherit) in _applied(saved).items() if allowed} == {"approval"}
    saved = world.save(world.body(general=REFUSE_ALL))
    assert not any(allowed for _own, allowed, _inherit in _applied(saved).values())


def test_a_request_with_no_general_rule_allows_every_kind_left_out(world):
    world.save(world.body(general=REFUSE_ALL))
    saved = world.disallow("review")
    assert saved["general"]["allowed"] is True
    assert {kind for kind, (_own, allowed, _inherit) in _applied(saved).items() if not allowed} == {"review"}


def test_an_exemption_lifts_the_general_rule(world):
    project_id = world.project["id"]
    world.save(world.body(general=REFUSE_ALL, exemptions=[_exemption(project_id, "approval", allows=True)]))
    assert world.status(project_id)["approval"]["allowed"] is True
    assert world.status(world.parent["id"])["approval"]["allowed"] is False
    listed = world.client.get(world.org_url(), headers=world.headers).json()["exemptions"]
    assert [(e["project_name"], e["project_code"]) for e in listed] == [(world.project["name"], world.project["code"])]


@pytest.mark.parametrize("role_key", [GOVERNANCE_ORG_MANAGER_ROLE, TRACEABILITY_ORG_MANAGER_ROLE])
def test_the_general_rule_needs_the_right_over_every_kind(world, role_key):
    headers = _delegate(world, role_key)
    assert world.client.get(world.org_url(), headers=headers).json()["general"]["can_change"] is False
    world.save(world.body(general=REFUSE_ALL), status=403, headers=headers)
    # A general rule sent with a meaningless inherit is the stored one, not a change.
    kind = "approval" if role_key == GOVERNANCE_ORG_MANAGER_ROLE else "traceability_rule"
    world.save(world.body(kind, general={"allowed": True, "inherit": True}), headers=headers)


def test_a_rule_of_the_other_half_cannot_be_pinned_or_removed(world):
    headers = _delegate(world, TRACEABILITY_ORG_MANAGER_ROLE)
    world.save(world.body(allowed=["approval"]), status=403, headers=headers)
    world.save(world.body(allowed=["approval"]))
    world.save(world.body(), status=403, headers=headers)


# --- exemptions ------------------------------------------------------------------------------------


def test_an_exemption_allows_what_the_setting_refuses_and_the_nearest_one_decides(world):
    parent, child, other = world.parent["id"], world.child["id"], world.project["id"]
    world.disallow("approval", exemptions=[_exemption(parent, "approval", allows=True, include_children=True)])
    allowed = {p: world.status(p)["approval"]["allowed"] for p in (parent, child, other)}
    assert allowed == {parent: True, child: True, other: False}

    world.disallow("approval", exemptions=[
        _exemption(parent, "approval", allows=True, include_children=True),
        _exemption(child, "approval", allows=False),
    ])
    assert world.status(child)["approval"]["decided_by"] == "an exemption of this project"


def test_an_exemption_keeps_its_meaning_when_the_setting_changes(world):
    parent, child, other = world.parent["id"], world.child["id"], world.project["id"]
    refusal = _exemption(parent, "baseline", allows=False, include_children=True)
    world.disallow(exemptions=[refusal])
    assert world.status(child)["baseline"]["decided_by"] == "an exemption of project Programme"
    assert world.status(other)["baseline"]["allowed"] is True
    world.disallow("baseline", exemptions=[refusal])
    assert world.status(child)["baseline"]["allowed"] is False
    assert world.status(other)["baseline"]["allowed"] is False


@pytest.mark.parametrize("exemption", [
    {"allows": True, "kinds": ["unknown"], "reason": "x"},
    {"allows": True, "kinds": ["approval"], "reason": "   "},
])
def test_an_invalid_exemption_is_refused(world, exemption):
    world.disallow(exemptions=[{"project_id": world.project["id"], **exemption}], status=422)


def test_conflicting_and_foreign_exemptions_are_refused(world, client, admin_token):
    project_id = world.project["id"]
    world.disallow(
        exemptions=[_exemption(project_id, "approval", allows=True), _exemption(project_id, "approval", allows=False)],
        status=422,
    )
    world.disallow(
        exemptions=[_exemption(project_id, "approval", allows=True), _exemption(project_id, "review", allows=True)],
        status=422,
    )
    elsewhere = Control(client, admin_token, f"Elsewhere {uuid_lib.uuid4().hex[:8]}")
    world.disallow(exemptions=[_exemption(elsewhere.project["id"], "approval", allows=False)], status=422)
    world.disallow("nonsense", status=422)


# --- inheritance -----------------------------------------------------------------------------------


def test_a_refused_child_takes_a_parents_rows_only_when_both_the_organisation_and_the_parent_allow_it(world):
    parent, child = world.parent["id"], world.child["id"]
    world.add_rule(parent, "From the programme")
    world.add_rule(child, "Own")
    parent_allowed = [_exemption(parent, "traceability_rule", allows=True)]

    world.disallow("traceability_rule", exemptions=parent_allowed)
    assert world.rules(child) == {"Own": False}

    world.disallow("traceability_rule", inherit=True, exemptions=parent_allowed)
    assert world.rules(child) == {"From the programme": True, "Own": False}
    assert world.status(child)["traceability_rule"]["inherits"] is True

    world.share(parent, "traceability_rule", False)
    assert world.status(parent)["traceability_rule"]["shared"] is False
    assert world.rules(child) == {"Own": False}
    world.share(parent, "traceability_rule", True)
    assert world.rules(child) == {"From the programme": True, "Own": False}


def test_a_refused_parents_rows_reach_no_child(world):
    parent, child = world.parent["id"], world.child["id"]
    world.set_review(parent, REVIEW)
    assert world.review(child)["effective"]["interval_days"] == 30
    world.disallow("review", exemptions=[_exemption(child, "review", allows=True)])
    assert world.status(child)["review"]["allowed"] is True
    assert world.review(child)["effective"]["interval_days"] is None


def test_sharing_is_unaffected_for_an_allowed_child(world):
    world.set_review(world.parent["id"], REVIEW)
    world.share(world.parent["id"], "review", False)
    assert world.review(world.child["id"])["effective"]["interval_days"] == 30


def test_sharing_needs_the_right_for_the_kind_and_a_signed_in_person(world):
    parent = world.parent["id"]
    world.share(parent, "review", False, status=403, headers=auth_headers(world.user_token))
    world.share(parent, "review", False, status=403, headers=world.token_headers())
    world.share(parent, "nonsense", False, status=404)
    world.share(parent, "review", False)
    world.share(parent, "review", False)
    events = _events("project_definition_sharing", world.org_id)
    assert [_detail(e)["after"] for e in events] == [{"shared": False}]


# --- who may change it -----------------------------------------------------------------------------


def _delegate(world: Control, role_key: str) -> dict:
    email = f"delegate_{uuid_lib.uuid4().hex[:8]}@example.com"
    user_id = create_org_user(world.client, world.token, world.org_id, email)
    resp = world.client.post(
        f"/api/v1/orgs/{world.org_id}/users/{user_id}/module-roles",
        json={"module_key": TRACEABILITY_MODULE_KEY, "role_key": role_key}, headers=world.headers,
    )
    assert resp.status_code == 204, resp.text
    return auth_headers(login(world.client, email, "Password123!"))


def test_each_manager_changes_only_the_kinds_of_their_half(world):
    governance = _delegate(world, GOVERNANCE_ORG_MANAGER_ROLE)
    traceability = _delegate(world, TRACEABILITY_ORG_MANAGER_ROLE)
    refused = world.disallow("approval", status=403, headers=traceability)
    assert "approval policy" in refused["detail"]
    world.disallow("traceability_rule", status=403, headers=governance)
    world.disallow("traceability_rule", headers=traceability)
    # A change that keeps the other half as it is needs only the right for what changes.
    world.disallow("traceability_rule", "approval", headers=governance)
    mine = world.client.get(world.org_url(), headers=governance).json()
    changeable = [s["kind"] for s in mine["settings"] if s["can_change"]]
    assert changeable == [
        "lifecycle", "stage_workflow", "approval", "review", "link_review", "baseline", "configuration_requirements",
        "governance_profile",
    ]


def test_a_member_a_token_and_a_server_administrator_cannot_change_it(world, admin_token):
    world.disallow("approval", status=403, headers=auth_headers(world.user_token))
    world.disallow("approval", status=403, headers=world.token_headers())
    assert world.client.get(world.org_url(), headers=world.token_headers()).status_code == 200
    resp = world.client.put(world.org_url(), json=world.body("approval"), headers=auth_headers(admin_token))
    assert resp.status_code in (403, 404), resp.text
    assert all(s["allowed"] for s in world.get(world.org_url())["settings"])


def test_each_change_writes_one_audit_event_with_the_values_before_and_after(world):
    world.disallow("approval", exemptions=[_exemption(world.project["id"], "approval", allows=True)])
    world.disallow("approval", exemptions=[_exemption(world.project["id"], "approval", allows=True)])
    world.disallow()
    events = _events(DEFINITION_CONTROL_ENTITY_TYPE, world.org_id)
    assert len(events) == 2
    assert events[0].project_id is None
    assert _detail(events[0])["before"] == {"general": {"allowed": True, "inherit": False}, "allowed": [], "not_allowed": [], "exemptions": []}
    assert _detail(events[0])["after"]["not_allowed"] == [{"kind": "approval", "inherit": False}]
    assert _detail(events[0])["after"]["exemptions"][0]["reason"] == "Agreed by the review board"
    assert _detail(events[1])["after"] == {"general": {"allowed": True, "inherit": False}, "allowed": [], "not_allowed": [], "exemptions": []}


# --- the hold --------------------------------------------------------------------------------------


def _switch(world: Control, project_id: str, enabled: bool, part: str | None = None, status: int = 200) -> dict:
    tail = "/enablement" if part is None else f"/subcomponents/{part}"
    return world.send("PUT", world.module_url(project_id, tail), status, json={"enabled": enabled})


def test_a_refusal_keeps_its_part_on_so_a_project_cannot_switch_it_off(world):
    project_id = world.project["id"]
    _switch(world, project_id, False)
    world.disallow("lifecycle")
    state = world.get(world.module_url(project_id, "/enablement"))
    assert state["effective_enabled"] is True
    assert state["kept_on_by"] == ["Project policy control"]
    assert state["kept_on_label"] == "organisation setting"
    refused = _switch(world, project_id, False, status=409)
    assert "organisation setting Project policy control" in refused["detail"]
    _switch(world, project_id, False, part=LIFECYCLE_POLICIES, status=409)
    # Only the refused kind's part is held.
    _switch(world, project_id, False, part="review_policies")
    world.disallow()
    assert world.get(world.module_url(project_id, "/enablement"))["effective_enabled"] is False


def test_a_part_the_organisation_switches_off_lifts_the_refusal(world):
    project_id = world.project["id"]
    world.disallow("lifecycle")
    resp = world.client.put(
        f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/subcomponents/{LIFECYCLE_POLICIES}",
        json={"enabled": False}, headers=world.headers,
    )
    assert resp.status_code == 200, resp.text
    assert world.status(project_id)["lifecycle"]["allowed"] is True
    world.set_lifecycle(project_id, ["under_review"])


def test_an_exempt_project_is_not_held(world):
    project_id = world.project["id"]
    _switch(world, project_id, False)
    world.disallow("approval", exemptions=[_exemption(project_id, "approval", allows=True)])
    assert world.get(world.module_url(project_id, "/enablement"))["effective_enabled"] is False


# --- preview ---------------------------------------------------------------------------------------


def test_the_preview_lists_what_stops_applying_and_what_switches_on_without_saving(world):
    project_id, parent = world.project["id"], world.parent["id"]
    world.set_approval(project_id, [{"kind": "project", "key": "stakeholder"}])
    world.set_review(parent, REVIEW)
    _switch(world, world.child["id"], False)
    found = world.preview("approval", "review")
    changes = {(c["project_name"], c["kind"]): c for c in found["changes"]}
    mine = changes[("Existing", "approval")]
    assert (mine["was_from"], mine["now_from"], mine["items"]) == ("Existing", None, ["Requirement"])
    assert changes[("Delivery", "review")]["was_from"] == "Programme"
    assert {p["project_name"] for p in found["switched_on"]} == {"Delivery"}
    # Nothing was saved or switched.
    assert world.status(project_id)["approval"]["allowed"] is True
    assert world.get(world.module_url(world.child["id"], "/enablement"))["effective_enabled"] is False


def test_the_preview_shows_rows_that_would_apply_again(world):
    project_id = world.project["id"]
    world.add_rule(project_id)
    world.disallow("traceability_rule")
    found = world.preview()
    assert [(c["project_name"], c["was_from"], c["now_from"]) for c in found["changes"]] == [("Existing", None, "Existing")]


# --- bundles ---------------------------------------------------------------------------------------


def _import_project(world: Control, content: bytes, name: str) -> dict:
    resp = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org_id, "name": name},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=world.headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_a_project_bundle_keeps_rows_and_sharing_and_reports_what_takes_no_effect(world):
    project_id = world.project["id"]
    world.add_rule(project_id)
    world.share(project_id, "traceability_rule", False)
    exported = world.client.get(f"/api/v1/projects/{project_id}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    world.disallow("traceability_rule")
    imported = _import_project(world, exported.content, "Copy")
    copy_id = imported["project"]["id"]
    assert any("traceability rules were kept but are not in effect" in w for w in imported["warnings"])
    assert world.rules(copy_id) == {"Traced": False}
    assert world.status(copy_id)["traceability_rule"]["shared"] is False


def test_an_organisation_bundle_carries_the_control(world, client, admin_token):
    world.save(world.body(
        "approval", inherit=True, allowed=["baseline"], general=REFUSE_ALL,
        exemptions=[_exemption(world.parent["id"], "approval", allows=True, include_children=True)],
    ))
    exported = client.get(f"/api/v1/orgs/{world.org_id}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    entry = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("org.json"))["governance_definition_control"]
    assert entry["general"] == REFUSE_ALL
    assert entry["allowed"] == ["baseline"]
    assert entry["not_allowed"] == [{"kind": "approval", "inherit": True}]
    assert entry["exemptions"][0]["kinds"] == ["approval"] and "project_ref" in entry["exemptions"][0]

    resp = client.post(
        "/api/v1/orgs/import", data={"name": f"Restored {uuid_lib.uuid4().hex[:8]}"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    restored = resp.json()
    organization_id = restored.get("organization", restored)["id"]
    db = SessionLocal()
    try:
        from app.modules.traceability import definition_control

        control = definition_control.read(db, uuid_lib.UUID(organization_id))
    finally:
        db.close()
    assert control.general == definition_control.KindRule(False)
    assert control.rules == {"approval": definition_control.KindRule(False, True), "baseline": definition_control.KindRule()}
    assert [(e.allows, e.include_children, sorted(e.kinds)) for e in control.exemptions] == [(True, True, ["approval"])]


def test_a_stage_keeps_the_phases_of_a_workflow_the_project_no_longer_offers(world):
    project_id = world.project["id"]
    own = world.add_workflow(project_id)
    world.send("POST", f"/api/v1/projects/{project_id}/stages", 201, json={"name": "Release", "workflow_id": own["id"]})
    world.disallow("stage_workflow")
    listed = {w["name"]: w for w in world.get(f"/api/v1/projects/{project_id}/stage-workflows")}
    assert listed["Agile"]["offered"] is False
    assert [p["name"] for p in listed["Agile"]["phases"]] == ["Open", "Done"]
    world.send("POST", f"/api/v1/projects/{project_id}/stages", 400, json={"name": "Next", "workflow_id": own["id"]})


def test_the_control_is_held_beside_an_enforced_profile(world):
    project_id = world.project["id"]
    world.profile(name="Safety rules")
    world.disallow("review")
    state = world.get(world.module_url(project_id, "/enablement"))
    assert state["kept_on_by"] == ["Safety rules", "Project policy control"]
    assert state["kept_on_label"] == "organisation setting"
    assert "organisation settings Safety rules, Project policy control" in _switch(world, project_id, False, status=409)["detail"]
