"""Tests for Copy on every record type (`services.record_copy`, `POST .../records/{type}/rows/{code}/copy`): a copy is a
new draft of the same project whose content, tags and places match the source and whose comments, links, status and
versions do not.

Covers the registry rule (every registered type is copied through a copier, through its table's create, or gives a
reason), the copy of a requirement, an action and a gated record (a pain point), the title, tags and places, what a copy
does not carry, the permission and isolation rules, a type that cannot be copied, and the columns response that tells the
page whether to offer Copy. Each test builds its own organisation.
"""

from __future__ import annotations

import csv
import io
import uuid

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.record_comment import RecordComment
from app.models.relationship import ArtefactLink
from app.modules.registry import (
    get_all_registered_artefact_types,
    get_not_copyable_types,
    get_record_copiers,
    get_record_table_providers,
)
from tests.conftest import auth_headers, create_org_user, login
from tests.link_world import ACTION, REQ, World

PAIN = "pain_point"


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Copy Org", context_strategy=True)


def _base(project: dict, record_type: str) -> str:
    return f"/api/v1/projects/{project['id']}/records/{record_type}"


def _only_code(world: World, project: dict, record_type: str) -> str:
    """The code of the one record of the type in the project, read from the type's own export."""
    rows = _export_rows(world, project, record_type)
    assert len(rows) == 1, "a test that reads the code from the export holds one record of the type"
    return next(iter(rows))


def _copy(world: World, project: dict, record_type: str, code: str, *, title: str | None = None, token: str | None = None):
    return world.client.post(
        f"{_base(project, record_type)}/rows/{code}/copy", json={"title": title} if title is not None else {},
        headers=auth_headers(token or world.token),
    )


def _export_rows(world: World, project: dict, record_type: str) -> dict[str, dict]:
    resp = world.client.get(f"{_base(project, record_type)}/export", headers=auth_headers(world.token))
    assert resp.status_code == 200, resp.text
    return {r["code"]: r for r in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))}


def _member(world: World, project: dict, role: str = "member") -> str:
    email = f"{role}-{uuid.uuid4().hex[:6]}@example.com"
    user_id = create_org_user(world.client, world.token, world.org["id"], email)
    resp = world.client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(world.token),
    )
    assert resp.status_code in (200, 201, 204), resp.text
    return login(world.client, email, "Password123!")


# --- the registry rule ----------------------------------------------------------------------------------------------


def test_every_registered_type_is_copied_through_a_copier_or_its_table_or_gives_a_reason():
    providers = get_record_table_providers()
    copiers, reasons = get_record_copiers(), get_not_copyable_types()
    registered = get_all_registered_artefact_types()
    for artefact_type in sorted(registered):
        provider = providers.get(artefact_type)
        via_table = provider is not None and provider.create is not None
        copier = copiers.get(artefact_type)
        assert via_table or (copier is not None and copier.create is not None) or artefact_type in reasons, artefact_type
    assert not set(copiers) & set(reasons), "a type with a copier gives no reason"
    for artefact_type, copier in copiers.items():
        assert copier.create is not None or (
            providers[artefact_type].create is not None and (copier.target or copier.copy_parts is not None)
        ), f"{artefact_type}: a copier with no create adds a target or parts to the table's create"
    for artefact_type, reason in reasons.items():
        assert artefact_type in registered and reason.strip(), artefact_type
    for artefact_type in copiers:
        assert artefact_type in registered, artefact_type


# --- the copy of a record --------------------------------------------------------------------------------------------


def test_a_requirement_copy_is_a_new_draft_with_the_same_content_and_place(world):
    project = world.project()
    world.requirement(project, "Login")
    source_code = next(iter(_export_rows(world, project, REQ)))
    resp = _copy(world, project, REQ, source_code)
    assert resp.status_code == 201, resp.text
    copied = resp.json()
    assert copied["artefact_type"] == REQ and copied["code"] != source_code
    rows = _export_rows(world, project, REQ)
    assert rows[copied["code"]]["name"] == "Login (copy)"
    assert (rows[copied["code"]]["component"], rows[copied["code"]]["category"]) == (rows[source_code]["component"], rows[source_code]["category"])
    assert rows[copied["code"]]["status"] == "Draft"
    assert rows[source_code]["name"] == "Login"


