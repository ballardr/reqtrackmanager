"""Test of a whole product policy entered as one governance profile of ten rules: record types narrowed by sub-type,
alternatives, recommended links beside required ones, a rule on completed records only, and record types of six modules.

It shows that the rule engine expresses every element of such a policy, that its Blocking rules switch on the modules and add
the sub-types they need, and that each rule judges a record with the link it asks for as met and one without as not met."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.database import SessionLocal
from app.modules import registry
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_rule_needs import _offer
from app.modules.traceability.tests.test_traceability_rules import REQ, _add_profile_rule, _body, _cond, _leaf, _project_url, _world
from app.services import record_subtypes
from tests.conftest import auth_headers
from tests.link_world import World
from tests.test_scaling_shapes import _Api

DECISION, STRATEGY, QUESTION = "decision", "strategy", "open_question"
DIAGRAM, MACHINE = "architecture_diagram", "architecture_state_machine_diagram"

#: The payload field that holds a record's sub-type.
_SUBTYPE_FIELD = {REQ: "type_id", DECISION: "decision_type_id", STRATEGY: "strategy_type_id"}


def _any_of(*targets: tuple[str, str | None]) -> dict:
    return {"op": "link", "targets": [{"artefact_type": t, "subtype": s} for t, s in targets]}


#: Each rule: name, source and its sub-type, what it requires, level, and the record that meets it.
_POLICY: list[tuple[str, tuple[str, str | None], dict, str, tuple[str, str | None]]] = [
    ("Product decisions name a stakeholder", (DECISION, "Product"), _leaf("stakeholder"), "required", ("stakeholder", None)),
    ("Product strategies link to a decision", (STRATEGY, "Product"), _leaf(DECISION, "Product"), "informational", (DECISION, "Product")),
    (
        "Product requirements have a source", (REQ, "Product"),
        _any_of((REQ, "Business"), (STRATEGY, "Product"), (DECISION, "Product"), ("pain_point", None)), "required", ("pain_point", None),
    ),
    (
        "Pain points come from people", ("pain_point", None), _any_of(("engagement", None), ("enhancement_request", None)),
        "warning", ("enhancement_request", None),
    ),
    ("Pain points name a persona", ("pain_point", None), _leaf("persona"), "required", ("persona", None)),
    ("Enhancement requests name a stakeholder", ("enhancement_request", None), _leaf("stakeholder"), "required", ("stakeholder", None)),
    (
        "Architecture diagrams have a reason", (DIAGRAM, None), _any_of((REQ, "Product"), (DECISION, "Architecture")),
        "required", (DECISION, "Architecture"),
    ),
    ("State machine diagrams belong to a diagram", (MACHINE, None), _leaf(DIAGRAM), "required", (DIAGRAM, None)),
    ("Architecture decisions serve a requirement", (DECISION, "Architecture"), _leaf(REQ, "Product"), "required", (REQ, "Product")),
]


class _Typed(_Api):
    """The probe API, adding a sub-type to the request that creates the record (the one that posts to `path`)."""

    def __init__(self, client, token: str, path: str, extra: dict) -> None:
        super().__init__(client, token)
        self._path, self._extra = path, extra

    def post(self, path, body=None):
        return super().post(path, {**(body or {}), **(self._extra if path.endswith(self._path) else {})})


class Policy:
    """An organisation that has every module, off by default, and a project the policy applies to."""

    def __init__(self, client, admin_token) -> None:
        self.client = client
        self.world: World = _world(client, admin_token, "Product Policy Org")
        _offer(self.world, "context_strategy", "decisions", "stakeholders", "product_feedback", "architecture")
        self.project = self.world.project()
        profile = _create(client, self.world.token, self.world.org["id"], "Product policy", mode="default")
        supersedes = self.world.link_type("Supersedes question", "Superseded by decision")
        self.link_type = supersedes
        question = _body(
            "Completed questions are superseded by a decision", source=QUESTION, level="required",
            applies_when=_cond("status", value="completed"),
            requires=_leaf(DECISION, "Product", direction="incoming", link_types={"mode": "types", "ids": [str(supersedes)]}),
        )
        for body in [question, *(_body(n, source=s, subtype=t, requires=r, level=lv) for n, (s, t), r, lv, _ in _POLICY)]:
            _add_profile_rule(client, self.world.token, self.world.org["id"], profile["id"], body)
        self._require_recommended(profile["id"])
        self._made = 0

    def _require_recommended(self, profile_id: str) -> None:
        """Adds what the rules only recommend (each named as one of several alternatives, or by a rule below Blocking) to the
        profile's required setup, so a record of every kind the policy names can be made."""
        headers = auth_headers(self.world.token)
        url = f"/api/v1/orgs/{self.world.org['id']}/modules/traceability/profiles/{profile_id}/configuration"
        demands = self.client.get(url, headers=headers).json()["rule_demands"]
        recommended = [d["requirement"] for d in demands if d["level"] == "recommended"]
        assert {(r["key"], r["sub_component"]) for r in recommended} >= {(REQ, "Business"), (STRATEGY, "Product")}
        saved = self.client.put(url, json={"rows": [{**r, "enforcement": "lock"} for r in recommended]}, headers=headers)
        assert saved.status_code == 200, saved.text

    def record(self, artefact_type: str, subtype: str | None = None) -> uuid.UUID:
        """Creates one record through its own create endpoint, of the sub-type given."""
        probe = registry.get_scaling_probes()[artefact_type]
        extra: dict = {}
        if subtype is not None:
            vocabulary: Any = record_subtypes._lists[artefact_type]
            with SessionLocal() as db:
                entries = vocabulary.resolve_effective(db, uuid.UUID(self.project["id"]), uuid.UUID(self.world.org["id"]))
                extra[_SUBTYPE_FIELD[artefact_type]] = str(next(entry.id for entry in entries if entry.name == subtype))
        self._made += 1
        api = _Typed(self.client, self.world.token, probe.list_path, extra)
        return uuid.UUID(probe.create(api, self.project["id"], self._made, 1)[0])

    def link(self, source: tuple[str, uuid.UUID], target: tuple[str, uuid.UUID], direction: str = "outgoing") -> None:
        made = self.world.generic_link(self.project, source, self.link_type, target, direction=direction)
        assert made.status_code == 201, made.text

    def state(self, artefact_type: str, record_id: uuid.UUID, rule: str) -> str | None:
        """How the record stands against the rule; `None` when the rule does not apply to it."""
        resp = self.client.get(
            _project_url(self.project["id"]).removesuffix("/rules") + f"/status/{artefact_type}/{record_id}",
            headers=auth_headers(self.world.token),
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["unevaluated_rules"] == []
        return next((r["state"] for r in resp.json()["rules"] if r["name"] == rule), None)


@pytest.fixture
def policy(client, admin_token) -> Policy:
    return Policy(client, admin_token)


def test_every_rule_of_a_product_policy_judges_records_as_it_is_drawn(policy: Policy):
    for name, (source, subtype), _requires, _level, (target, target_subtype) in _POLICY:
        without, linked = policy.record(source, subtype), policy.record(source, subtype)
        policy.link((source, linked), (target, policy.record(target, target_subtype)))
        assert policy.state(source, without, name) == "unmet", name
        assert policy.state(source, linked, name) == "met", name
    # A record of another sub-type is not judged.
    assert policy.state(REQ, policy.record(REQ, "Business"), "Product requirements have a source") is None

    rule = "Completed questions are superseded by a decision"
    question = policy.record(QUESTION)
    assert policy.state(QUESTION, question, rule) is None
    url = f"/api/v1/projects/{policy.project['id']}/modules/context_strategy/open-questions/{question}"
    for step in ("investigate", "resolve"):
        assert policy.client.post(f"{url}/{step}", json={}, headers=auth_headers(policy.world.token)).status_code == 200
    assert policy.state(QUESTION, question, rule) == "unmet"
    policy.link((DECISION, policy.record(DECISION, "Product")), (QUESTION, question))
    assert policy.state(QUESTION, question, rule) == "met"
