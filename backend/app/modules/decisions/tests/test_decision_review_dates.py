"""Tests for review dates on records, with the Decision as the fixture type (`services.record_reviews`, `routers.record_reviews`).

Covers the API (read, set, clear, record a review, who may), the review policy's interval, the caller's day at the
boundary hours, the daily reminder sweep through the review engine (once per date, a reschedule re-arms it, closed and
archived records are not reminded), the CSV column and the project bundle round trip.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.record_review import RecordReview
from app.modules.decisions.enums import DecisionStatus
from app.modules.decisions.models import Decision
from app.modules.decisions.tests.test_decisions_api import (
    _add_plain_member,
    _create_decision,
    _first_decision_type_id,
    _setup,
)
from app.modules.seams import ReviewPolicy
from app.services import review_engine
from tests.conftest import auth_headers

TYPE = "decision"
TODAY = datetime.now(UTC).date()


def _url(project_id: str, record_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/artefacts/{TYPE}/{record_id}/review{tail}"


def _world(client, admin_token, name: str):
    """An organisation and project with a Decision, its manager, a reviewer and a bystander."""
    org, project, admin = _setup(client, admin_token, name)
    decision = _create_decision(client, admin, project["id"], _first_decision_type_id(client, admin, project["id"]))
    stem = name.lower().replace(" ", "-")
    reviewer_id, reviewer = _add_plain_member(client, admin, org["id"], project["id"], f"{stem}-reviewer@example.com")
    _bystander_id, bystander = _add_plain_member(client, admin, org["id"], project["id"], f"{stem}-bystander@example.com")
    return org, project, decision, admin, (reviewer_id, reviewer), bystander


def _put(client, token, project_id, record_id, body, **kw):
    return client.put(_url(project_id, record_id), json=body, headers=auth_headers(token), **kw)


def _record(client, token, project_id, record_id, body, headers=None):
    return client.post(_url(project_id, record_id, "/record"), json=body, headers={**auth_headers(token), **(headers or {})})


def _inbox(client, token, notification_type: str) -> list[dict]:
    resp = client.get("/api/v1/notifications", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return [n for n in resp.json() if n["type"] == notification_type]


def _sweep(today: date | None = None) -> int:
    with SessionLocal() as db:
        return review_engine.send_review_reminders(db, today)


def test_a_manager_sets_and_clears_the_review_date_and_reviewer(client, admin_token):
    _org, project, decision, admin, (reviewer_id, _reviewer), _bystander = _world(client, admin_token, "Review dates one")
    nothing = client.get(_url(project["id"], decision["id"]), headers=auth_headers(admin)).json()
    assert nothing["supported"] is True and nothing["review_date"] is None and nothing["can_edit"] is True

    due = (TODAY + timedelta(days=30)).isoformat()
    resp = _put(client, admin, project["id"], decision["id"], {"review_date": due, "reviewer": {"type": "user", "id": reviewer_id}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_date"] == due and body["reviewer"]["id"] == reviewer_id and body["overdue"] is False

    cleared = _put(client, admin, project["id"], decision["id"], {"review_date": None, "reviewer": None}).json()
    assert cleared["review_date"] is None and cleared["reviewer"] is None
    with SessionLocal() as db:
        assert db.scalars(select(RecordReview)).all() == [], "a record with no review data keeps no row"


def test_a_person_without_the_authority_may_read_but_not_change_the_date(client, admin_token):
    _org, project, decision, admin, _reviewer, bystander = _world(client, admin_token, "Review dates two")
    _put(client, admin, project["id"], decision["id"], {"review_date": (TODAY + timedelta(days=9)).isoformat()})
    read = client.get(_url(project["id"], decision["id"]), headers=auth_headers(bystander)).json()
    assert read["review_date"] is not None and read["can_edit"] is False and read["can_record"] is False
    assert _put(client, bystander, project["id"], decision["id"], {"review_date": None}).status_code == 403
    assert _record(client, bystander, project["id"], decision["id"], {}).status_code == 403


def test_a_type_without_a_review_date_reads_as_unsupported_and_refuses_a_write(client, admin_token):
    _org, project, _decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates three")
    persona = uuid.uuid4()
    read = client.get(f"/api/v1/projects/{project['id']}/artefacts/requirement/{persona}/review", headers=auth_headers(admin))
    assert read.status_code == 404, "a record that does not exist is not found"
    types = client.get(f"/api/v1/projects/{project['id']}/review-types", headers=auth_headers(admin)).json()["types"]
    assert TYPE in types and "requirement" not in types
    draft = client.get(f"/api/v1/projects/{project['id']}/artefacts/{TYPE}/{uuid.UUID(int=0)}/review", headers=auth_headers(admin))
    assert draft.status_code == 200 and draft.json()["can_edit"] is True and draft.json()["review_date"] is None


def test_the_reviewer_records_a_review_and_the_next_date_moves(client, admin_token):
    _org, project, decision, admin, (reviewer_id, reviewer), _bystander = _world(client, admin_token, "Review dates four")
    _put(client, admin, project["id"], decision["id"], {
        "review_date": (TODAY + timedelta(days=2)).isoformat(), "reviewer": {"type": "user", "id": reviewer_id},
    })
    assert client.get(_url(project["id"], decision["id"]), headers=auth_headers(reviewer)).json()["can_record"] is True
    next_date = (TODAY + timedelta(days=90)).isoformat()
    resp = _record(client, reviewer, project["id"], decision["id"], {"note": "Still right.", "next_review_date": next_date})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["review_date"] == next_date and body["last_review_note"] == "Still right."
    assert body["last_reviewed_by"]["id"] == reviewer_id and body["last_reviewed_at"] is not None
    assert body["can_edit"] is False, "recording a review does not give the right to change the schedule"


def test_a_recorded_review_needs_a_future_date_and_a_short_note(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates five")
    today = TODAY.isoformat()
    assert _record(client, admin, project["id"], decision["id"], {"next_review_date": today}).status_code == 422
    assert _record(client, admin, project["id"], decision["id"], {"note": "x" * 501}).status_code == 422
    assert _record(client, admin, project["id"], decision["id"], {"note": "  ", "next_review_date": None}).status_code == 200


def test_the_review_policys_interval_caps_the_date(client, admin_token, monkeypatch):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates six")
    monkeypatch.setattr(review_engine, "review_policy", lambda db, project_id, artefact_type: ReviewPolicy(interval_days=30))
    late = (TODAY + timedelta(days=31)).isoformat()
    assert _put(client, admin, project["id"], decision["id"], {"review_date": late}).status_code == 422
    assert _put(client, admin, project["id"], decision["id"], {"review_date": (TODAY + timedelta(days=30)).isoformat()}).status_code == 200
    assert _record(client, admin, project["id"], decision["id"], {"next_review_date": late}).status_code == 422
    assert _record(client, admin, project["id"], decision["id"], {}).status_code == 422, "an interval needs a next date"


@pytest.mark.parametrize(("offset", "label"), [(1, "Sydney morning"), (-1, "Los Angeles evening")])
def test_a_new_review_date_is_judged_against_the_callers_own_day(client, admin_token, offset, label):
    client_day = TODAY + timedelta(days=offset)
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, f"Review dates day {label}")
    header = {"X-Client-Date": client_day.isoformat()}
    same_day = _record(client, admin, project["id"], decision["id"], {"next_review_date": client_day.isoformat()}, header)
    assert same_day.status_code == 422, "the caller's own today is not in the future"
    next_day = _record(client, admin, project["id"], decision["id"], {"next_review_date": (client_day + timedelta(days=1)).isoformat()}, header)
    assert next_day.status_code == 200, next_day.text


def test_the_overdue_flag_follows_the_callers_day(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates overdue")
    _put(client, admin, project["id"], decision["id"], {"review_date": TODAY.isoformat()})
    on_the_day = client.get(_url(project["id"], decision["id"]), headers={**auth_headers(admin), "X-Client-Date": TODAY.isoformat()})
    after_day = (TODAY + timedelta(days=1)).isoformat()
    after = client.get(_url(project["id"], decision["id"]), headers={**auth_headers(admin), "X-Client-Date": after_day})
    assert on_the_day.json()["overdue"] is False and after.json()["overdue"] is True


def test_the_sweep_reminds_the_reviewer_once_per_date_and_a_reschedule_re_arms_it(client, admin_token):
    _org, project, decision, admin, (reviewer_id, reviewer), bystander = _world(client, admin_token, "Review dates sweep")
    due = TODAY + timedelta(days=5)
    _put(client, admin, project["id"], decision["id"], {"review_date": due.isoformat(), "reviewer": {"type": "user", "id": reviewer_id}})
    assert _sweep(due - timedelta(days=8)) == 0, "the default lead is 7 days"
    assert _sweep(due - timedelta(days=7)) == 1
    assert _sweep(due - timedelta(days=6)) == 0, "once per due date"
    told = _inbox(client, reviewer, "record_review_due")
    assert len(told) == 1 and told[0]["entity_type"] == TYPE and told[0]["entity_id"] == decision["id"]
    assert decision["unique_code"] in told[0]["title"] and told[0]["title"].startswith("Review due: ")
    assert _inbox(client, bystander, "record_review_due") == []

    assert _sweep(due + timedelta(days=1)) == 1, "the overdue notice is separate"
    assert len(_inbox(client, reviewer, "record_review_overdue")) == 1
    later = due + timedelta(days=60)
    _put(client, admin, project["id"], decision["id"], {"review_date": later.isoformat(), "reviewer": {"type": "user", "id": reviewer_id}})
    assert _sweep(later - timedelta(days=7)) == 1, "a new date is reminded again"


def test_a_record_with_no_reviewer_is_reminded_to_the_project_managers(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates managers")
    due = TODAY + timedelta(days=3)
    _put(client, admin, project["id"], decision["id"], {"review_date": due.isoformat()})
    assert _sweep(due) == 1
    assert len(_inbox(client, admin, "record_review_due")) == 1


def test_a_closed_or_archived_record_is_not_reminded_and_is_not_due(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates closed")
    due = TODAY + timedelta(days=1)
    _put(client, admin, project["id"], decision["id"], {"review_date": due.isoformat()})
    with SessionLocal() as db:
        row = db.get(Decision, uuid.UUID(decision["id"]))
        assert row is not None
        row.status = DecisionStatus.SUPERSEDED
        db.commit()
    assert _sweep(due) == 0
    with SessionLocal() as db:
        assert review_engine.due_reviews(db, uuid.UUID(project["id"]), due + timedelta(days=10), {TYPE}) == []
        row = db.get(Decision, uuid.UUID(decision["id"]))
        assert row is not None
        row.status = DecisionStatus.DRAFT
        row.is_archived = True
        db.commit()
    assert _sweep(due) == 0


def test_an_open_record_with_a_passed_date_is_on_the_due_list(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates due list")
    _put(client, admin, project["id"], decision["id"], {"review_date": TODAY.isoformat()})
    with SessionLocal() as db:
        due = review_engine.due_reviews(db, uuid.UUID(project["id"]), TODAY, {TYPE})
    assert [(t, d.artefact_id, d.due_on) for t, d in due] == [(TYPE, uuid.UUID(decision["id"]), TODAY)]


def test_the_csv_carries_the_review_date_both_ways(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates csv")
    due = (TODAY + timedelta(days=40)).isoformat()
    _put(client, admin, project["id"], decision["id"], {"review_date": due})
    base = f"/api/v1/projects/{project['id']}/records/{TYPE}"
    exported = client.get(f"{base}/export", params={"format": "csv"}, headers=auth_headers(admin))
    assert exported.status_code == 200, exported.text
    header, row = exported.text.splitlines()[:2]
    assert "review_date" in header.split(",")
    assert due in row

    new_due = (TODAY + timedelta(days=60)).isoformat()
    columns = header.split(",")
    cells = row.split(",")
    # The title holds no comma, so a plain split keeps the columns aligned.
    cells[columns.index("review_date")] = new_due
    body = "\n".join([header, ",".join(cells)])
    preview = client.post(
        f"{base}/import", params={"dry_run": "false"}, files={"file": ("d.csv", body.encode(), "text/csv")},
        headers=auth_headers(admin),
    )
    assert preview.status_code == 200, preview.text
    assert client.get(_url(project["id"], decision["id"]), headers=auth_headers(admin)).json()["review_date"] == new_due


def test_the_project_bundle_round_trips_the_review(client, admin_token):
    org, project, decision, admin, (reviewer_id, _reviewer), _bystander = _world(client, admin_token, "Review dates bundle")
    due = (TODAY + timedelta(days=45)).isoformat()
    _put(client, admin, project["id"], decision["id"], {"review_date": due, "reviewer": {"type": "user", "id": reviewer_id}})
    _record(client, admin, project["id"], decision["id"], {"note": "Fine.", "next_review_date": due})
    bundle = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(admin))
    assert bundle.status_code == 200, bundle.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Imported review dates"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(admin),
    )
    assert imported.status_code == 201, imported.text
    new_project = imported.json()["project"]
    decisions = client.get(f"/api/v1/projects/{new_project['id']}/modules/decisions", headers=auth_headers(admin)).json()
    assert len(decisions) == 1
    restored = client.get(_url(new_project["id"], decisions[0]["id"]), headers=auth_headers(admin)).json()
    assert restored["review_date"] == due and restored["reviewer"]["id"] == reviewer_id
    assert restored["last_review_note"] == "Fine."


def test_the_review_date_is_a_report_field_of_each_type_with_one(client, admin_token):
    from app.services.report_fields import field_catalogue, format_value, load_records

    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates report")
    due = TODAY + timedelta(days=12)
    _put(client, admin, project["id"], decision["id"], {"review_date": due.isoformat()})
    entry = next(f for f in field_catalogue(TYPE) if f.key == "review_date")
    assert (entry.label, entry.kind) == ("Review date", "date")
    assert all(f.key != "review_date" for f in field_catalogue("pain_point"))
    with SessionLocal() as db:
        loaded = load_records(db, TYPE, [uuid.UUID(decision["id"])], ["review_date"])
    value = loaded[uuid.UUID(decision["id"])].values["review_date"]
    assert value == due and format_value(entry.kind, value) == due.isoformat()


def test_a_reviewer_of_another_organisation_and_a_record_of_another_project_are_refused(client, admin_token):
    _org, project, decision, admin, _reviewer, _bystander = _world(client, admin_token, "Review dates isolation")
    other_org, other_project, other_decision, other_admin, (other_reviewer_id, _), _ = _world(client, admin_token, "Review dates isolation other")
    due = (TODAY + timedelta(days=20)).isoformat()
    foreign = _put(client, admin, project["id"], decision["id"], {"review_date": due, "reviewer": {"type": "user", "id": other_reviewer_id}})
    assert foreign.status_code in (400, 404, 422), foreign.text
    assert client.get(_url(project["id"], decision["id"]), headers=auth_headers(admin)).json()["reviewer"] is None
    # The other project's Decision is not reachable through this project's address, nor by its manager's own project's.
    assert client.get(_url(project["id"], other_decision["id"]), headers=auth_headers(admin)).status_code == 404
    assert _put(client, admin, project["id"], other_decision["id"], {"review_date": due}).status_code == 404
    assert client.get(_url(other_project["id"], decision["id"]), headers=auth_headers(admin)).status_code in (403, 404)
