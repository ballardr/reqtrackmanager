"""`GET /projects/{id}/configuration`: the sections a project offers, the effective values each returns (inheritance, hidden
organisation defaults, modules that are off), the permission each section applies (the permission of the existing read it
repeats), a withheld section named with its reason, no secret or integration value in any section, and the guard that every
module declares its sections or a reason."""

from __future__ import annotations

import json

import pytest

from app.modules.registry import get_module_registry
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

PASSWORD = "Password123!"
MODULE_KEYS = ("architecture", "decisions", "compliance", "context_strategy", "product_feedback", "risk_management", "stakeholders", "traceability")

#: Each core section's existing read: `(address, route, who the route admits without a project role)`.
CORE_READS: tuple[tuple[str, str, bool], ...] = (
    ("general", "/api/v1/projects/{p}", True),
    ("hierarchy", "/api/v1/projects/{p}/ancestors", True),
    ("modules", "/api/v1/projects/{p}/modules", True),
    ("my_roles", "/api/v1/projects/{p}/my-roles", True),
    ("structure", "/api/v1/projects/{p}/components", False),
    ("stages", "/api/v1/projects/{p}/stages", False),
    ("types", "/api/v1/projects/{p}/action-types", False),
    ("lifecycles", "/api/v1/projects/{p}/lifecycles", False),
    ("approvals", "/api/v1/projects/{p}/approval-separation", False),
    ("code_prefixes", "/api/v1/projects/{p}/code-prefixes", False),
    ("link_types", "/api/v1/projects/{p}/link-types", True),
    ("terminology", "/api/v1/projects/{p}/nav-labels", False),
    ("tags", "/api/v1/projects/{p}/tags", False),
    ("external_systems", "/api/v1/projects/{p}/external-systems", False),
)


def _read(client, token, project_id, expected=200, **params):
    resp = client.get(f"/api/v1/projects/{project_id}/configuration", params=params, headers=auth_headers(token))
    assert resp.status_code == expected, resp.text
    return resp.json()


def _person(client, admin, org_id, project_id, email, role="member", org_role="member"):
    user_id = create_org_user(client, admin, org_id, email, role=org_role)
    if project_id is not None:
        resp = client.post(f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(admin))
        assert resp.status_code == 204, resp.text
    return login(client, email, PASSWORD)


def _enable(client, admin, org_id, *keys):
    for key in keys:
        resp = client.put(f"/api/v1/orgs/{org_id}/modules/{key}", json={"enabled": True}, headers=auth_headers(admin))
        assert resp.status_code == 200, resp.text


