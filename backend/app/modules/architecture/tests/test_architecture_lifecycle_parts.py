"""
Module: test_architecture_lifecycle_parts

Pins the parts an Architecture diagram moves with (`modules.architecture.lifecycle_parts`, `services.lifecycle_parts`):
the preview of an approval and of a withdrawal, approving a diagram with its elements and connections in one action,
all or nothing when a part is refused, a shared part moved once, records of another owner left alone, one audit event per
record, and withdrawing a diagram with the parts nothing else uses.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.modules.architecture._shared import DIAGRAM_MANAGE_PERMISSION
from app.modules.architecture.tests._helpers import (
    add_member,
    machine_version,
    make_connection,
    make_diagram,
    make_element,
    make_org_element,
    place_all,
    project_base,
    setup,
    sound_machine,
)
from tests.conftest import auth_headers, create_project


def _world(client, admin_token, name):
    """A project with elements A, B and C, a connection A to B, and a diagram that places A and B (not C), all in Draft."""
    _org, project, token = setup(client, admin_token, name)
    pid = project["id"]
    a, b, c = (make_element(client, token, pid, n) for n in ("A", "B", "C"))
    link = make_connection(client, token, pid, a["id"], b["id"])
    diagram = place_all(client, token, pid, make_diagram(client, token, pid, "Context"), a["id"], b["id"])
    return project, token, a, b, c, link, diagram


def _parts(client, token, pid, diagram_id, action, artefact_type="architecture_diagram"):
    resp = client.get(
        f"/api/v1/projects/{pid}/artefacts/{artefact_type}/{diagram_id}/lifecycle-parts", params={"action": action},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["parts"]


def _approve(client, token, pid, diagram, *, cascade=True, expect=200):
    resp = client.post(
        f"{project_base(pid)}/diagrams/{diagram['id']}/status",
        json={"version": diagram["version"], "status": "active", "cascade_parts": cascade}, headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _status(client, token, pid, kind, record_id):
    return client.get(f"{project_base(pid)}/{kind}/{record_id}", headers=auth_headers(token)).json()["status"]


def _events(entity_id, action):
    with SessionLocal() as db:
        return list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == entity_id, AuditEvent.action == action)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))


def test_the_preview_lists_the_elements_a_diagram_places_and_the_connections_it_draws(client, admin_token):
    project, token, a, b, c, link, diagram = _world(client, admin_token, "Parts preview")
    rows = _parts(client, token, project["id"], diagram["id"], "approve")
    assert [(r["artefact_type"], r["code"]) for r in rows] == [
        ("architecture_element", a["unique_code"]), ("architecture_element", b["unique_code"]),
        ("architecture_connection", link["unique_code"]),
    ]
    assert c["unique_code"] not in {r["code"] for r in rows}
    assert all((r["state"], r["target"], r["blocked"], r["offered"], r["used_by"]) == ("draft", "active", None, True, []) for r in rows)


def test_a_diagram_with_parts_approves_them_in_one_action(client, admin_token):
    project, token, a, b, c, link, diagram = _world(client, admin_token, "Parts approve")
    pid = project["id"]
    assert _approve(client, token, pid, diagram)["status"] == "active"
    assert _status(client, token, pid, "elements", a["id"]) == "active"
    assert _status(client, token, pid, "elements", b["id"]) == "active"
    assert _status(client, token, pid, "connections", link["id"]) == "active"
    assert _status(client, token, pid, "elements", c["id"]) == "draft"
    assert _parts(client, token, pid, diagram["id"], "approve") == []


def test_without_the_option_only_the_diagram_moves(client, admin_token):
    project, token, a, _b, _c, link, diagram = _world(client, admin_token, "Parts diagram only")
    pid = project["id"]
    _approve(client, token, pid, diagram, cascade=False)
    assert _status(client, token, pid, "elements", a["id"]) == "draft"
    assert _status(client, token, pid, "connections", link["id"]) == "draft"


def test_the_option_is_refused_for_a_move_that_is_not_an_approval(client, admin_token):
    project, token, a, _b, _c, _link, diagram = _world(client, admin_token, "Parts not approval")
    pid = project["id"]
    resp = client.post(
        f"{project_base(pid)}/diagrams/{diagram['id']}/status",
        json={"version": diagram["version"], "status": "under_review", "cascade_parts": True}, headers=auth_headers(token),
    )
    assert resp.status_code == 422, resp.text
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "draft"
    assert _status(client, token, pid, "elements", a["id"]) == "draft"


def test_a_part_under_review_is_approved_and_an_active_part_is_left_alone(client, admin_token):
    project, token, a, b, _c, _link, diagram = _world(client, admin_token, "Parts mixed")
    pid, h = project["id"], auth_headers(token)
    client.post(f"{project_base(pid)}/elements/{a['id']}/status", json={"version": a["version"], "status": "under_review"}, headers=h)
    client.post(f"{project_base(pid)}/elements/{b['id']}/status", json={"version": b["version"], "status": "active"}, headers=h)
    rows = _parts(client, token, pid, diagram["id"], "approve")
    assert [r["code"] for r in rows if r["artefact_type"] == "architecture_element"] == [a["unique_code"]]
    _approve(client, token, pid, diagram)
    assert _status(client, token, pid, "elements", a["id"]) == "active"


def test_every_moved_record_has_one_audit_event_and_the_diagram_names_them(client, admin_token):
    project, token, a, b, _c, link, diagram = _world(client, admin_token, "Parts audit")
    pid = project["id"]
    _approve(client, token, pid, diagram)
    for record in (a, b, link):
        events = _events(record["id"], "status_changed")
        assert len(events) == 1 and (events[0].detail or {})["status"] == "active"
    summary = _events(diagram["id"], "parts_moved")
    assert len(summary) == 1
    detail = summary[0].detail or {}
    assert detail["action"] == "approve" and detail["count"] == 3
    assert set(detail["codes"]) == {a["unique_code"], b["unique_code"], link["unique_code"]}


def test_a_shared_part_is_reported_and_moved_once(client, admin_token):
    project, token, a, b, c, link, diagram = _world(client, admin_token, "Parts shared")
    pid = project["id"]
    other = place_all(client, token, pid, make_diagram(client, token, pid, "Other"), b["id"], c["id"])
    rows = {r["code"]: r for r in _parts(client, token, pid, diagram["id"], "approve")}
    assert rows[b["unique_code"]]["used_by"] == [other["unique_code"]]
    assert rows[a["unique_code"]]["used_by"] == []
    assert rows[link["unique_code"]]["used_by"] == []
    _approve(client, token, pid, diagram)
    assert _status(client, token, pid, "elements", b["id"]) == "active"
    assert len(_events(b["id"], "status_changed")) == 1
    assert _status(client, token, pid, "diagrams", other["id"]) == "draft"


def test_a_connection_another_diagram_draws_is_reported_as_shared(client, admin_token):
    project, token, a, b, _c, link, diagram = _world(client, admin_token, "Parts shared connection")
    pid = project["id"]
    other = place_all(client, token, pid, make_diagram(client, token, pid, "Other"), a["id"], b["id"])
    rows = {r["code"]: r for r in _parts(client, token, pid, diagram["id"], "approve")}
    assert rows[link["unique_code"]]["used_by"] == [other["unique_code"]]


def test_an_element_of_the_organisation_is_never_a_part_and_never_moved(client, admin_token):
    project, token, a, _b, _c, _link, diagram = _world(client, admin_token, "Parts org element")
    pid = project["id"]
    shared = make_org_element(client, token, project["organization_id"], "Platform")
    assert shared["status"] == "draft"
    with SessionLocal() as db:
        from app.modules.architecture.models import ArchitectureDiagramPlacement

        db.add(ArchitectureDiagramPlacement(diagram_id=diagram["id"], element_id=shared["id"], x=900, y=0, width=160, height=80))
        db.commit()
    titles = {r["title"] for r in _parts(client, token, pid, diagram["id"], "approve")}
    assert "Platform" not in titles and "A" in titles
    _approve(client, token, pid, diagram)
    org_after = client.get(
        f"/api/v1/orgs/{project['organization_id']}/modules/architecture/elements/{shared['id']}", headers=auth_headers(token),
    )
    assert org_after.status_code == 200, org_after.text
    assert org_after.json()["status"] == "draft"


def test_a_part_of_another_project_is_never_listed_or_moved(client, admin_token):
    project, token, a, _b, _c, _link, diagram = _world(client, admin_token, "Parts other project")
    pid = project["id"]
    elsewhere = create_project(client, token, project["organization_id"], "Parts other project 2")
    stranger = make_element(client, token, elsewhere["id"], "Stranger")
    with SessionLocal() as db:
        from app.modules.architecture.models import ArchitectureDiagramPlacement

        db.add(ArchitectureDiagramPlacement(diagram_id=diagram["id"], element_id=stranger["id"], x=900, y=0, width=160, height=80))
        db.commit()
    assert "Stranger" not in {r["title"] for r in _parts(client, token, pid, diagram["id"], "approve")}
    _approve(client, token, pid, diagram)
    assert _status(client, token, elsewhere["id"], "elements", stranger["id"]) == "draft"


def test_a_part_the_person_may_not_move_blocks_the_whole_action_and_names_it(client, admin_token):
    project, token, a, b, _c, link, diagram = _world(client, admin_token, "Parts blocked")
    pid, org_id = project["id"], project["organization_id"]
    user_id, member = add_member(client, token, org_id, pid, "layout@parts-blocked.example.com")
    role = client.post(
        f"/api/v1/orgs/{org_id}/custom-roles",
        json={"name": "Diagram only", "description": "", "scope": "project", "permissions": [DIAGRAM_MANAGE_PERMISSION]},
        headers=auth_headers(token),
    )
    assert role.status_code == 201, role.text
    granted = client.post(
        f"/api/v1/orgs/{org_id}/custom-roles/{role.json()['id']}/users/{user_id}", json={"project_id": pid}, headers=auth_headers(token),
    )
    assert granted.status_code == 204, granted.text
    rows = _parts(client, member, pid, diagram["id"], "approve")
    assert all(r["blocked"] for r in rows if r["artefact_type"] in ("architecture_element", "architecture_connection"))
    refused = _approve(client, member, pid, diagram, expect=403)
    assert a["unique_code"] in refused["detail"] and "cannot be approved with the record" in refused["detail"]
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "draft"
    assert _status(client, token, pid, "elements", a["id"]) == "draft"
    assert _approve(client, member, pid, diagram, cascade=False)["status"] == "active"


def test_a_child_is_listed_and_moved_before_its_parent(client, admin_token):
    project, token, _a, b, _c, _link, diagram = _world(client, admin_token, "Parts order")
    pid, h = project["id"], auth_headers(token)
    child = make_element(client, token, pid, "Child", parent_id=b["id"])
    diagram = place_all(client, token, pid, client.get(f"{project_base(pid)}/diagrams/{diagram['id']}", headers=h).json(), child["id"])
    titles = [r["title"] for r in _parts(client, token, pid, diagram["id"], "approve") if r["artefact_type"] == "architecture_element"]
    assert titles.index("Child") < titles.index("B")
    _approve(client, token, pid, diagram)
    assert _status(client, token, pid, "elements", child["id"]) == "active"
    assert _status(client, token, pid, "elements", b["id"]) == "active"


def test_a_part_reaches_the_approved_state_through_the_steps_a_type_needs(monkeypatch):
    """When the approved state is not a direct move, the route goes through the states between."""
    from unittest.mock import MagicMock

    from app.models.project import Project
    from app.modules.registry import LifecycleDefinition
    from app.services import lifecycle_parts
    from app.services.lifecycles import ResolvedLifecycle

    definition = LifecycleDefinition(
        label="Thing", path=("draft", "under_review", "active"), labels={},
        transitions={"draft": frozenset({"under_review"}), "under_review": frozenset({"active"}), "active": frozenset()},
    )
    resolved = ResolvedLifecycle(
        artefact_type="thing", module_key="thing", definition=definition, own=None, chosen=frozenset(), source="default",
        required=frozenset(), exempt=False, disabled=frozenset(),
    )
    monkeypatch.setattr(lifecycle_parts, "lifecycle_for", lambda *_args: resolved)
    db, project = MagicMock(spec=Session), MagicMock(spec=Project)
    assert lifecycle_parts._route(db, project, "thing", "draft", "active") == ["under_review", "active"]
    assert lifecycle_parts._route(db, project, "thing", "under_review", "active") == ["active"]
    assert lifecycle_parts._route(db, project, "thing", "active", "draft") is None


def test_a_state_machine_diagram_moves_with_its_element_and_that_elements_connections(client, admin_token):
    _org, project, token = setup(client, admin_token, "Parts machine")
    pid = project["id"]
    a, b = make_element(client, token, pid, "Motor"), make_element(client, token, pid, "Drive")
    link = make_connection(client, token, pid, a["id"], b["id"])
    machine, _states = sound_machine(client, token, pid, a["id"])
    rows = _parts(client, token, pid, machine["id"], "approve", "architecture_state_machine_diagram")
    assert [r["code"] for r in rows] == [a["unique_code"], link["unique_code"]]
    resp = client.post(
        f"{project_base(pid)}/state-machine-diagrams/{machine['id']}/status",
        json={"version": machine_version(client, token, pid, machine["id"]), "status": "active", "cascade_parts": True},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert _status(client, token, pid, "elements", a["id"]) == "active"
    assert _status(client, token, pid, "connections", link["id"]) == "active"
    assert _status(client, token, pid, "elements", b["id"]) == "draft"


def test_a_refusal_part_way_through_leaves_every_record_as_it_was(client, admin_token, monkeypatch):
    from app.modules.architecture import records

    project, token, a, b, _c, link, diagram = _world(client, admin_token, "Parts rollback")
    pid = project["id"]

    def refuse(*_args, **_kwargs):
        raise records.RuleError("This connection cannot move.", 409)

    monkeypatch.setattr(records, "change_connection_status", refuse)
    refused = _approve(client, token, pid, diagram, expect=409)
    assert link["unique_code"] in refused["detail"] and "This connection cannot move." in refused["detail"]
    monkeypatch.undo()
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "draft"
    assert _status(client, token, pid, "elements", a["id"]) == "draft"
    assert _status(client, token, pid, "elements", b["id"]) == "draft"
    assert _events(a["id"], "status_changed") == []


def _approved_world(client, admin_token, name):
    project, token, a, b, c, link, diagram = _world(client, admin_token, name)
    diagram = _approve(client, token, project["id"], diagram)
    return project, token, a, b, c, link, diagram


def _retired(client, token, pid):
    reasons = client.get(f"/api/v1/projects/{pid}/end-reasons", headers=auth_headers(token)).json()
    return next(r for r in reasons if r["kind"] == "retired")


def _withdraw(client, token, pid, diagram_id, parts, *, expect=200):
    resp = client.post(
        f"/api/v1/projects/{pid}/artefacts/architecture_diagram/{diagram_id}/withdraw",
        json={"reason_id": _retired(client, token, pid)["id"], "note": "Done", "parts": parts}, headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _refs(rows):
    return [{"artefact_type": r["artefact_type"], "id": r["id"]} for r in rows]


def test_withdrawing_a_diagram_offers_the_parts_nothing_else_uses(client, admin_token):
    project, token, a, b, c, link, diagram = _approved_world(client, admin_token, "Parts withdraw offer")
    pid = project["id"]
    other = place_all(client, token, pid, make_diagram(client, token, pid, "Other"), b["id"], c["id"])
    rows = {r["code"]: r for r in _parts(client, token, pid, diagram["id"], "withdraw")}
    assert rows[a["unique_code"]]["offered"] is True and rows[a["unique_code"]]["target"] == "withdrawn"
    assert rows[b["unique_code"]]["offered"] is False and rows[b["unique_code"]]["used_by"] == [other["unique_code"]]
    assert rows[link["unique_code"]]["offered"] is True


def test_withdrawing_with_parts_withdraws_them_with_the_same_reason(client, admin_token):
    project, token, a, b, _c, link, diagram = _approved_world(client, admin_token, "Parts withdraw")
    pid, h = project["id"], auth_headers(token)
    offered = [r for r in _parts(client, token, pid, diagram["id"], "withdraw") if r["offered"]]
    _withdraw(client, token, pid, diagram["id"], _refs(offered))
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "withdrawn"
    for kind, record in (("elements", a), ("elements", b), ("connections", link)):
        assert _status(client, token, pid, kind, record["id"]) == "withdrawn"
        end_state = client.get(
            f"/api/v1/projects/{pid}/artefacts/architecture_{kind[:-1]}/{record['id']}/end-state", headers=h,
        ).json()
        assert end_state["outcome"]["reason_kind"] == "retired" and end_state["outcome"]["note"] == "Done"
        assert end_state["outcome"]["successor_id"] is None
    assert len(_events(a["id"], "withdrawn")) == 1


def test_a_withdrawal_without_parts_leaves_them_in_force(client, admin_token):
    project, token, a, _b, _c, _link, diagram = _approved_world(client, admin_token, "Parts withdraw none")
    pid = project["id"]
    _withdraw(client, token, pid, diagram["id"], [])
    assert _status(client, token, pid, "elements", a["id"]) == "active"


def test_a_part_another_live_diagram_uses_is_refused_and_nothing_is_withdrawn(client, admin_token):
    project, token, a, b, c, _link, diagram = _approved_world(client, admin_token, "Parts withdraw shared")
    pid = project["id"]
    place_all(client, token, pid, make_diagram(client, token, pid, "Other"), b["id"], c["id"])
    refs = _refs([r for r in _parts(client, token, pid, diagram["id"], "withdraw") if r["code"] in (a["unique_code"], b["unique_code"])])
    refused = _withdraw(client, token, pid, diagram["id"], refs, expect=409)
    assert b["unique_code"] in refused["detail"] and "stays in force" in refused["detail"]
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "active"
    assert _status(client, token, pid, "elements", a["id"]) == "active"


def test_a_record_that_is_not_a_part_of_the_diagram_is_refused(client, admin_token):
    project, token, _a, _b, c, _link, diagram = _approved_world(client, admin_token, "Parts withdraw stranger")
    pid = project["id"]
    client.post(f"{project_base(pid)}/elements/{c['id']}/status", json={"version": c["version"], "status": "active"}, headers=auth_headers(token))
    refused = _withdraw(client, token, pid, diagram["id"], [{"artefact_type": "architecture_element", "id": c["id"]}], expect=422)
    assert "not an approved part" in refused["detail"]
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "active"


def test_a_part_whose_own_rules_refuse_the_withdrawal_stops_the_whole_action(client, admin_token):
    project, token, a, b, _c, _link, diagram = _approved_world(client, admin_token, "Parts withdraw child")
    pid = project["id"]
    child = make_element(client, token, pid, "Child", parent_id=b["id"], activate=True)
    assert child["status"] == "active"
    refs = _refs([r for r in _parts(client, token, pid, diagram["id"], "withdraw") if r["code"] in (a["unique_code"], b["unique_code"])])
    refused = _withdraw(client, token, pid, diagram["id"], refs, expect=409)
    assert b["unique_code"] in refused["detail"] and "child element(s) in use" in refused["detail"]
    assert _status(client, token, pid, "diagrams", diagram["id"]) == "active"
    assert _status(client, token, pid, "elements", a["id"]) == "active"


def test_a_type_with_no_parts_answers_an_empty_preview(client, admin_token):
    project, token, a, _b, _c, _link, _diagram = _world(client, admin_token, "Parts none")
    assert _parts(client, token, project["id"], a["id"], "approve", "architecture_element") == []
