"""Tests for the Modules step of New project: `POST /projects/creation-modules` (the rows a new project would start
with, read from a stand-in project that is rolled back) and `ProjectCreate.modules` (the switches applied in the create
transaction through `services.module_switches`, with the rules of the Modules administration screen).

Uses real registered modules (Decisions, whose parts and floor are stable) and a stand-in hold provider, never fixtures
that change the registry for other tests."""

# module-ownership-ok: module switching is a core mechanism; Decisions is the sample module

from __future__ import annotations

import dataclasses
import uuid as uuid_lib

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.module import ProjectModuleEnablement
from app.models.project import Project
from app.modules import registry
from app.modules.seams import ModuleHold, ModuleHoldProvider
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, login

MODULE = "decisions"
#: A module that declares parts (Decisions declares none).
PARTED_MODULE = "risk_management"


@pytest.fixture
def org_admin(client, admin_token):
    """A new organisation with its own administrator: `(organisation, headers)`."""
    org, token = create_org_admin_in(client, admin_token, f"Creation Modules {uuid_lib.uuid4().hex[:8]}")
    return org, auth_headers(token)


def _set_org_module(client, headers, org_id, *, enabled: bool, default_on: bool, module: str = MODULE) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{module}", json={"enabled": enabled, "default_project_enabled": default_on}, headers=headers,
    )
    assert resp.status_code == 200, resp.text


def _preview(client, headers, org_id, **extra):
    resp = client.post("/api/v1/projects/creation-modules", json={"organization_id": org_id, **extra}, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(preview: dict, module_key: str = MODULE) -> dict:
    return next(m for m in preview["modules"] if m["module_key"] == module_key)


def _project_row(client, headers, project_id: str, module_key: str = MODULE) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}/modules", headers=headers)
    assert resp.status_code == 200, resp.text
    return next(m for m in resp.json() if m["module_key"] == module_key)


def _create(client, headers, org_id, name, **extra):
    return client.post(
        "/api/v1/projects", json={"organization_id": org_id, "name": name, "summary": "", **extra}, headers=headers,
    )


def _project_count(org_id: str) -> int:
    db = SessionLocal()
    try:
        return db.query(Project).filter(Project.organization_id == org_id).count()
    finally:
        db.close()


def _switch_events(project_id: str) -> list[str]:
    db = SessionLocal()
    try:
        return [
            e.action for e in db.query(AuditEvent)
            .filter(AuditEvent.project_id == project_id, AuditEvent.action.like("module.%"))
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ]
    finally:
        db.close()


def _as_template(client, headers, project_id: str) -> None:
    resp = client.patch(f"/api/v1/projects/{project_id}", json={"is_template": True}, headers=headers)
    assert resp.status_code == 200, resp.text


def _hold_every_project(monkeypatch) -> None:
    provider = ModuleHoldProvider(
        source_label="Stand-in rule", for_project=lambda _db, _project_id: ModuleHold(("Rule A",)),
        for_organization=lambda _db, _org: {},
    )
    definition = registry.get_module_registry()[MODULE]
    monkeypatch.setitem(registry.get_module_registry(), MODULE, dataclasses.replace(definition, hold_provider=provider))


def test_the_preview_starts_from_the_organisation_defaults(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=False)
    off = _preview(client, headers, org["id"])
    assert off["can_choose"] is True
    assert _row(off)["effective_enabled"] is False
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    assert _row(_preview(client, headers, org["id"]))["effective_enabled"] is True


def test_the_preview_omits_a_module_the_organisation_has_off(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=False, default_on=False)
    assert MODULE not in {m["module_key"] for m in _preview(client, headers, org["id"])["modules"]}


def test_the_preview_lists_the_parts_of_a_module(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True, module=PARTED_MODULE)
    row = _row(_preview(client, headers, org["id"]), PARTED_MODULE)
    listed = client.get(f"/api/v1/orgs/{org['id']}/modules/{PARTED_MODULE}/subcomponents", headers=headers).json()
    assert row["sub_components"]
    assert {s["subcomponent_key"] for s in row["sub_components"]} <= {s["subcomponent_key"] for s in listed}


