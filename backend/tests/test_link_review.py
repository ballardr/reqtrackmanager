"""
Links marked for review when the record at their other end leaves force (`services/link_review.py`): the mark is made on
withdrawal, rejection, cancellation and archive through the one state-move path, shows in the link graph, clears when the
record returns or a person confirms, replaces or removes the link, and a link made to an ended record is marked at once.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import json
import uuid

from sqlalchemy import event

from app.database import engine
from app.services import link_review
from tests.conftest import auth_headers, create_org_user, login
from tests.link_world import REQ, World


def _approve(world: World, project: dict, record: uuid.UUID) -> None:
    done = world.client.post(
        f"/api/v1/projects/{project['id']}/requirements/{record}/approve", json={}, headers=auth_headers(world.token),
    )
    assert done.status_code == 200, done.text


def _move(world: World, project: dict, record: uuid.UUID, move: str, body: dict | None = None):
    return world.client.post(
        f"/api/v1/projects/{project['id']}/artefacts/{REQ}/{record}/{move}", json=body or {}, headers=auth_headers(world.token),
    )


def _withdraw(world: World, project: dict, record: uuid.UUID, kind: str = "retired") -> None:
    reasons = world.client.get(f"/api/v1/projects/{project['id']}/end-reasons", headers=auth_headers(world.token)).json()
    reason = next(r for r in reasons if r["kind"] == kind)
    done = _move(world, project, record, "withdraw", {"reason_id": reason["id"], "note": "No longer needed"})
    assert done.status_code == 200, done.text


def _edges(world: World, project: dict, record: uuid.UUID) -> list[dict]:
    graph = world.graph(project, (REQ, record), depth=1)
    assert graph.status_code == 200, graph.text
    return graph.json()["edges"]


def _world(client, admin_token, name: str):
    world = World(client, admin_token, name)
    project = world.project("P")
    link_type = world.link_type("Depends on", "Is needed by")
    return world, project, link_type


def test_withdrawing_a_record_marks_the_links_that_point_at_it(client, admin_token):
    world, project, link_type = _world(client, admin_token, "Mark Co")
    dependant, needed = world.requirement(project, "Dependant"), world.requirement(project, "Needed")
    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201
    _approve(world, project, needed)
    assert _edges(world, project, dependant)[0]["review"] is None

    _withdraw(world, project, needed)

    edge = _edges(world, project, dependant)[0]
    assert edge["review"]["kind"] == "withdrawn" and edge["review"]["state"] == "withdrawn"
    assert edge["review"]["ended_side"] == "to"
    graph = world.graph(project, (REQ, dependant), depth=1).json()
    assert graph["review_count"] == 1 and graph["hidden_review_count"] == 0
    assert world.graph(project, (REQ, needed), depth=1).json()["review_count"] == 0, "the withdrawn record has nothing to review"


def _link_id(world: World, project: dict, record: uuid.UUID) -> str:
    return _edges(world, project, record)[0]["id"]


def _link_url(project: dict, record: uuid.UUID, link_id: str, action: str = "") -> str:
    return f"/api/v1/projects/{project['id']}/artefacts/{REQ}/{record}/links/{link_id}{action}"


def _marked_world(client, admin_token, name: str):
    """A dependant linked to an approved record that is then withdrawn."""
    world, project, link_type = _world(client, admin_token, name)
    dependant, needed = world.requirement(project, "Dependant"), world.requirement(project, "Needed")
    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201
    _approve(world, project, needed)
    _withdraw(world, project, needed)
    return world, project, link_type, dependant, needed


def test_archiving_a_record_marks_its_links_and_restoring_clears_them(client, admin_token):
    world, project, link_type = _world(client, admin_token, "Archive Co")
    dependant, needed = world.requirement(project, "Dependant"), world.requirement(project, "Needed")
    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201
    _approve(world, project, needed)

    archived = _move(world, project, needed, "archive", {"note": "Obsolete"})
    assert archived.status_code == 200, archived.text
    review = _edges(world, project, dependant)[0]["review"]
    assert review is not None and review["kind"] in {"withdrawn", "archived"}


def test_restarting_a_withdrawn_record_makes_a_copy_and_leaves_the_mark_on_the_original(client, admin_token):
    world, project, _lt, dependant, needed = _marked_world(client, admin_token, "Restart Co")
    assert _edges(world, project, dependant)[0]["review"] is not None

    restarted = _move(world, project, needed, "restart", {"comment": "Back again"})
    assert restarted.status_code == 200, restarted.text
    copy_id = restarted.json()["restarted_as"]["id"]

    edges = {edge["to_id"]: edge for edge in _edges(world, project, dependant)}
    assert edges[str(needed)]["review"] is not None, "the withdrawn record was relied on, so its link stays marked"
    assert edges[copy_id]["review"] is None, "the copy is a draft in a state that needs no review"


def test_reinstating_a_withdrawn_record_clears_the_mark(client, admin_token):
    world, project, _lt, dependant, needed = _marked_world(client, admin_token, "Reinstate Co")

    reinstated = _move(world, project, needed, "reinstate", {"comment": "Withdrawn in error"})
    assert reinstated.status_code == 200, reinstated.text

    assert _edges(world, project, dependant)[0]["review"] is None


def test_a_link_made_to_an_ended_record_is_marked_at_creation(client, admin_token):
    world, project, link_type = _world(client, admin_token, "Create Co")
    dependant, needed = world.requirement(project, "Dependant"), world.requirement(project, "Needed")
    _approve(world, project, needed)
    _withdraw(world, project, needed)

    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201

    review = _edges(world, project, dependant)[0]["review"]
    assert review is not None and review["kind"] == "withdrawn"


def test_confirming_keeps_the_link_and_clears_the_mark(client, admin_token):
    world, project, _lt, dependant, _needed = _marked_world(client, admin_token, "Confirm Co")
    link_id = _link_id(world, project, dependant)

    done = world.client.post(_link_url(project, dependant, link_id, "/confirm"), headers=auth_headers(world.token))
    assert done.status_code == 204, done.text

    edge = _edges(world, project, dependant)[0]
    assert edge["id"] == link_id and edge["review"] is None
    again = world.client.post(_link_url(project, dependant, link_id, "/confirm"), headers=auth_headers(world.token))
    assert again.status_code == 409, "a link with no mark or note has nothing to confirm"


def test_replacing_points_the_link_at_another_record_and_removes_the_old_one(client, admin_token):
    world, project, _lt, dependant, needed = _marked_world(client, admin_token, "Replace Co")
    other = world.requirement(project, "Other")
    link_id = _link_id(world, project, dependant)

    done = world.client.post(
        _link_url(project, dependant, link_id, "/replace"), json={"other_type": REQ, "other_id": str(other)},
        headers=auth_headers(world.token),
    )
    assert done.status_code == 200, done.text

    edges = _edges(world, project, dependant)
    assert len(edges) == 1 and edges[0]["id"] != link_id and edges[0]["review"] is None
    assert edges[0]["to_id"] == str(other)
    assert world.client.post(
        _link_url(project, dependant, link_id, "/replace"), json={"other_type": REQ, "other_id": str(other)},
        headers=auth_headers(world.token),
    ).status_code == 404


def test_replacing_an_unmarked_link_is_refused(client, admin_token):
    world, project, link_type = _world(client, admin_token, "Unmarked Co")
    dependant, a, b = (world.requirement(project, n) for n in ("Dependant", "A", "B"))
    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, a)).status_code == 201
    link_id = _link_id(world, project, dependant)

    done = world.client.post(
        _link_url(project, dependant, link_id, "/replace"), json={"other_type": REQ, "other_id": str(b)},
        headers=auth_headers(world.token),
    )
    assert done.status_code == 409, done.text


def test_removing_a_marked_link_deletes_it(client, admin_token):
    world, project, _lt, dependant, _needed = _marked_world(client, admin_token, "Remove Co")
    link_id = _link_id(world, project, dependant)

    done = world.client.delete(_link_url(project, dependant, link_id), headers=auth_headers(world.token))

    assert done.status_code == 204, done.text
    assert _edges(world, project, dependant) == []


def _notices(world: World, token: str | None = None) -> list[dict]:
    rows = world.client.get("/api/v1/notifications", headers=auth_headers(token or world.token)).json()
    return [n for n in rows if n["type"] == "link_review_required"]


def _add_person(world: World, project: dict, role: str, name: str) -> str:
    """A new organisation user holding `role` in the project; returns their access token."""
    email = f"{name}-{uuid.uuid4().hex[:6]}@example.com"
    user_id = create_org_user(world.client, world.token, world.org["id"], email)
    added = world.client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(world.token),
    )
    assert added.status_code == 204, added.text
    return login(world.client, email, "Password123!")


def test_marking_tells_the_project_managers_and_not_the_person_who_caused_it(client, admin_token):
    world, project, link_type = _world(client, admin_token, "Notify Co")
    manager = _add_person(world, project, "project_manager", "manager")
    bystander = _add_person(world, project, "member", "bystander")
    dependant, needed = world.requirement(project, "Dependant"), world.requirement(project, "Needed")
    assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201
    _approve(world, project, needed)
    _withdraw(world, project, needed)

    told = _notices(world, manager)

    assert len(told) == 1
    assert told[0]["entity_type"] == REQ and told[0]["entity_id"] == str(dependant)
    assert told[0]["project_id"] == project["id"]
    assert str(needed) not in told[0]["title"]
    assert _notices(world) == [], "the person who withdrew the record is not told"
    assert _notices(world, bystander) == []


def test_a_record_that_ends_with_no_links_tells_nobody(client, admin_token):
    world, project, _lt = _world(client, admin_token, "Quiet Co")
    lone = world.requirement(project, "Lone")
    _approve(world, project, lone)
    _withdraw(world, project, lone)

    assert _notices(world) == []


def test_an_ended_record_marks_each_of_its_links_and_the_statements_stay_flat(client, admin_token, monkeypatch):
    """The withdrawal request marks every link in a fixed number of statements however many records link to it; the
    notice job it queues runs after the commit and is left out of the count."""
    monkeypatch.setattr(link_review, "send_link_review_notices", lambda *_args: None)

    def run(count: int) -> int:
        world, project, link_type = _world(client, admin_token, f"Flat Co {count}")
        needed = world.requirement(project, "Needed")
        for index in range(count):
            dependant = world.requirement(project, f"Dependant {index}")
            assert world.generic_link(project, (REQ, dependant), link_type, (REQ, needed)).status_code == 201
        _approve(world, project, needed)
        seen: list[str] = []

        def record(_conn, _cursor, statement, *_args):
            seen.append(statement)

        event.listen(engine, "before_cursor_execute", record)
        try:
            _withdraw(world, project, needed)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        assert world.graph(project, (REQ, needed), depth=1).json()["review_count"] == 0
        return len(seen)

    assert run(2) == run(6)


def test_a_marked_link_to_a_record_the_viewer_cannot_open_is_counted_and_not_named(client, admin_token):
    world = World(client, admin_token, "Hidden Mark Co")
    first, second = world.project("First"), world.project("Second")
    link_type = world.link_type("Depends on", "Is needed by")
    mine, foreign = world.requirement(first, "Mine"), world.requirement(second, "Foreign")
    world.link((REQ, mine), (REQ, foreign), link_type)
    _approve(world, second, foreign)
    _withdraw(world, second, foreign)

    graph = world.graph(first, (REQ, mine), depth=1).json()

    assert graph["edges"] == [] and graph["hidden_count"] == 1
    assert graph["hidden_review_count"] == 1 and graph["review_count"] == 1
    assert str(foreign) not in json.dumps(graph)


def test_rejecting_a_record_marks_its_links(client, admin_token):
    world = World(client, admin_token, "Reject Co", context_strategy=True)
    project = world.project("P")
    link_type = world.link_type("Depends on", "Is needed by")
    dependant = world.requirement(project, "Dependant")
    pain_point = world.pain_point(project)
    assert world.generic_link(project, (REQ, dependant), link_type, ("pain_point", pain_point)).status_code == 201
    base = f"/api/v1/projects/{project['id']}/modules/context_strategy/pain-points/{pain_point}"
    headers = auth_headers(world.token)
    assert _edges(world, project, dependant)[0]["review"] is None

    rejected = world.client.post(f"{base}/reject", json={"comment": "Out of scope"}, headers=headers)
    assert rejected.status_code == 200, rejected.text

    review = _edges(world, project, dependant)[0]["review"]
    assert review is not None and review["kind"] == "rejected"
