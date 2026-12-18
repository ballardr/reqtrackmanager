"""
Tests for the generic record subscriptions (`routers.record_subscriptions`, `services.engagement`) and the comment
notice they feed (`services.record_notices`), on core records (a requirement and a change request); a module type is
tested in its own module's tests.

Covers: the subscription state, subscribe and unsubscribe, the watchers routes and their rights, a record that cannot
be opened being a 404, a first comment subscribing its author (a later one never re-subscribing after an unsubscribe),
the notice reaching users and the members of watching groups but never the author, never twice, and never a person
who cannot open the record; and the cleanup when a person loses access.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.database import SessionLocal
from app.models.engagement import Subscription
from app.models.notification import Notification
from tests.conftest import (
    auth_headers,
    create_component_and_category,
    create_org_group,
    create_org_user,
    create_project,
    login,
)


def _world(client, admin_token, org_id):
    """A project with a requirement and two members (`ann`, `bob`) who can open it; returns tokens and addresses."""
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Watched record", "component_id": component_id, "category_id": category_id},
        headers=auth_headers(admin_token),
    ).json()
    people = {}
    for name in ("ann", "bob"):
        user_id = create_org_user(client, admin_token, org_id, f"{name}-sub@example.com")
        client.post(
            f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"},
            headers=auth_headers(admin_token),
        )
        people[name] = (user_id, login(client, f"{name}-sub@example.com", "Password123!"))
    root = f"/api/v1/projects/{project['id']}/artefacts/requirement/{requirement['id']}"
    return project, requirement, people, root


def _told(client, token, record_id: str) -> list[dict]:
    listed = client.get("/api/v1/notifications", headers=auth_headers(token)).json()
    return [n for n in listed if n["type"] == "comment_added" and n["entity_id"] == record_id]


def test_subscribe_and_unsubscribe_follow_the_state(client, admin_token, org_id):
    _project, _requirement, people, root = _world(client, admin_token, org_id)
    token = people["ann"][1]
    state = client.get(f"{root}/subscription", headers=auth_headers(token))
    assert state.status_code == 200, state.text
    assert state.json()["subscribed"] is False and state.json()["can_manage_watchers"] is False
    assert state.json()["organization_id"] == org_id
    assert client.put(f"{root}/subscription", headers=auth_headers(token)).status_code == 204
    assert client.put(f"{root}/subscription", headers=auth_headers(token)).status_code == 204, "idempotent"
    assert client.get(f"{root}/subscription", headers=auth_headers(token)).json()["subscribed"] is True
    watchers = client.get(f"{root}/watchers", headers=auth_headers(token)).json()
    assert [w["id"] for w in watchers] == [people["ann"][0]]
    assert client.delete(f"{root}/subscription", headers=auth_headers(token)).status_code == 204
    assert client.get(f"{root}/subscription", headers=auth_headers(token)).json()["subscribed"] is False


def test_the_requirement_route_and_the_generic_route_share_one_subscription(client, admin_token, org_id):
    project, requirement, people, root = _world(client, admin_token, org_id)
    token = people["ann"][1]
    legacy = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/subscription"
    assert client.put(legacy, headers=auth_headers(token)).status_code == 204
    assert client.get(f"{root}/subscription", headers=auth_headers(token)).json()["subscribed"] is True
    assert client.delete(f"{root}/subscription", headers=auth_headers(token)).status_code == 204
    record = client.get(f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}", headers=auth_headers(token))
    assert record.json()["is_subscribed"] is False


def test_a_record_the_caller_cannot_open_is_a_404(client, admin_token, org_id):
    project, _requirement, people, root = _world(client, admin_token, org_id)
    token = people["ann"][1]
    base = f"/api/v1/projects/{project['id']}/artefacts"
    for path in (f"{base}/requirement/{uuid.uuid4()}", f"{base}/no_such_type/{uuid.uuid4()}"):
        assert client.get(f"{path}/subscription", headers=auth_headers(token)).status_code == 404
        assert client.put(f"{path}/subscription", headers=auth_headers(token)).status_code == 404
        assert client.get(f"{path}/watchers", headers=auth_headers(token)).status_code == 404
    other = create_project(client, admin_token, org_id)
    other_component, other_category = create_component_and_category(client, admin_token, other["id"])
    elsewhere = client.post(
        f"/api/v1/projects/{other['id']}/requirements",
        json={"name": "Elsewhere", "component_id": other_component, "category_id": other_category},
        headers=auth_headers(admin_token),
    ).json()
    through_this_project = f"{base}/requirement/{elsewhere['id']}/subscription"
    assert client.put(through_this_project, headers=auth_headers(token)).status_code == 404


def test_only_a_project_manager_adds_or_removes_a_watcher(client, admin_token, org_id):
    _project, _requirement, people, root = _world(client, admin_token, org_id)
    ann_id, ann = people["ann"]
    body = {"principal": {"type": "user", "id": people["bob"][0]}}
    assert client.post(f"{root}/watchers", json=body, headers=auth_headers(ann)).status_code == 403
    added = client.post(f"{root}/watchers", json=body, headers=auth_headers(admin_token))
    assert added.status_code == 201, added.text
    assert [w["id"] for w in added.json()] == [people["bob"][0]]
    assert client.get(f"{root}/subscription", headers=auth_headers(admin_token)).json()["can_manage_watchers"] is True
    assert client.delete(f"{root}/watchers/user/{people['bob'][0]}", headers=auth_headers(ann)).status_code == 403
    removed = client.delete(f"{root}/watchers/user/{people['bob'][0]}", headers=auth_headers(admin_token))
    assert removed.status_code == 200 and removed.json() == []


def test_a_first_comment_subscribes_and_a_later_one_never_does_after_an_unsubscribe(client, admin_token, org_id):
    project, requirement, people, root = _world(client, admin_token, org_id)
    ann = people["ann"][1]
    comments = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    assert client.post(comments, json={"body": "First"}, headers=auth_headers(ann)).status_code == 201
    assert client.get(f"{root}/subscription", headers=auth_headers(ann)).json()["subscribed"] is True
    assert client.delete(f"{root}/subscription", headers=auth_headers(ann)).status_code == 204
    assert client.post(comments, json={"body": "Second"}, headers=auth_headers(ann)).status_code == 201
    assert client.get(f"{root}/subscription", headers=auth_headers(ann)).json()["subscribed"] is False


def test_a_comment_tells_subscribers_once_and_never_its_author_or_a_non_subscriber(client, admin_token, org_id):
    project, requirement, people, root = _world(client, admin_token, org_id)
    ann, bob = people["ann"][1], people["bob"][1]
    comments = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    assert client.put(f"{root}/subscription", headers=auth_headers(ann)).status_code == 204
    assert client.post(comments, json={"body": "Hello"}, headers=auth_headers(bob)).status_code == 201

    told = _told(client, ann, requirement["id"])
    assert [n["body"] for n in told] == ["Hello"]
    assert told[0]["title"].startswith("New comment on ")
    assert _told(client, bob, requirement["id"]) == [], "the author is never told"
    assert client.post(comments, json={"body": "Again"}, headers=auth_headers(admin_token)).status_code == 201
    assert sorted(n["body"] for n in _told(client, ann, requirement["id"])) == ["Again", "Hello"]
    assert len(_told(client, bob, requirement["id"])) == 1, "the first comment subscribed bob to the next one"


def test_a_watching_group_tells_its_project_members_only(client, admin_token, org_id):
    project, requirement, people, root = _world(client, admin_token, org_id)
    outsider_id = create_org_user(client, admin_token, org_id, "outsider-sub@example.com")
    outsider = login(client, "outsider-sub@example.com", "Password123!")
    group_id = create_org_group(client, admin_token, org_id, "Watching group", users=[people["ann"][0], outsider_id])
    body = {"principal": {"type": "org_group", "id": group_id}}
    assert client.post(f"{root}/watchers", json=body, headers=auth_headers(admin_token)).status_code == 201
    comments = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    assert client.post(comments, json={"body": "To the group"}, headers=auth_headers(admin_token)).status_code == 201
    assert [n["body"] for n in _told(client, people["ann"][1], requirement["id"])] == ["To the group"]
    assert _told(client, outsider, requirement["id"]) == [], "a group member with no role on the project is not told"


def test_losing_access_removes_the_subscription_and_the_notice_stops(client, admin_token, org_id):
    project, requirement, people, root = _world(client, admin_token, org_id)
    ann_id, ann = people["ann"]
    assert client.put(f"{root}/subscription", headers=auth_headers(ann)).status_code == 204
    removed = client.delete(f"/api/v1/projects/{project['id']}/roles/{ann_id}/member", headers=auth_headers(admin_token))
    assert removed.status_code == 204, removed.text
    with SessionLocal() as db:
        assert db.scalars(select(Subscription).where(Subscription.subscriber_id == uuid.UUID(ann_id))).all() == []
    comments = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}/comments"
    assert client.post(comments, json={"body": "After"}, headers=auth_headers(admin_token)).status_code == 201
    with SessionLocal() as db:
        told = db.scalars(select(Notification).where(Notification.user_id == uuid.UUID(ann_id), Notification.type == "comment_added")).all()
    assert told == []


def test_a_subscription_records_the_owner_of_its_record(client, admin_token, org_id):
    project, _requirement, people, root = _world(client, admin_token, org_id)
    assert client.put(f"{root}/subscription", headers=auth_headers(people["ann"][1])).status_code == 204
    with SessionLocal() as db:
        row = db.scalars(select(Subscription).where(Subscription.subscriber_id == uuid.UUID(people["ann"][0]))).one()
    assert str(row.project_id) == project["id"] and row.organization_id is None and row.entity_type == "requirement"
