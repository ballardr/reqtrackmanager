"""Tests for asking the holders of the Link permission to remove or confirm a link
(`POST .../links/{link_id}/request`), the graph's `link_blocked_by`, and a change request that removes a link to a
record that is not a requirement.

Each test builds its own organisation (`tests.link_world.World`), so none depends on state left by another test or run.
"""

# module-ownership-ok: link requests are a core mechanism; a Decision is the sample linkable record

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.enums import ArtefactType
from app.models.relationship import ArtefactLink
from app.models.user import User
from app.services.permissions import encode_permission
from tests.conftest import auth_headers
from tests.link_world import REQ, World
from tests.test_link_permission import _approve, _linker, _with_role

DEC = "decision"


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Link Request Org", decisions=True)


def _request_url(project: dict, page: tuple[str, uuid.UUID], link_id: str) -> str:
    return f"/api/v1/projects/{project['id']}/artefacts/{page[0]}/{page[1]}/links/{link_id}/request"


def _ask(world: World, project: dict, page, link_id: str, token: str, action: str = "remove", reason: str = "Created in error"):
    return world.client.post(
        _request_url(project, page, link_id), json={"action": action, "reason": reason}, headers=auth_headers(token),
    )


def _scene(world: World) -> tuple[dict, tuple[str, uuid.UUID], tuple[str, uuid.UUID], str]:
    """A project with an approved requirement A linked to a draft requirement B; returns the link's id."""
    project = world.project()
    a, b = (REQ, world.requirement(project, "A")), (REQ, world.requirement(project, "B"))
    related = world.link_types_by_name()["Related to"]["id"]
    link_id = world.generic_link(project, a, related, b).json()["id"]
    _approve(world, project, a[1])
    return project, a, b, link_id