def test_the_preview_starts_from_the_templates_switches(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    resp = _create(client, headers, org["id"], "Template")
    assert resp.status_code == 201, resp.text
    template_id = resp.json()["id"]
    assert client.put(
        f"/api/v1/projects/{template_id}/modules/{MODULE}/enablement", json={"enabled": False}, headers=headers,
    ).status_code == 200
    _as_template(client, headers, template_id)

    from_template = _preview(client, headers, org["id"], template_project_id=template_id)
    assert _row(from_template)["effective_enabled"] is False
    blank = _preview(client, headers, org["id"], use_template=False)
    assert _row(blank)["effective_enabled"] is True


def test_the_preview_stores_nothing(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    projects = _project_count(org["id"])
    db = SessionLocal()
    try:
        rows = db.query(ProjectModuleEnablement).count()
    finally:
        db.close()
    _preview(client, headers, org["id"])
    _preview(client, headers, org["id"])
    db = SessionLocal()
    try:
        assert db.query(ProjectModuleEnablement).count() == rows
    finally:
        db.close()
    assert _project_count(org["id"]) == projects


def test_the_preview_shows_what_keeps_a_module_on(client, org_admin, monkeypatch):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=False)
    _hold_every_project(monkeypatch)
    row = _row(_preview(client, headers, org["id"]))
    assert (row["effective_enabled"], row["kept_on_by"], row["kept_on_label"]) == (True, ["Rule A"], "Stand-in rule")


def test_the_preview_follows_the_authorisation_of_creating_a_project(client, admin_token, org_admin):
    org, headers = org_admin
    email = f"preview-plain-{uuid_lib.uuid4().hex[:6]}@example.com"
    create_org_user(client, admin_token, org["id"], email, role="member")
    plain = auth_headers(login(client, email, "Password123!"))
    resp = client.post("/api/v1/projects/creation-modules", json={"organization_id": org["id"]}, headers=plain)
    assert resp.status_code == 403
    unknown = client.post("/api/v1/projects/creation-modules", json={"organization_id": str(uuid_lib.uuid4())}, headers=headers)
    assert unknown.status_code == 404


def test_the_preview_withholds_the_choice_from_a_creator_who_will_not_manage_the_project(client, admin_token, org_admin):
    org, headers = org_admin
    template = _create(client, headers, org["id"], "Managed Template").json()
    _as_template(client, headers, template["id"])
    email = f"preview-creator-{uuid_lib.uuid4().hex[:6]}@example.com"
    create_org_user(client, admin_token, org["id"], email, role="project_creator")
    creator = auth_headers(login(client, email, "Password123!"))
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/default-template", json={"project_id": template["id"]}, headers=headers,
    )
    assert resp.status_code == 200, resp.text

    blank = _preview(client, creator, org["id"], use_template=False)
    assert blank["can_choose"] is True and blank["modules"]
    from_template = _preview(client, creator, org["id"])
    assert from_template == {"can_choose": False, "modules": []}


def test_a_create_applies_the_chosen_switches_and_audits_each(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=False, module=PARTED_MODULE)
    part = _row(_preview(client, headers, org["id"]), PARTED_MODULE)["sub_components"][0]["subcomponent_key"]
    resp = _create(
        client, headers, org["id"], "With Modules",
        modules={PARTED_MODULE: {"enabled": True, "sub_components": {part: False}}},
    )
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["id"]

    assert _project_row(client, headers, project_id, PARTED_MODULE)["effective_enabled"] is True
    subs = client.get(f"/api/v1/projects/{project_id}/modules/{PARTED_MODULE}/subcomponents", headers=headers).json()
    assert next(s for s in subs if s["subcomponent_key"] == part)["effective_enabled"] is False
    assert _switch_events(project_id) == ["module.enablement_updated", "module.subcomponent_enablement_updated"]


def test_a_choice_equal_to_the_starting_state_stores_no_event(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    resp = _create(client, headers, org["id"], "Same As Default", modules={MODULE: {"enabled": True}})
    assert resp.status_code == 201, resp.text
    assert _switch_events(resp.json()["id"]) == []


def test_a_create_from_a_template_applies_the_choice_over_the_template(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    template = _create(client, headers, org["id"], "Switch Template").json()
    client.put(f"/api/v1/projects/{template['id']}/modules/{MODULE}/enablement", json={"enabled": False}, headers=headers)
    _as_template(client, headers, template["id"])
    resp = _create(
        client, headers, org["id"], "Over Template", template_project_id=template["id"], modules={MODULE: {"enabled": True}},
    )
    assert resp.status_code == 201, resp.text
    assert _project_row(client, headers, resp.json()["id"])["effective_enabled"] is True


def test_a_switch_off_that_a_hold_refuses_fails_the_create_and_stores_no_project(client, org_admin, monkeypatch):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=True, default_on=True)
    _hold_every_project(monkeypatch)
    before = _project_count(org["id"])
    resp = _create(client, headers, org["id"], "Held Off", modules={MODULE: {"enabled": False}})
    assert resp.status_code == 409
    assert "Rule A" in resp.json()["detail"]
    assert _project_count(org["id"]) == before


def test_a_switch_on_above_the_organisation_floor_fails_the_create(client, org_admin):
    org, headers = org_admin
    _set_org_module(client, headers, org["id"], enabled=False, default_on=False)
    before = _project_count(org["id"])
    resp = _create(client, headers, org["id"], "Above Floor", modules={MODULE: {"enabled": True}})
    assert resp.status_code == 400
    assert _project_count(org["id"]) == before


def test_an_unknown_module_or_part_fails_the_create(client, org_admin):
    org, headers = org_admin
    before = _project_count(org["id"])
    assert _create(client, headers, org["id"], "No Module", modules={"no_such_module": {"enabled": True}}).status_code == 404
    assert _create(
        client, headers, org["id"], "No Part", modules={MODULE: {"sub_components": {"no_such_part": True}}},
    ).status_code == 404
    assert _project_count(org["id"]) == before


def test_a_creator_who_will_not_manage_the_project_cannot_send_choices(client, admin_token, org_admin):
    org, headers = org_admin
    template = _create(client, headers, org["id"], "Closed Template").json()
    _as_template(client, headers, template["id"])
    email = f"creation-creator-{uuid_lib.uuid4().hex[:6]}@example.com"
    create_org_user(client, admin_token, org["id"], email, role="project_creator")
    creator = auth_headers(login(client, email, "Password123!"))
    assert client.put(
        f"/api/v1/orgs/{org['id']}/default-template", json={"project_id": template["id"]}, headers=headers,
    ).status_code == 200
    before = _project_count(org["id"])

    refused = _create(client, creator, org["id"], "Not Mine", modules={MODULE: {"enabled": False}})
    assert refused.status_code == 403
    assert _project_count(org["id"]) == before
    assert _create(client, creator, org["id"], "Without Choices").status_code == 201
