"""Tests for an Enforced governance profile keeping the module and its parts switched on (`modules.traceability.hold`,
`ModuleDefinition.hold_provider`): projects already off and new ones, the locked switches and their refusal, release by
mode, exemption, targets and deletion, the organisation's floor, required groups reaching a held project, the warnings
before the module is switched off (organisation and server level), the project list's module filter and the profile
screen's account of what is not in effect."""

from __future__ import annotations

import uuid as uuid_lib

import pytest

from app.database import SessionLocal
from app.models.enums import ProjectRole
from app.modules import registry
from app.modules.traceability._shared import (
    CROSS_PROJECT_TRACEABILITY,
    REQUIRED_GROUPS,
    TRACEABILITY_EXCEPTIONS,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
)
from app.modules.traceability.tests.test_governance_profiles import _choose, _exempt
from app.modules.traceability.tests.test_governance_required_groups import STAKEHOLDER, World
from tests.conftest import auth_headers, create_org_admin_in, create_project

PARTS = [sub.key for sub in registry.get_module_registry()[TRACEABILITY_MODULE_KEY].sub_components]


@pytest.fixture
def world(client, admin_token):
    return World(client, admin_token, f"Enforced Hold {uuid_lib.uuid4().hex[:8]}")


def _project_url(project_id: str) -> str:
    return f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}"


def _org_url(world: World) -> str:
    return f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}"


def _switch(world: World, project_id: str, enabled: bool, *, part: str | None = None, status: int = 200) -> dict:
    tail = "/enablement" if part is None else f"/subcomponents/{part}"
    resp = world.client.put(_project_url(project_id) + tail, json={"enabled": enabled}, headers=world.headers)
    assert resp.status_code == status, resp.text
    return resp.json()


