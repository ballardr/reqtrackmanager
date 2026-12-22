"""
Tests for the generic notices every record type gets (`services.record_notices`): the reading of a state move, the
registry guarantee that every gated lifecycle is covered, deferral until the commit, and the comment notice on a core
record (owners and subscribers, no duplicate for a subscriber, a person who may no longer open the record).

Per-module behaviour (a Decision's approvers, an organisation-owned Strategy) is tested in the module's own tests.
"""

from __future__ import annotations

import uuid

from app.models.notification import Notification
from app.modules.registry import LifecycleDefinition, get_lifecycles
from app.services.record_notices import (
    APPROVED,
    REFUSED,
    REQUESTED,
    classify_move,
    queue_move_notice,
    requests_on_creation,
)
from tests.conftest import auth_headers, create_component_and_category, create_org_user, create_project, login

_PATH = ("draft", "proposed", "review", "approved", "active")
_DEFINITION = LifecycleDefinition(
    label="Sample", path=_PATH,
    transitions={
        "draft": frozenset({"proposed"}), "proposed": frozenset({"review", "refused"}),
        "review": frozenset({"approved", "refused", "draft"}), "approved": frozenset({"active"}),
        "active": frozenset(), "refused": frozenset(),
    },
    labels={s: s.title() for s in (*_PATH, "refused")}, optional=("proposed", "review"), gated=("approved",),
    refusal_states=("refused",),
)


def test_a_move_to_the_step_before_the_gated_state_asks_for_approval():
    assert classify_move(_DEFINITION, frozenset(), "proposed", "review") == (REQUESTED, "approved")
    assert classify_move(_DEFINITION, frozenset(), "draft", "proposed") is None


def test_turning_a_step_off_moves_the_request_to_the_step_before_it():
    assert classify_move(_DEFINITION, frozenset({"review"}), "draft", "proposed") == (REQUESTED, "approved")
    assert classify_move(_DEFINITION, frozenset({"review", "proposed"}), "draft", "approved") == (APPROVED, "approved")
    two = LifecycleDefinition(
        label="Two", path=("draft", "proposed", "approved"),
        transitions={"draft": frozenset({"proposed"}), "proposed": frozenset({"approved"}), "approved": frozenset()},
        labels={"draft": "Draft", "proposed": "Proposed", "approved": "Approved"}, optional=("proposed",), gated=("approved",),
    )
    assert classify_move(two, frozenset(), "draft", "proposed") == (REQUESTED, "approved")


def test_approval_and_refusal_are_decisions_and_other_moves_are_not():
    assert classify_move(_DEFINITION, frozenset(), "review", "approved") == (APPROVED, "approved")
    assert classify_move(_DEFINITION, frozenset(), "review", "refused") == (REFUSED, "refused")
    assert classify_move(_DEFINITION, frozenset(), "review", "draft") is None
    assert classify_move(_DEFINITION, frozenset(), "approved", "active") is None


def test_every_gated_type_is_covered_or_says_why_it_sends_its_own():
    """A type with an approval gate on its path gets a request at the step before it, or names why it notifies itself."""
    uncovered: list[str] = []
    for artefact_type, (_module, definition) in get_lifecycles().items():
        gated = [g for g in definition.gated if g in definition.path]
        if not gated:
            continue
        if definition.notifies_itself:
            continue
        for state in gated:
            index = definition.path.index(state)
            if index == 1 and requests_on_creation(definition):
                continue
            if index < 2:
                uncovered.append(f"{artefact_type}: {state} follows the first state, so no move into a step before it exists")
                continue
            previous, before = definition.path[index - 1], definition.path[index - 2]
            if classify_move(definition, frozenset(), before, previous) != (REQUESTED, state):
                uncovered.append(f"{artefact_type}: no request when entering {previous}")
            if definition.entry_guard is None:
                uncovered.append(f"{artefact_type}: no entry_guard to find the approvers")
    assert uncovered == []


def test_a_type_that_sends_its_own_notices_is_gated_and_gives_a_reason():
    for artefact_type, (_module, definition) in get_lifecycles().items():
        if definition.notifies_itself:
            assert definition.gated, f"{artefact_type} has no approval gate to notify about"


