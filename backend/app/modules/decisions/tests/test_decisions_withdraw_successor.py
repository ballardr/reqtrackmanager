"""
A successor named when a Decision is withdrawn or abandoned (`services.withdrawal`, `services.supersession_links`) is also
recorded as the typed "Supersedes" link, once, in the same transaction; a successor of another project, or a refused
withdrawal, leaves no link, and a restart as a copy links the copy to the withdrawn original.

Each test builds its own organisation, so the file passes alone, first, last or repeated.
"""

from __future__ import annotations

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.decisions.tests.test_decisions_api import (
    _advance_to_under_review,
    _approve,
    _base,
    _create_decision,
    _first_decision_type_id,
    _setup,
)
from tests.conftest import auth_headers, create_project


def _approved(client, token, project_id, title) -> dict:
    decision = _create_decision(client, token, project_id, _first_decision_type_id(client, token, project_id), title=title)
    _advance_to_under_review(client, token, project_id, decision["id"])
    _approve(client, token, project_id, decision["id"])
    return decision


def _route(project_id, record_id, move) -> str:
    return f"/api/v1/projects/{project_id}/artefacts/decision/{record_id}/{move}"


def _reason(client, token, project_id, kind) -> dict:
    rows = client.get(f"/api/v1/projects/{project_id}/end-reasons", headers=auth_headers(token))
    assert rows.status_code == 200, rows.text
    return next(row for row in rows.json() if row["kind"] == kind)


def _supersedes_links(source_id, target_id) -> list[ArtefactLink]:
    """The Supersedes links from `source_id` to `target_id`."""
    db = SessionLocal()
    try:
        return list(db.scalars(
            select(ArtefactLink)
            .join(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == ArtefactLink.link_type_id)
            .where(
                RequirementLinkTypeDefinition.forward_name == "Supersedes",
                ArtefactLink.source_id == source_id, ArtefactLink.target_id == target_id,
            )
            .order_by(ArtefactLink.id)
        ))
    finally:
        db.close()


def _events(entity_id, action) -> list[AuditEvent]:
    """The audit events of one action on one entity, oldest first."""
    db = SessionLocal()
    try:
        return list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == str(entity_id), AuditEvent.action == action)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))
    finally:
        db.close()


def _withdraw_naming(client, token, project_id, record, successor, kind="superseded"):
    return client.post(
        _route(project_id, record["id"], "withdraw"),
        json={
            "reason_id": _reason(client, token, project_id, kind)["id"], "successor_type": "decision",
            "successor_id": successor["id"],
        },
        headers=auth_headers(token),
    )


def test_withdrawing_with_a_successor_records_the_supersedes_link_once(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Link Co")
    old, new = (_approved(client, token, project["id"], title) for title in ("Old decision", "New decision"))

    done = _withdraw_naming(client, token, project["id"], old, new)
    assert done.status_code == 200, done.text
    assert done.json()["outcome"]["successor_id"] == new["id"]
    links = _supersedes_links(new["id"], old["id"])
    assert len(links) == 1 and links[0].source_type == "decision" and links[0].target_type == "decision"

    relationships = client.get(f"{_base(project['id'])}/{old['id']}/relationships", headers=auth_headers(token))
    assert any(r["direction"] == "incoming" and r["other_id"] == new["id"] for r in relationships.json())

    created, ended = _events(links[0].id, "created"), _events(old["id"], "withdrawn")
    assert len(created) == 1 and (created[0].detail or {}).get("via") == "end_state"
    assert (ended[0].detail or {}).get("supersession_link_id") == str(links[0].id)


def test_a_supersession_made_with_the_decisions_own_action_keeps_one_link(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Reuse Co")
    old, new = (_approved(client, token, project["id"], title) for title in ("Old decision", "New decision"))
    made = client.post(
        f"{_base(project['id'])}/{new['id']}/supersessions", json={"old_decision_id": old["id"]}, headers=auth_headers(token),
    )
    assert made.status_code == 201, made.text

    state = client.get(_route(project["id"], old["id"], "end-state"), headers=auth_headers(token)).json()
    assert state["outcome"]["successor_id"] == new["id"]
    links = _supersedes_links(new["id"], old["id"])
    assert len(links) == 1
    assert len(_events(links[0].id, "created")) == 1


def test_a_replaced_draft_is_linked_to_its_replacement(client, admin_token):
    _, project, token = _setup(client, admin_token, "Abandon Link Co")
    type_id = _first_decision_type_id(client, token, project["id"])
    draft = _create_decision(client, token, project["id"], type_id, title="Draft decision")
    replacement = _create_decision(client, token, project["id"], type_id, title="Replacement decision")
    done = client.post(
        _route(project["id"], draft["id"], "abandon"),
        json={
            "reason_id": _reason(client, token, project["id"], "replaced")["id"], "successor_type": "decision",
            "successor_id": replacement["id"],
        },
        headers=auth_headers(token),
    )
    assert done.status_code == 200, done.text
    assert len(_supersedes_links(replacement["id"], draft["id"])) == 1


def test_a_refused_withdrawal_leaves_no_link(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Refused Co")
    type_id = _first_decision_type_id(client, token, project["id"])
    draft = _create_decision(client, token, project["id"], type_id, title="Draft decision")
    new = _approved(client, token, project["id"], "New decision")

    refused = _withdraw_naming(client, token, project["id"], draft, new)
    assert refused.status_code == 409, refused.text
    assert _supersedes_links(new["id"], draft["id"]) == []


def test_a_failure_after_the_link_is_made_rolls_the_link_back(client, admin_token, monkeypatch):
    from fastapi import HTTPException

    from app.services import withdrawal

    _, project, token = _setup(client, admin_token, "Withdraw Rollback Co")
    old, new = (_approved(client, token, project["id"], title) for title in ("Old decision", "New decision"))

    def fail(*_args, **_kwargs):
        raise HTTPException(409, "Announcement failed.")

    monkeypatch.setattr(withdrawal, "_announce", fail)
    refused = _withdraw_naming(client, token, project["id"], old, new)
    assert refused.status_code == 409, refused.text
    assert _supersedes_links(new["id"], old["id"]) == []
    state = client.get(_route(project["id"], old["id"], "end-state"), headers=auth_headers(token)).json()
    assert state["kind"] == "approved"


def test_a_successor_in_another_project_is_stored_without_a_link(client, admin_token):
    org, project, token = _setup(client, admin_token, "Withdraw Other Project Co")
    other = create_project(client, token, org["id"], "Second project")
    old = _approved(client, token, project["id"], "Old decision")
    new = _approved(client, token, other["id"], "New decision")

    done = _withdraw_naming(client, token, project["id"], old, new)
    assert done.status_code == 200, done.text
    assert done.json()["outcome"]["successor_id"] == new["id"]
    assert _supersedes_links(new["id"], old["id"]) == []


def test_restarting_a_withdrawn_decision_links_the_copy_to_it(client, admin_token):
    _, project, token = _setup(client, admin_token, "Withdraw Restart Co")
    old = _approved(client, token, project["id"], "Old decision")
    retired = client.post(
        _route(project["id"], old["id"], "withdraw"),
        json={"reason_id": _reason(client, token, project["id"], "retired")["id"]}, headers=auth_headers(token),
    )
    assert retired.status_code == 200, retired.text

    restarted = client.post(_route(project["id"], old["id"], "restart"), json={}, headers=auth_headers(token))
    assert restarted.status_code == 200, restarted.text
    copy_id = restarted.json()["restarted_as"]["id"]
    assert len(_supersedes_links(copy_id, old["id"])) == 1
