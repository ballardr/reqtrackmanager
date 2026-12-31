"""Tests for restarting a withdrawn Persona, through the real HTTP endpoints.

A Persona withdrawn from Active moves only back to Active, so Restart is offered because it makes a copy of the record.
"""

from __future__ import annotations

from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _enable_every_module


def test_a_withdrawn_persona_offers_restart_as_a_copy(client, admin_token):
    """A withdrawn persona reads `can_restart` and restarts as a new draft that names the withdrawn record's successor."""
    org, token = create_org_admin_in(client, admin_token, "Withdraw Persona Co")
    _enable_every_module(client, token, org["id"])
    project = create_project(client, token, org["id"], "Withdraw Persona Co project")
    pid, headers = project["id"], auth_headers(token)
    base = f"/api/v1/projects/{pid}/modules/stakeholders/personas"
    persona = client.post(base, json={"name": "Pat Planner"}, headers=headers)
    assert persona.status_code == 201, persona.text
    persona_id = persona.json()["id"]
    assert client.post(f"{base}/{persona_id}/activate", json={}, headers=headers).status_code == 200

    reasons = client.get(f"/api/v1/projects/{pid}/end-reasons", headers=headers).json()
    retired = next(row for row in reasons if row["kind"] == "retired")
    route = f"/api/v1/projects/{pid}/artefacts/persona/{persona_id}"
    withdrawn = client.post(f"{route}/withdraw", json={"reason_id": retired["id"]}, headers=headers)
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["kind"] == "withdrawn" and withdrawn.json()["can_restart"] is True

    restarted = client.post(f"{route}/restart", json={}, headers=headers)
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["restarted_as"] is not None
