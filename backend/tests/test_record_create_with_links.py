"""Tests for creating a record with its links in one transaction (`POST .../artefacts/{type}`, `services.record_create`,
`database.hold_commits`): everything is stored or nothing is, each link is checked and audited as one made on its own, the
type's own create decides who may create it, and every type with a create route works.

Each test builds its own organisation (`tests.link_world.World`), so none depends on state left by another test."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.database import SessionLocal, hold_commits
from app.models.audit import AuditEvent
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement
from app.modules.registry import get_scaling_probes
from app.services import after_commit
from app.services.record_create import create_routes
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login
from tests.link_world import REQ, World
from tests.test_scaling_shapes import _Api, _enable_every_module
from tests.test_write_ceilings import _RequestStatements

DEC = "decision"
PAIN = "pain_point"
#: Statements a requirement and one link take in one request, and what each further link may add.
CREATE_WITH_ONE_LINK = 150
PER_LINK = 30


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Create Links Org", decisions=True, context_strategy=True)


def _fields(project: dict, name: str = "Linked at once") -> dict:
    return {"name": name, "component_id": project["component_id"], "category_id": project["category_id"]}


def _create(world: World, project: dict, fields: dict, links: list[dict], *, record_type=REQ, token=None):
    return world.client.post(
        f"/api/v1/projects/{project['id']}/artefacts/{record_type}", json={"fields": fields, "links": links},
        headers=auth_headers(token or world.token),
    )


def _link(link_type, other: tuple[str, uuid.UUID], direction: str = "outgoing", **extra) -> dict:
    return {"link_type_id": str(link_type), "direction": direction, "other_type": other[0], "other_id": str(other[1]), **extra}


def _counts(project: dict) -> tuple[int, int]:
    """The project's requirements and the links from them."""
    project_id = uuid.UUID(project["id"])
    with SessionLocal() as db:
        requirements = db.scalar(select(func.count()).select_from(Requirement).where(Requirement.project_id == project_id)) or 0
        links = db.scalar(select(func.count()).select_from(ArtefactLink).join(
            Requirement, Requirement.id == ArtefactLink.source_id,
        ).where(Requirement.project_id == project_id)) or 0
        return requirements, links


def _events(record_id: str) -> list[tuple[str, str]]:
    with SessionLocal() as db:
        rows = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at, AuditEvent.id))
        return [(e.entity_type, e.action) for e in rows if record_id in (e.entity_id, *map(str, (e.detail or {}).values()))]


def test_the_record_and_every_link_are_stored_with_their_audit_events(world):
    project = world.project()
    pain, decision = world.pain_point(project), world.decision(project)
    link_type = world.link_type("Answers", "Answered by")
    made = _create(world, project, _fields(project), [
        _link(link_type, (PAIN, pain)), _link(link_type, (DEC, decision), "incoming"),
    ])
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["record"]["unique_code"] and body["record"]["status"] == "draft"
    assert [(link["direction"], link["other"]["id"]) for link in body["links"]] == [
        ("outgoing", str(pain)), ("incoming", str(decision)),
    ]
    graph = world.graph(project, (REQ, uuid.UUID(body["record"]["id"]))).json()
    assert {n["id"] for n in graph["nodes"]} >= {str(pain), str(decision)}
    events = _events(body["record"]["id"])
    assert ("requirement", "created") in events
    with SessionLocal() as db:
        link_ids = [link["id"] for link in body["links"]]
        logged = db.scalars(select(AuditEvent.entity_id).where(AuditEvent.entity_id.in_(link_ids), AuditEvent.action == "created"))
        assert set(logged) == set(link_ids)


def test_one_refused_link_stores_nothing_and_says_which_and_why(world):
    project = world.project()
    pain = world.pain_point(project)
    link_type = world.link_type("Answers", "Answered by")
    before = _counts(project)
    good = _link(link_type, (PAIN, pain))
    for bad, status, reason in (
        (_link(link_type, (PAIN, uuid.uuid4())), 422, "Linked record not found."),
        (good, 409, "already linked this way"),
        (_link(uuid.uuid4(), (PAIN, pain)), 400, ""),
    ):
        refused = _create(world, project, _fields(project), [good, bad])
        assert refused.status_code == status, refused.text
        assert refused.json()["detail"].startswith("Nothing was created. Link 2 of 2: ") and reason in refused.json()["detail"]
        assert _counts(project) == before

    made = _create(world, project, _fields(project), [good])
    assert made.status_code == 201, made.text
    assert _counts(project) == (before[0] + 1, before[1] + 1)


def test_a_refused_create_answers_as_the_types_own_route_does(world):
    project = world.project()
    body = {"name": "No component"}
    own = world.client.post(f"/api/v1/projects/{project['id']}/requirements", json=body, headers=auth_headers(world.token))
    refused = _create(world, project, body, [])
    assert (refused.status_code, refused.json()) == (own.status_code, own.json()) and own.status_code == 422
    assert _create(world, project, {}, [], record_type="no_such_type").status_code == 404
    assert _create(world, project, {}, [], record_type="stage_phase").status_code == 404


