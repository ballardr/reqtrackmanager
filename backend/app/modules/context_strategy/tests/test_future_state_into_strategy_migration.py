"""Tests for the migration that turns a Future State into a Strategy of the type "Future state"
(`migrations/0249_future_state_into_strategy.py`).

Runs the real migration both ways on populated data, not a reimplementation of its SQL: records are created through the API
at head, the live test database is downgraded to revision 0248 (which recreates the Future State tables), configuration,
roles and sub-component switches of both kinds are written with SQL, and the database is upgraded to head again and read
through the API and SQL. It always returns to head, even on failure, so the schema stays what every other test expects.
"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager

import pytest
from sqlalchemy import text

from alembic import command
from app.database import engine
from tests.conftest import auth_headers, build_alembic_config, create_org_admin_in, create_org_user, create_project

MODULE_KEY = "context_strategy"
_LAYOUT_TREE = {
    "schema_version": 1, "family": "document",
    "nodes": [{
        "type": "each", "as": "fs", "source": {"record_type": "future_state", "sort": [{"field": "outcomes"}]},
        "children": [{"type": "text", "text": "{{fs.title}} {{fs.desired_state}}"}],
    }],
}
_FS_TITLE = "Dual-redundant platform certified"


def _project_base(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/context_strategy"


@contextmanager
def _downgraded_to_0248():
    """Downgrades the live test database to revision 0248 (the Future State tables exist again) for the `with` block,
    then always upgrades back to head."""
    command.downgrade(build_alembic_config(), "0248")
    try:
        yield
    finally:
        command.upgrade(build_alembic_config(), "head")


def _setup(client, admin_token, org_name: str):
    """Creates an organisation with its administrator and a project, with the module switched on."""
    org, token = create_org_admin_in(client, admin_token, org_name)
    resp = client.put(f"/api/v1/orgs/{org['id']}/modules/{MODULE_KEY}", json={"enabled": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return org, create_project(client, token, org["id"], f"{org_name} Project"), token


def _type_id(client, token, project_id: str, name: str) -> str:
    resp = client.get(_project_base(project_id) + "/strategy-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return next(row["id"] for row in resp.json() if row["name"] == name)


def _create(client, token, project_id: str, title: str, type_name: str) -> dict:
    resp = client.post(
        _project_base(project_id) + "/strategies",
        json={"title": title, "strategy_type_id": _type_id(client, token, project_id, type_name), "target_date": "2027-06-30"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _add_layout(conn, organization_id: str) -> str:
    """Stores a report layout (one version and a draft) whose block reads the Future State records."""
    layout_id = str(uuid.uuid4())
    conn.execute(text(
        "INSERT INTO report_layouts (id, created_at, updated_at, organization_id, name, description, folder, family, current_version) "
        "VALUES (:i, now(), now(), :o, 'Future states', '', '', 'document', 1)"
    ), {"i": layout_id, "o": organization_id})
    conn.execute(text(
        "INSERT INTO report_layout_versions (id, created_at, layout_id, tree, tree_hash, version, schema_version, comment) "
        "VALUES (gen_random_uuid(), now(), :l, CAST(:t AS jsonb), 'stale', 1, 1, '')"
    ), {"l": layout_id, "t": json.dumps(_LAYOUT_TREE)})
    conn.execute(text(
        "INSERT INTO report_layout_drafts (id, layout_id, tree, tree_hash, base_version, revision, updated_at) "
        "VALUES (gen_random_uuid(), :l, CAST(:t AS jsonb), 'stale', 1, 1, now())"
    ), {"l": layout_id, "t": json.dumps(_LAYOUT_TREE)})
    return layout_id


def _grant(conn, user_id: str, organization_id: str, project_id: str, role_key: str) -> None:
    conn.execute(text(
        "INSERT INTO user_module_roles (id, created_at, updated_at, user_id, module_key, role_key, organization_id, project_id) "
        "VALUES (gen_random_uuid(), now(), now(), :u, :m, :r, :o, :p)"
    ), {"u": user_id, "m": MODULE_KEY, "r": role_key, "o": organization_id, "p": project_id})


def test_future_states_become_strategies_with_the_stricter_configuration(client, admin_token):
    org, project, token = _setup(client, admin_token, "FS Migration Co")
    pid, oid = project["id"], org["id"]
    plain = _create(client, token, pid, "Plain strategy", "Strategy")
    future = _create(client, token, pid, _FS_TITLE, "Future state")
    assert future["unique_code"].startswith("FUT-")
    owner_only_old = create_org_user(client, token, oid, "fs-old@example.com")
    owner_only_new = create_org_user(client, token, oid, "fs-new@example.com")
    owner_both = create_org_user(client, token, oid, "fs-both@example.com")

    with _downgraded_to_0248():
        with engine.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM future_states WHERE id = :i"), {"i": future["id"]}).scalar() == 1
            assert conn.execute(text("SELECT count(*) FROM strategies WHERE id = :i"), {"i": future["id"]}).scalar() == 0
            assert conn.execute(text("SELECT count(*) FROM strategies WHERE id = :i"), {"i": plain["id"]}).scalar() == 1
            assert conn.execute(text(
                "SELECT count(*) FROM project_sequence_counters WHERE project_id = :p AND artefact_type = 'future_state'"
            ), {"p": pid}).scalar() == 1
            assert (conn.execute(text(
                "SELECT count(*) FROM audit_events WHERE entity_type = 'future_state' AND entity_id = :i"
            ), {"i": future["id"]}).scalar() or 0) >= 1
            layout_id = _add_layout(conn, oid)
            _grant(conn, owner_only_old, oid, pid, "future_state_owner")
            _grant(conn, owner_only_new, oid, pid, "strategy_owner")
            _grant(conn, owner_both, oid, pid, "future_state_owner")
            _grant(conn, owner_both, oid, pid, "strategy_owner")
            for artefact_type, separate in (("strategy", False), ("future_state", True)):
                conn.execute(text(
                    "INSERT INTO project_approval_separation_settings (id, created_at, updated_at, project_id, artefact_type, "
                    "separate_approver) VALUES (gen_random_uuid(), now(), now(), :p, :t, :s)"
                ), {"p": pid, "t": artefact_type, "s": separate})
            for artefact_type, states in (("strategy", '["proposed","active"]'), ("future_state", '["active"]')):
                conn.execute(text(
                    "INSERT INTO project_lifecycle_settings (id, created_at, updated_at, project_id, artefact_type, "
                    "disabled_states) VALUES (gen_random_uuid(), now(), now(), :p, :t, CAST(:s AS jsonb))"
                ), {"p": pid, "t": artefact_type, "s": states})
            conn.execute(text(
                "DELETE FROM project_module_subcomponent_enablements WHERE project_id = :p AND module_key = :m "
                "AND subcomponent_key IN ('strategy', 'future_state')"
            ), {"p": pid, "m": MODULE_KEY})
            for key, enabled in (("strategy", True), ("future_state", False)):
                conn.execute(text(
                    "INSERT INTO project_module_subcomponent_enablements (id, created_at, updated_at, project_id, module_key, "
                    "subcomponent_key, enabled) VALUES (gen_random_uuid(), now(), now(), :p, :m, :k, :e)"
                ), {"p": pid, "m": MODULE_KEY, "k": key, "e": enabled})

    with engine.begin() as conn:
        assert conn.execute(text("SELECT to_regclass('future_states')")).scalar() is None
        row = conn.execute(text(
            "SELECT s.unique_code, v.title, v.target_date, v.priority, v.time_horizon FROM strategies s "
            "JOIN strategy_versions v ON v.strategy_id = s.id AND v.valid_to IS NULL WHERE s.id = :i"
        ), {"i": future["id"]}).one()
        assert row.unique_code == future["unique_code"] and row.title == _FS_TITLE
        assert str(row.target_date) == "2027-06-30" and (row.priority, row.time_horizon) == ("medium", "medium_term")
        assert (conn.execute(text(
            "SELECT count(*) FROM audit_events WHERE entity_type = 'strategy' AND entity_id = :i"
        ), {"i": future["id"]}).scalar() or 0) >= 1
        counters = {r[0] for r in conn.execute(text("SELECT artefact_type FROM project_sequence_counters WHERE project_id = :p"), {"p": pid})}
        assert "strategy:FUT" in counters and "future_state" not in counters

        roles = conn.execute(text(
            "SELECT user_id::text, role_key FROM user_module_roles WHERE organization_id = :o AND module_key = :m "
            "AND role_key LIKE '%strategy%' ORDER BY user_id"
        ), {"o": oid, "m": MODULE_KEY}).all()
        assert sorted(roles) == sorted([(owner_only_old, "strategy_owner"), (owner_only_new, "strategy_owner"), (owner_both, "strategy_owner")])
        widened = conn.execute(text(
            "SELECT detail FROM audit_events WHERE organization_id = :o AND action = 'roles_widened'"
        ), {"o": oid}).scalar_one()
        gaining = {entry["principal_id"]: entry["gains"] for entry in widened["principals_gaining_a_role"]}
        assert gaining == {owner_only_old: "strategy", owner_only_new: "future_state"}

        assert conn.execute(text(
            "SELECT separate_approver FROM project_approval_separation_settings WHERE project_id = :p AND artefact_type = 'strategy'"
        ), {"p": pid}).scalar_one() is True
        assert conn.execute(text(
            "SELECT count(*) FROM project_approval_separation_settings WHERE project_id = :p AND artefact_type = 'future_state'"
        ), {"p": pid}).scalar() == 0
        assert conn.execute(text(
            "SELECT disabled_states FROM project_lifecycle_settings WHERE project_id = :p AND artefact_type = 'strategy'"
        ), {"p": pid}).scalar_one() == ["proposed", "active"][1:]
        tightened = conn.execute(text(
            "SELECT detail FROM audit_events WHERE project_id = :p AND action = 'tightened' AND entity_type = 'record_type_merge'"
        ), {"p": pid}).scalar_one()
        assert {entry["setting"] for entry in tightened["settings"]} >= {"project_approval_separation_settings", "project_lifecycle_settings"}

        switches = conn.execute(text(
            "SELECT subcomponent_key, enabled FROM project_module_subcomponent_enablements WHERE project_id = :p AND module_key = :m "
            "AND subcomponent_key IN ('strategy', 'future_state')"
        ), {"p": pid, "m": MODULE_KEY}).all()
        assert switches == [("strategy", True)]
        for table in ("report_layout_versions", "report_layout_drafts"):
            tree, tree_hash = conn.execute(text(f"SELECT tree, tree_hash FROM {table} WHERE layout_id = :l"), {"l": layout_id}).one()  # noqa: S608
            block = tree["nodes"][0]
            assert block["source"]["record_type"] == "strategy"
            assert block["source"]["where"] == [{"field": "strategy_type", "op": "eq", "value": "Future state"}]
            assert block["source"]["sort"] == [{"field": "expected_outcomes"}]
            assert block["children"][0]["text"] == "{{fs.title}} {{fs.desired_future_state}}"
            assert tree_hash != "stale" and len(tree_hash) == 64
        hidden = conn.execute(text(
            "SELECT t.name FROM project_definition_suppressions s JOIN strategy_type_definitions t ON t.id = s.org_definition_id "
            "WHERE s.project_id = :p AND s.definition_kind = 'strategy_type'"
        ), {"p": pid}).scalars().all()
        assert hidden == ["Future state"]

    listing = client.get(_project_base(pid) + "/strategies", headers=auth_headers(token))
    assert listing.status_code == 200, listing.text
    by_title = {row["title"]: row for row in listing.json()}
    assert by_title[_FS_TITLE]["strategy_type_name"] == "Future state"
    assert by_title["Plain strategy"]["strategy_type_name"] == "Strategy"


def test_a_shared_code_stops_the_upgrade_and_leaves_the_data_unchanged(client, admin_token):
    _, project, token = _setup(client, admin_token, "FS Collision Co")
    pid = project["id"]
    plain = _create(client, token, pid, "Plain strategy", "Strategy")
    future = _create(client, token, pid, _FS_TITLE, "Future state")
    command.downgrade(build_alembic_config(), "0248")
    try:
        with engine.begin() as conn:
            conn.execute(text("UPDATE future_states SET unique_code = :c WHERE id = :i"), {"c": plain["unique_code"], "i": future["id"]})
        with pytest.raises(RuntimeError, match="share a code"):
            command.upgrade(build_alembic_config(), "head")
        with engine.begin() as conn:
            assert conn.execute(text("SELECT count(*) FROM future_states WHERE id = :i"), {"i": future["id"]}).scalar() == 1
            conn.execute(text("UPDATE future_states SET unique_code = 'FUT-099' WHERE id = :i"), {"i": future["id"]})
    finally:
        command.upgrade(build_alembic_config(), "head")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT unique_code FROM strategies WHERE id = :i"), {"i": future["id"]}).scalar() == "FUT-099"


def test_the_downgrade_and_upgrade_round_trip_keeps_the_future_state(client, admin_token):
    _, project, token = _setup(client, admin_token, "FS Round Trip Co")
    pid = project["id"]
    future = _create(client, token, pid, _FS_TITLE, "Future state")
    with _downgraded_to_0248():
        pass
    with _downgraded_to_0248():
        with engine.begin() as conn:
            assert conn.execute(text(
                "SELECT desired_state IS NOT NULL FROM future_state_versions WHERE future_state_id = :i"
            ), {"i": future["id"]}).scalar() is True
    resp = client.get(f"{_project_base(pid)}/strategies/{future['id']}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["strategy_type_name"] == "Future state"
    assert resp.json()["unique_code"] == future["unique_code"]
    assert uuid.UUID(resp.json()["id"]) == uuid.UUID(future["id"])
