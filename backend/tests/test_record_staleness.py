"""
The stale record policy through the real endpoints and the sweep (`services/stale_policy.py`, `services/record_staleness.py`):
thresholds merge to the shortest, a draft is reminded once per period of inactivity, the reminder always comes before an
automatic abandon, a person's activity and "Still needed" re-arm it, the system user's own events are not activity, Restart
reverses an abandon, and one organisation's policy never reaches another's records.

A Requirement draft is the record under test. Each test builds its own organisation, so the file passes alone, first, last or
repeated. Sweep instants are chosen relative to the record's measured last activity, so the exact-day boundary is exact.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import event

from app.database import SessionLocal, engine
from app.models.user import User
from app.modules.registry import get_lifecycles
from app.services import record_staleness
from app.services.service_users import SERVICE_AUTH_BACKEND
from app.services.system_actor import system_user_ids
from tests.conftest import (
    auth_headers,
    create_component_and_category,
    create_org_admin_in,
    create_org_user,
    create_project,
    login,
)

REQUIREMENT = "requirement"
#: The most statements one reminder to a single owner may run (the savepoint, the place lookup, the recipients, the
#: notification, the reminder row and the audit event); it runs 35.
WRITES_PER_REMINDER = 40


def _world(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    return org, create_project(client, token, org["id"], f"{name} project"), token


def _draft(client, token, project_id, name="Stale one") -> str:
    component_id, category_id = create_component_and_category(client, token, project_id)
    created = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _set_org(client, token, org_id, remind=10, abandon=None, comment=False, kind=REQUIREMENT):
    body = {"artefact_type": kind, "remind_after_days": remind, "abandon_after_days": abandon, "post_comment": comment}
    return client.post(f"/api/v1/orgs/{org_id}/stale-policy", json=body, headers=auth_headers(token))


def _activity(org_id: str, project_id: str, record_id: str) -> datetime:
    """The record's measured last activity."""
    db = SessionLocal()
    try:
        definition = get_lifecycles()[REQUIREMENT][1]
        rows = record_staleness.candidates(db, REQUIREMENT, definition, UUID(project_id), UUID(org_id))
        mine = [c for c in rows if str(c.record_id) == record_id]
        assert mine, "the draft is a candidate"
        return record_staleness.last_activity(db, REQUIREMENT, mine, system_user_ids(db, UUID(org_id)))[mine[0].record_id]
    finally:
        db.close()


def _sweep(org_id: str, now: datetime) -> record_staleness.SweepResult:
    db = SessionLocal()
    try:
        return record_staleness.run_sweep(db, now, only_organizations=[UUID(org_id)])
    finally:
        db.close()


def _status(client, token, project_id, record_id) -> str:
    return client.get(f"/api/v1/projects/{project_id}/requirements/{record_id}", headers=auth_headers(token)).json()["status"]


def _reminders(client, token) -> list[dict]:
    rows = client.get("/api/v1/notifications", headers=auth_headers(token)).json()
    return [n for n in rows if n["type"] == "record_stale_reminder"]