def _module_state(world: World, project_id: str) -> dict:
    resp = world.client.get(_project_url(project_id) + "/enablement", headers=world.headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _parts(world: World, project_id: str) -> dict[str, dict]:
    resp = world.client.get(_project_url(project_id) + "/subcomponents", headers=world.headers)
    assert resp.status_code == 200, resp.text
    return {row["subcomponent_key"]: row for row in resp.json()}


def _in_effect(project_id: str) -> tuple[bool, set[str]]:
    """The module's effective state and the parts in effect, as every gate resolves them."""
    db = SessionLocal()
    try:
        pid = uuid_lib.UUID(project_id)
        module_on = registry.is_module_enabled_for_project(db, pid, TRACEABILITY_MODULE_KEY)
        return module_on, {
            key for key in PARTS if registry.is_module_subcomponent_enabled(db, pid, TRACEABILITY_MODULE_KEY, key)
        }
    finally:
        db.close()


def _all_off(world: World, project_id: str) -> None:
    """The project's own switches: every part off, then the module."""
    for part in PARTS:
        _switch(world, project_id, False, part=part)
    _switch(world, project_id, False)


def _update(world: World, profile_id: str, **changes) -> None:
    resp = world.client.patch(world.url(profile_id), json=changes, headers=world.headers)
    assert resp.status_code == 200, resp.text


# --- the hold ------------------------------------------------------------------------------------


def test_an_enforced_profile_switches_the_module_and_every_part_on_where_they_were_off(world):
    project_id = world.project["id"]
    _all_off(world, project_id)
    assert _in_effect(project_id) == (False, set())
    world.profile(name="Safety rules")
    module_on, parts = _in_effect(project_id)
    assert module_on
    # Cross-project traceability and exceptions need traceability rules, which is kept on with them.
    assert parts == set(PARTS)
    state = _module_state(world, project_id)
    assert state["effective_enabled"] is True
    assert state["project_override_enabled"] is False
    assert state["kept_on_by"] == ["Safety rules"]
    assert state["kept_on_label"] == "Enforced governance profile"
    shown = _parts(world, project_id)
    assert shown[TRACEABILITY_MATRICES]["effective_enabled"] is True
    assert shown[TRACEABILITY_MATRICES]["kept_on_by"] == ["Safety rules"]
    assert world.client.get(_project_url(project_id) + "/profiles", headers=world.headers).status_code == 200


def test_a_new_project_is_held_even_when_the_organisation_default_is_off(world):
    resp = world.client.put(_org_url(world), json={"enabled": True, "default_project_enabled": False}, headers=world.headers)
    assert resp.status_code == 200, resp.text
    world.profile()
    project = create_project(world.client, world.token, world.org_id, "Later")
    module_on, parts = _in_effect(project["id"])
    assert module_on and parts == set(PARTS)


def test_the_locked_switches_refuse_to_go_off_and_name_the_profiles(world):
    project_id = world.project["id"]
    world.profile(name="Beta")
    world.profile(name="Alpha")
    refused = _switch(world, project_id, False, status=409)
    assert "Enforced governance profiles Alpha, Beta" in refused["detail"]
    for part in (TRACEABILITY_MATRICES, TRACEABILITY_EXCEPTIONS, CROSS_PROJECT_TRACEABILITY):
        assert "Alpha, Beta" in _switch(world, project_id, False, part=part, status=409)["detail"]
    assert _in_effect(project_id) == (True, set(PARTS))
    # Switching on stores the project's choice, which applies once released.
    _switch(world, project_id, True)
    _switch(world, project_id, True, part=TRACEABILITY_MATRICES)


@pytest.mark.parametrize("release", ["mode", "exemption", "targets", "deletion"])
def test_the_project_switch_applies_again_when_the_profile_releases_it(world, release):
    project_id = world.project["id"]
    _all_off(world, project_id)
    profile = world.profile()
    assert _in_effect(project_id)[0]
    if release == "mode":
        _update(world, profile["id"], mode="default")
    elif release == "exemption":
        _exempt(world.client, world.token, world.org_id, profile["id"], project_id)
    elif release == "targets":
        other = create_project(world.client, world.token, world.org_id, "Other")
        world.targets(profile["id"], "selected_projects", [{"project_id": other["id"]}])
    else:
        assert world.client.delete(world.url(profile["id"]), headers=world.headers).status_code == 204
    assert _in_effect(project_id) == (False, set())
    assert _module_state(world, project_id)["kept_on_by"] == []
    _switch(world, project_id, True)


@pytest.mark.parametrize("mode", ["default", "opt_in"])
def test_a_default_or_opt_in_profile_locks_nothing(world, mode):
    project_id = world.project["id"]
    profile = world.profile(mode=mode)
    if mode == "opt_in":
        _choose(world.client, world.token, project_id, profile["id"], True)
    assert _module_state(world, project_id)["kept_on_by"] == []
    _switch(world, project_id, False, part=TRACEABILITY_MATRICES)
    _switch(world, project_id, False)
    assert _in_effect(project_id) == (False, set())


def test_a_parent_target_holds_nested_projects(world):
    parent = create_project(world.client, world.token, world.org_id, "Parent", can_be_parent=True)
    child = create_project(world.client, world.token, world.org_id, "Child", parent_project_id=parent["id"])
    _all_off(world, child["id"])
    world.profile(target_kind="selected_projects", targets=[{"project_id": parent["id"], "include_children": True}])
    assert _in_effect(child["id"])[0]
    assert _module_state(world, world.project["id"])["kept_on_by"] == []


def test_the_organisation_switches_and_entitlement_stay_the_floor(world, admin_token):
    project_id = world.project["id"]
    world.profile()
    part = f"{_org_url(world)}/subcomponents/{TRACEABILITY_MATRICES}"
    assert world.client.put(part, json={"enabled": False}, headers=world.headers).status_code == 200
    assert TRACEABILITY_MATRICES not in _in_effect(project_id)[1]
    assert TRACEABILITY_MATRICES not in _parts(world, project_id)
    assert world.client.put(_org_url(world), json={"enabled": False}, headers=world.headers).status_code == 200
    assert _in_effect(project_id) == (False, set())
    assert _module_state(world, project_id)["kept_on_by"] == []
    # With nothing to hold, the project's switch is the project's again.
    _switch(world, project_id, False)
    assert world.client.put(_org_url(world), json={"enabled": True}, headers=world.headers).status_code == 200
    assert _in_effect(project_id)[0]
    entitlement = f"/api/v1/system/orgs/{world.org_id}/module-entitlements/{TRACEABILITY_MODULE_KEY}"
    assert world.client.put(entitlement, json={"entitled": False}, headers=auth_headers(admin_token)).status_code == 200
    assert _in_effect(project_id) == (False, set())


def test_a_required_group_reaches_a_project_that_had_the_module_off_and_the_preview_says_so(world):
    project_id = world.project["id"]
    _switch(world, project_id, False)
    profile = world.profile(mode="default")
    world.require(profile, org_group=world.org_group, roles=(STAKEHOLDER,))
    assert world.roles_of(world.user_id, project_id) == set()
    preview = world.client.post(world.url(profile["id"], "/access-preview"), json={"mode": "enforced"}, headers=world.headers)
    assert preview.status_code == 200, preview.text
    assert [p["project_id"] for p in preview.json()["projects"]] == [project_id]
    assert world.roles_of(world.user_id, project_id) == set()
    _update(world, profile["id"], mode="enforced")
    assert world.roles_of(world.user_id, project_id) == {ProjectRole.STAKEHOLDER}
    _switch(world, project_id, False, part=REQUIRED_GROUPS, status=409)


# --- the organisation warning ----------------------------------------------------------------------


def _use(world: World, *, part: str | None = None, status: int = 200, headers=None) -> dict:
    params = {} if part is None else {"subcomponent_key": part}
    resp = world.client.get(f"{_org_url(world)}/use-summary", params=params, headers=headers or world.headers)
    assert resp.status_code == status, resp.text
    return resp.json()


def test_the_organisation_use_summary_counts_active_projects_and_names_what_holds_them(world):
    other = create_project(world.client, world.token, world.org_id, "Other")
    archived = create_project(world.client, world.token, world.org_id, "Archived")
    assert world.client.post(f"/api/v1/projects/{archived['id']}/archive", headers=world.headers).status_code in (200, 204)
    assert _use(world) == {
        "project_count": 2, "kept_on_by": [], "kept_on_label": None, "required_by": [], "required_by_label": None,
    }
    profile = world.profile(name="Safety rules", target_kind="selected_projects", targets=[{"project_id": other["id"]}])
    assert _use(world) == {
        "project_count": 2, "kept_on_by": ["Safety rules"], "kept_on_label": "Enforced governance profile",
        "required_by": [], "required_by_label": None,
    }
    assert _use(world, part=TRACEABILITY_MATRICES)["kept_on_by"] == ["Safety rules"]
    _update(world, profile["id"], mode="default")
    assert _use(world)["kept_on_by"] == []
    _use(world, part="no_such_part", status=404)
    _use(world, headers=auth_headers(world.user_token), status=403)


# --- the server warning ----------------------------------------------------------------------------


def _losses(world: World, path: str, body: dict, token: str, status: int = 200) -> list[dict]:
    resp = world.client.post(f"/api/v1/system/{path}", json=body, headers=auth_headers(token))
    assert resp.status_code == status, resp.text
    return [] if status != 200 else [loss for loss in resp.json()["losses"] if loss["organization_id"] == world.org_id]


@pytest.mark.parametrize(("path", "body"), [
    ("orgs/{org}/module-entitlements/traceability/preview", {"entitled": False}),
    ("module-entitlement-policy/preview", {"default_module_entitlement_policy": "closed"}),
    ("module-defaults/traceability/preview", {"org_enabled": False, "project_default_enabled": False}),
])
def test_a_server_change_preview_reports_the_organisations_that_use_the_module_without_changing_it(
    world, admin_token, path, body,
):
    # An organisation with no row of its own follows the server default, so the default can switch it off.
    db = SessionLocal()
    try:
        from sqlalchemy import delete

        from app.models.module import OrganizationModuleEnablement

        if path.startswith("module-defaults"):
            db.execute(delete(OrganizationModuleEnablement).where(
                OrganizationModuleEnablement.organization_id == uuid_lib.UUID(world.org_id),
            ))
            db.commit()
    finally:
        db.close()
    if path.startswith("module-defaults"):
        resp = world.client.put(
            f"/api/v1/system/module-defaults/{TRACEABILITY_MODULE_KEY}",
            json={"org_enabled": True, "project_default_enabled": True}, headers=auth_headers(admin_token),
        )
        assert resp.status_code == 200, resp.text
    found = [
        loss for loss in _losses(world, path.format(org=world.org_id), body, admin_token)
        if loss["module_key"] == TRACEABILITY_MODULE_KEY
    ]
    assert len(found) == 1
    assert found[0]["organization_name"] == world.org["name"]
    assert found[0]["module_name"] == "Traceability & Governance"
    # The server administrator holds no role in this organisation, so learns only that it uses the module.
    assert found[0]["project_count"] is None
    assert _in_effect(world.project["id"])[0]


def test_a_server_preview_gives_the_count_to_a_caller_who_administers_the_organisation(world, admin_token):
    assert world.client.post(
        f"/api/v1/orgs/{world.org_id}/join-as-admin", headers=auth_headers(admin_token),
    ).status_code in (200, 201, 204)
    path = f"orgs/{world.org_id}/module-entitlements/{TRACEABILITY_MODULE_KEY}/preview"
    found = _losses(world, path, {"entitled": False}, admin_token)
    assert [loss["project_count"] for loss in found] == [1]
    # A change that switches nothing off, or an organisation with no project using the module, warns of nothing.
    assert _losses(world, path, {"entitled": True}, admin_token) == []
    _switch(world, world.project["id"], False)
    assert _losses(world, path, {"entitled": False}, admin_token) == []


def test_applying_the_server_defaults_is_previewed(world, admin_token):
    resp = world.client.put(
        f"/api/v1/system/module-defaults/{TRACEABILITY_MODULE_KEY}",
        json={"org_enabled": False, "project_default_enabled": False}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200, resp.text
    try:
        found = _losses(world, "module-defaults/apply/preview", {"module_key": TRACEABILITY_MODULE_KEY}, admin_token)
        assert [loss["module_key"] for loss in found] == [TRACEABILITY_MODULE_KEY]
        assert _in_effect(world.project["id"])[0]
    finally:
        world.client.put(
            f"/api/v1/system/module-defaults/{TRACEABILITY_MODULE_KEY}",
            json={"org_enabled": True, "project_default_enabled": True}, headers=auth_headers(admin_token),
        )


def test_server_previews_need_the_server_role(world):
    path = f"orgs/{world.org_id}/module-entitlements/{TRACEABILITY_MODULE_KEY}/preview"
    _losses(world, path, {"entitled": False}, world.token, status=403)


# --- the project list and the profile screen -------------------------------------------------------


def test_the_project_list_filters_by_a_module_or_part_in_use(world):
    other = create_project(world.client, world.token, world.org_id, "Without matrices")
    _switch(world, other["id"], False, part=TRACEABILITY_MATRICES)
    off = create_project(world.client, world.token, world.org_id, "Without module")
    _switch(world, off["id"], False)

    def names(module: str | None) -> set[str]:
        params = {"organization_id": world.org_id, "include_unjoined": "true"} | ({} if module is None else {"module": module})
        resp = world.client.get("/api/v1/projects", params=params, headers=world.headers)
        assert resp.status_code == 200, resp.text
        return {p["name"] for p in resp.json()}

    assert names(None) == {"Existing", "Without matrices", "Without module"}
    assert names(TRACEABILITY_MODULE_KEY) == {"Existing", "Without matrices"}
    assert names(f"{TRACEABILITY_MODULE_KEY}:{TRACEABILITY_MATRICES}") == {"Existing"}
    assert names("no_such_module") == set()

    resp = world.client.get("/api/v1/projects/module-filter-options", headers=world.headers)
    assert resp.status_code == 200, resp.text
    options = {o["value"]: o["label"] for o in resp.json()}
    assert options[TRACEABILITY_MODULE_KEY] == "Traceability & Governance"
    assert options[f"{TRACEABILITY_MODULE_KEY}:{TRACEABILITY_MATRICES}"] == "Traceability & Governance: Traceability matrices"


def test_the_module_filter_offers_nothing_the_organisation_cannot_use(client, admin_token):
    org, token = create_org_admin_in(client, admin_token, f"No Traceability {uuid_lib.uuid4().hex[:8]}")
    resp = client.put(
        f"/api/v1/orgs/{org['id']}/modules/{TRACEABILITY_MODULE_KEY}", json={"enabled": False}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    options = client.get("/api/v1/projects/module-filter-options", headers=auth_headers(token)).json()
    assert not [o for o in options if o["value"].startswith(TRACEABILITY_MODULE_KEY)]


def test_the_profile_screen_says_where_an_applying_profile_has_no_effect(world):
    off = create_project(world.client, world.token, world.org_id, "Module off")
    _switch(world, off["id"], False)
    profile = world.profile(mode="default")
    world.require(profile, org_group=world.org_group)
    _switch(world, world.project["id"], False, part=REQUIRED_GROUPS)

    def rows() -> dict[str, tuple[bool, list[str]]]:
        resp = world.client.get(world.url(profile["id"]), headers=world.headers)
        assert resp.status_code == 200, resp.text
        return {p["project_name"]: (p["module_on"], p["parts_off"]) for p in resp.json()["projects"]}

    assert rows() == {"Existing": (True, ["Required groups"]), "Module off": (False, [])}
    _update(world, profile["id"], mode="enforced")
    assert rows() == {"Existing": (True, []), "Module off": (True, [])}
