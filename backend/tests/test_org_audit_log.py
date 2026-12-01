"""Tests for the organisation audit log (`services.org_audit_log`, `routers.orgs.audit_log`): who may read it, which
events it holds (organisation events and organisation controls naming a project, never project record activity or
another organisation's events), its filters and paging, and the audited CSV export with its personal-data rule."""

from __future__ import annotations

import csv
import io
import uuid as uuid_lib

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.services import record_policy
from app.services.audit import log_event
from app.services.org_audit_log import REMOVED_VALUE
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    login,
)
from tests.seed_routing import route_seed_httpx

# `tests.seed_routing` puts `scripts/` on the import path, so it is imported first.
import seed_demo_data  # isort: skip


class World:
    """An organisation with a project, one organisation event, one project event and one control naming the project."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.org, self.token = create_org_admin_in(client, admin_token, name)
        self.org_id = self.org["id"]
        self.headers = auth_headers(self.token)
        self.project = create_project(client, self.token, self.org_id, "Apollo")
        self.slug = uuid_lib.uuid4().hex[:8]
        self.url = f"/api/v1/orgs/{self.org_id}/audit-log"

    def exempt(self) -> None:
        resp = self.client.post(
            f"/api/v1/orgs/{self.org_id}/lifecycles/skip/exemptions",
            json={"project_id": self.project["id"], "include_children": False}, headers=self.headers,
        )
        assert resp.status_code in (200, 201), resp.text

    def log(self, query: str = "", *, headers=None) -> tuple[list[dict], int]:
        resp = self.client.get(f"{self.url}?limit=1000{query}", headers=headers or self.headers)
        assert resp.status_code == 200, resp.text
        return resp.json(), int(resp.headers["X-Total-Count"])

    def member(self, name: str, role: str = "member") -> tuple[str, dict]:
        email = f"{name}_{self.slug}@example.com"
        user_id = create_org_user(self.client, self.token, self.org_id, email, role=role)
        return user_id, auth_headers(login(self.client, email, "Password123!"))

    def auditor_group(self, user_id: str, permissions=("view_org_audit_log",)) -> str:
        role = self.client.post(
            f"/api/v1/orgs/{self.org_id}/custom-roles",
            json={"name": f"Auditor {uuid_lib.uuid4().hex[:6]}", "description": "", "scope": "org", "permissions": list(permissions)},
            headers=self.headers,
        )
        assert role.status_code == 201, role.text
        group = create_org_group(self.client, self.token, self.org_id, f"Auditors {uuid_lib.uuid4().hex[:6]}", users=[user_id])
        granted = self.client.post(
            f"/api/v1/orgs/{self.org_id}/custom-roles/{role.json()['id']}/groups/{group}", json={}, headers=self.headers,
        )
        assert granted.status_code == 204, granted.text
        return group


@pytest.fixture
def world(client, admin_token):
    return World(client, admin_token, f"Audit Log {uuid_lib.uuid4().hex[:8]}")


def test_only_an_administrator_or_a_holder_of_the_view_permission_reads_it(client, admin_token, world):
    user_id, member = world.member("auditor")
    for path in ("", "/facets", "/actors", "/export"):
        assert client.get(world.url + path, headers=member).status_code == 403
        assert client.get(world.url + path, headers=auth_headers(admin_token)).status_code == 403
    world.auditor_group(user_id)
    for path in ("", "/facets", "/actors", "/export"):
        assert client.get(world.url + path, headers=member).status_code == 200, path


def test_it_holds_organisation_events_and_controls_and_no_project_activity(client, admin_token, world):
    renamed = client.put(
        f"/api/v1/orgs/{world.org_id}/name", json={"name": f"Renamed {world.slug}"}, headers=world.headers,
    )
    assert renamed.status_code == 200, renamed.text
    component = client.post(
        f"/api/v1/projects/{world.project['id']}/components", json={"name": "Quiet component", "prefix": "QC"},
        headers=world.headers,
    )
    assert component.status_code == 201, component.text
    world.exempt()
    entries, total = world.log()
    assert total == len(entries)
    found = {(e["entity_type"], e["action"]) for e in entries}
    assert {("organization", "renamed"), ("organization", "created"), ("lifecycle_settings", "skip_exemption_added")} <= found
    assert not [e for e in entries if "Quiet component" in str(e["detail"])]
    exemption = next(e for e in entries if e["action"] == "skip_exemption_added")
    assert (exemption["project_id"], exemption["project_name"]) == (world.project["id"], "Apollo")
    assert exemption["detail"]["before"] is None and exemption["detail"]["after"] == {"include_children": False}
    assert exemption["actor_display_name"] == "Org Admin"

    other = World(client, admin_token, f"Other Audit {uuid_lib.uuid4().hex[:8]}")
    other.exempt()
    ids = {e["id"] for e in world.log()[0]}
    assert not ids & {e["id"] for e in other.log()[0]}


def test_a_project_hiding_an_organisation_default_is_listed(client, world):
    org_type = client.post(
        f"/api/v1/orgs/{world.org_id}/requirement-types", json={"name": "Safety rule"}, headers=world.headers,
    )
    assert org_type.status_code == 201, org_type.text
    hidden = client.delete(
        f"/api/v1/projects/{world.project['id']}/requirement-types/{org_type.json()['id']}", headers=world.headers,
    )
    assert hidden.status_code == 204, hidden.text
    entries, _ = world.log("&action=hidden")
    assert [(e["entity_type"], e["project_name"]) for e in entries] == [("project_requirement_type", "Apollo")]


def test_filters_paging_order_and_facets(client, world):
    world.exempt()
    facets = client.get(world.url + "/facets", headers=world.headers).json()
    assert "lifecycle_settings" in facets["entity_types"] and "skip_exemption_added" in facets["actions"]
    assert facets["total"] == world.log()[1]
    entries, total = world.log("&entity_type=lifecycle_settings&action=skip_exemption_added")
    assert total == len(entries) == 1
    me = client.get("/api/v1/auth/me", headers=world.headers).json()["id"]
    assert world.log(f"&actor=user:{me}&entity_type=lifecycle_settings")[1] == 1
    nobody, _ = world.member("quiet")
    assert world.log(f"&actor=user:{nobody}")[1] == 0
    group = create_org_group(client, world.token, world.org_id, "Admins", users=[me])
    assert world.log(f"&actor=org_group:{group}&entity_type=lifecycle_settings")[1] == 1
    assert client.get(f"{world.url}?actor=project_group:{group}", headers=world.headers).status_code == 422
    assert client.get(f"{world.url}?actor=nonsense", headers=world.headers).status_code == 422
    assert world.log("&since=2999-01-01T00:00:00Z")[1] == 0
    assert world.log("&until=2999-01-01T00:00:00Z")[1] == world.log()[1]
    for key in ("type", "action", "subject", "project", "person"):
        for order in ("asc", "desc"):
            assert world.log(f"&sort={key}&order={order}")[1] == world.log()[1]
    types = [e["entity_type"] for e in world.log("&sort=type&order=asc")[0]]
    assert types == sorted(types)
    assert client.get(f"{world.url}?sort=detail", headers=world.headers).status_code == 422
    oldest = client.get(f"{world.url}?limit=2&order=asc", headers=world.headers).json()
    newest = client.get(f"{world.url}?limit=2", headers=world.headers).json()
    assert oldest[0]["timestamp"] <= oldest[1]["timestamp"] < newest[0]["timestamp"]
    second = client.get(f"{world.url}?limit=1&offset=1", headers=world.headers).json()
    assert second[0]["id"] == newest[1]["id"]
    named = client.get(f"{world.url}/actors?actor=user:{me}&actor=org_group:{group}", headers=world.headers).json()
    assert [p["label"] for p in named] == ["Org Admin", "Admins"]


def _csv(response) -> list[dict[str, str]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_the_export_follows_the_filters_guards_formulas_and_is_audited(client, world):
    world.exempt()
    with SessionLocal() as db:
        log_event(
            db, entity_type="probe", entity_id=world.org_id, action="invited", actor_id=None,
            organization_id=uuid_lib.UUID(world.org_id),
            detail={"name": "=1+1", "email": "person@example.com", "password": "never shown", "note": "ask a@b.co first"},
        )
        db.commit()
    # Personal data stays out of every export until the organisation's policy allows it.
    closed = _csv(client.get(f"{world.url}/export?entity_type=probe", headers=world.headers))
    assert "Person" not in closed[0] and "person@example.com" not in closed[0]["Details"]
    with SessionLocal() as db:
        me = client.get("/api/v1/auth/me", headers=world.headers).json()["id"]
        record_policy.set_organization_override(db, uuid_lib.UUID(world.org_id), "personal", True, uuid_lib.UUID(me))
        db.commit()
    rows = _csv(client.get(f"{world.url}/export?entity_type=probe", headers=world.headers))
    assert [row["Subject"] for row in rows] == ["'=1+1"]
    assert "person@example.com" in rows[0]["Details"] and "never shown" not in rows[0]["Details"]
    assert "Person" in rows[0]

    user_id, auditor = world.member("auditor")
    world.auditor_group(user_id)
    without = _csv(client.get(f"{world.url}/export?entity_type=probe", headers=auditor))
    assert "Person" not in without[0]
    assert "person@example.com" not in without[0]["Details"] and "a@b.co" not in without[0]["Details"]
    assert REMOVED_VALUE in without[0]["Details"]

    with SessionLocal() as db:
        events = db.scalars(select(AuditEvent).where(
            AuditEvent.organization_id == uuid_lib.UUID(world.org_id), AuditEvent.action == "audit_log_exported",
        ).order_by(AuditEvent.created_at)).all()
        assert [e.detail["rows"] for e in events] == [1, 1, 1]
        assert events[0].detail["filters"] == ["entity_type"]
        assert [e.detail["omitted_sensitivity"] for e in events] == [["personal"], [], ["personal"]]
        assert "person@example.com" not in str([e.detail for e in events])


def test_my_access_names_what_a_delegate_holds(client, world):
    user_id, member = world.member("delegate")
    url = f"/api/v1/orgs/{world.org_id}/my-access"
    assert client.get(url, headers=member).json() == {"is_org_admin": False, "permissions": [], "module_roles": []}
    world.auditor_group(user_id)
    assert client.get(url, headers=member).json()["permissions"] == ["view_org_audit_log"]
    own = client.get(url, headers=world.headers).json()
    assert own["is_org_admin"] is True and "view_org_audit_log" in own["permissions"]


def test_the_demonstration_auditor_role_reads_the_log(client, world, monkeypatch):
    route_seed_httpx(client, monkeypatch, seed_demo_data)
    user_id, member = world.member("demo_auditor")
    seed_demo_data.create_auditor_role(world.headers, world.org_id, user_id)
    assert client.get(world.url, headers=member).status_code == 200
