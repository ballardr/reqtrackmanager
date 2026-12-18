"""
Tests for the organisation tier of the Decision types: the organisation's list and its gates, a project's overrides
(rename, reorder, disable), selection rules, the project and organisation bundles, and the migration that moves a
project's own types onto the organisation's list without changing what any project sees.
Through the real HTTP API and the real migration chain.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from contextlib import contextmanager

from sqlalchemy import select, text

from alembic import command
from app.database import SessionLocal, engine
from app.modules.decisions.models import Decision
from app.modules.decisions.service import DECISION_TYPES
from app.modules.decisions.tests.test_decisions_api import (
    _add_plain_member,
    _base,
    _create_decision,
    _org_base,
    _setup,
)
from tests.conftest import auth_headers, build_alembic_config, create_project
from tests.db_helpers import must_get

_DEFAULTS = ["Architecture", "Design", "Engineering", "Strategy", "Operational"]


def _org_types(client, token, org_id) -> list[dict]:
    resp = client.get(f"{_org_base(org_id)}/decision-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _project_types(client, token, project_id) -> list[dict]:
    resp = client.get(f"{_base(project_id)}/decision-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _by_name(types: list[dict], name: str) -> dict:
    return next(t for t in types if t["name"] == name)


# --- The organisation's list ---------------------------------------------------------------------------------------


def test_a_new_organisation_lists_the_five_default_types(client, admin_token):
    org, _project, token = _setup(client, admin_token, "Decision Org Types Defaults Co")

    assert [t["name"] for t in _org_types(client, token, org["id"])] == _DEFAULTS


def test_an_organisation_admin_adds_renames_reorders_deactivates_and_deletes_a_type(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Admin Co")
    base = f"{_org_base(org['id'])}/decision-types"
    headers = auth_headers(token)

    created = client.post(base, json={"name": "Regulatory"}, headers=headers)
    assert created.status_code == 201, created.text
    type_id = created.json()["id"]
    assert client.post(base, json={"name": "Regulatory"}, headers=headers).status_code == 400
    assert client.patch(f"{base}/{type_id}", json={"name": "Legal"}, headers=headers).status_code == 200
    assert client.post(f"{base}/{type_id}/move", json={"direction": "up"}, headers=headers).status_code == 200
    assert "Legal" in [t["name"] for t in _project_types(client, token, project["id"])]

    assert client.patch(f"{base}/{type_id}", json={"is_active": False}, headers=headers).status_code == 200
    assert "Legal" not in [t["name"] for t in _project_types(client, token, project["id"])]
    assert client.delete(f"{base}/{type_id}", headers=headers).status_code == 204
    assert "Legal" not in [t["name"] for t in _org_types(client, token, org["id"])]


def test_only_an_organisation_admin_changes_the_organisation_list(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Gate Co")
    _user_id, member = _add_plain_member(client, token, org["id"], project["id"], "decision-org-types-member@example.com")
    base = f"{_org_base(org['id'])}/decision-types"

    assert client.get(base, headers=auth_headers(member)).status_code == 200
    assert client.post(base, json={"name": "Nope"}, headers=auth_headers(member)).status_code == 403


def test_an_organisation_type_a_decision_uses_cannot_be_deleted(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types In Use Co")
    types = _project_types(client, token, project["id"])
    _create_decision(client, token, project["id"], types[0]["id"])
    org_type = _by_name(_org_types(client, token, org["id"]), types[0]["name"])

    resp = client.delete(f"{_org_base(org['id'])}/decision-types/{org_type['id']}", headers=auth_headers(token))

    assert resp.status_code == 409


# --- A project's view -----------------------------------------------------------------------------------------------


def test_a_type_chosen_from_the_organisation_list_is_stored_as_the_projects_own_row(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Row Co")
    entry = _by_name(_project_types(client, token, project["id"]), "Design")
    org_type = _by_name(_org_types(client, token, org["id"]), "Design")
    assert entry["id"] == org_type["id"]

    decision = _create_decision(client, token, project["id"], entry["id"])

    assert decision["decision_type_id"] != org_type["id"]
    assert decision["decision_type_name"] == "Design"
    again = _by_name(_project_types(client, token, project["id"]), "Design")
    assert again["id"] == decision["decision_type_id"] and again["source"] == "project_override"


def test_a_request_that_loses_the_race_to_create_the_projects_row_uses_the_winners_row(client, admin_token, monkeypatch):
    from app.models.project import Project
    from app.modules.decisions.models import ProjectDecisionType
    from app.services import definition_suppression

    org, project, token = _setup(client, admin_token, "Decision Org Types Race Co")
    org_type = _by_name(_org_types(client, token, org["id"]), "Design")
    original = definition_suppression.get_suppressed_ids

    def _insert_the_winner_first(db, project_id, kind):
        rival = SessionLocal()
        try:
            rival.add(ProjectDecisionType(project_id=project_id, org_type_id=uuid.UUID(org_type["id"]), is_enabled=True))
            rival.commit()
        finally:
            rival.close()
        return original(db, project_id, kind)

    monkeypatch.setattr(definition_suppression, "get_suppressed_ids", _insert_the_winner_first)
    db = SessionLocal()
    try:
        project_row = must_get(db, Project, uuid.UUID(project["id"]))
        row = DECISION_TYPES.get_or_create_project_type(db, project_row.id, project_row.organization_id, uuid.UUID(org_type["id"]))
        winner_count = len(db.scalars(select(ProjectDecisionType).where(ProjectDecisionType.project_id == project_row.id)).all())
        assert row.org_type_id == uuid.UUID(org_type["id"]) and winner_count == 1
    finally:
        db.close()


def test_a_project_renames_a_type_without_changing_the_organisation_list(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Rename Co")
    base = f"{_base(project['id'])}/decision-types"
    entry = _by_name(_project_types(client, token, project["id"]), "Strategy")
    decision = _create_decision(client, token, project["id"], entry["id"])

    resp = client.put(f"{base}/{decision['decision_type_id']}", json={"name": "Direction"}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text

    assert "Direction" in [t["name"] for t in _project_types(client, token, project["id"])]
    assert "Strategy" in [t["name"] for t in _org_types(client, token, org["id"])]
    refreshed = client.get(f"{_base(project['id'])}/{decision['id']}", headers=auth_headers(token)).json()
    assert refreshed["decision_type_name"] == "Direction"


def test_a_disabled_type_is_not_selectable_but_a_decision_keeps_it(client, admin_token):
    _org, project, token = _setup(client, admin_token, "Decision Org Types Disable Co")
    base = f"{_base(project['id'])}/decision-types"
    headers = auth_headers(token)
    types = _project_types(client, token, project["id"])
    architecture, design = _by_name(types, "Architecture"), _by_name(types, "Design")
    decision = _create_decision(client, token, project["id"], architecture["id"])

    assert client.put(f"{base}/{decision['decision_type_id']}", json={"is_enabled": False}, headers=headers).status_code == 200
    assert client.put(f"{base}/{design['id']}", json={"is_enabled": False}, headers=headers).status_code == 200

    new = client.post(
        _base(project["id"]),
        json={"title": "New", "decision_statement": "x", "decision_type_id": design["id"]}, headers=headers,
    )
    assert new.status_code == 400, new.text
    kept = client.put(
        f"{_base(project['id'])}/{decision['id']}", headers=headers,
        json={
            "title": "Renamed", "decision_statement": decision["decision_statement"],
            "decision_type_id": decision["decision_type_id"], "owner": {"type": "user", "id": decision["owner"]["id"]},
        },
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["decision_type_name"] == "Architecture"


def test_a_decision_keeps_a_type_the_project_hides_and_the_list_filter_still_finds_it(client, admin_token):
    _org, project, token = _setup(client, admin_token, "Decision Org Types Hide Co")
    headers = auth_headers(token)
    entry = _by_name(_project_types(client, token, project["id"]), "Engineering")
    decision = _create_decision(client, token, project["id"], entry["id"])

    removed = client.delete(f"{_base(project['id'])}/decision-types/{decision['decision_type_id']}", headers=headers)
    assert removed.status_code == 204, removed.text

    assert "Engineering" not in [t["name"] for t in _project_types(client, token, project["id"])]
    shown = client.get(f"{_base(project['id'])}/{decision['id']}", headers=headers).json()
    assert shown["decision_type_name"] == "Engineering"
    by_org_id = client.get(_base(project["id"]), params={"decision_type_id": entry["id"]}, headers=headers).json()
    assert [d["id"] for d in by_org_id] == [decision["id"]]


def test_the_type_names_a_role_may_name_follow_the_organisation_list_and_project_overrides(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Subtype Co")
    assert client.post(
        f"{_org_base(org['id'])}/decision-types", json={"name": "Regulatory"}, headers=auth_headers(token),
    ).status_code == 201
    entry = _by_name(_project_types(client, token, project["id"]), "Design")
    assert client.put(
        f"{_base(project['id'])}/decision-types/{entry['id']}", json={"name": "Visual design"}, headers=auth_headers(token),
    ).status_code == 200

    db = SessionLocal()
    try:
        from app.modules.decisions.service import list_decision_type_names_for_organization

        names = list_decision_type_names_for_organization(db, uuid.UUID(org["id"]))
    finally:
        db.close()

    assert {"Regulatory", "Visual design", *_DEFAULTS} <= set(names)


# --- Bundles ----------------------------------------------------------------------------------------------------------


def _import_project(client, token, org_id, bundle: bytes, name: str) -> dict:
    resp = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": name},
        files={"file": ("bundle.zip", bundle, "application/zip")}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _export_project(client, token, project_id) -> bytes:
    resp = client.get(f"/api/v1/projects/{project_id}/export", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.content


def test_a_project_bundle_carries_overrides_local_types_and_hidden_organisation_types(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Bundle Co")
    base = f"{_base(project['id'])}/decision-types"
    headers = auth_headers(token)
    types = _project_types(client, token, project["id"])
    assert client.put(f"{base}/{_by_name(types, 'Design')['id']}", json={"name": "Visual design"}, headers=headers).status_code == 200
    assert client.post(base, json={"name": "Local only"}, headers=headers).status_code == 201
    assert client.delete(f"{base}/{_by_name(types, 'Operational')['id']}", headers=headers).status_code == 204
    entry = _by_name(_project_types(client, token, project["id"]), "Visual design")
    _create_decision(client, token, project["id"], entry["id"])

    imported = _import_project(client, token, org["id"], _export_project(client, token, project["id"]), "Decision Types Copy")

    assert imported["warnings"] == []
    copy_id = imported["project"]["id"]
    names = [t["name"] for t in _project_types(client, token, copy_id)]
    assert names == [t["name"] for t in _project_types(client, token, project["id"])]
    assert "Operational" not in names and {"Visual design", "Local only"} <= set(names)
    db = SessionLocal()
    try:
        from sqlalchemy import select

        copied = db.scalar(select(Decision).where(Decision.project_id == uuid.UUID(copy_id)))
        assert copied is not None
        assert DECISION_TYPES.display_name(db, org_type_id=None, project_type_id=copied.decision_type_id) == "Visual design"
    finally:
        db.close()


def test_a_project_bundle_written_before_the_organisation_tier_imports_its_types_as_the_projects_own(client, admin_token):
    org, project, token = _setup(client, admin_token, "Decision Org Types Legacy Co")
    entry = _by_name(_project_types(client, token, project["id"]), "Design")
    _create_decision(client, token, project["id"], entry["id"])
    original = io.BytesIO(_export_project(client, token, project["id"]))
    legacy = io.BytesIO()
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(legacy, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.namelist():
            data = source.read(item)
            if item.endswith(".json"):
                document = json.loads(data)
                section = _find_decision_types(document)
                if section is not None:
                    section[0]["decision_types"] = [{"name": "Legacy type", "sort_order": 0}, {"name": "Design", "sort_order": 1}]
                    data = json.dumps(document).encode()
            target.writestr(item, data)

    imported = _import_project(client, token, org["id"], legacy.getvalue(), "Decision Types Legacy Copy")

    names = [t["name"] for t in _project_types(client, token, imported["project"]["id"])]
    assert "Legacy type" in names and "Design" in names


def _find_decision_types(node) -> tuple[dict, str] | None:
    """The mapping that holds the `decision_types` key in a bundle document, found by walking it."""
    if isinstance(node, dict):
        if "decision_types" in node:
            return node, "decision_types"
        for value in node.values():
            found = _find_decision_types(value)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_decision_types(value)
            if found is not None:
                return found
    return None


def test_an_organisation_bundle_carries_the_decision_types(client, admin_token):
    org, _project, token = _setup(client, admin_token, "Decision Org Types Org Bundle Co")
    assert client.post(
        f"{_org_base(org['id'])}/decision-types", json={"name": "Regulatory"}, headers=auth_headers(token),
    ).status_code == 201
    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200, export.text

    resp = client.post(
        "/api/v1/orgs/import", data={"name": "Decision Org Types Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )

    assert resp.status_code == 201, resp.text
    new_org = uuid.UUID(resp.json()["organization"]["id"])
    db = SessionLocal()
    try:
        from sqlalchemy import select

        from app.modules.decisions.models import DecisionTypeDefinition

        names = list(db.scalars(
            select(DecisionTypeDefinition.name).where(DecisionTypeDefinition.organization_id == new_org)
            .order_by(DecisionTypeDefinition.sort_order, DecisionTypeDefinition.name)
        ))
    finally:
        db.close()
    assert names == [*_DEFAULTS, "Regulatory"]


# --- The migration ---------------------------------------------------------------------------------------------------


@contextmanager
def _at_revision(revision: str):
    """Downgrades the shared test database to `revision`, yields, and always upgrades back to head."""
    command.downgrade(build_alembic_config(), revision)
    try:
        yield
    finally:
        command.upgrade(build_alembic_config(), "head")


def test_the_migration_keeps_the_list_each_project_saw(client, admin_token):
    """A project's own rows from before the organisation tier: a default-named row becomes a passthrough (its order
    kept), another row stays the project's own, a default the project lacked is hidden there, and a Decision keeps
    the same row."""
    org, project, token = _setup(client, admin_token, "Decision Org Types Migration Co")
    other = create_project(client, token, org["id"], "Decision Org Types Migration Untouched")
    me = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()["id"]
    design_row, custom_row, decision_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with _at_revision("0231"):
        with engine.begin() as conn:
            for row, name, order in ((design_row, "Design", 0), (uuid.uuid4(), "Architecture", 1), (custom_row, "Custom", 2)):
                conn.execute(
                    text(
                        "INSERT INTO decision_type_definitions (id, created_at, updated_at, project_id, name, sort_order) "
                        "VALUES (:id, now(), now(), :project, :name, :order)"
                    ),
                    {"id": row, "project": project["id"], "name": name, "order": order},
                )
            conn.execute(
                text(
                    "INSERT INTO decisions (id, created_at, updated_at, project_id, unique_code, title, decision_statement, "
                    "decision_type_id, status, owner_type, owner_id, creator_id, is_archived) VALUES "
                    "(:id, now(), now(), :project, 'DEC-MIG', 'Legacy', 'Legacy row', :type, 'draft', 'user', :me, :me, false)"
                ),
                {"id": decision_id, "project": project["id"], "type": custom_row, "me": me},
            )

    assert [t["name"] for t in _project_types(client, token, project["id"])] == ["Design", "Architecture", "Custom"]
    assert [t["name"] for t in _project_types(client, token, other["id"])] == _DEFAULTS
    db = SessionLocal()
    try:
        assert must_get(db, Decision, decision_id).decision_type_id == custom_row
        assert DECISION_TYPES.display_name(db, org_type_id=None, project_type_id=custom_row) == "Custom"
    finally:
        db.close()
    shown = client.get(f"{_base(project['id'])}/{decision_id}", headers=auth_headers(token)).json()
    assert shown["decision_type_name"] == "Custom"
    design = _by_name(_project_types(client, token, project["id"]), "Design")
    assert design["id"] == str(design_row) and design["source"] == "project_override"
