"""
Standard end states through the real endpoints (`routers/withdrawal.py`, `services/withdrawal.py`): a Requirement is
withdrawn with each reason kind, read back with its overlay, reinstated inside the window and restarted outside it, the
window and the reason list are configured per organisation and project, a Withdrawn record is frozen, and the overlay
travels in a project bundle.

Each test builds its own organisation and project, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

import io
import uuid
import zipfile

import pytest

from app.modules.registry import get_lifecycles
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project

REQUIREMENT = "requirement"


def _setup(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    return org, create_project(client, token, org["id"], f"{name} project"), token


def _approved_requirement(client, token, project_id, name="Boot fast") -> str:
    component_id, category_id = create_component_and_category(client, token, project_id)
    created = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    approved = client.post(f"/api/v1/projects/{project_id}/requirements/{record_id}/approve", json={}, headers=auth_headers(token))
    assert approved.status_code == 200, approved.text
    return record_id


def _route(project_id, record_id, move) -> str:
    return f"/api/v1/projects/{project_id}/artefacts/{REQUIREMENT}/{record_id}/{move}"


def _status(client, token, project_id, record_id) -> str:
    return client.get(f"/api/v1/projects/{project_id}/requirements/{record_id}", headers=auth_headers(token)).json()["status"]


def _reasons(client, token, project_id) -> dict[str, dict]:
    rows = client.get(f"/api/v1/projects/{project_id}/end-reasons", headers=auth_headers(token))
    assert rows.status_code == 200, rows.text
    return {row["kind"]: row for row in rows.json()}


@pytest.mark.parametrize("kind", ["superseded", "retired", "revoked"])
def test_a_record_is_withdrawn_with_each_reason_and_reads_back_its_overlay(client, admin_token, kind):
    _, project, token = _setup(client, admin_token, f"Withdraw {kind} Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    reason = _reasons(client, token, pid)[kind]

    before = client.get(_route(pid, record, "end-state"), headers=auth_headers(token)).json()
    assert before["kind"] == "approved" and before["can_withdraw"] is True and before["outcome"] is None

    done = client.post(_route(pid, record, "withdraw"), json={"reason_id": reason["id"], "note": "Done with it"}, headers=auth_headers(token))
    assert done.status_code == 200, done.text
    assert _status(client, token, pid, record) == "withdrawn"
    state = done.json()
    assert state["kind"] == "withdrawn" and state["can_withdraw"] is False
    assert state["outcome"]["reason_kind"] == kind and state["outcome"]["note"] == "Done with it"
    assert state["outcome"]["previous_state"] == "approved"


def test_revoked_needs_a_note_and_a_draft_cannot_be_withdrawn(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Rules Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    revoked = _reasons(client, token, pid)["revoked"]

    refused = client.post(_route(pid, record, "withdraw"), json={"reason_id": revoked["id"]}, headers=auth_headers(token))
    assert refused.status_code in (400, 409, 422), refused.text
    assert _status(client, token, pid, record) == "approved"

    approved = client.get(f"/api/v1/projects/{pid}/requirements/{record}", headers=auth_headers(token)).json()
    draft = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"name": "Draft one", "component_id": approved["component_id"], "category_id": approved["category_id"]},
        headers=auth_headers(token),
    ).json()["id"]
    assert client.post(_route(pid, draft, "withdraw"), json={"reason_id": revoked["id"], "note": "x"}, headers=auth_headers(token)).status_code == 409


def test_reinstating_inside_the_window_restores_the_state_and_restarting_makes_a_draft_copy(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Reinstate Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    retired = _reasons(client, token, pid)["retired"]
    assert client.post(_route(pid, record, "withdraw"), json={"reason_id": retired["id"]}, headers=auth_headers(token)).status_code == 200

    # A reinstatement needs a comment.
    assert client.post(_route(pid, record, "reinstate"), json={}, headers=auth_headers(token)).status_code in (400, 409, 422)
    back = client.post(_route(pid, record, "reinstate"), json={"comment": "Needed again"}, headers=auth_headers(token))
    assert back.status_code == 200, back.text
    assert _status(client, token, pid, record) == "approved"
    assert back.json()["outcome"] is None

    assert client.post(_route(pid, record, "withdraw"), json={"reason_id": retired["id"]}, headers=auth_headers(token)).status_code == 200
    restarted = client.post(_route(pid, record, "restart"), json={"comment": "Start over"}, headers=auth_headers(token))
    assert restarted.status_code == 200, restarted.text
    copy = restarted.json()["restarted_as"]
    assert copy is not None and copy["id"] != record
    assert _status(client, token, pid, record) == "withdrawn"
    assert _status(client, token, pid, copy["id"]) == "draft"


def test_a_closed_window_refuses_reinstate_and_leaves_restart(client, admin_token):
    org, project, token = _setup(client, admin_token, "Withdraw Window Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    window = client.put(f"/api/v1/projects/{pid}/reinstate-window", json={"days": 0}, headers=auth_headers(token))
    assert window.status_code == 200, window.text
    assert window.json()["effective_days"] == 0 and window.json()["has_setting"] is True

    retired = _reasons(client, token, pid)["retired"]
    withdrawn = client.post(_route(pid, record, "withdraw"), json={"reason_id": retired["id"]}, headers=auth_headers(token)).json()
    assert withdrawn["outcome"]["can_reinstate"] is False
    assert client.post(_route(pid, record, "reinstate"), json={"comment": "x"}, headers=auth_headers(token)).status_code == 409
    restarted = client.post(_route(pid, record, "restart"), json={"comment": "x"}, headers=auth_headers(token))
    assert restarted.status_code == 200 and restarted.json()["restarted_as"] is not None

    cleared = client.delete(f"/api/v1/projects/{pid}/reinstate-window", headers=auth_headers(token))
    assert cleared.status_code == 200 and cleared.json()["has_setting"] is False
    org_window = client.put(f"/api/v1/orgs/{org['id']}/reinstate-window", json={"days": 14}, headers=auth_headers(token))
    assert org_window.status_code == 200, org_window.text
    assert client.get(f"/api/v1/projects/{pid}/reinstate-window", headers=auth_headers(token)).json()["effective_days"] == 14


def test_a_withdrawn_record_is_frozen(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Frozen Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    retired = _reasons(client, token, pid)["retired"]
    assert client.post(_route(pid, record, "withdraw"), json={"reason_id": retired["id"]}, headers=auth_headers(token)).status_code == 200
    current = client.get(f"/api/v1/projects/{pid}/requirements/{record}", headers=auth_headers(token)).json()
    edited = client.put(
        f"/api/v1/projects/{pid}/requirements/{record}",
        json={"name": "Renamed", "component_id": current["component_id"], "category_id": current["category_id"],
              "owner": {"type": current["owner"]["type"], "id": current["owner"]["id"]}},
        headers=auth_headers(token),
    )
    assert edited.status_code in (403, 409), edited.text


def test_a_project_hides_and_restores_an_organisation_reason(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Reasons Co")
    pid = project["id"]
    superseded = _reasons(client, token, pid)["superseded"]
    assert client.delete(f"/api/v1/projects/{pid}/end-reasons/{superseded['id']}", headers=auth_headers(token)).status_code == 204
    reasons = _reasons(client, token, pid)
    assert "superseded" not in {r["kind"] for r in reasons.values() if r["is_enabled"]} or "superseded" not in reasons
    restored = client.post(f"/api/v1/projects/{pid}/end-reasons/restore", json={"org_type_ids": None}, headers=auth_headers(token))
    assert restored.status_code in (200, 204), restored.text
    assert "superseded" in _reasons(client, token, pid)


def test_the_overlay_travels_in_a_project_bundle(client, admin_token):
    org, project, token = _setup(client, admin_token, "Withdraw Bundle Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    retired = _reasons(client, token, pid)["retired"]
    assert client.post(
        _route(pid, record, "withdraw"), json={"reason_id": retired["id"], "note": "Bundle me"}, headers=auth_headers(token),
    ).status_code == 200

    exported = client.get(f"/api/v1/projects/{pid}/export", headers=auth_headers(token))
    assert exported.status_code == 200
    import json
    section = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("project.json"))["record_outcomes"]
    assert [(e["type"], e["reason_kind"], e["note"]) for e in section] == [(REQUIREMENT, "retired", "Bundle me")]

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Withdraw copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    new_pid = imported.json()["project"]["id"]
    rows = client.get(f"/api/v1/projects/{new_pid}/requirements?include_archived=true", headers=auth_headers(token)).json()
    copy = next(r for r in rows if r["name"] == "Boot fast")
    assert copy["status"] == "withdrawn"
    state = client.get(_route(new_pid, copy["id"], "end-state"), headers=auth_headers(token)).json()
    assert state["outcome"] is not None and state["outcome"]["reason_kind"] == "retired" and state["outcome"]["note"] == "Bundle me"


def test_an_overlay_for_a_record_that_is_not_withdrawn_is_ignored_on_import(client, admin_token):
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models.record_outcome import RecordOutcome
    from app.models.user import User
    from app.services import bundle_outcomes
    from app.services.bundle_record_links import Restored

    org, project, token = _setup(client, admin_token, "Withdraw Ignored Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])
    db = SessionLocal()
    try:
        restored = Restored(records={(REQUIREMENT, "k1"): uuid.UUID(record)})
        entry = {"type": REQUIREMENT, "key": "k1", "end_kind": "withdrawn", "reason_kind": "retired", "reason_name": "Retired",
                 "note": None, "successor": None, "previous_state": "approved"}
        user = db.scalars(select(User).where(User.email == "admin@example.com")).one()
        from app.models.project import Project

        bundle_outcomes.import_record_outcomes(
            db, restored, [entry], project=db.get(Project, uuid.UUID(pid)), organization_id=uuid.UUID(org["id"]),
            current_user=user, warnings=None,
        )
        assert db.scalars(select(RecordOutcome).where(RecordOutcome.artefact_id == uuid.UUID(record)).order_by(RecordOutcome.id)).first() is None
    finally:
        db.rollback()
        db.close()


def test_erasing_a_withdrawn_stakeholder_removes_its_outcome(client, admin_token):
    from sqlalchemy import func, select

    from app.database import SessionLocal
    from app.models.record_outcome import RecordOutcome

    org, project, token = _setup(client, admin_token, "Withdraw Erase Co")
    pid = project["id"]
    assert client.put(
        f"/api/v1/orgs/{org['id']}/modules/stakeholders", json={"enabled": True}, headers=auth_headers(token),
    ).status_code == 200
    base = f"/api/v1/projects/{pid}/modules/stakeholders/stakeholders"
    created = client.post(base, json={"name": "Erase me"}, headers=auth_headers(token))
    assert created.status_code == 201, created.text
    sid = created.json()["id"]
    assert client.post(f"{base}/{sid}/activate", json={}, headers=auth_headers(token)).status_code == 200
    reason = _reasons(client, token, pid)["retired"]
    done = client.post(
        f"/api/v1/projects/{pid}/artefacts/stakeholder/{sid}/withdraw",
        json={"reason_id": reason["id"], "note": "Personal detail"}, headers=auth_headers(token),
    )
    assert done.status_code == 200, done.text

    assert client.delete(f"{base}/{sid}", headers=auth_headers(token)).status_code == 204
    with SessionLocal() as db:
        remaining = db.scalar(select(func.count()).select_from(RecordOutcome).where(RecordOutcome.artefact_id == uuid.UUID(sid)))
    assert remaining == 0


def test_a_successor_of_another_organisation_is_refused(client, admin_token):
    from sqlalchemy import func, select

    from app.database import SessionLocal
    from app.models.relationship import ArtefactLink

    _org, project, token = _setup(client, admin_token, "Successor home")
    _other_org, other_project, other_token = _setup(client, admin_token, "Successor away")
    pid = project["id"]
    record = _approved_requirement(client, token, pid)
    foreign = _approved_requirement(client, other_token, other_project["id"], "Foreign requirement")
    first = client.get(f"/api/v1/projects/{pid}/requirements/{record}", headers=auth_headers(token)).json()
    made = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"name": "Home requirement", "component_id": first["component_id"], "category_id": first["category_id"]},
        headers=auth_headers(token),
    )
    assert made.status_code == 201, made.text
    home = made.json()["id"]
    superseded = _reasons(client, token, pid)["superseded"]
    refused = client.post(
        _route(pid, record, "withdraw"),
        json={"reason_id": superseded["id"], "successor_type": REQUIREMENT, "successor_id": foreign}, headers=auth_headers(token),
    )
    assert refused.status_code == 422, refused.text
    assert _status(client, token, pid, record) == "approved"
    accepted = client.post(
        _route(pid, record, "withdraw"),
        json={"reason_id": superseded["id"], "successor_type": REQUIREMENT, "successor_id": home}, headers=auth_headers(token),
    )
    assert accepted.status_code == 200, accepted.text
    assert "Home requirement" in accepted.json()["outcome"]["successor_label"]
    with SessionLocal() as db:
        linked = db.scalar(select(func.count()).select_from(ArtefactLink).where(ArtefactLink.target_id == uuid.UUID(record)))
    assert linked == 0  # a Requirement has no supersession link type: the successor is stored on the overlay only


def _draft_requirement(client, token, project_id, name="Draft boot") -> str:
    component_id, category_id = create_component_and_category(client, token, project_id)
    created = client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"name": name, "component_id": component_id, "category_id": category_id}, headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


@pytest.mark.parametrize("kind", ["not_needed", "replaced", "inactive", "other"])
def test_a_working_record_is_abandoned_with_each_reason_and_restarted_as_the_same_record(client, admin_token, kind):
    _, project, token = _setup(client, admin_token, f"Abandon {kind} Co")
    pid, record = project["id"], _draft_requirement(client, token, project["id"])
    reason = _reasons(client, token, pid)[kind]

    before = client.get(_route(pid, record, "end-state"), headers=auth_headers(token)).json()
    assert before["can_abandon"] is True and before["can_withdraw"] is False

    done = client.post(_route(pid, record, "abandon"), json={"reason_id": reason["id"], "note": "Dropped"}, headers=auth_headers(token))
    assert done.status_code == 200, done.text
    assert _status(client, token, pid, record) == "abandoned"
    state = done.json()
    assert state["kind"] == "abandoned" and state["can_abandon"] is False and state["can_restart"] is True
    assert state["outcome"]["reason_kind"] == kind and state["outcome"]["end_kind"] == "abandoned"

    restarted = client.post(_route(pid, record, "restart"), json={}, headers=auth_headers(token))
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["restarted_as"] is None
    assert _status(client, token, pid, record) == "draft"
    assert client.get(_route(pid, record, "end-state"), headers=auth_headers(token)).json()["outcome"] is None


def test_abandon_refuses_an_approved_record_and_a_reason_that_serves_only_withdrawal(client, admin_token):
    _, project, token = _setup(client, admin_token, "Abandon Refusals Co")
    pid = project["id"]
    approved = _approved_requirement(client, token, pid)
    placed = client.get(f"/api/v1/projects/{pid}/requirements/{approved}", headers=auth_headers(token)).json()
    draft = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"name": "Draft boot", "component_id": placed["component_id"], "category_id": placed["category_id"]},
        headers=auth_headers(token),
    ).json()["id"]
    reasons = _reasons(client, token, pid)

    refused = client.post(_route(pid, approved, "abandon"), json={"reason_id": reasons["not_needed"]["id"]}, headers=auth_headers(token))
    assert refused.status_code == 409
    assert _status(client, token, pid, approved) == "approved"
    wrong = client.post(_route(pid, draft, "abandon"), json={"reason_id": reasons["retired"]["id"]}, headers=auth_headers(token))
    assert wrong.status_code in (409, 422), wrong.text
    assert client.post(_route(pid, draft, "abandon"), json={}, headers=auth_headers(token)).status_code in (400, 409, 422)
    assert _status(client, token, pid, draft) == "draft"
    not_in_force = client.post(_route(pid, draft, "withdraw"), json={"reason_id": reasons["not_needed"]["id"]}, headers=auth_headers(token))
    assert not_in_force.status_code == 409


def test_an_abandoned_record_is_frozen(client, admin_token):
    _, project, token = _setup(client, admin_token, "Abandon Frozen Co")
    pid, record = project["id"], _draft_requirement(client, token, project["id"])
    reason = _reasons(client, token, pid)["not_needed"]
    assert client.post(_route(pid, record, "abandon"), json={"reason_id": reason["id"]}, headers=auth_headers(token)).status_code == 200
    current = client.get(f"/api/v1/projects/{pid}/requirements/{record}", headers=auth_headers(token)).json()
    edited = client.put(
        f"/api/v1/projects/{pid}/requirements/{record}",
        json={"name": "Renamed", "component_id": current["component_id"], "category_id": current["category_id"],
              "owner": {"type": current["owner"]["type"], "id": current["owner"]["id"]}},
        headers=auth_headers(token),
    )
    assert edited.status_code in (403, 409), edited.text


def test_the_reason_list_has_the_seven_kinds_and_an_organisation_adds_hides_and_restores_a_name(client, admin_token):
    org, project, token = _setup(client, admin_token, "End Reasons Co")
    pid = project["id"]
    assert set(_reasons(client, token, pid)) == {"superseded", "retired", "revoked", "not_needed", "replaced", "inactive", "other"}

    added = client.post(
        f"/api/v1/orgs/{org['id']}/end-reasons", json={"name": "Merged away", "kind": "replaced"}, headers=auth_headers(token),
    )
    assert added.status_code in (200, 201), added.text
    names = {r["name"] for r in client.get(f"/api/v1/projects/{pid}/end-reasons", headers=auth_headers(token)).json()}
    assert "Merged away" in names

    mine = next(r for r in client.get(f"/api/v1/projects/{pid}/end-reasons", headers=auth_headers(token)).json() if r["name"] == "Merged away")
    assert client.delete(f"/api/v1/projects/{pid}/end-reasons/{mine['id']}", headers=auth_headers(token)).status_code == 204
    hidden = {r["name"] for r in client.get(f"/api/v1/projects/{pid}/end-reasons", headers=auth_headers(token)).json()}
    assert "Merged away" not in hidden
    restore = client.post(f"/api/v1/projects/{pid}/end-reasons/restore", json={"org_type_ids": None}, headers=auth_headers(token))
    assert restore.status_code in (200, 204)
    restored = {r["name"] for r in client.get(f"/api/v1/projects/{pid}/end-reasons", headers=auth_headers(token)).json()}
    assert "Merged away" in restored


def test_a_successors_title_is_given_only_to_a_caller_who_may_view_its_type(client, admin_token, monkeypatch):
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models.record_outcome import RecordOutcome
    from app.models.user import User
    from app.routers import withdrawal as router
    from app.services import withdrawal as svc

    org, project, token = _setup(client, admin_token, "Successor label Co")
    pid = project["id"]
    record = _approved_requirement(client, token, pid)
    first = client.get(f"/api/v1/projects/{pid}/requirements/{record}", headers=auth_headers(token)).json()
    made = client.post(
        f"/api/v1/projects/{pid}/requirements",
        json={"name": "Successor requirement", "component_id": first["component_id"], "category_id": first["category_id"]},
        headers=auth_headers(token),
    )
    assert made.status_code == 201, made.text
    successor = made.json()["id"]
    reason = _reasons(client, token, pid)["superseded"]
    done = client.post(
        _route(pid, record, "withdraw"),
        json={"reason_id": reason["id"], "successor_type": REQUIREMENT, "successor_id": successor}, headers=auth_headers(token),
    )
    assert done.status_code == 200, done.text
    assert "Successor requirement" in done.json()["outcome"]["successor_label"]

    with SessionLocal() as db:
        outcome = svc.outcome_of(db, REQUIREMENT, uuid.UUID(record))
        assert outcome is not None and isinstance(outcome, RecordOutcome)
        owner = svc.RecordOwner(organization_id=uuid.UUID(org["id"]), project_id=uuid.UUID(pid))
        user = db.scalars(select(User).where(User.email == "admin@example.com")).one()
        monkeypatch.setattr(router, "permission_satisfied", lambda *_args: False)
        hidden = router._outcome_out(db, owner, outcome, may_reinstate=False, user=user)
    assert hidden.successor_id == uuid.UUID(successor) and hidden.successor_label is None


def test_every_type_with_end_state_moves_can_name_its_owner():
    """A type whose table names neither a project nor an organisation declares `StateAccess.project_id`, or every end-state
    request on its records fails."""
    unowned = [
        artefact_type for artefact_type, (_module, definition) in get_lifecycles().items()
        if definition.access is not None and definition.access.project_id is None
        and not any(hasattr(definition.record_model, column) for column in ("project_id", "organization_id"))
    ]
    assert unowned == []


def test_an_end_reason_of_another_organisation_or_an_unrelated_project_is_refused(client, admin_token):
    """A reason id is read only from the record's own organisation and project tree, and a foreign id reads as absent."""
    org, project, token = _setup(client, admin_token, "Reason Owner Co")
    pid, record = project["id"], _approved_requirement(client, token, project["id"])

    _, foreign_project, foreign_token = _setup(client, admin_token, "Reason Foreign Co")
    foreign = _reasons(client, foreign_token, foreign_project["id"])["retired"]
    sibling = create_project(client, token, org["id"], "Reason sibling project")
    local = client.post(
        f"/api/v1/projects/{sibling['id']}/end-reasons", json={"name": "Sibling only", "kind": "retired"}, headers=auth_headers(token),
    )
    assert local.status_code == 201, local.text

    for reason_id in (foreign["id"], local.json()["id"]):
        refused = client.post(_route(pid, record, "withdraw"), json={"reason_id": reason_id}, headers=auth_headers(token))
        assert refused.status_code == 422, refused.text
        assert refused.json()["detail"] == "The reason does not exist."
    assert _status(client, token, pid, record) == "approved"


def test_an_end_reason_a_child_project_inherits_from_its_parent_is_accepted(client, admin_token):
    """A child with no list of its own offers its parent's names, so a parent's own reason ends the child's record."""
    org, token = create_org_admin_in(client, admin_token, "Reason Parent Co")
    parent = create_project(client, token, org["id"], "Reason parent", can_be_parent=True)
    local = client.post(
        f"/api/v1/projects/{parent['id']}/end-reasons", json={"name": "Parent reason", "kind": "retired"}, headers=auth_headers(token),
    )
    assert local.status_code == 201, local.text
    pid = create_project(client, token, org["id"], "Reason child", parent_project_id=parent["id"])["id"]
    record = _approved_requirement(client, token, pid)
    done = client.post(_route(pid, record, "withdraw"), json={"reason_id": local.json()["id"]}, headers=auth_headers(token))
    assert done.status_code == 200, done.text
    assert done.json()["outcome"]["reason_name"] == "Parent reason"
