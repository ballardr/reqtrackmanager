"""
Tests for the generic approval and comment notices on Decisions (`services.record_notices`), through the real endpoints.

Covers who is told when a Decision awaits approval (holders of the approval right who may open it, never the actor or
a member without the right), who is told of the decision (its author and owner), and the comment notice (owner and
subscribers, never the commenter).
"""

from __future__ import annotations

from app.modules.decisions.tests.test_decisions_api import (
    _add_plain_member,
    _advance_to_under_review,
    _base,
    _create_decision,
    _first_decision_type_id,
    _grant_project_module_role,
    _setup,
)
from tests.conftest import auth_headers

APPROVAL = "record_approval_requested"
DECIDED = "record_decided"


def _inbox(client, token, notification_type: str) -> list[dict]:
    resp = client.get("/api/v1/notifications", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return [n for n in resp.json() if n["type"] == notification_type]


def _world(client, admin_token, name: str):
    """An organisation and project with an author, an approver (holds `decision_approver`) and a bystander."""
    org, project, admin = _setup(client, admin_token, name)
    decision_type_id = _first_decision_type_id(client, admin, project["id"])
    stem = name.lower().replace(" ", "-")

    def member(role: str) -> tuple[str, str]:
        return _add_plain_member(client, admin, org["id"], project["id"], f"{stem}-{role}@example.com")

    author_id, author = member("author")
    approver_id, approver = member("approver")
    _bystander_id, bystander = member("bystander")
    _grant_project_module_role(client, admin, project["id"], approver_id, "decision_approver")
    return org, project, decision_type_id, admin, (author_id, author), (approver_id, approver), bystander


def test_submitting_for_review_tells_the_approvers_only(client, admin_token):
    _org, project, type_id, admin, (_aid, author), (_pid, approver), bystander = _world(client, admin_token, "Decision notices one")
    decision = _create_decision(client, author, project["id"], type_id)
    _advance_to_under_review(client, author, project["id"], decision["id"])

    told = _inbox(client, approver, APPROVAL)
    assert len(told) == 1
    assert told[0]["entity_type"] == "decision" and told[0]["entity_id"] == decision["id"]
    assert told[0]["project_id"] == project["id"]
    assert told[0]["title"].startswith("Approval requested: ")
    assert decision["unique_code"] in told[0]["title"]
    assert told[0]["target_kinds"] == ["record"]
    assert _inbox(client, admin, APPROVAL), "a project manager may approve and is told"
    assert _inbox(client, bystander, APPROVAL) == []
    assert _inbox(client, author, APPROVAL) == [], "the person who made the move is never told"


def test_a_proposal_alone_asks_nobody_while_the_review_step_is_on(client, admin_token):
    _org, project, type_id, _admin, (_aid, author), (_pid, approver), _bystander = _world(client, admin_token, "Decision notices two")
    decision = _create_decision(client, author, project["id"], type_id)
    resp = client.post(f"{_base(project['id'])}/{decision['id']}/propose", headers=auth_headers(author))
    assert resp.status_code == 200, resp.text
    assert _inbox(client, approver, APPROVAL) == []


def test_approval_and_rejection_tell_the_author_and_owner(client, admin_token):
    _org, project, type_id, admin, (_aid, author), (_pid, approver), _bystander = _world(client, admin_token, "Decision notices three")
    approved = _create_decision(client, author, project["id"], type_id)
    _advance_to_under_review(client, author, project["id"], approved["id"])
    resp = client.post(f"{_base(project['id'])}/{approved['id']}/approve", json={"comment": "Agreed"}, headers=auth_headers(approver))
    assert resp.status_code == 200, resp.text
    refused = _create_decision(client, author, project["id"], type_id, title="Use MySQL instead")
    _advance_to_under_review(client, author, project["id"], refused["id"])
    resp = client.post(f"{_base(project['id'])}/{refused['id']}/reject", json={"comment": "Not supported"}, headers=auth_headers(approver))
    assert resp.status_code == 200, resp.text

    titles = sorted(n["title"] for n in _inbox(client, author, DECIDED))
    assert len(titles) == 2
    assert titles[0].startswith("Approved: ") and approved["unique_code"] in titles[0]
    assert titles[1].startswith("Rejected: ") and refused["unique_code"] in titles[1]
    assert _inbox(client, approver, DECIDED) == [], "the approver made the move and is not told"


def test_a_comment_tells_the_owner_and_subscribers_but_not_the_author_of_it(client, admin_token):
    _org, project, type_id, admin, (_aid, author), (_pid, approver), bystander = _world(client, admin_token, "Decision notices four")
    decision = _create_decision(client, author, project["id"], type_id)
    url = f"{_base(project['id'])}/{decision['id']}/comments"
    assert client.post(url, json={"body": "Needs a cost estimate"}, headers=auth_headers(approver)).status_code == 201
    assert client.post(url, json={"body": "Added one"}, headers=auth_headers(author)).status_code == 201

    to_author = _inbox(client, author, "comment_added")
    assert [n["body"] for n in to_author] == ["Needs a cost estimate"]
    assert to_author[0]["title"].startswith("New comment on ")
    to_approver = _inbox(client, approver, "comment_added")
    assert [n["body"] for n in to_approver] == ["Added one"], "a first comment subscribes its author to the replies"
    assert _inbox(client, bystander, "comment_added") == []


def test_a_decision_has_subscribers_and_the_first_comment_subscribes_its_author(client, admin_token):
    _org, project, type_id, admin, (_aid, author), (_pid, approver), bystander = _world(client, admin_token, "Decision notices five")
    decision = _create_decision(client, author, project["id"], type_id)
    root = f"/api/v1/projects/{project['id']}/artefacts/decision/{decision['id']}"
    comments = f"{_base(project['id'])}/{decision['id']}/comments"
    assert client.get(f"{root}/subscription", headers=auth_headers(approver)).json()["subscribed"] is False

    assert client.post(comments, json={"body": "A question"}, headers=auth_headers(approver)).status_code == 201
    assert client.get(f"{root}/subscription", headers=auth_headers(approver)).json()["subscribed"] is True
    assert client.put(f"{root}/subscription", headers=auth_headers(bystander)).status_code == 204
    assert {w["type"] for w in client.get(f"{root}/watchers", headers=auth_headers(admin)).json()} == {"user"}
    assert len(client.get(f"{root}/watchers", headers=auth_headers(admin)).json()) == 2

    assert client.post(comments, json={"body": "An answer"}, headers=auth_headers(author)).status_code == 201
    assert [n["body"] for n in _inbox(client, bystander, "comment_added")] == ["An answer"]
    assert [n["body"] for n in _inbox(client, approver, "comment_added")] == ["An answer"]
    assert client.delete(f"{root}/subscription", headers=auth_headers(bystander)).status_code == 204
