"""
Abandon and Restart on every registered record type that offers them, through the one route.

One record of each probed type is created through the real create endpoint and abandoned from its first state with a
reason kind rotated through the kinds Abandon serves, so every kind is used by some type. Each abandonment must leave the
record in the type's Abandoned state with its overlay, refuse a reason that serves only a withdrawal, and be undone by
Restart, which returns the same record. A type that cannot be abandoned must say so in the registry and be refused with a 409.
"""

from __future__ import annotations

from app.modules.registry import get_lifecycles, get_not_abandonable_types, get_scaling_probes, working_states
from app.services.end_reasons import END_ABANDONED, REASON_KIND_LABEL, REASON_KINDS, REASON_REVOKED, offered_for
from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _Api, _enable_every_module

_ABANDON_KINDS = [kind for kind in REASON_KINDS if offered_for(kind, END_ABANDONED)]


def _route(project_id: str, artefact_type: str, record_id: str, move: str) -> str:
    return f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/{move}"


def test_every_type_that_offers_abandon_abandons_and_restarts_through_the_one_route(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Abandon Every Type Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Abandon Every Type Project")["id"]
    api = _Api(client, token)
    probes = get_scaling_probes()
    refused_types = get_not_abandonable_types()
    headers = auth_headers(token)

    failures: list[str] = []
    abandoned = 0
    for artefact_type, (_module, definition) in sorted(get_lifecycles().items()):
        if definition.access is None or definition.record_model is None or artefact_type not in probes:
            continue
        if not hasattr(definition.record_model, "project_id") or not working_states(definition):
            continue
        record = probes[artefact_type].create(api, project_id, 0, 1)[0]
        if artefact_type in refused_types:
            refusal = client.post(
                _route(project_id, artefact_type, record, "abandon"), json={"reason_kind": "not_needed"}, headers=headers,
            )
            if refusal.status_code != 409:
                failures.append(f"{artefact_type}: a type that cannot be abandoned answered {refusal.status_code}")
            continue
        kind = _ABANDON_KINDS[abandoned % len(_ABANDON_KINDS)]
        abandoned += 1
        wrong = client.post(
            _route(project_id, artefact_type, record, "abandon"), json={"reason_kind": REASON_KINDS[1]}, headers=headers,
        )
        if wrong.status_code != 422:
            failures.append(f"{artefact_type}: a withdrawal-only reason answered {wrong.status_code}")
        missing = client.post(_route(project_id, artefact_type, record, "abandon"), json={}, headers=headers)
        if missing.status_code != 422:
            failures.append(f"{artefact_type}: no reason answered {missing.status_code}")
        done = client.post(_route(project_id, artefact_type, record, "abandon"), json={"reason_kind": kind}, headers=headers)
        if done.status_code != 200:
            failures.append(f"{artefact_type}: abandon with {kind} answered {done.status_code} {done.text[:160]}")
            continue
        body = done.json()
        outcome = body["outcome"] or {}
        if body["kind"] != "abandoned" or outcome.get("reason_kind") != kind or outcome.get("reason_name") != REASON_KIND_LABEL[kind]:
            failures.append(f"{artefact_type}: the overlay read {body['kind']} {outcome}")
        again = client.post(_route(project_id, artefact_type, record, "abandon"), json={"reason_kind": kind}, headers=headers)
        if again.status_code != 409:
            failures.append(f"{artefact_type}: abandoning an abandoned record answered {again.status_code}")
        restarted = client.post(_route(project_id, artefact_type, record, "restart"), json={}, headers=headers)
        if restarted.status_code != 200:
            failures.append(f"{artefact_type}: restart answered {restarted.status_code} {restarted.text[:160]}")
        elif restarted.json()["restarted_as"] is not None or restarted.json()["kind"] == "abandoned":
            failures.append(f"{artefact_type}: restart of an abandoned record did not return the same record to a working state")
    assert failures == [], "\n".join(failures)
    assert abandoned >= 10, "most registered types are covered"


def test_a_reason_that_serves_only_withdrawal_is_refused_for_an_abandon(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Abandon Revoked Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Abandon Revoked Project")["id"]
    record = get_scaling_probes()["requirement"].create(_Api(client, token), project_id, 0, 1)[0]
    headers = auth_headers(token)
    resp = client.post(
        _route(project_id, "requirement", record, "abandon"), json={"reason_kind": REASON_REVOKED}, headers=headers,
    )
    assert resp.status_code == 422