def test_a_requirement_with_a_mixed_case_prefix_is_found_by_its_code_in_any_case(world):
    """A prefix keeps the case it was created in, so a code as exported and the same code typed in capitals both find it."""
    project = world.project()
    headers = auth_headers(world.token)
    base = f"/api/v1/projects/{project['id']}"
    component = world.client.post(f"{base}/components", json={"name": "Mixed", "prefix": "Mx"}, headers=headers).json()
    category = world.client.post(f"{base}/categories", json={"name": "Case", "prefix": "Fn", "component_id": component["id"]}, headers=headers).json()
    made = world.client.post(
        f"{base}/requirements", json={"name": "Mixed", "component_id": component["id"], "category_id": category["id"]}, headers=headers,
    )
    assert made.status_code == 201, made.text
    code = made.json()["unique_code"]
    assert code != code.upper()
    assert _copy(world, project, REQ, code).status_code == 201
    assert _copy(world, project, REQ, code.upper()).status_code == 201
    assert _copy(world, project, REQ, code.lower()).status_code == 201


def test_a_title_in_the_request_names_the_copy(world):
    project = world.project()
    world.action(project, "Review the design")
    source_code = next(iter(_export_rows(world, project, ACTION)))
    copied = _copy(world, project, ACTION, source_code, title="Review the interface").json()
    assert _export_rows(world, project, ACTION)[copied["code"]]["title"] == "Review the interface"


def test_the_code_may_be_qualified_with_the_project_code(world):
    project = world.project()
    world.requirement(project, "Qualified")
    source_code = next(iter(_export_rows(world, project, REQ)))
    resp = _copy(world, project, REQ, f"{project['code']}-{source_code}")
    assert resp.status_code == 201, resp.text


def test_a_gated_record_is_copied_at_its_first_status_whatever_the_source_status(world):
    project = world.project()
    source_id = world.pain_point(project, "Slow reports")
    accepted = world.client.post(
        f"/api/v1/projects/{project['id']}/modules/context_strategy/pain-points/{source_id}/accept", json={},
        headers=auth_headers(world.token),
    )
    assert accepted.status_code == 200, accepted.text
    source_code = _only_code(world, project, PAIN)
    copied = _copy(world, project, PAIN, source_code).json()
    rows = _export_rows(world, project, PAIN)
    assert rows[copied["code"]]["title"] == "Slow reports (copy)"
    assert rows[source_code]["status"] != rows[copied["code"]]["status"] == "Under review"


def test_a_tagged_requirement_is_copied_with_its_tags_once(world):
    """A requirement's create path writes its keywords, so the engine must not write the same tags a second time."""
    project = world.project()
    source_id = world.requirement(project, "Tagged requirement")
    base = f"/api/v1/projects/{project['id']}/artefacts/{REQ}/{source_id}"
    assert world.client.put(f"{base}/tags", json={"tags": ["alpha", "beta"]}, headers=auth_headers(world.token)).status_code in (200, 201)
    resp = _copy(world, project, REQ, _only_code(world, project, REQ))
    assert resp.status_code == 201, resp.text
    assert resp.json()["tags"] == 2
    listing = world.client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(world.token)).json()
    new_id = next(r["id"] for r in listing if r["unique_code"] == resp.json()["code"])
    tags = world.client.get(f"/api/v1/projects/{project['id']}/artefacts/{REQ}/{new_id}/tags", headers=auth_headers(world.token)).json()
    assert sorted(t["name"] for t in tags["tags"]) == ["alpha", "beta"]


def test_a_copy_carries_tags_and_places_but_not_comments_or_links(world):
    project = world.project()
    source_id = world.pain_point(project, "Tagged")
    other = world.requirement(project, "Other")
    base = f"/api/v1/projects/{project['id']}/artefacts/{PAIN}/{source_id}"
    assert world.client.put(f"{base}/tags", json={"tags": ["alpha", "beta"]}, headers=auth_headers(world.token)).status_code in (200, 201)
    place = {"component_id": project["component_id"], "category_id": project["category_id"]}
    assert world.client.put(f"{base}/placements", json={"placements": [place]}, headers=auth_headers(world.token)).status_code == 200
    world.link((PAIN, source_id), (REQ, other), source_project_id=None)
    db = SessionLocal()
    try:
        db.add(RecordComment(project_id=uuid.UUID(project["id"]), artefact_type=PAIN, record_id=source_id, author_id=world.user_id, body="Hello"))
        db.commit()
    finally:
        db.close()

    source_code = _only_code(world, project, PAIN)
    copied = _copy(world, project, PAIN, source_code).json()
    assert copied["tags"] == 2 and copied["places"] == 1
    listing = world.client.get(
        f"/api/v1/projects/{project['id']}/modules/context_strategy/pain-points", headers=auth_headers(world.token),
    ).json()
    new_id = next(r["id"] for r in listing if r["unique_code"] == copied["code"])
    tags = world.client.get(f"/api/v1/projects/{project['id']}/artefacts/{PAIN}/{new_id}/tags", headers=auth_headers(world.token)).json()
    assert sorted(t["name"] for t in tags["tags"]) == ["alpha", "beta"]
    places = world.client.get(f"/api/v1/projects/{project['id']}/artefacts/{PAIN}/{new_id}/placements", headers=auth_headers(world.token)).json()
    assert len(places["placements"]) == 1
    db = SessionLocal()
    try:
        assert db.query(RecordComment).filter(RecordComment.record_id == uuid.UUID(str(new_id))).count() == 0
        assert db.query(ArtefactLink).filter(
            (ArtefactLink.source_id == uuid.UUID(str(new_id))) | (ArtefactLink.target_id == uuid.UUID(str(new_id)))
        ).count() == 0
        assert db.query(ArtefactLink).filter(ArtefactLink.source_id == source_id).count() == 1
    finally:
        db.close()


