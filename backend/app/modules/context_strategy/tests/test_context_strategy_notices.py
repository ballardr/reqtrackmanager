"""
Tests for the generic approval and comment notices on organisation-owned Strategies (`services.record_notices`):
the notification carries the organisation (a record with no project), reaches only the people who may approve or
open it, and opens the record at its organisation page.
"""

from __future__ import annotations

from app.modules.context_strategy.tests.test_context_strategy_api import (
    _create_org_strategy,
    _grant_org_module_role,
    _org_base,
    _setup,
)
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
    for step in ("propose", "submit-for-review"):
        assert client.post(f"{base}/{step}", headers=auth_headers(admin)).status_code == 200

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
    assert len(decided) == 1 and decided[0]["title"].startswith("Approved: ")
    assert decided[0]["organization_id"] == org["id"]


def test_a_comment_on_an_organisation_strategy_tells_the_earlier_commenter(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "CtxStrategy Notice Comment Co")
    member_id = create_org_user(client, admin, org["id"], "notice_org_commenter@example.com")
    _grant_org_module_role(client, admin, org["id"], member_id, "org_strategy_approver")
    commenter = login(client, "notice_org_commenter@example.com", "Password123!")
    strategy = _create_org_strategy(client, admin, org["id"])
    url = f"{_org_base(org['id'])}/strategies/{strategy['id']}/comments"

    assert client.post(url, json={"body": "A first remark"}, headers=auth_headers(commenter)).status_code == 201
    assert client.post(url, json={"body": "A reply"}, headers=auth_headers(admin)).status_code == 201

    told = _inbox(client, commenter, "comment_added")
    assert [n["body"] for n in told] == ["A reply"]
    assert told[0]["project_id"] is None and told[0]["organization_id"] == org["id"]
