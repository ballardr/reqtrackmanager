"""
Tests for lifecycle configuration (`services.lifecycles`, `routers.lifecycles`): the pure move rule over every
registered definition, the project and organisation settings, enforcement on a record's own transitions, nested
projects, exemptions, permissions and the audit trail.
"""

from __future__ import annotations

import itertools

import pytest

from app.models.audit import AuditEvent
from app.modules.registry import get_lifecycles
from app.services.lifecycles import effective_moves, table_from_enum, validate_definition
from tests.conftest import SessionLocal, auth_headers, create_org_admin_in, create_org_user, create_project, login

OQ = "/modules/context_strategy/open-questions"
_OPEN_QUESTION_FIELDS = {
    "question": "Should the fleet standardise on one battery vendor?", "context": "Two vendors qualify today.",
    "evidence": "A six-week lead-time gap.", "priority": "high", "due_date": "2026-10-15",
}


# --- the pure rule -----------------------------------------------------------------------------


@pytest.mark.parametrize("artefact_type", sorted(get_lifecycles()))
def test_every_registered_definition_is_valid(artefact_type):
    _, definition = get_lifecycles()[artefact_type]
    assert validate_definition(definition) == []


@pytest.mark.parametrize("artefact_type", sorted(get_lifecycles()))
def test_moves_with_every_subset_of_optional_states_off(artefact_type):
    """A turned-off state is never a target, a record in one still moves on, and every state keeps a way forward."""
    _, definition = get_lifecycles()[artefact_type]
    optional = definition.optional
    for size in range(len(optional) + 1):
        for off in itertools.combinations(optional, size):
            for state, base_next in definition.transitions.items():
                moves = effective_moves(definition, off, state)
                assert not set(moves) & set(off), (state, off)
                assert state not in moves
                # Every move is reachable through only turned-off states from a base move.
                for target, skipped in moves.items():
                    assert set(skipped) <= set(off)
                    assert target in {n for ns in definition.transitions.values() for n in ns}
                # An empty off set changes nothing.
                if not off:
                    assert set(moves) == set(base_next) - {state}
                    assert all(s == () for s in moves.values())
            # The end of the path stays reachable from the start.
            reachable, frontier = {definition.path[0]}, [definition.path[0]]
            while frontier:
                for nxt in effective_moves(definition, off, frontier.pop()):
                    if nxt not in reachable:
                        reachable.add(nxt)
                        frontier.append(nxt)
            assert definition.path[-1] in reachable or definition.path[-1] in off


def test_moves_step_over_a_turned_off_state_and_name_it():
    _, definition = get_lifecycles()["open_question"]
    assert effective_moves(definition, set(), "open") == {"investigating": (), "abandoned": ()}
    moves = effective_moves(definition, {"investigating"}, "open")
    assert moves == {"completed": ("investigating",), "abandoned": ()}


def test_a_record_parked_in_a_turned_off_state_still_moves_on():
    _, definition = get_lifecycles()["open_question"]
    assert "completed" in effective_moves(definition, {"investigating"}, "investigating")


def test_two_adjacent_states_off_are_both_stepped_over():
    _, definition = get_lifecycles()["risk"]
    off = {"treatment_planned", "treatment_in_progress"}
    assert effective_moves(definition, off, "assessed")["mitigated"] == ("treatment_planned", "treatment_in_progress")


def test_table_from_enum_keeps_every_state():
    from app.modules.decisions.enums import DecisionStatus

    table = table_from_enum({DecisionStatus.DRAFT: {DecisionStatus.UNDER_REVIEW}, DecisionStatus.UNDER_REVIEW: set()})
    assert table == {"draft": frozenset({"under_review"}), "under_review": frozenset()}


# --- fixtures and helpers ------------------------------------------------------------------------


def _enable(client, token, org_id, *modules: str) -> None:
    for key in modules:
        resp = client.put(f"/api/v1/orgs/{org_id}/modules/{key}", json={"enabled": True}, headers=auth_headers(token))
        assert resp.status_code == 200, resp.text


def _setup(client, admin_token, name: str, *modules: str, can_be_parent: bool = False):
    org, token = create_org_admin_in(client, admin_token, name)
    _enable(client, token, org["id"], *(modules or ("context_strategy",)))
    project = create_project(client, token, org["id"], f"{name} project", can_be_parent=can_be_parent or None)
    return org, project, token