def test_every_core_section_reads_for_a_project_manager(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config One")
    body = _read(client, admin_token, project["id"])
    assert body["project"] == {"id": project["id"], "code": project["code"], "name": "Config One"}
    assert body["withheld"] == []
    for address, _route, _open in CORE_READS:
        assert address in body["sections"], address
    assert {"scoring"} <= set(body["sections"])
    assert all(entry["readable"] for entry in body["available"])


def test_the_sections_option_limits_the_answer_and_an_unknown_section_is_refused(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Pick")
    body = _read(client, admin_token, project["id"], sections="stages, code_prefixes")
    assert list(body["sections"]) == ["stages", "code_prefixes"]
    assert len(body["available"]) > 2
    refused = client.get(f"/api/v1/projects/{project['id']}/configuration", params={"sections": "stages,nonsense"}, headers=auth_headers(admin_token))
    assert refused.status_code == 422
    assert "nonsense" in refused.text and "stages" in refused.text


def test_stage_values_say_status_and_carry_the_workflow(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Stages")
    stages = _read(client, admin_token, project["id"], sections="stages")["sections"]["stages"]
    stage = stages["stages"][0]
    assert {"status", "status_type", "workflow", "current"} <= set(stage)
    assert "phase_name" not in stage and "phase_id" not in stage
    workflow = next(w for w in stages["workflows"] if w["id"] == stage["workflow_id"])
    assert stage["status"] in [s["name"] for s in workflow["statuses"]]


def test_a_member_without_the_right_to_manage_reads_the_sections_a_member_may_read(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Member")
    member = _person(client, admin_token, org_id, project["id"], "member1@example.com")
    body = _read(client, member, project["id"])
    assert body["withheld"] == []
    assert body["sections"]["my_roles"]["can_manage_settings"] is False
    assert body["sections"]["general"]["member_role_visibility"]["caller_can_see_roles"] is False


def test_an_organisation_administrator_without_a_project_role_gets_the_sections_the_existing_reads_allow(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Org Admin")
    outsider = _person(client, admin_token, org_id, None, "orgadmin2@example.com", org_role="org_admin")
    body = _read(client, outsider, project["id"])
    readable = {e["section"] for e in body["available"] if e["readable"]}
    for address, route, open_without_role in CORE_READS:
        direct = client.get(route.format(p=project["id"]), headers=auth_headers(outsider)).status_code
        assert (direct == 200) == open_without_role, (address, route, direct)
        assert (address in readable) == open_without_role, address
    withheld = {w["section"]: w["reason"] for w in body["withheld"]}
    assert "structure" in withheld and "role in the project" in withheld["structure"]
    assert set(withheld) == {e["section"] for e in body["available"] if not e["readable"]}
    assert "structure" not in body["sections"]


def test_a_person_with_no_access_to_the_project_is_refused(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Closed")
    stranger = _person(client, admin_token, org_id, None, "stranger@example.com")
    _read(client, stranger, project["id"], expected=403)


def test_a_module_that_is_off_has_no_sections_and_an_enabled_one_adds_its_own(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Modules")
    before = {e["section"] for e in _read(client, admin_token, project["id"])["available"]}
    assert not any(a.startswith("risk_management.") for a in before)
    _enable(client, admin_token, org_id, "risk_management")
    after = _read(client, admin_token, project["id"])
    assert "risk_management.risk_types" in {e["section"] for e in after["available"]}
    assert [t["name"] for t in after["sections"]["risk_management.risk_types"]]


def test_every_module_section_reads_and_follows_its_sub_component(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config All Modules")
    _enable(client, admin_token, org_id, *MODULE_KEYS)
    body = _read(client, admin_token, project["id"])
    addresses = {e["section"] for e in body["available"]}
    for key in MODULE_KEYS:
        assert any(a.startswith(f"{key}.") for a in addresses), key
    assert body["withheld"] == []
    assert body["sections"]["decisions.decision_types"]


def test_organisation_defaults_a_project_hid_are_left_out_and_a_child_follows_its_parent(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Config Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Config Child", parent_project_id=parent["id"])
    org_types = client.get(f"/api/v1/orgs/{org_id}/requirement-types", headers=auth_headers(admin_token)).json()
    hidden = org_types[0]
    resp = client.delete(f"/api/v1/projects/{parent['id']}/requirement-types/{hidden['id']}", headers=auth_headers(admin_token))
    assert resp.status_code in (200, 204), resp.text
    names = [t["name"] for t in _read(client, admin_token, parent["id"], sections="types")["sections"]["types"]["requirement_types"]]
    assert hidden["name"] not in names and len(names) == len(org_types) - 1
    inherited = _read(client, admin_token, child["id"], sections="hierarchy")["sections"]["hierarchy"]
    assert inherited["parent_project_id"] == parent["id"]


def test_no_section_carries_a_secret_a_credential_or_an_integration_setting(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Hygiene")
    _enable(client, admin_token, org_id, *MODULE_KEYS)
    systems = client.get(f"/api/v1/orgs/{org_id}/external-systems", headers=auth_headers(admin_token)).json()
    text = json.dumps(_read(client, admin_token, project["id"])).lower()
    for forbidden in ("password", "secret", "token", "api_key", "credential", "webhook", "url_template"):
        assert forbidden not in text, forbidden
    for system in systems:
        for template in (system.get("url_template"),):
            if template:
                assert template.lower() not in text


def test_a_token_limited_to_other_projects_and_another_organisation_are_refused(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config Token")
    other = create_project(client, admin_token, org_id, "Config Token Other")
    made = client.post(
        "/api/v1/me/pats", json={"name": "scoped", "allowed_organization_ids": [org_id], "allowed_project_ids": [project["id"]]},
        headers=auth_headers(admin_token),
    )
    assert made.status_code == 201, made.text
    pat = made.json()["token"]
    _read(client, pat, project["id"])
    _read(client, pat, other["id"], expected=403)
    _org, outsider = create_org_admin_in(client, admin_token, "Elsewhere Config Org")
    _read(client, outsider, project["id"], expected=403)


def test_a_child_project_with_no_action_types_of_its_own_reads_its_parent_s(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Config Types Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Config Types Child", parent_project_id=parent["id"])
    own = _read(client, admin_token, parent["id"], sections="types")["sections"]["types"]["action_types"]
    inherited = _read(client, admin_token, child["id"], sections="types")["sections"]["types"]["action_types"]
    assert own and [t["name"] for t in inherited] == [t["name"] for t in own]


def test_the_configuration_is_read_only(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Config ReadOnly")
    resp = client.put(f"/api/v1/projects/{project['id']}/configuration", json={}, headers=auth_headers(admin_token))
    assert resp.status_code == 405


@pytest.mark.parametrize("key", sorted(get_module_registry()))
def test_every_module_declares_configuration_sections_or_a_reason(key):
    definition = get_module_registry()[key]
    assert bool(definition.configuration_sections) != bool(definition.no_configuration), (
        f"Module {key!r} needs `configuration_sections` or `no_configuration` (a reason), not both and not neither."
    )
    if definition.no_configuration is not None:
        assert definition.no_configuration.strip()
    keys = [s.key for s in definition.configuration_sections]
    assert len(keys) == len(set(keys))
    for section in definition.configuration_sections:
        assert section.sub_component is None or section.sub_component in {s.key for s in definition.sub_components}
