"""Tests for a record type that is in force before its approval, under Traceability: a rule that asks for an approved record
follows the project's setting (`services.lifecycles.approved_states_in`), and a governance profile can apply and lock that
setting. The type used is the options comparison, whose Concluded state is in force and whose Approved state is optional."""

from __future__ import annotations

import uuid

from app.modules.traceability.tests.test_configuration_requirements import _set_profile
from app.modules.traceability.tests.test_configuration_settings import _setting
from app.modules.traceability.tests.test_governance_baseline_policy import _set_project, _settings
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_traceability_rules import _add_rule, _body, _project_url, _world
from tests.conftest import auth_headers

TYPE = "options_comparison"
SETTING = "decisions:comparisons_counted_as_approved"


class Evidence:
    """A project with Decisions and Traceability on, one Decision and one options comparison linked to it."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client, self.world = client, _world(client, admin_token, name)
        self.world.enable("decisions")
        self.token, self.org_id = self.world.token, self.world.org["id"]
        self.headers = auth_headers(self.token)
        project = self.world.project()
        self.pid = project["id"]
        self.base = f"/api/v1/projects/{self.pid}/modules/decisions"
        types = self.ok(client.get(f"{self.base}/comparison-types", headers=self.headers))
        self.comparison = self.ok(client.post(
            f"{self.base}/comparisons", json={"title": "Which?", "comparison_type_id": types[0]["id"]}, headers=self.headers,
        ))["id"]
        self.world.link(("decision", self.world.decision(project)), (TYPE, uuid.UUID(self.comparison)))

    @staticmethod
    def ok(resp):
        assert resp.status_code in (200, 201), resp.text
        return resp.json()

    def move(self, *actions: str) -> None:
        url = f"{self.base}/comparisons/{self.comparison}"
        for action in actions:
            version = self.ok(self.client.get(url, headers=self.headers))["row_version"]
            self.ok(self.client.post(f"{url}/{action}", json={"row_version": version}, headers=self.headers))

    def counts(self, value: bool | None):
        """The response to setting whether a Concluded comparison counts as approved."""
        return self.client.put(
            f"{self.base}/comparison-settings", json={"concluded_counts_as_approved": value}, headers=self.headers,
        )

    def met(self) -> bool:
        """Whether the Decision meets a rule that asks for an approved comparison."""
        rule = _add_rule(self.client, self.token, self.pid, {**_body(
            "Decisions rest on an approved comparison", source="decision",
            requires={
                "op": "link", "link_types": {"mode": "any"}, "min": 1, "targets": [{"artefact_type": TYPE, "approval": "approved"}],
            },
        ), "name": uuid.uuid4().hex})
        found = self.ok(self.client.get(_project_url(self.pid, f"/{rule['id']}/evaluation"), headers=self.headers))
        assert found["problems"] == [] and found["in_scope"] == 1
        return found["satisfied"] == 1


def test_a_rule_for_an_approved_record_follows_the_projects_setting(client, admin_token):
    e = Evidence(client, admin_token, "Unapproved Rule Org")
    assert not e.met()
    e.move("start", "conclude")
    assert not e.met(), "Concluded is not Approved unless the project says so"
    e.ok(e.counts(True))
    assert e.met()
    e.ok(e.counts(False))
    assert not e.met()
    e.move("approve")
    assert e.met()


def test_a_profile_applies_and_locks_the_setting(client, admin_token):
    e = Evidence(client, admin_token, "Unapproved Lock Org")
    e.ok(e.counts(True))
    profile = _create(client, e.token, e.org_id, "Approved evidence", mode="default")
    _set_profile(client, e.token, e.org_id, profile["id"], [_setting(SETTING, "approved_only", "lock")])
    settings = e.ok(client.get(f"{e.base}/comparison-settings", headers=e.headers))
    assert settings["concluded_counts_as_approved"] is False
    refused = e.counts(True)
    assert refused.status_code == 409 and "Approved evidence" in refused.json()["detail"]
    assert e.ok(client.get(f"{e.base}/comparison-settings", headers=e.headers))["concluded_counts_as_approved"] is False


def test_a_stricter_project_meets_a_profile_that_accepts_concluded(client, admin_token):
    e = Evidence(client, admin_token, "Unapproved Stricter Org")
    profile = _create(client, e.token, e.org_id, "Any evidence", mode="default")
    _set_profile(client, e.token, e.org_id, profile["id"], [_setting(SETTING, "concluded_or_approved", "lock")])
    e.ok(e.counts(False))
    e.ok(e.counts(True))


def test_a_baseline_that_requires_approvals_holds_only_comparisons_that_count_as_approved(client, admin_token):
    e = Evidence(client, admin_token, "Unapproved Baseline Org")
    _set_project(client, e.token, e.pid, _settings(checks=["traceability:required_approvals"], stage=False, manual=True))

    def refusal() -> list[dict]:
        resp = client.post(
            f"/api/v1/projects/{e.pid}/baselines", json={"label": uuid.uuid4().hex, "item_types": [TYPE]}, headers=e.headers,
        )
        assert resp.status_code in (201, 409), resp.text
        return resp.json()["detail"]["failures"] if resp.status_code == 409 else []

    assert [(f["code"], f["message"]) for f in refusal()] == [("MCA-001", "The record is not approved (status draft).")]
    e.move("start", "conclude")
    assert len(refusal()) == 1
    e.ok(e.counts(True))
    assert refusal() == []
    e.ok(e.counts(False))
    assert len(refusal()) == 1
    e.move("approve")
    assert refusal() == []
