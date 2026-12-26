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
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from app.database import Base, engine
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


def _assert_schema_matches_the_models() -> None:
    """Fails when the upgraded tables differ from the models. A fresh database is built by `create_all()`, so only a
    database that goes through the migrations shows a table or constraint they create differently."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert not diff, diff


def _scalar(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()


def _reason(client, token, project_id, kind) -> str:
    rows = client.get(f"/api/v1/projects/{project_id}/end-reasons", headers=auth_headers(token)).json()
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
        ) == "approved"
        assert _scalar("SELECT is_archived FROM requirements WHERE id = :id", id=requirement) is True
        assert _scalar(
            "SELECT status FROM persona_versions WHERE persona_id = :id AND valid_to IS NULL", id=persona,
        ) == "active"
        assert _scalar("SELECT is_archived FROM personas WHERE id = :id", id=persona) is True
        assert _scalar("SELECT status FROM change_requests WHERE id = :id", id=change_request) == "withdrawn"
        assert _scalar("SELECT outcome_status FROM requirement_actions WHERE id = :id", id=action) == "completed"

    assert _scalar(
        "SELECT status FROM requirement_versions WHERE requirement_id = :id AND valid_to IS NULL", id=requirement,
    ) == "withdrawn"
    assert _scalar(
        "SELECT status FROM persona_versions WHERE persona_id = :id AND valid_to IS NULL", id=persona,
    ) == "withdrawn"
    assert _scalar("SELECT status FROM change_requests WHERE id = :id", id=change_request) == "abandoned"
    assert _scalar("SELECT result FROM requirement_action_results WHERE action_id = :id", id=action) == "passed"
    for artefact_type, record_id in (("requirement", requirement), ("persona", persona)):
        assert _scalar(
            "SELECT reason_kind FROM record_outcomes WHERE artefact_type = :t AND artefact_id = :id",
            t=artefact_type, id=record_id,
        ) in {"retired", "archived"}, artefact_type
    assert uuid.UUID(action)
    _assert_schema_matches_the_models()


def test_flagged_records_and_a_project_that_turned_review_off_move_to_the_standard_end_states(client, admin_token):
    """A record the old archive flag hid becomes Withdrawn when it was approved and Abandoned when it never was, the flag
    column goes, an action and an evidence record take a status, and a project's turned-off `reviewed` state is renamed."""
    org, token = create_org_admin_in(client, admin_token, "End State Flag Migration Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "End State Flag Migration Project")["id"]
    api = _Api(client, token)
    probes = get_scaling_probes()

    approved = probes["requirement"].create(api, project_id, 0, 2)[0]
    assert client.post(
        f"/api/v1/projects/{project_id}/requirements/{approved}/approve", json={}, headers=auth_headers(token),
    ).status_code == 200
    draft = probes["requirement"].create(api, project_id, 1, 2)[0]
    action = probes["requirement_action"].create(api, project_id, 0, 1)[0]
    evidence = probes["compliance_evidence"].create(api, project_id, 0, 1)[0]
    assert client.post(
        f"/api/v1/projects/{project_id}/artefacts/compliance_evidence/{evidence}/withdraw",
        json={"reason_id": _reason(client, token, project_id, "retired")}, headers=auth_headers(token),
    ).status_code == 200

    with _downgraded():
        assert _scalar("SELECT is_archived FROM compliance_evidence WHERE id = :id", id=evidence) is True
        with engine.begin() as conn:
            conn.execute(text("UPDATE requirements SET is_archived = true WHERE id IN (:a, :d)"), {"a": approved, "d": draft})
            conn.execute(text("UPDATE requirement_actions SET is_archived = true WHERE id = :id"), {"id": action})
            conn.execute(text(
                "INSERT INTO project_lifecycle_settings (id, created_at, updated_at, project_id, artefact_type, disabled_states) "
                "VALUES (gen_random_uuid(), now(), now(), :p, 'requirement', CAST('[\"reviewed\"]' AS jsonb))"
            ), {"p": project_id})

    for record_id, status, end_kind, reason in (
        (approved, "withdrawn", "withdrawn", "retired"), (draft, "abandoned", "abandoned", "other"),
    ):
        assert _scalar(
            "SELECT status FROM requirement_versions WHERE requirement_id = :id AND valid_to IS NULL", id=record_id,
        ) == status
        row = _scalar(
            "SELECT end_kind || ':' || reason_kind FROM record_outcomes WHERE artefact_type = 'requirement' AND artefact_id = :id",
            id=record_id,
        )
        assert row == f"{end_kind}:{reason}", record_id
    assert _scalar("SELECT status FROM requirement_actions WHERE id = :id", id=action) == "withdrawn"
    assert _scalar("SELECT status FROM compliance_evidence WHERE id = :id", id=evidence) == "withdrawn"
    assert _scalar(
        "SELECT reason_kind FROM record_outcomes WHERE artefact_type = 'compliance_evidence' AND artefact_id = :id", id=evidence,
    ) == "retired"
    assert _scalar(
        "SELECT count(*) FROM information_schema.columns WHERE table_name = 'requirements' AND column_name = 'is_archived'"
    ) == 0
    assert _scalar(
        "SELECT disabled_states::text FROM project_lifecycle_settings WHERE project_id = :p AND artefact_type = 'requirement'",
        p=project_id,
    ) == '["under_review"]'
