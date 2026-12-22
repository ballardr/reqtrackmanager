"""
Tests for the generic approval and comment notices on organisation-owned Strategies (`services.record_notices`):
the notification carries the organisation (a record with no project), reaches only the people who may approve or
open it, and opens the record at its organisation page.
"""

from __future__ import annotations

import uuid

from app.modules.context_strategy.tests.test_context_strategy_api import (
    _create_org_strategy,
    _grant_org_module_role,
    _org_base,
    _setup,
)
from app.modules.context_strategy.tests.test_context_strategy_pain_point_api import (
    _add_plain_member,
    _create_pain_point,
    _grant_project_module_role,
)
from app.modules.context_strategy.tests.test_context_strategy_pain_point_api import _setup as _setup_project
from tests.conftest import auth_headers, create_org_user, login


def _inbox(client, token, notification_type: str) -> list[dict]:
    resp = client.get("/api/v1/notifications", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return [n for n in resp.json() if n["type"] == notification_type]


def test_an_organisation_strategy_asks_its_approvers_and_tells_its_author(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "CtxStrategy Notice Org Co")
    approver_id = create_org_user(client, admin, org["id"], "notice_org_approver@example.com")
    approver = login(client, "notice_org_approver@example.com", "Password123!")
    _grant_org_module_role(client, admin, org["id"], approver_id, "org_strategy_approver")
    create_org_user(client, admin, org["id"], "notice_org_bystander@example.com")
    bystander = login(client, "notice_org_bystander@example.com", "Password123!")

    strategy = _create_org_strategy(client, admin, org["id"])
    base = f"{_org_base(org['id'])}/strategies/{strategy['id']}"
    assert client.post(f"{base}/submit-for-review", headers=auth_headers(admin)).status_code == 200

    asked = _inbox(client, approver, "record_approval_requested")
    assert len(asked) == 1
    assert asked[0]["project_id"] is None and asked[0]["organization_id"] == org["id"]
    assert asked[0]["entity_type"] == "strategy" and asked[0]["entity_id"] == strategy["id"]
    assert asked[0]["title"].startswith("Approval requested: ") and "STR-" in asked[0]["title"]
    assert _inbox(client, bystander, "record_approval_requested") == []
    assert _inbox(client, admin, "record_approval_requested") == [], "the person who made the move is not told"
    detail = client.get(f"/api/v1/notifications/{asked[0]['id']}", headers=auth_headers(approver))
    assert detail.status_code == 200 and detail.json()["subject_available"] is True

    assert client.post(f"{base}/approve", json={}, headers=auth_headers(approver)).status_code == 200
    decided = _inbox(client, admin, "record_decided")
    assert len(decided) == 1 and decided[0]["title"].startswith("Active: ")
    assert decided[0]["organization_id"] == org["id"]


def test_a_comment_on_an_organisation_strategy_subscribes_its_author_who_hears_the_reply(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "CtxStrategy Notice Comment Co")
    member_id = create_org_user(client, admin, org["id"], "notice_org_commenter@example.com")
    _grant_org_module_role(client, admin, org["id"], member_id, "org_strategy_approver")
    commenter = login(client, "notice_org_commenter@example.com", "Password123!")
    strategy = _create_org_strategy(client, admin, org["id"])
    url = f"{_org_base(org['id'])}/strategies/{strategy['id']}/comments"
    state = f"/api/v1/orgs/{org['id']}/artefacts/strategy/{strategy['id']}/subscription"

    assert client.get(state, headers=auth_headers(commenter)).json()["subscribed"] is False
    assert client.post(url, json={"body": "A first remark"}, headers=auth_headers(commenter)).status_code == 201
    assert client.get(state, headers=auth_headers(commenter)).json()["subscribed"] is True
    assert client.post(url, json={"body": "A reply"}, headers=auth_headers(admin)).status_code == 201

    told = _inbox(client, commenter, "comment_added")
    assert [n["body"] for n in told] == ["A reply"]
    assert told[0]["project_id"] is None and told[0]["organization_id"] == org["id"]

    assert client.delete(state, headers=auth_headers(commenter)).status_code == 204
    assert client.get(state, headers=auth_headers(commenter)).json()["subscribed"] is False
    assert client.post(url, json={"body": "Another reply"}, headers=auth_headers(admin)).status_code == 201
    assert len(_inbox(client, commenter, "comment_added")) == 1


def test_only_an_organisation_administrator_changes_the_watchers_of_an_organisation_strategy(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "CtxStrategy Watchers Co")
    member_id = create_org_user(client, admin, org["id"], "watcher_org_member@example.com")
    member = login(client, "watcher_org_member@example.com", "Password123!")
    strategy = _create_org_strategy(client, admin, org["id"])
    root = f"/api/v1/orgs/{org['id']}/artefacts/strategy/{strategy['id']}"
    body = {"principal": {"type": "user", "id": member_id}}

    assert client.post(f"{root}/watchers", json=body, headers=auth_headers(member)).status_code == 403
    added = client.post(f"{root}/watchers", json=body, headers=auth_headers(admin))
    assert added.status_code == 201, added.text
    assert [w["id"] for w in added.json()] == [member_id]
    state = client.get(f"{root}/subscription", headers=auth_headers(member)).json()
    assert state["subscribed"] is True and state["can_manage_watchers"] is False
    assert client.get(f"{root}/subscription", headers=auth_headers(admin)).json()["can_manage_watchers"] is True
    outsider = {"principal": {"type": "user", "id": str(uuid.uuid4())}}
    assert client.post(f"{root}/watchers", json=outsider, headers=auth_headers(admin)).status_code == 400
    assert client.delete(f"{root}/watchers/user/{member_id}", headers=auth_headers(member)).status_code == 403
    removed = client.delete(f"{root}/watchers/user/{member_id}", headers=auth_headers(admin))
    assert removed.status_code == 200 and removed.json() == []


def test_the_organisation_routes_refuse_a_record_the_organisation_does_not_own(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "CtxStrategy Watchers Refuse Co")
    other_org, _other_project, other_admin = _setup(client, admin_token, "CtxStrategy Watchers Other Co")
    strategy = _create_org_strategy(client, admin, org["id"])
    paths = (
        f"/api/v1/orgs/{org['id']}/artefacts/strategy/{uuid.uuid4()}/subscription",
        f"/api/v1/orgs/{org['id']}/artefacts/no_such_type/{strategy['id']}/subscription",
    )
    for path in paths:
        assert client.get(path, headers=auth_headers(admin)).status_code == 404
    assert client.get(
        f"/api/v1/orgs/{other_org['id']}/artefacts/strategy/{strategy['id']}/subscription", headers=auth_headers(other_admin),
    ).status_code == 404, "another organisation's record is not found through this organisation"
    assert client.get(
        f"/api/v1/orgs/{other_org['id']}/artefacts/strategy/{strategy['id']}/subscription", headers=auth_headers(admin),
    ).status_code == 403


def test_a_new_pain_point_asks_its_acceptors_and_not_its_author(client, admin_token):
    org, project, admin = _setup_project(client, admin_token, "CtxPainPoint Notice Co")
    acceptor_id, acceptor = _add_plain_member(client, admin, org["id"], project["id"], "pp_notice_acceptor@example.com")
    _grant_project_module_role(client, admin, project["id"], acceptor_id, "pain_point_manager")
    _, bystander = _add_plain_member(client, admin, org["id"], project["id"], "pp_notice_bystander@example.com")

    pain_point = _create_pain_point(client, admin, project["id"])

    asked = _inbox(client, acceptor, "record_approval_requested")
    assert [(n["entity_type"], n["entity_id"]) for n in asked] == [("pain_point", pain_point["id"])]
    assert "awaits approval" in asked[0]["body"]
    assert _inbox(client, bystander, "record_approval_requested") == []
    assert _inbox(client, admin, "record_approval_requested") == [], "the person who created it is not told"