def test_the_shortest_threshold_wins_and_a_project_cannot_lengthen_the_organisation(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Merge Co")
    assert _set_org(client, token, org["id"], remind=10, abandon=30).status_code == 200
    longer = client.post(
        f"/api/v1/projects/{project['id']}/stale-policy",
        json={"artefact_type": REQUIREMENT, "remind_after_days": 40, "abandon_after_days": 60}, headers=auth_headers(token),
    )
    assert longer.status_code == 200, longer.text
    effective = {row["artefact_type"]: row for row in longer.json()["effective"]}[REQUIREMENT]
    assert (effective["remind_after_days"], effective["abandon_after_days"]) == (10, 30)
    assert effective["remind_source"] == "organization" and effective["abandon_source"] == "organization"

    shorter = client.post(
        f"/api/v1/projects/{project['id']}/stale-policy",
        json={"artefact_type": REQUIREMENT, "remind_after_days": 5}, headers=auth_headers(token),
    ).json()
    effective = {row["artefact_type"]: row for row in shorter["effective"]}[REQUIREMENT]
    assert effective["remind_after_days"] == 5 and effective["remind_source"] == "project"
    assert effective["abandon_after_days"] == 30


def test_a_row_for_every_type_applies_until_a_type_has_its_own(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale All Types Co")
    assert _set_org(client, token, org["id"], remind=20, kind="*").status_code == 200
    assert _set_org(client, token, org["id"], remind=7, kind=REQUIREMENT).status_code == 200
    rows = client.get(f"/api/v1/orgs/{org['id']}/stale-policy", headers=auth_headers(token)).json()["effective"]
    by_type = {row["artefact_type"]: row for row in rows}
    assert by_type[REQUIREMENT]["remind_after_days"] == 7
    assert any(row["remind_after_days"] == 20 for key, row in by_type.items() if key != REQUIREMENT)


def test_invalid_rows_are_refused_and_deleting_a_row_turns_the_policy_off(client, admin_token):
    org, _, token = _world(client, admin_token, "Stale Invalid Co")
    assert _set_org(client, token, org["id"], remind=10, abandon=10).status_code == 422
    assert _set_org(client, token, org["id"], remind=10, abandon=5).status_code == 422
    assert _set_org(client, token, org["id"], remind=10, kind="no_such_type").status_code == 404
    assert _set_org(client, token, org["id"], remind=10, kind="stage").status_code in (404, 422)
    assert _set_org(client, token, org["id"], remind=10, abandon=20).status_code == 200
    gone = client.delete(f"/api/v1/orgs/{org['id']}/stale-policy/{REQUIREMENT}", headers=auth_headers(token))
    assert gone.status_code == 200 and gone.json()["rows"] == []
    assert {row["remind_after_days"] for row in gone.json()["effective"]} == {None}


def test_only_an_administrator_changes_the_policy(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Gate Co")
    email = "member-stale-gate@example.com"
    create_org_user(client, token, org["id"], email)
    member = login(client, email, "Password123!")
    assert _set_org(client, member, org["id"]).status_code == 403
    assert client.get(f"/api/v1/orgs/{org['id']}/stale-policy", headers=auth_headers(member)).status_code == 200


def test_a_draft_is_reminded_once_then_abandoned_a_day_after_the_reminder(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Sweep Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=10, abandon=20, comment=True).status_code == 200
    at = _activity(org["id"], pid, record)

    assert _sweep(org["id"], at + timedelta(days=10) - timedelta(minutes=1)).reminded == 0
    first = _sweep(org["id"], at + timedelta(days=10))
    assert (first.reminded, first.abandoned) == (1, 0)
    assert len(_reminders(client, token)) == 1
    assert _sweep(org["id"], at + timedelta(days=11)).reminded == 0, "a reminder is sent once per period of inactivity"
    assert len(_reminders(client, token)) == 1

    comments = client.get(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/comments", headers=auth_headers(token))
    if comments.status_code == 200:
        assert any(c["author_name"] == "System" for c in comments.json())
    assert _activity(org["id"], pid, record) == at, "the system user's comment and event are not activity"

    assert _sweep(org["id"], at + timedelta(days=19)).abandoned == 0
    ended = _sweep(org["id"], at + timedelta(days=20))
    assert ended.abandoned == 1
    assert _status(client, token, pid, record) == "abandoned"
    state = client.get(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/end-state", headers=auth_headers(token)).json()
    assert state["outcome"]["reason_kind"] == "inactive" and state["outcome"]["end_kind"] == "abandoned"
    assert state["can_restart"] is True

    restarted = client.post(
        f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/restart", json={"comment": "Needed after all"},
        headers=auth_headers(token),
    )
    assert restarted.status_code == 200, restarted.text
    assert _status(client, token, pid, record) == "draft"


def test_an_abandon_never_happens_in_the_same_run_as_the_first_reminder(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Late Policy Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=5, abandon=10).status_code == 200
    at = _activity(org["id"], pid, record)

    late = _sweep(org["id"], at + timedelta(days=30))
    assert (late.reminded, late.abandoned) == (1, 0)
    assert _status(client, token, pid, record) == "draft"
    assert _sweep(org["id"], at + timedelta(days=30, hours=12)).abandoned == 0, "the reminder has a day first"
    assert _sweep(org["id"], at + timedelta(days=31, minutes=1)).abandoned == 1


def test_a_reminder_without_an_abandon_threshold_never_abandons(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Remind Only Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=3).status_code == 200
    at = _activity(org["id"], pid, record)
    _sweep(org["id"], at + timedelta(days=4))
    assert _sweep(org["id"], at + timedelta(days=400)).abandoned == 0
    assert _status(client, token, pid, record) == "draft"


def test_still_needed_is_activity_and_re_arms_the_reminder(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Needed Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=10, abandon=30).status_code == 200
    at = _activity(org["id"], pid, record)
    assert _sweep(org["id"], at + timedelta(days=10)).reminded == 1

    state = client.get(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/end-state", headers=auth_headers(token)).json()
    assert state["stale"]["remind_after_days"] == 10 and state["stale"]["can_confirm"] is True
    assert state["stale"]["reminded_at"] is not None

    confirmed = client.post(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/still-needed", headers=auth_headers(token))
    assert confirmed.status_code == 204, confirmed.text
    after = _activity(org["id"], pid, record)
    assert after > at

    assert _sweep(org["id"], after + timedelta(days=10) - timedelta(minutes=1)).reminded == 0
    assert _sweep(org["id"], after + timedelta(days=10)).reminded == 1
    assert len(_reminders(client, token)) == 2
    assert _sweep(org["id"], after + timedelta(days=30) - timedelta(minutes=1)).abandoned == 0
    assert _sweep(org["id"], after + timedelta(days=30)).abandoned == 1, "the second period ends in an abandon"


def test_a_record_in_force_is_never_stale_and_confirming_it_is_refused(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Approved Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert client.post(f"/api/v1/projects/{pid}/requirements/{record}/approve", json={}, headers=auth_headers(token)).status_code == 200
    assert _set_org(client, token, org["id"], remind=1, abandon=2).status_code == 200
    result = _sweep(org["id"], datetime.now(UTC) + timedelta(days=500))
    assert (result.reminded, result.abandoned) == (0, 0)
    refused = client.post(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/still-needed", headers=auth_headers(token))
    assert refused.status_code == 409


def test_one_organisations_policy_never_reaches_another_organisations_records(client, admin_token):
    org_a, project_a, token_a = _world(client, admin_token, "Stale Tenant A Co")
    org_b, project_b, token_b = _world(client, admin_token, "Stale Tenant B Co")
    record_b = _draft(client, token_b, project_b["id"], "Other organisation draft")
    _draft(client, token_a, project_a["id"], "Own draft")
    assert _set_org(client, token_a, org_a["id"], remind=1, abandon=2).status_code == 200
    future = datetime.now(UTC) + timedelta(days=100)
    _sweep(org_a["id"], future)
    _sweep(org_a["id"], future + timedelta(days=2))
    assert _status(client, token_b, project_b["id"], record_b) == "draft"
    assert _reminders(client, token_b) == []


def test_every_type_with_a_working_state_can_be_listed_for_the_sweep(client, admin_token):
    """The sweep reads each type through its search provider; a provider whose status column or scope cannot be queried
    would stop the sweep for every owner, so every registered lifecycle is listed once for a project and an organisation."""
    org, project, token = _world(client, admin_token, "Stale Every Type Co")
    db = SessionLocal()
    try:
        listed = 0
        for artefact_type, (_module, definition) in sorted(get_lifecycles().items()):
            for project_id in (UUID(project["id"]), None):
                record_staleness.candidates(db, artefact_type, definition, project_id, UUID(org["id"]))
            listed += 1
        assert listed > 20
    finally:
        db.close()


def test_the_system_user_is_hidden_from_service_user_administration(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale System Hidden Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=1, comment=True).status_code == 200
    at = _activity(org["id"], pid, record)
    assert _sweep(org["id"], at + timedelta(days=1)).reminded == 1

    db = SessionLocal()
    try:
        ids = system_user_ids(db, UUID(org["id"]))
        assert len(ids) == 1, "one system user per organisation, created on first use"
    finally:
        db.close()
    listed = client.get(f"/api/v1/orgs/{org['id']}/service-users", headers=auth_headers(token)).json()
    assert [row["name"] for row in listed] == []
    issued = client.post(f"/api/v1/orgs/{org['id']}/service-users/{next(iter(ids))}/tokens", json={"name": "x"}, headers=auth_headers(token))
    assert issued.status_code == 404
    members = client.get(f"/api/v1/orgs/{org['id']}/users", headers=auth_headers(token)).json()
    assert all(m["display_name"] != "System" for m in members)

    db = SessionLocal()
    try:
        system = db.get(User, next(iter(ids)))
        assert system is not None and system.password_hash is None and system.auth_backend == SERVICE_AUTH_BACKEND
        address = system.email
    finally:
        db.close()
    for password in ("", "Password123!", "ChangeMe123!"):
        attempt = client.post("/api/v1/auth/login", json={"email": address, "password": password})
        assert attempt.status_code in (401, 422), attempt.text


def test_a_person_with_no_stake_in_the_record_cannot_confirm_it(client, admin_token):
    org, project, token = _world(client, admin_token, "Stale Bystander Co")
    pid, record = project["id"], _draft(client, token, project["id"])
    assert _set_org(client, token, org["id"], remind=10).status_code == 200
    email = "bystander-stale@example.com"
    user_id = create_org_user(client, token, org["id"], email)
    added = client.post(
        f"/api/v1/projects/{pid}/roles", json={"user_id": str(user_id), "role": "member"}, headers=auth_headers(token),
    )
    assert added.status_code in (200, 201, 204), added.text
    bystander = login(client, email, "Password123!")
    state = client.get(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/end-state", headers=auth_headers(bystander))
    assert state.status_code == 200 and (state.json()["stale"] or {}).get("can_confirm", False) is False
    refused = client.post(f"/api/v1/projects/{pid}/artefacts/{REQUIREMENT}/{record}/still-needed", headers=auth_headers(bystander))
    assert refused.status_code == 403, refused.text


class _Statements:
    """Counts every SQL statement the engine runs while the block is open."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, *_args, **_kwargs) -> None:
        self.count += 1

    def __enter__(self) -> _Statements:
        event.listen(engine, "before_cursor_execute", self)
        return self

    def __exit__(self, *_exc) -> None:
        event.remove(engine, "before_cursor_execute", self)


def _sweep_statements(client, admin_token, name: str, records: int) -> tuple[int, int]:
    """The statements of a sweep that reminds `records` drafts, then of the next sweep that has nothing to do."""
    org, project, token = _world(client, admin_token, name)
    places = create_component_and_category(client, token, project["id"])
    for index in range(records):
        created = client.post(
            f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(token),
            json={"name": f"Idle {index}", "component_id": places[0], "category_id": places[1]},
        )
        assert created.status_code == 201, created.text
    assert _set_org(client, token, org["id"], remind=10, abandon=40).status_code == 200
    later = datetime.now(UTC) + timedelta(days=11)
    with _Statements() as first:
        assert _sweep(org["id"], later).reminded == records
    with _Statements() as second:
        assert _sweep(org["id"], later).reminded == 0
    return first.count, second.count


def test_the_sweep_reads_in_a_constant_number_of_statements_and_writes_a_bounded_number_per_record(client, admin_token):
    few_first, few_idle = _sweep_statements(client, admin_token, "Sweep Few", 2)
    many_first, many_idle = _sweep_statements(client, admin_token, "Sweep Many", 8)
    assert many_idle == few_idle, "a sweep with nothing to do reads in a constant number of statements"
    per_record = (many_first - few_first) / 6
    assert per_record <= WRITES_PER_REMINDER, f"a reminder costs {per_record} statements"
    assert per_record >= 1
