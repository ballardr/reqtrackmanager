"""Guards the cost of a governance policy in force, in SQL statements: a change of status its rules check, a link its rules
judge, and a page's statuses run the same number however many records a rule counts, and a policy of a hundred rules adds no
more to them than the ceilings below allow."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.modules.traceability import perf_policy
from app.modules.traceability.tests.test_traceability_statement_counts import _Statements
from app.services.perf_dataset.policies import OrgApi, PolicyRequest
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project
from tests.test_scaling_shapes import _enable_every_module

#: The most statements each request may run, by the number of rules in force: what it runs and at most three more.
CEILINGS = {
    11: {"link": 50, "approve": 98, "status page": 65, "status record": 69},
    100: {"link": 50, "approve": 98, "status page": 74, "status record": 78},
}


class _Governed:
    """An organisation with the measured policy in force and one project it reaches."""

    def __init__(self, client, admin_token: str, rules: int) -> None:
        self.client = client
        self.org, token = create_org_admin_in(client, admin_token, f"Policy of {rules}")
        self.headers = auth_headers(token)
        _enable_every_module(client, token, self.org["id"])
        client.get(f"/api/v1/orgs/{self.org['id']}/link-types", headers=self.headers)
        api = OrgApi(client, self.headers, self.org["id"])
        perf_policy.prepare(api)
        self.persona = api.get("modules/stakeholders/personas")[0]["id"]
        project = create_project(client, token, self.org["id"], "Governed")
        self.base = f"/api/v1/projects/{project['id']}"
        self.place = create_component_and_category(client, token, project["id"])
        assert perf_policy.apply(api, PolicyRequest(rules=rules, reach=1.0)) == rules
        types = self.get("/requirement-types")
        self.product = next(t["id"] for t in types if t["name"] == perf_policy.PRODUCT_REQUIREMENT)
        self.architecture = next(t["id"] for t in self.get("/modules/decisions/decision-types") if t["name"] == "Architecture")

    def get(self, path: str):
        response = self.client.get(f"{self.base}{path}", headers=self.headers)
        assert response.status_code == 200, f"{path}: {response.text}"
        return response.json()

    def post(self, path: str, body: dict | None = None, *, expected: tuple[int, ...] = (200, 201)) -> tuple[dict, int]:
        """The answer to a write and the statements it ran."""
        with _Statements() as statements:
            response = self.client.post(f"{self.base}{path}", json=body or {}, headers=self.headers)
        assert response.status_code in expected, f"{path}: {response.status_code} {response.text}"
        return response.json(), statements.count

    def link(self, decision_id: str, other_type: str, other_id: str) -> int:
        """Links a decision to a record; returns the statements the request ran."""
        options = self.get(f"/artefacts/decision/{decision_id}/link-types?other_type={other_type}")
        option = next(o for o in options if o["direction"] == "outgoing")
        body = {"link_type_id": option["link_type_id"], "direction": "outgoing", "other_type": other_type, "other_id": other_id}
        return self.post(f"/artefacts/decision/{decision_id}/links", body)[1]

    def decision_in_review(self, linked: int) -> tuple[str, int]:
        """An Architecture decision in review that names a Product Requirement and `linked` engagements that cover the persona
        the policy names; returns its id and the statements the last link ran."""
        made, _ = self.post("/modules/decisions", {
            "title": f"Decision with {linked}", "decision_statement": "S.", "decision_type_id": self.architecture, "rationale": "R.",
        })
        requirement, _ = self.post("/requirements", {
            "name": f"Requirement for {linked}", "reasoning": "R.", "type_id": self.product,
            "component_id": self.place[0], "category_id": self.place[1],
        })
        self.link(made["id"], "requirement", requirement["id"])
        last = 0
        for number in range(linked):
            engagement, _ = self.post("/modules/stakeholders/engagements", {
                "title": f"Briefing {linked}-{number}", "channel": "meeting", "engagement_date": "2026-01-15", "persona_ids": [self.persona],
            })
            last = self.link(made["id"], "engagement", engagement["id"])
        self.post(f"/modules/decisions/{made['id']}/submit-for-review")
        return made["id"], last

    def costs(self, linked: int) -> dict[str, int]:
        """Statements of a link, an approval its rules allow, and the status of a page of decisions."""
        decision_id, last_link = self.decision_in_review(linked)
        _, approved = self.post(f"/modules/decisions/{decision_id}/approve", {"comment": "Approved."})
        with _Statements() as page:
            self.get(f"/modules/traceability/status/decision?record_id={decision_id}")
        with _Statements() as record:
            self.get(f"/modules/traceability/status/decision/{decision_id}")
        return {"link": last_link, "approve": approved, "status page": page.count, "status record": record.count}


@pytest.mark.slow
def test_a_policy_costs_the_same_however_many_records_its_rules_count_and_little_more_with_a_hundred_rules(
    client, admin_token, monkeypatch,
):
    monkeypatch.setattr(get_settings(), "email_delivery", "disabled")
    for rules, ceilings in CEILINGS.items():
        world = _Governed(client, admin_token, rules)
        world.costs(1)  # the first use of each path creates what is created once
        few, many = world.costs(1), world.costs(6)
        assert many == few, f"{rules} rules: the statements grew with the linked records"
        over = {name: count for name, count in many.items() if count > ceilings[name]}
        assert not over, f"{rules} rules: {over} over {ceilings}"