def _inbox(world: World, token: str) -> list[dict]:
    resp = world.client.get("/api/v1/notifications", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return [n for n in resp.json() if n["type"] == "link_change_requested"]


def _events(link_id: str, action: str) -> list[AuditEvent]:
    db = SessionLocal()
    try:
        return list(db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "artefact_link", AuditEvent.entity_id == link_id, AuditEvent.action == action,
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all())
    finally:
        db.close()


def _exists(link_id: str) -> bool:
    db = SessionLocal()
    try:
        return db.get(ArtefactLink, uuid.UUID(link_id)) is not None
    finally:
        db.close()


def _carry_over(link_id: str) -> None:
    """Marks the link as carried over, so it has a note to confirm."""
    db = SessionLocal()
    try:
        link = db.get(ArtefactLink, uuid.UUID(link_id))
        assert link is not None
        link.note = "Carried over from a copy"
        db.commit()
    finally:
        db.close()


def test_a_stakeholder_asks_for_a_removal_and_the_link_holders_are_told(world):
    project, a, _b, link_id = _scene(world)
    stakeholder = _with_role(world, project, "stakeholder")
    holder = _linker(world, project, [encode_permission(REQ, "link")])
    bystander = _with_role(world, project, "member")

    asked = _ask(world, project, a, link_id, stakeholder, reason="  Created in error  ")
    assert asked.status_code == 204, asked.text

    assert _exists(link_id), "a request changes nothing"
    [event] = _events(link_id, "change_requested")
    assert event.detail["requested"] == "remove" and event.detail["reason"] == "Created in error"
    [notice] = _inbox(world, holder)
    assert notice["entity_type"] == REQ and notice["entity_id"] == str(a[1]) and notice["project_id"] == project["id"]
    assert notice["title"].startswith("Link change requested: ") and "Created in error" in notice["body"]
    assert "remove the link" in notice["body"]
    assert _inbox(world, stakeholder) == [], "the person asking is not told"
    assert _inbox(world, bystander) == [], "a person without the Link permission is not told"


def test_a_request_to_confirm_names_a_carried_over_link(world):
    project, a, _b, link_id = _scene(world)
    _carry_over(link_id)
    holder = _linker(world, project, [encode_permission(REQ, "link")])
    stakeholder = _with_role(world, project, "stakeholder")

    assert _ask(world, project, a, link_id, stakeholder, action="confirm", reason="Still needed").status_code == 204
    [notice] = _inbox(world, holder)
    assert "confirm the link" in notice["body"]
    assert _events(link_id, "change_requested")[0].detail["requested"] == "confirm"


def test_confirming_a_link_that_needs_no_confirmation_is_refused(world):
    project, a, _b, link_id = _scene(world)
    stakeholder = _with_role(world, project, "stakeholder")
    refused = _ask(world, project, a, link_id, stakeholder, action="confirm")
    assert refused.status_code == 409 and "nothing to confirm" in refused.json()["detail"]
    assert _events(link_id, "change_requested") == []


def test_a_person_who_can_change_the_link_is_told_to_do_so(world):
    project, a, _b, link_id = _scene(world)
    holder = _linker(world, project, [encode_permission(REQ, "link")])
    refused = _ask(world, project, a, link_id, holder)
    assert refused.status_code == 409 and "change this link yourself" in refused.json()["detail"]

    draft = world.requirement(project, "Draft")
    other = world.requirement(project, "Other")
    related = world.link_types_by_name()["Related to"]["id"]
    open_link = world.generic_link(project, (REQ, draft), related, (REQ, other)).json()["id"]
    stakeholder = _with_role(world, project, "stakeholder")
    assert _ask(world, project, (REQ, draft), open_link, stakeholder).status_code == 409, (
        "a stakeholder may change the link of a requirement that is not approved"
    )


def test_a_member_without_a_link_right_may_ask(world):
    project, a, _b, link_id = _scene(world)
    holder = _linker(world, project, [encode_permission(REQ, "link")])
    assert _ask(world, project, a, link_id, _with_role(world, project, "member")).status_code == 204
    assert len(_inbox(world, holder)) == 1


def test_a_reason_is_required_and_bounded(world):
    project, a, _b, link_id = _scene(world)
    stakeholder = _with_role(world, project, "stakeholder")
    assert _ask(world, project, a, link_id, stakeholder, reason="   ").status_code == 400
    assert _ask(world, project, a, link_id, stakeholder, reason="x" * 501).status_code == 400
    assert _ask(world, project, a, link_id, stakeholder, reason="x" * 500).status_code == 204


def test_a_person_outside_the_project_cannot_ask(world, client, admin_token):
    project, a, _b, link_id = _scene(world)
    other = World(client, admin_token, "Another Link Request Org")
    assert _ask(world, project, a, link_id, other.token).status_code in (403, 404)
    assert _events(link_id, "change_requested") == []


def test_the_link_must_touch_the_record_it_is_asked_about(world):
    project, a, _b, link_id = _scene(world)
    elsewhere = (REQ, world.requirement(project, "Elsewhere"))
    assert _ask(world, project, elsewhere, link_id, _with_role(world, project, "stakeholder")).status_code == 404


def test_a_structural_link_cannot_be_asked_removed(world):
    project, a, _b, _link_id = _scene(world)
    db = SessionLocal()
    try:
        structural = ArtefactLink(
            source_type=ArtefactType.REQUIREMENT_ACTION.value, source_id=uuid.uuid4(),
            target_type=ArtefactType.REQUIREMENT.value, target_id=a[1], link_type_id=None,
            created_by=db.scalars(select(User.id).order_by(User.created_at, User.id)).first(),
        )
        db.add(structural)
        db.commit()
        structural_id = str(structural.id)
    finally:
        db.close()
    refused = _ask(world, project, a, structural_id, _with_role(world, project, "stakeholder"))
    assert refused.status_code == 400 and "structural" in refused.json()["detail"]


def test_the_managers_are_asked_when_nobody_holds_the_link_permission(world):
    project, a, _b, link_id = _scene(world)
    manager = _with_role(world, project, "project_manager")
    stakeholder = _with_role(world, project, "stakeholder")
    assert _ask(world, project, a, link_id, stakeholder).status_code == 204
    assert len(_inbox(world, manager)) == 1


def test_the_graph_says_why_links_cannot_be_changed(world):
    project, a, b, _link_id = _scene(world)

    def blocked(token: str, page) -> str | None:
        return world.graph(project, page, token=token).json()["link_blocked_by"]

    stakeholder = _with_role(world, project, "stakeholder")
    assert blocked(stakeholder, a) == "approved"
    assert blocked(stakeholder, b) is None, "the draft end may be changed by the role"
    assert blocked(_with_role(world, project, "member"), a) == "permission"
    assert blocked(_linker(world, project, [encode_permission(REQ, "link")]), a) is None


def test_a_change_request_removes_a_link_to_a_record_that_is_not_a_requirement(world, client):
    project = world.project()
    req, dec = (REQ, world.requirement(project, "A")), (DEC, world.decision(project))
    affects = world.link_types_by_name()["Affects"]["id"]
    link_id = world.generic_link(project, dec, affects, req).json()["id"]
    _approve(world, project, req[1])
    client.patch(
        f"/api/v1/projects/{project['id']}", json={"require_change_request_for_approved_links": True},
        headers=auth_headers(world.token),
    )
    direct = client.delete(
        f"/api/v1/projects/{project['id']}/artefacts/{DEC}/{dec[1]}/links/{link_id}", headers=auth_headers(world.token),
    )
    assert direct.status_code == 409, "the project sends the removal through a change request"

    created = client.post(
        f"/api/v1/projects/{project['id']}/change-requests",
        json={"kind": "remove_link", "requirement_id": str(req[1]), "proposed_link_id": link_id, "reason": "Wrong decision"},
        headers=auth_headers(world.token),
    )
    assert created.status_code == 201, created.text
    cr = created.json()
    assert "DEC-" in cr["proposed_link_label"]

    cr_url = f"/api/v1/projects/{project['id']}/change-requests/{cr['id']}"
    assert client.post(f"{cr_url}/submit", headers=auth_headers(world.token)).status_code == 200
    decided = client.post(f"{cr_url}/decide", json={"approve": True, "note": ""}, headers=auth_headers(world.token))
    assert decided.status_code == 200, decided.text
    assert not _exists(link_id)
    db = SessionLocal()
    try:
        [event] = db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "artefact_link", AuditEvent.entity_id == link_id, AuditEvent.action == "deleted",
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all()
        assert event.detail["via"] == "change_request" and event.detail["source_type"] == DEC
    finally:
        db.close()


def test_a_change_request_cannot_remove_a_link_of_another_requirement(world, client):
    project = world.project()
    a, b, c = (world.requirement(project, name) for name in "ABC")
    related = world.link_types_by_name()["Related to"]["id"]
    link_id = world.generic_link(project, (REQ, a), related, (REQ, b)).json()["id"]
    _approve(world, project, c)
    client.patch(
        f"/api/v1/projects/{project['id']}", json={"require_change_request_for_approved_links": True},
        headers=auth_headers(world.token),
    )
    refused = client.post(
        f"/api/v1/projects/{project['id']}/change-requests",
        json={"kind": "remove_link", "requirement_id": str(c), "proposed_link_id": link_id, "reason": "x"},
        headers=auth_headers(world.token),
    )
    assert refused.status_code == 400