def test_organisation_owned_types_with_an_entry_guard_can_name_their_approvers():
    for artefact_type, (_module, definition) in get_lifecycles().items():
        if definition.organization_entry_guard is not None:
            assert definition.record_model is not None, artefact_type
            assert hasattr(definition.record_model, "organization_id"), artefact_type


def test_a_move_notice_waits_for_the_commit_and_writes_nothing_itself(client):
    from app.database import SessionLocal

    with SessionLocal() as db:
        db.connection()
        queue_move_notice(
            db, project_id=uuid.uuid4(), artefact_type="decision", record_id=uuid.uuid4(), definition=_DEFINITION,
            disabled=frozenset(), current="proposed", target="review",
        )
        pending = db.info["after_commit_work"]
        assert len(pending) == 1 and pending[0][0].__name__ == "send_move_notice"
        assert not db.new
        db.rollback()
        assert "after_commit_work" not in db.info


def _requirement(client, token, project_id, component_id, category_id) -> dict:
    return client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": "Notice target", "component_id": component_id, "category_id": category_id},
        headers=auth_headers(token),
    ).json()


def _comment_notices(client, token, requirement_id: str) -> list[dict]:
    listed = client.get("/api/v1/notifications", headers=auth_headers(token)).json()
    return [n for n in listed if n["type"] == "comment_added" and n["entity_id"] == requirement_id]


def test_a_comment_tells_the_owner_and_subscribers_once(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    requirement = _requirement(client, admin_token, project["id"], component_id, category_id)
    base = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}"

    person = create_org_user(client, admin_token, org_id, "noticed@example.com")
    follower = create_org_user(client, admin_token, org_id, "follower@example.com")
    for user in (person, follower):
        client.post(f"/api/v1/projects/{project['id']}/roles", json={"user_id": user, "role": "member"}, headers=auth_headers(admin_token))
    person_token = login(client, "noticed@example.com", "Password123!")
    follower_token = login(client, "follower@example.com", "Password123!")
    assert client.put(f"{base}/subscription", headers=auth_headers(follower_token)).status_code == 204

    assert client.post(f"{base}/comments", json={"body": "First"}, headers=auth_headers(person_token)).status_code == 201
    assert client.post(f"{base}/comments", json={"body": "Second"}, headers=auth_headers(admin_token)).status_code == 201

    owner_told = _comment_notices(client, admin_token, requirement["id"])
    assert [n["body"] for n in owner_told] == ["First"]
    person_told = _comment_notices(client, person_token, requirement["id"])
    assert [n["body"] for n in person_told] == ["Second"], "a first comment subscribes its author to the replies"
    assert len(_comment_notices(client, follower_token, requirement["id"])) == 2, "one notice per comment, not two"
    assert all(n["title"].startswith("New comment on ") for n in _comment_notices(client, follower_token, requirement["id"]))


def test_a_person_who_can_no_longer_open_the_record_is_not_told(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    requirement = _requirement(client, admin_token, project["id"], component_id, category_id)
    base = f"/api/v1/projects/{project['id']}/requirements/{requirement['id']}"
    user_id = create_org_user(client, admin_token, org_id, "leaver@example.com")
    client.post(f"/api/v1/projects/{project['id']}/roles", json={"user_id": user_id, "role": "member"}, headers=auth_headers(admin_token))
    leaver_token = login(client, "leaver@example.com", "Password123!")
    assert client.post(f"{base}/comments", json={"body": "Before leaving"}, headers=auth_headers(leaver_token)).status_code == 201

    removed = client.delete(f"/api/v1/projects/{project['id']}/roles/{user_id}/member", headers=auth_headers(admin_token))
    assert removed.status_code == 204, removed.text
    assert client.post(f"{base}/comments", json={"body": "After"}, headers=auth_headers(admin_token)).status_code == 201

    from sqlalchemy import select

    from app.database import SessionLocal

    with SessionLocal() as db:
        told = db.scalars(select(Notification).where(Notification.user_id == uuid.UUID(user_id), Notification.type == "comment_added")).all()
    assert told == []
