"""Tests for copying a change request (`services.change_request_copy`, `POST .../records/change_request/rows/{code}/copy`):
the copy proposes the same change as a new draft, optionally against another requirement, and meets every rule a
request raised by hand meets.

Covers a modification copied against the same and against another approved requirement, the refusals (a requirement
that is not approved, an unknown code, an override the type does not take), a new-requirement request's proposed name,
what a copy does not carry, and the audit event naming the override. Each test builds its own organisation.
"""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from tests.conftest import auth_headers
from tests.link_world import REQ, World

CR = "change_request"


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "CR Copy Org")


def _approved(world: World, project: dict, name: str) -> tuple[uuid.UUID, str]:
    """An approved requirement and its code."""
    req = world.requirement(project, name)
    headers = auth_headers(world.token)
    resp = world.client.post(f"/api/v1/projects/{project['id']}/requirements/{req}/approve", headers=headers)
    assert resp.status_code == 200, resp.text
    code = world.client.get(f"/api/v1/projects/{project['id']}/requirements/{req}", headers=headers).json()["unique_code"]
    return req, code


def _modify(world: World, project: dict, req: uuid.UUID) -> dict:
    resp = world.client.post(
        f"/api/v1/projects/{project['id']}/change-requests",
        json={
            "kind": "modify_requirement", "requirement_id": str(req), "changed_fields": ["description"],
            "proposed_description": "A clearer description", "reason": "The wording is ambiguous",
        },
        headers=auth_headers(world.token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _copy(world: World, project: dict, code: str, **body):
    return world.client.post(
        f"/api/v1/projects/{project['id']}/records/{CR}/rows/{code}/copy", json=body, headers=auth_headers(world.token),
    )


def _read(world: World, project: dict, cr_id: str) -> dict:
    resp = world.client.get(f"/api/v1/projects/{project['id']}/change-requests/{cr_id}", headers=auth_headers(world.token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_a_copy_proposes_the_same_change_against_the_same_requirement(world):
    project = world.project()
    req, _ = _approved(world, project, "Target")
    source = _modify(world, project, req)
    resp = _copy(world, project, source["unique_code"])
    assert resp.status_code == 201, resp.text
    copied = _read(world, project, resp.json()["id"])
    assert copied["unique_code"] != source["unique_code"] and copied["status"] == "draft"
    assert copied["requirement_id"] == str(req) and copied["kind"] == "modify_requirement"
    assert (copied["changed_fields"], copied["proposed_description"], copied["reason"]) == (
        ["description"], "A clearer description", "The wording is ambiguous",
    )


def test_a_copy_can_be_raised_against_another_requirement(world):
    project = world.project()
    first, _ = _approved(world, project, "First")
    second, second_code = _approved(world, project, "Second")
    source = _modify(world, project, first)
    resp = _copy(world, project, source["unique_code"], overrides={"requirement": second_code})
    assert resp.status_code == 201, resp.text
    assert _read(world, project, resp.json()["id"])["requirement_id"] == str(second)
    assert _read(world, project, source["id"])["requirement_id"] == str(first)
    with SessionLocal() as db:
        event = db.query(AuditEvent).filter(AuditEvent.entity_id == resp.json()["id"], AuditEvent.action == "record_copied").one()
        assert event.detail["overrides"] == ["requirement"] and second_code not in str(event.detail)


def test_a_requirement_that_is_not_approved_refuses_the_copy_and_stores_nothing(world):
    project = world.project()
    first, _ = _approved(world, project, "First")
    draft = world.requirement(project, "Draft")
    draft_code = world.client.get(
        f"/api/v1/projects/{project['id']}/requirements/{draft}", headers=auth_headers(world.token),
    ).json()["unique_code"]
    source = _modify(world, project, first)
    resp = _copy(world, project, source["unique_code"], overrides={"requirement": draft_code})
    assert resp.status_code == 400 and "approved" in resp.json()["detail"]
    listing = world.client.get(f"/api/v1/projects/{project['id']}/change-requests", headers=auth_headers(world.token)).json()
    assert len(listing) == 1


def test_an_unknown_requirement_code_is_refused(world):
    project = world.project()
    req, _ = _approved(world, project, "Target")
    source = _modify(world, project, req)
    resp = _copy(world, project, source["unique_code"], overrides={"requirement": "NOPE-999"})
    assert resp.status_code == 422 and "NOPE-999" in resp.json()["detail"]


def test_a_requirement_of_another_project_is_not_found(world):
    project = world.project("One")
    other = world.project("Two")
    req, _ = _approved(world, project, "Target")
    _approved(world, other, "First elsewhere")
    _, elsewhere = _approved(world, other, "Elsewhere")  # a code that this project does not use
    source = _modify(world, project, req)
    assert _copy(world, project, source["unique_code"], overrides={"requirement": elsewhere}).status_code == 422


def test_only_the_target_column_can_be_changed(world):
    project = world.project()
    req, _ = _approved(world, project, "Target")
    source = _modify(world, project, req)
    resp = _copy(world, project, source["unique_code"], overrides={"reason": "Another reason"})
    assert resp.status_code == 422 and "requirement" in resp.json()["detail"]


def test_a_new_requirement_request_copy_names_the_new_requirement_as_a_copy(world):
    project = world.project()
    made = world.client.post(
        f"/api/v1/projects/{project['id']}/change-requests",
        json={
            "kind": "new_requirement", "proposed_name": "Audit export", "reason": "Needed for audit",
            "proposed_component_id": project["component_id"], "proposed_category_id": project["category_id"],
        },
        headers=auth_headers(world.token),
    )
    assert made.status_code == 201, made.text
    resp = _copy(world, project, made.json()["unique_code"])
    assert resp.status_code == 201, resp.text
    assert _read(world, project, resp.json()["id"])["proposed_name"] == "Audit export (copy)"
    named = _copy(world, project, made.json()["unique_code"], title="Audit export, second request")
    assert _read(world, project, named.json()["id"])["proposed_name"] == "Audit export, second request"


def test_a_copy_does_not_carry_the_sources_decision_or_comments(world):
    project = world.project()
    req, _ = _approved(world, project, "Target")
    source = _modify(world, project, req)
    headers = auth_headers(world.token)
    base = f"/api/v1/projects/{project['id']}/change-requests/{source['id']}"
    assert world.client.post(f"{base}/submit", headers=headers).status_code == 200
    assert world.client.post(f"{base}/decide", json={"approve": False, "note": "No"}, headers=headers).status_code == 200
    copied = _read(world, project, _copy(world, project, source["unique_code"]).json()["id"])
    assert copied["status"] == "draft" and copied["decision_note"] in (None, "") and copied["decided_by"] is None
    assert copied["comment_count"] == 0


def test_the_columns_response_names_the_copy_target(world):
    project = world.project()
    columns = world.client.get(
        f"/api/v1/projects/{project['id']}/records/{CR}/columns", headers=auth_headers(world.token),
    ).json()
    assert columns["copyable"] is True and columns["can_copy"] is True
    assert columns["copy_target"] == {"key": "requirement", "label": "Requirement"}
    plain = world.client.get(f"/api/v1/projects/{project['id']}/records/{REQ}/columns", headers=auth_headers(world.token)).json()
    assert plain["copy_target"] is None