def test_a_record_of_another_organisation_is_reported_as_not_found(world, client, admin_token):
    other = World(client, admin_token, "Create Links Other Org", context_strategy=True)
    foreign_project = other.project()
    foreign = other.pain_point(foreign_project)
    project = world.project()
    link_type = world.link_type("Answers", "Answered by")
    before = _counts(project)
    for extra in ({}, {"other_project_id": foreign_project["id"]}):
        refused = _create(world, project, _fields(project), [_link(link_type, (PAIN, foreign), **extra)])
        assert refused.status_code == 422 and "not found" in refused.json()["detail"], refused.text
    foreign_type = other.link_type("Foreign", "Foreign back")
    own = world.pain_point(project)
    assert _create(world, project, _fields(project), [_link(foreign_type, (PAIN, own))]).status_code == 400
    assert _counts(project) == before


def test_a_link_into_a_parent_project_is_stored_in_the_same_request(world):
    parent = world.project("Programme")
    child = world.project("Subsystem", parent=parent)
    above = world.requirement(parent, "Above")
    link_type = world.link_type("Derives", "Derived by", nesting_scope="ancestor_either_way")
    made = _create(world, child, _fields(child), [_link(link_type, (REQ, above), other_project_id=parent["id"])])
    assert made.status_code == 201, made.text
    assert made.json()["links"][0]["other"]["project_id"] == parent["id"]


def test_the_caller_needs_the_create_right_and_the_link_right(world):
    project = world.project()
    pain = world.pain_point(project)
    link_type = world.link_type("Answers", "Answered by")
    email = f"viewer_{uuid.uuid4().hex[:8]}@example.com"
    user_id = create_org_user(world.client, world.token, world.org["id"], email)
    token = login(world.client, email, "Password123!")
    before = _counts(project)
    assert _create(world, project, _fields(project), [], token=token).status_code == 403
    role = world.client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"},
        headers=auth_headers(world.token),
    )
    assert role.status_code == 204, role.text
    assert _create(world, project, _fields(project), [_link(link_type, (PAIN, pain))], token=token).status_code == 403

    context = f"/api/v1/projects/{project['id']}/modules/context_strategy"
    opened = world.client.put(
        f"{context}/pain-point-settings", json={"submission_policy": "members"}, headers=auth_headers(world.token),
    )
    assert opened.status_code == 200, opened.text
    pain_type = world.client.get(
        f"{context}/pain-point-types", headers=auth_headers(world.token),
    ).json()[0]["id"]
    raised = _create(
        world, project, {"title": "Raised", "pain_point_type_id": pain_type}, [_link(link_type, (REQ, world.requirement(project)))],
        record_type=PAIN, token=token,
    )
    assert raised.status_code == 403 and raised.json()["detail"].startswith("Nothing was created. Link 1 of 1: "), raised.text
    assert _counts(project)[1] == before[1]


def test_work_that_waits_for_the_commit_runs_once_and_not_for_a_refused_create(world):
    ran: list[str] = []
    with SessionLocal() as db:
        with hold_commits(db):
            after_commit.defer(db, ran.append, "kept")
            db.commit()
            assert ran == []
        db.commit()
        assert ran == ["kept"]
        with hold_commits(db):
            db.scalar(select(func.count()).select_from(ArtefactLink))
            after_commit.defer(db, ran.append, "dropped")
            db.commit()
        db.rollback()
        db.commit()
    assert ran == ["kept"]


def test_the_statements_stay_under_the_ceiling_with_and_without_links(world):
    project = world.project()
    link_type = world.link_type("Answers", "Answered by")
    pains = [world.pain_point(project, f"Pain {n}") for n in range(5)]
    _create(world, project, _fields(project), [_link(link_type, (PAIN, pains[0]))])

    def count(links: int) -> int:
        with _RequestStatements() as statements:
            made = _create(world, project, _fields(project), [_link(link_type, (PAIN, p)) for p in pains[:links]])
        assert made.status_code == 201, made.text
        return statements.count

    one, five = count(1), count(5)
    assert one <= CREATE_WITH_ONE_LINK, one
    assert five - one <= 4 * PER_LINK, (one, five)


class _RoutedApi(_Api):
    """A probe API whose create of the probed type goes through the create-with-links route."""

    def __init__(self, client, token: str, project_id: str, artefact_type: str, path: str) -> None:
        super().__init__(client, token)
        self._own = path.format(project_id=project_id).removeprefix("/api/v1")
        self._generic = f"/projects/{project_id}/artefacts/{artefact_type}"
        self.routed = 0

    def post(self, path, body=None):
        if path != self._own:
            return super().post(path, body)
        self.routed += 1
        return super().post(self._generic, {"fields": body or {}, "links": []})["record"]


def test_every_type_with_a_create_route_is_created_through_it(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, "Create Every Type Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Every Type")["id"]
    probes = get_scaling_probes()
    unprobed = []
    for artefact_type, path in create_routes().items():
        if artefact_type not in probes:
            unprobed.append(artefact_type)
            continue
        api = _RoutedApi(client, token, project_id, artefact_type, path)
        record_id = probes[artefact_type].create(api, project_id, 0, 1)[0]
        if not api.routed:
            unprobed.append(artefact_type)
            continue
        listed = client.get(
            f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/link-graph", headers=auth_headers(token),
        )
        assert listed.status_code in (200, 404), f"{artefact_type}: {listed.text}"
    assert unprobed == [], unprobed
    assert len(create_routes()) >= 18
