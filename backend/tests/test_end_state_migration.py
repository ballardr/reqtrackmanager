"""
The standard end state migrations (`alembic/versions/0235` and the module migrations 0236 to 0243) on populated data.

A requirement, a persona, a change request and an action are put into their end states through the API, the database is
downgraded to the revision before the migrations (every record returns to its earlier state value), then upgraded again
(every record returns to its standard end state with the reason the old value implied). The database always returns to
head, even on failure, so the shared session database matches what the suite expects.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager

from sqlalchemy import text

from alembic import command
from app.database import engine
from app.modules.registry import get_scaling_probes
from tests.conftest import auth_headers, build_alembic_config, create_org_admin_in, create_project
from tests.test_scaling_shapes import _Api, _enable_every_module

BEFORE = "0234"


@contextmanager
def _downgraded():
    """Downgrades the test database to the revision before the end state migrations, then always upgrades to head."""
    command.downgrade(build_alembic_config(), BEFORE)
    try:
        yield
    finally:
        command.upgrade(build_alembic_config(), "head")


def _scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def _reason(client, token, project_id, kind) -> str:
    rows = client.get(f"/api/v1/projects/{project_id}/withdrawal-reasons", headers=auth_headers(token)).json()
    return next(row["id"] for row in rows if row["kind"] == kind)


def _withdraw(client, token, project_id, artefact_type, record_id, kind) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/withdraw",
        json={"reason_id": _reason(client, token, project_id, kind), "note": "Migration"}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def test_end_states_round_trip_through_the_migrations_on_populated_data(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "End State Migration Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "End State Migration Project")["id"]
    api = _Api(client, token)
    probes = get_scaling_probes()

    requirement = probes["requirement"].create(api, project_id, 0, 1)[0]
    assert client.post(
        f"/api/v1/projects/{project_id}/requirements/{requirement}/approve", json={}, headers=auth_headers(token),
    ).status_code == 200
    _withdraw(client, token, project_id, "requirement", requirement, "retired")

    persona = probes["persona"].create(api, project_id, 0, 1)[0]
    assert client.post(
        f"/api/v1/projects/{project_id}/modules/stakeholders/personas/{persona}/activate", json={}, headers=auth_headers(token),
    ).status_code == 200
    _withdraw(client, token, project_id, "persona", persona, "retired")

    change_request = probes["change_request"].create(api, project_id, 0, 1)[0]
    assert client.post(
        f"/api/v1/projects/{project_id}/change-requests/{change_request}/submit", headers=auth_headers(token),
    ).status_code == 200
    assert client.post(
        f"/api/v1/projects/{project_id}/change-requests/{change_request}/withdraw", headers=auth_headers(token),
    ).status_code == 200

    action = probes["requirement_action"].create(api, project_id, 0, 1)[0]
    recorded = client.put(
        f"/api/v1/projects/{project_id}/actions/{action}/results", json={"requirement_id": None, "result": "passed"},
        headers=auth_headers(token),
    )
    assert recorded.status_code == 200, recorded.text

    with _downgraded():
        assert _scalar(
            "SELECT status FROM requirement_versions WHERE requirement_id = :id AND valid_to IS NULL", id=requirement,
        ) == "archived"
        assert _scalar(
            "SELECT status FROM persona_versions WHERE persona_id = :id AND valid_to IS NULL", id=persona,
        ) == "retired"
        assert _scalar("SELECT status FROM change_requests WHERE id = :id", id=change_request) == "withdrawn"
        assert _scalar("SELECT outcome_status FROM requirement_actions WHERE id = :id", id=action) == "completed"

    assert _scalar(
        "SELECT status FROM requirement_versions WHERE requirement_id = :id AND valid_to IS NULL", id=requirement,
    ) == "withdrawn"
    assert _scalar(
        "SELECT status FROM persona_versions WHERE persona_id = :id AND valid_to IS NULL", id=persona,
    ) == "withdrawn"
    assert _scalar("SELECT status FROM change_requests WHERE id = :id", id=change_request) == "cancelled"
    assert _scalar("SELECT result FROM requirement_action_results WHERE action_id = :id", id=action) == "passed"
    for artefact_type, record_id in (("requirement", requirement), ("persona", persona)):
        assert _scalar(
            "SELECT reason_kind FROM record_outcomes WHERE artefact_type = :t AND artefact_id = :id",
            t=artefact_type, id=record_id,
        ) in {"retired", "archived"}, artefact_type
    assert uuid.UUID(action)
