"""Tests for review dates on Strategies, Future States and Guiding Principles (`services.record_reviews`).

Covers setting and clearing the date on a project record, an organisation-owned Strategy through the organisation route,
the CSV column of each type, the reminder to the reviewer, and the reviewer cleared when its group is deleted.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.database import SessionLocal
from app.modules.context_strategy.tests.test_context_strategy_api import (
    _add_plain_member,
    _create_org_strategy,
    _create_project_strategy,
    _setup,
)
from app.modules.context_strategy.tests.test_context_strategy_future_state_api import (
    _create_project_future_state,
)
from app.modules.context_strategy.tests.test_context_strategy_guiding_principle_api import (
    _create_project_guiding_principle,
)
from app.services import review_engine
from tests.conftest import auth_headers, create_org_group

TODAY = datetime.now(UTC).date()

CREATORS = {
    "strategy": _create_project_strategy,
    "future_state": _create_project_future_state,
    "guiding_principle": _create_project_guiding_principle,
}


def _project_url(project_id: str, artefact_type: str, record_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/review{tail}"


def _org_url(org_id: str, artefact_type: str, record_id: str, tail: str = "") -> str:
    return f"/api/v1/orgs/{org_id}/artefacts/{artefact_type}/{record_id}/review{tail}"


@pytest.mark.parametrize("artefact_type", sorted(CREATORS))
def test_a_manager_sets_reads_and_clears_the_review_date(client, admin_token, artefact_type):
    _org, project, admin = _setup(client, admin_token, f"Review {artefact_type} Co")
    record = CREATORS[artefact_type](client, admin, project["id"])
    url = _project_url(project["id"], artefact_type, record["id"])
    assert client.get(url, headers=auth_headers(admin)).json()["review_date"] is None
    due = (TODAY + timedelta(days=30)).isoformat()
    put = client.put(url, json={"review_date": due}, headers=auth_headers(admin))
    assert put.status_code == 200, put.text
    assert client.get(url, headers=auth_headers(admin)).json()["review_date"] == due
    cleared = client.put(url, json={"review_date": None}, headers=auth_headers(admin))
    assert cleared.status_code == 200, cleared.text
    assert client.get(url, headers=auth_headers(admin)).json()["review_date"] is None


@pytest.mark.parametrize("artefact_type", sorted(CREATORS))
def test_the_csv_carries_the_review_date_of_each_type(client, admin_token, artefact_type):
    _org, project, admin = _setup(client, admin_token, f"Review csv {artefact_type} Co")
    record = CREATORS[artefact_type](client, admin, project["id"])
    due = (TODAY + timedelta(days=21)).isoformat()
    client.put(_project_url(project["id"], artefact_type, record["id"]), json={"review_date": due}, headers=auth_headers(admin))
    exported = client.get(
        f"/api/v1/projects/{project['id']}/records/{artefact_type}/export", params={"format": "csv"}, headers=auth_headers(admin),
    )
    assert exported.status_code == 200, exported.text
    header, row = exported.text.splitlines()[:2]
    assert "review_date" in header.split(",")
    assert due in row


def test_an_organisation_owned_strategy_has_its_review_through_the_organisation_route(client, admin_token):
    org, _project, admin = _setup(client, admin_token, "Review org strategy Co")
    strategy = _create_org_strategy(client, admin, org["id"])
    url = _org_url(org["id"], "strategy", strategy["id"])
    due = (TODAY + timedelta(days=14)).isoformat()
    put = client.put(url, json={"review_date": due}, headers=auth_headers(admin))
    assert put.status_code == 200, put.text
    read = client.get(url, headers=auth_headers(admin)).json()
    assert read["review_date"] == due and read["can_edit"] is True
    # The record is the organisation's, so the project route does not reach it.
    other = client.get(_project_url(str(uuid.uuid4()), "strategy", strategy["id"]), headers=auth_headers(admin))
    assert other.status_code in (403, 404)


def test_the_reviewer_of_a_future_state_is_reminded_once(client, admin_token):
    org, project, admin = _setup(client, admin_token, "Review reminder fs Co")
    future_state = _create_project_future_state(client, admin, project["id"])
    reviewer_id, reviewer = _add_plain_member(client, admin, org["id"], project["id"], "fs-reviewer@example.com")
    client.put(
        _project_url(project["id"], "future_state", future_state["id"]),
        json={"review_date": TODAY.isoformat(), "reviewer": {"type": "user", "id": reviewer_id}}, headers=auth_headers(admin),
    )
    with SessionLocal() as db:
        assert review_engine.send_review_reminders(db, TODAY) >= 1
    with SessionLocal() as db:
        assert review_engine.send_review_reminders(db, TODAY) == 0
    inbox = client.get("/api/v1/notifications", headers=auth_headers(reviewer)).json()
    assert [n for n in inbox if n["type"] == "record_review_due"]


def test_deleting_a_reviewer_group_clears_the_reviewer(client, admin_token):
    org, project, admin = _setup(client, admin_token, "Review group Co")
    principle = _create_project_guiding_principle(client, admin, project["id"])
    team = create_org_group(client, admin, org["id"], "Reviewing Team")
    url = _project_url(project["id"], "guiding_principle", principle["id"])
    due = (TODAY + timedelta(days=10)).isoformat()
    client.put(url, json={"review_date": due, "reviewer": {"type": "org_group", "id": team}}, headers=auth_headers(admin))
    group_url = f"/api/v1/orgs/{org['id']}/groups/{team}"
    usage = client.get(f"{group_url}/usage", headers=auth_headers(admin)).json()
    assert [(i["label"], i["count"]) for i in usage["items"]] == [("record reviewers", 1)]
    done = client.delete(group_url, params={"clear_optional": "true"}, headers=auth_headers(admin))
    assert done.status_code == 204, done.text
    read = client.get(url, headers=auth_headers(admin)).json()
    assert read["reviewer"] is None and read["review_date"] == due