def test_a_copy_writes_one_audit_event_naming_the_source(world):
    project = world.project()
    world.requirement(project, "Audited")
    source_code = next(iter(_export_rows(world, project, REQ)))
    copied = _copy(world, project, REQ, source_code).json()
    db = SessionLocal()
    try:
        events = db.query(AuditEvent).filter(AuditEvent.entity_id == copied["id"], AuditEvent.action == "record_copied").all()
        assert len(events) == 1
        assert set(events[0].detail) == {"source_id", "tags", "places", "omitted_sensitivity", "overrides"}
    finally:
        db.close()


# --- who may copy, and what ------------------------------------------------------------------------------------------


def test_a_code_of_another_project_is_not_found(world):
    mine, other = world.project("Mine"), world.project("Other")
    world.requirement(other, "Elsewhere")
    foreign = next(iter(_export_rows(world, other, REQ)))
    resp = _copy(world, mine, REQ, foreign)
    assert resp.status_code == 404, resp.text


def test_a_reader_without_the_right_to_create_cannot_copy(world):
    project = world.project()
    world.requirement(project, "Protected")
    source_code = next(iter(_export_rows(world, project, REQ)))
    reader = _member(world, project, "member")
    resp = _copy(world, project, REQ, source_code, token=reader)
    assert resp.status_code == 403, resp.text
    assert len(_export_rows(world, project, REQ)) == 1


def test_a_type_with_a_reason_is_refused_with_it(world):
    project = world.project()
    world.enable("architecture")
    resp = _copy(world, project, "architecture_state", "STA-001")
    assert resp.status_code == 422 and "state machine diagram" in resp.json()["detail"].lower()


def test_overrides_change_a_column_of_a_table_copy_and_an_unknown_column_is_refused(world):
    project = world.project()
    world.pain_point(project, "Slow reports")
    source_code = _only_code(world, project, PAIN)
    resp = world.client.post(
        f"{_base(project, PAIN)}/rows/{source_code}/copy", json={"overrides": {"priority": "High"}}, headers=auth_headers(world.token),
    )
    assert resp.status_code == 201, resp.text
    rows = _export_rows(world, project, PAIN)
    assert rows[resp.json()["code"]]["priority"] == "High" and rows[source_code]["priority"] != "High"
    unknown = world.client.post(
        f"{_base(project, PAIN)}/rows/{source_code}/copy", json={"overrides": {"no_such_column": "x"}}, headers=auth_headers(world.token),
    )
    assert unknown.status_code == 422 and "no_such_column" in unknown.json()["detail"]
    assert len(_export_rows(world, project, PAIN)) == 2


def test_a_title_the_record_cannot_hold_is_refused_and_stores_nothing(world):
    project = world.project()
    world.pain_point(project, "Short")
    source_code = _only_code(world, project, PAIN)
    resp = _copy(world, project, PAIN, source_code, title="x" * 450)
    assert resp.status_code in (409, 422), resp.text
    assert len(_export_rows(world, project, PAIN)) == 1


def test_the_columns_response_says_whether_the_caller_may_copy(world):
    project = world.project()
    mine = world.client.get(f"{_base(project, REQ)}/columns", headers=auth_headers(world.token)).json()
    assert mine["copyable"] is True and mine["can_copy"] is True and mine["not_copyable_reason"] is None
    reader = world.client.get(f"{_base(project, REQ)}/columns", headers=auth_headers(_member(world, project))).json()
    assert reader["copyable"] is True and reader["can_copy"] is False
    world.enable("architecture")
    refused = world.client.get(f"{_base(project, 'architecture_state')}/columns", headers=auth_headers(world.token)).json()
    assert refused["copyable"] is False and refused["can_copy"] is False and refused["not_copyable_reason"]