def _project_role(client, org_admin_token, org_id, project_id, email, role) -> str:
    user_id = create_org_user(client, org_admin_token, org_id, email)
    resp = client.post(
        f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role},
        headers=auth_headers(org_admin_token),
    )
    assert resp.status_code == 204, resp.text
    return login(client, email, "Password123!")


def _put_project(client, token, project_id, artefact_type, disabled):
    return client.put(
        f"/api/v1/projects/{project_id}/lifecycles/{artefact_type}", json={"disabled_states": disabled},
        headers=auth_headers(token),
    )


def _get_project(client, token, project_id) -> dict:
    resp = client.get(f"/api/v1/projects/{project_id}/lifecycles", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _entry(payload: dict, artefact_type: str) -> dict:
    return next(x for x in payload["lifecycles"] if x["artefact_type"] == artefact_type)


def _open_question(client, token, project_id) -> str:
    resp = client.post(
        f"/api/v1/projects/{project_id}/modules/context_strategy/open-questions",
        json=_OPEN_QUESTION_FIELDS, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _post_oq(client, token, project_id, open_question_id, action, **body):
    return client.post(
        f"/api/v1/projects/{project_id}/modules/context_strategy/open-questions/{open_question_id}/{action}",
        json=body, headers=auth_headers(token),
    )


def _set_required(client, token, org_id, artefact_type, states):
    return client.put(
        f"/api/v1/orgs/{org_id}/lifecycles/{artefact_type}", json={"required_states": states}, headers=auth_headers(token)
    )


# --- project settings ----------------------------------------------------------------------------


def test_default_project_uses_every_state(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Default Co")
    payload = _get_project(client, token, project["id"])
    entry = _entry(payload, "open_question")
    assert entry["disabled"] == [] and entry["own_disabled"] is None and entry["source"] == "default"
    assert set(entry["transitions"]["open"]) == {"investigating", "abandoned"}
    assert [s["key"] for s in entry["path"]][:2] == ["open", "investigating"]
    assert {s["key"] for s in entry["off_path"]} == {"abandoned"}
    assert payload["can_manage"] is True


def test_a_module_the_project_cannot_use_is_left_out(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Module Gate Co")
    types = {x["artefact_type"] for x in _get_project(client, token, project["id"])["lifecycles"]}
    assert "open_question" in types and "decision" not in types and "risk" not in types


def test_turning_a_state_off_lets_an_open_question_skip_it(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Skip Co")
    open_question = _open_question(client, token, project["id"])
    assert _post_oq(client, token, project["id"], open_question, "resolve").status_code == 409

    resp = _put_project(client, token, project["id"], "open_question", ["investigating"])
    assert resp.status_code == 200, resp.text
    entry = _entry(resp.json(), "open_question")
    assert entry["disabled"] == ["investigating"] and entry["own_disabled"] == ["investigating"]
    assert set(entry["transitions"]["open"]) == {"completed", "abandoned"}

    investigate = _post_oq(client, token, project["id"], open_question, "investigate")
    assert investigate.status_code == 409 and "turned off" in investigate.json()["detail"]
    resolved = _post_oq(client, token, project["id"], open_question, "resolve")
    assert resolved.status_code == 200 and resolved.json()["status"] == "completed"


def test_turning_a_state_back_on_restores_the_path(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Restore Co")
    _put_project(client, token, project["id"], "open_question", ["investigating"])
    resp = _put_project(client, token, project["id"], "open_question", [])
    assert _entry(resp.json(), "open_question")["disabled"] == []
    open_question = _open_question(client, token, project["id"])
    assert _post_oq(client, token, project["id"], open_question, "resolve").status_code == 409


def test_a_record_in_a_state_later_turned_off_can_still_move_on(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Parked Co")
    open_question = _open_question(client, token, project["id"])
    assert _post_oq(client, token, project["id"], open_question, "investigate").status_code == 200
    _put_project(client, token, project["id"], "open_question", ["investigating"])
    assert _post_oq(client, token, project["id"], open_question, "resolve").status_code == 200


def test_a_state_that_is_not_optional_is_refused(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Not Optional Co")
    assert _put_project(client, token, project["id"], "open_question", ["completed"]).status_code == 422
    assert _put_project(client, token, project["id"], "open_question", ["open"]).status_code == 422
    assert _put_project(client, token, project["id"], "nonsense", []).status_code == 404


def test_only_project_administrators_may_change_it(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Permission Co")
    manager = _project_role(client, token, org["id"], project["id"], "lc-manager@example.com", "project_manager")
    member = _project_role(client, token, org["id"], project["id"], "lc-member@example.com", "member")
    administrator = _project_role(
        client, token, org["id"], project["id"], "lc-admin@example.com", "project_administrator"
    )
    assert _put_project(client, member, project["id"], "open_question", ["investigating"]).status_code == 403
    assert _put_project(client, administrator, project["id"], "open_question", ["investigating"]).status_code == 200
    # A project manager holds the administrator role too, so it may change the setting as well.
    assert _put_project(client, manager, project["id"], "open_question", ["investigating"]).status_code == 200
    assert _get_project(client, member, project["id"])["can_manage"] is False
    assert _entry(_get_project(client, member, project["id"]), "open_question")["disabled"] == ["investigating"]


def test_the_change_is_audited_with_the_values_before_and_after(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Audit Co")
    _put_project(client, token, project["id"], "open_question", ["investigating"])
    db = SessionLocal()
    try:
        event = db.query(AuditEvent).filter(
            AuditEvent.entity_type == "lifecycle_settings", AuditEvent.project_id == project["id"]
        ).one()
        assert event.action == "updated"
        assert event.detail == {
            "artefact_type": "open_question", "disabled_states": ["investigating"], "inherits": False,
            "before": {"disabled_states": None}, "after": {"disabled_states": ["investigating"]},
        }
    finally:
        db.close()


# --- nested projects -----------------------------------------------------------------------------


def test_a_child_without_a_choice_uses_its_nearest_ancestors(client, admin_token):
    org, parent, token = _setup(client, admin_token, "Lifecycle Nested Co", can_be_parent=True)
    child = create_project(client, token, org["id"], "Child", parent_project_id=parent["id"])
    _put_project(client, token, parent["id"], "open_question", ["investigating"])
    entry = _entry(_get_project(client, token, child["id"]), "open_question")
    assert entry["disabled"] == ["investigating"] and entry["source"] == "parent_project" and entry["own_disabled"] is None

    # An own choice, even an empty one, ends the inheritance.
    _put_project(client, token, child["id"], "open_question", [])
    entry = _entry(_get_project(client, token, child["id"]), "open_question")
    assert entry["disabled"] == [] and entry["source"] == "project"

    # `null` follows the ancestor again.
    resp = _put_project(client, token, child["id"], "open_question", None)
    assert _entry(resp.json(), "open_question")["disabled"] == ["investigating"]


# --- organisation requirement and exemption -------------------------------------------------------


def test_an_organisation_requirement_locks_the_state_for_every_project(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Required Co", can_be_parent=True)
    child = create_project(client, token, org["id"], "Child", parent_project_id=project["id"])
    open_question = _open_question(client, token, project["id"])
    _put_project(client, token, project["id"], "open_question", ["investigating"])

    assert _set_required(client, token, org["id"], "open_question", ["investigating"]).status_code == 200
    entry = _entry(_get_project(client, token, project["id"]), "open_question")
    # The project's stored choice is kept but no longer applies.
    assert entry["required"] == ["investigating"] and entry["disabled"] == [] and entry["own_disabled"] == ["investigating"]
    assert _entry(_get_project(client, token, child["id"]), "open_question")["required"] == ["investigating"]
    assert _post_oq(client, token, project["id"], open_question, "resolve").status_code == 409

    refused = _put_project(client, token, project["id"], "open_question", ["investigating"])
    assert refused.status_code == 409 and "requires" in refused.json()["detail"]

    # Removing the requirement gives the project's own choice back.
    _set_required(client, token, org["id"], "open_question", [])
    assert _entry(_get_project(client, token, project["id"]), "open_question")["disabled"] == ["investigating"]


def test_an_exempt_project_may_turn_the_required_state_off(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Exempt Co")
    other = create_project(client, token, org["id"], "Other")
    _set_required(client, token, org["id"], "open_question", ["investigating"])
    resp = client.post(
        f"/api/v1/orgs/{org['id']}/lifecycles/open_question/exemptions",
        json={"project_id": project["id"], "include_children": False}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    entry = next(x for x in resp.json() if x["artefact_type"] == "open_question")
    assert entry["exemptions"][0]["project_id"] == project["id"] and entry["required"] == ["investigating"]

    assert _put_project(client, token, project["id"], "open_question", ["investigating"]).status_code == 200
    assert _entry(_get_project(client, token, project["id"]), "open_question")["exempt"] is True
    assert _put_project(client, token, other["id"], "open_question", ["investigating"]).status_code == 409

    gone = client.delete(
        f"/api/v1/orgs/{org['id']}/lifecycles/open_question/exemptions/{project['id']}", headers=auth_headers(token)
    )
    assert gone.status_code == 200
    # The stored choice stays but the requirement binds again.
    assert _entry(_get_project(client, token, project["id"]), "open_question")["disabled"] == []


def test_an_exemption_covers_children_only_when_asked(client, admin_token):
    org, parent, token = _setup(client, admin_token, "Lifecycle Exempt Children Co", can_be_parent=True)
    child = create_project(client, token, org["id"], "Child", parent_project_id=parent["id"])
    _set_required(client, token, org["id"], "open_question", ["investigating"])
    url = f"/api/v1/orgs/{org['id']}/lifecycles/open_question/exemptions"
    client.post(url, json={"project_id": parent["id"], "include_children": False}, headers=auth_headers(token))
    assert _entry(_get_project(client, token, child["id"]), "open_question")["exempt"] is False
    client.post(url, json={"project_id": parent["id"], "include_children": True}, headers=auth_headers(token))
    assert _entry(_get_project(client, token, child["id"]), "open_question")["exempt"] is True
    assert _entry(_get_project(client, token, parent["id"]), "open_question")["exempt"] is True


def test_organisation_endpoints_validate_and_reach_only_their_own_organisation(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Org Rules Co")
    other_org, other_project, other_token = _setup(client, admin_token, "Lifecycle Other Org Co")
    assert _set_required(client, token, org["id"], "open_question", ["completed"]).status_code == 422
    assert _set_required(client, token, org["id"], "unknown", []).status_code == 404
    url = f"/api/v1/orgs/{org['id']}/lifecycles/open_question/exemptions"
    foreign = client.post(url, json={"project_id": other_project["id"]}, headers=auth_headers(token))
    assert foreign.status_code == 404
    assert client.get(f"/api/v1/orgs/{org['id']}/lifecycles", headers=auth_headers(other_token)).status_code in (403, 404)
    listing = client.get(f"/api/v1/orgs/{org['id']}/lifecycles", headers=auth_headers(token))
    assert listing.status_code == 200
    assert {x["artefact_type"] for x in listing.json()} == {
            "requirement", "open_question", "strategy", "guiding_principle",
            "project_stage", "component_stage", "project_compliance_requirement",
        }
    assert other_org["id"] != org["id"]


def test_organisation_settings_need_the_organisation_permission(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Org Permission Co")
    administrator = _project_role(
        client, token, org["id"], project["id"], "lc-org-admin@example.com", "project_administrator"
    )
    assert client.get(f"/api/v1/orgs/{org['id']}/lifecycles", headers=auth_headers(administrator)).status_code == 403
    assert _set_required(client, administrator, org["id"], "open_question", ["investigating"]).status_code == 403


def test_required_state_changes_are_audited(client, admin_token):
    org, _, token = _setup(client, admin_token, "Lifecycle Org Audit Co")
    _set_required(client, token, org["id"], "open_question", ["investigating"])
    db = SessionLocal()
    try:
        event = db.query(AuditEvent).filter(
            AuditEvent.entity_type == "lifecycle_settings", AuditEvent.organization_id == org["id"]
        ).one()
        assert event.detail == {
            "artefact_type": "open_question", "required_states": ["investigating"],
            "before": {"required_states": []}, "after": {"required_states": ["investigating"]},
        }
    finally:
        db.close()


# --- other types ---------------------------------------------------------------------------------


def test_a_decision_goes_from_draft_to_approved_behind_the_approver(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Decision Co", "decisions")
    base = f"/api/v1/projects/{project['id']}/modules/decisions"
    types = client.get(f"{base}/decision-types", headers=auth_headers(token)).json()
    decision = client.post(
        base, json={"title": "Use Postgres", "decision_statement": "We will.", "decision_type_id": types[0]["id"]},
        headers=auth_headers(token),
    ).json()
    approve = f"{base}/{decision['id']}/approve"
    assert client.post(approve, json={}, headers=auth_headers(token)).status_code == 409

    assert _put_project(client, token, project["id"], "decision", ["under_review"]).status_code == 200
    member = _project_role(client, token, org["id"], project["id"], "lc-decision-member@example.com", "member")
    assert client.post(approve, json={}, headers=auth_headers(member)).status_code == 403
    approved = client.post(approve, json={}, headers=auth_headers(token))
    assert approved.status_code == 200 and approved.json()["status"] == "approved"


def test_a_skipped_risk_state_still_applies_its_checks(client, admin_token):
    _, project, token = _setup(client, admin_token, "Lifecycle Risk Co", "risk_management")
    _put_project(client, token, project["id"], "risk", ["treatment_planned", "treatment_in_progress"])
    entry = _entry(_get_project(client, token, project["id"]), "risk")
    assert "mitigated" in entry["transitions"]["assessed"]
    assert "treatment_planned" not in entry["transitions"]["assessed"]


# --- bundles and templates -----------------------------------------------------------------------


def test_project_bundle_round_trip_keeps_the_choice(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Bundle Co")
    _put_project(client, token, project["id"], "open_question", ["investigating"])
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Imported lifecycle project"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    new_id = imported.json()["project"]["id"]
    entry = _entry(_get_project(client, token, new_id), "open_question")
    assert entry["own_disabled"] == ["investigating"] and entry["disabled"] == ["investigating"]


def test_an_imported_choice_never_turns_off_a_required_state(client, admin_token):
    org, project, token = _setup(client, admin_token, "Lifecycle Bundle Required Co")
    _put_project(client, token, project["id"], "open_question", ["investigating"])
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    _set_required(client, token, org["id"], "open_question", ["investigating"])
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Imported under requirement"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    entry = _entry(_get_project(client, token, imported.json()["project"]["id"]), "open_question")
    assert entry["disabled"] == [] and entry["required"] == ["investigating"]


def test_a_bundle_state_that_cannot_be_turned_off_is_skipped_with_a_warning(client, admin_token):
    import io
    import json
    import zipfile

    org, project, token = _setup(client, admin_token, "Lifecycle Bundle Warn Co")
    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    source = zipfile.ZipFile(io.BytesIO(export.content))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name in source.namelist():
            data = source.read(name)
            if name == "project.json":
                body = json.loads(data)
                body["lifecycles"] = [
                    {"artefact_type": "open_question", "disabled_states": ["completed", "investigating"]},
                    {"artefact_type": "no_such_type", "disabled_states": []},
                ]
                data = json.dumps(body).encode()
            out.writestr(name, data)
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Imported with warnings"},
        files={"file": ("bundle.zip", buffer.getvalue(), "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    warnings = " ".join(imported.json().get("warnings", []))
    assert "cannot be turned off" in warnings and "unknown record type" in warnings
    entry = _entry(_get_project(client, token, imported.json()["project"]["id"]), "open_question")
    assert entry["disabled"] == ["investigating"]


def test_a_project_made_from_a_template_passes_the_choice_on(client, admin_token):
    org, template, token = _setup(client, admin_token, "Lifecycle Template Co")
    _put_project(client, token, template["id"], "open_question", ["investigating"])
    client.patch(f"/api/v1/projects/{template['id']}", json={"is_template": True}, headers=auth_headers(token))
    created = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "From template", "summary": "", "template_project_id": template["id"]},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    assert _entry(_get_project(client, token, created.json()["id"]), "open_question")["disabled"] == ["investigating"]


def test_organisation_bundle_round_trip_keeps_requirements_and_exemptions(client, admin_token):
    from app.models.lifecycle import OrganizationLifecycleExemption, OrganizationLifecycleRequirement

    org, project, token = _setup(client, admin_token, "Lifecycle Org Bundle Co")
    _set_required(client, token, org["id"], "open_question", ["investigating"])
    client.post(
        f"/api/v1/orgs/{org['id']}/lifecycles/open_question/exemptions",
        json={"project_id": project["id"], "include_children": True}, headers=auth_headers(token),
    )
    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert export.status_code == 200, export.text
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Lifecycle Org Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    new_org_id = imported.json()["organization"]["id"]
    db = SessionLocal()
    try:
        requirements = db.query(OrganizationLifecycleRequirement).filter_by(organization_id=new_org_id).all()
        assert [(r.artefact_type, r.state) for r in requirements] == [("open_question", "investigating")]
        exemptions = db.query(OrganizationLifecycleExemption).filter_by(organization_id=new_org_id).all()
        assert len(exemptions) == 1 and exemptions[0].include_children is True
        assert str(exemptions[0].project_id) != project["id"]
    finally:
        db.close()
