"""Tests for the project's governance starting page (`governance_overview`, `permission_holders`): every setting listed with
its source, the lock of an Enforced profile, who can change it, a profile read as it applies to the project, and that every
policy kind a profile can hold has a row."""

from __future__ import annotations

import uuid as uuid_lib

import pytest

from app.database import SessionLocal
from app.models.user import User
from app.modules import registry
from app.modules.traceability import governance_overview
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.tests.test_governance_approval_policy import MEMBER, _set_profile
from app.modules.traceability.tests.test_governance_project_profiles import Programme
from app.modules.traceability.tests.test_traceability_rules import _add_profile_rule, _add_rule, _body
from app.services import permission_holders
from tests.conftest import auth_headers

REQ = "requirement"


@pytest.fixture
def world(client, admin_token):
    return Programme(client, admin_token, f"Overview {uuid_lib.uuid4().hex[:8]}")


def _overview(world: Programme, project_id: str, headers: dict | None = None, status: int = 200) -> dict:
    resp = world.client.get(
        f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}/governance-overview",
        headers=headers or world.owner["headers"],
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _rows(overview: dict) -> dict[str, dict]:
    return {row["key"]: row for row in overview["rows"]}


def _display_name(user_id: str) -> str:
    db = SessionLocal()
    try:
        user = db.get(User, uuid_lib.UUID(user_id))
        assert user is not None
        return user.display_name
    finally:
        db.close()


def _view(world: Programme, project_id: str, profile_id: str, headers: dict | None = None, status: int = 200) -> dict:
    resp = world.client.get(
        f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}/profiles/{profile_id}/in-project",
        headers=headers or world.owner["headers"],
    )
    assert resp.status_code == status, resp.text
    return resp.json()


# --- the rows --------------------------------------------------------------------------------------


def test_a_project_with_no_policy_lists_every_setting_with_the_default_source(world: Programme) -> None:
    overview = _overview(world, world.parent["id"])
    rows = _rows(overview)

    assert list(rows) == [
        "governance-profiles", "governance-own-profiles", "governance-approval", "governance-review",
        "governance-link-review", "governance-baseline", "governance-configuration", "governance-health",
        "traceability-rules", "traceability-matrices", "lifecycles", "end-reasons",
    ]
    for key in ("governance-approval", "governance-review", "governance-link-review", "governance-baseline",
                "governance-configuration", "traceability-rules", "lifecycles"):
        assert [s["kind"] for s in rows[key]["sources"]] == ["default"], key
        assert rows[key]["locked_by"] == [], key
    assert [s["kind"] for s in rows["governance-own-profiles"]["sources"]] == ["project"]
    assert [s["kind"] for s in rows["end-reasons"]["sources"]] == ["organisation"]
    assert overview["locked_settings"] == []
    assert overview["organisation_changers"] is None


def test_an_enforced_profile_is_the_source_and_locks_the_part_it_sets(world: Programme) -> None:
    profile = world.profile("Regulated", mode="enforced")
    _set_profile(world.client, world.token, world.org_id, profile["id"], REQ, [MEMBER])

    overview = _overview(world, world.parent["id"])
    approval = _rows(overview)["governance-approval"]

    assert approval["locked_by"] == ["Regulated"]
    assert approval["sources"][0] == {"kind": "profile", "name": "Regulated", "profile_id": profile["id"], "enforced": True}
    assert "1 of" in approval["summary"]
    assert "1 Enforced" in _rows(overview)["governance-profiles"]["summary"]
    changers = overview["organisation_changers"]
    assert changers is not None and changers["right"] == "Manage organisation governance"
    assert changers["complete"] is True


def test_an_optional_profile_is_a_source_without_a_lock(world: Programme) -> None:
    profile = world.profile("Offered", mode="default")
    _set_profile(world.client, world.token, world.org_id, profile["id"], REQ, [MEMBER])

    approval = _rows(_overview(world, world.parent["id"]))["governance-approval"]

    assert approval["locked_by"] == []
    assert approval["sources"] == [{"kind": "profile", "name": "Offered", "profile_id": profile["id"], "enforced": False}]


def test_a_rule_of_the_project_and_one_of_a_parent_name_their_sources(world: Programme) -> None:
    _add_rule(world.client, world.token, world.parent["id"], _body("Parent rule"))

    child = _rows(_overview(world, world.child["id"], world.delivery["headers"]))["traceability-rules"]
    parent = _rows(_overview(world, world.parent["id"]))["traceability-rules"]

    assert child["sources"] == [{"kind": "ancestor", "name": "Programme", "profile_id": None, "enforced": False}]
    assert [s["kind"] for s in parent["sources"]] == ["project"]
    assert parent["summary"] == "1 rule apply."


def test_a_profile_rule_counts_under_its_profile(world: Programme) -> None:
    profile = world.profile("Rules profile", mode="enforced")
    _add_profile_rule(world.client, world.token, world.org_id, profile["id"], _body("Profile rule"))

    rules = _rows(_overview(world, world.parent["id"]))["traceability-rules"]

    assert rules["locked_by"] == ["Rules profile"]


# --- who can change a setting ------------------------------------------------------------------------


def test_the_people_who_can_change_a_setting_are_named_and_the_caller_is_told_whether_they_can(world: Programme) -> None:
    plain = world._person(world.parent["id"], "member")

    managed = _overview(world, world.parent["id"], world.headers)
    plain_view = _overview(world, world.parent["id"], plain["headers"])

    approval = _rows(managed)["governance-approval"]
    assert _display_name(world.owner["id"]) in approval["changers"]["names"]
    assert approval["changers"]["right"] == "Manage project governance"
    assert approval["changers"]["names_hidden"] is False
    assert approval["can_change"] is True
    assert _display_name(plain["id"]) not in approval["changers"]["names"]
    assert _rows(plain_view)["governance-approval"]["can_change"] is False


HIDDEN = {"names": [], "more": 0, "complete": True, "names_hidden": True}


def _show_roles(world: Programme, project_id: str, value: str = "members") -> None:
    world.send("PUT", f"/api/v1/projects/{project_id}/member-role-visibility", 200, world.headers, json={"visibility": value})


def test_a_member_reads_the_right_and_no_holder_while_member_roles_are_for_managers(world: Programme, monkeypatch) -> None:
    profile = world.profile("Regulated", mode="enforced")
    _set_profile(world.client, world.token, world.org_id, profile["id"], REQ, [MEMBER])
    plain = world._person(world.parent["id"], "member")

    def no_search(*_args, **_kwargs):
        raise AssertionError("a holder was searched for on behalf of a person who may not see one")

    monkeypatch.setattr(permission_holders, "find_holders", no_search)
    overview = _overview(world, world.parent["id"], plain["headers"])
    view = _view(world, world.parent["id"], profile["id"], plain["headers"])

    for row in overview["rows"]:
        assert {**HIDDEN, "right": row["changers"]["right"]} == row["changers"], row["key"]
    assert _rows(overview)["governance-approval"]["changers"]["right"] == "Manage project governance"
    assert overview["organisation_changers"] == {**HIDDEN, "right": "Manage organisation governance"}
    assert view["changers"] == {**HIDDEN, "right": "Manage organisation governance"}


def test_a_member_reads_the_holders_when_the_project_shows_member_roles(world: Programme) -> None:
    plain = world._person(world.parent["id"], "member")
    _show_roles(world, world.parent["id"])

    changers = _rows(_overview(world, world.parent["id"], plain["headers"]))["governance-approval"]["changers"]

    assert changers["names_hidden"] is False
    assert _display_name(world.owner["id"]) in changers["names"]


def test_the_holders_of_a_parent_projects_profile_are_shown_only_to_people_with_a_role_there(world: Programme) -> None:
    own = world.own(world.parent["id"], "Programme policy")
    _show_roles(world, world.parent["id"])
    in_child_only = world._person(world.child["id"], "member")

    hidden = _view(world, world.child["id"], own["id"], in_child_only["headers"])
    shown = _view(world, world.child["id"], own["id"], world.headers)

    assert hidden["changers"] == {**HIDDEN, "right": "Manage project governance"}
    assert _display_name(world.owner["id"]) in shown["changers"]["names"]


def test_a_person_outside_the_project_cannot_read_the_overview(world: Programme) -> None:
    _overview(world, world.other["id"], world.delivery["headers"], status=404)


def test_a_person_with_no_login_cannot_read_the_overview(world: Programme) -> None:
    resp = world.client.get(
        f"/api/v1/projects/{world.parent['id']}/modules/{TRACEABILITY_MODULE_KEY}/governance-overview",
    )
    assert resp.status_code == 401


# --- a profile as it applies to the project ----------------------------------------------------------


def test_a_member_reads_a_profile_that_reaches_the_project(world: Programme) -> None:
    profile = world.profile("Regulated", mode="enforced")
    _set_profile(world.client, world.token, world.org_id, profile["id"], REQ, [MEMBER])
    plain = world._person(world.parent["id"], "member")

    seen = _view(world, world.parent["id"], profile["id"], plain["headers"])

    assert seen["name"] == "Regulated"
    assert seen["outcome"] == "enforced"
    assert seen["can_open"] is False
    assert [(s["name"], s["count"], s["row_key"]) for s in seen["settings"]] == [("Approval policy", 1, "governance-approval")]
    assert seen["changers"]["right"] == "Manage organisation governance"


def test_an_organisation_administrator_may_open_the_profile_page(world: Programme) -> None:
    profile = world.profile("Regulated", mode="enforced")

    seen = _view(world, world.parent["id"], profile["id"], auth_headers(world.token))

    assert seen["can_open"] is True


def test_a_profile_that_does_not_reach_the_project_is_not_found(world: Programme) -> None:
    profile = world.profile("Elsewhere only", mode="enforced", target_kind="selected_projects", targets=[
        {"project_id": world.other["id"], "include_children": False},
    ])

    _view(world, world.parent["id"], profile["id"], status=404)


def test_a_profile_owned_by_the_project_names_its_owner_and_its_managers(world: Programme) -> None:
    own = world.own(world.parent["id"], "Programme policy")

    seen = _view(world, world.parent["id"], own["id"], world.headers)

    assert seen["owner_project_name"] == "Programme"
    assert seen["can_open"] is True
    assert seen["changers"]["right"] == "Manage project governance"
    assert _display_name(world.owner["id"]) in seen["changers"]["names"]


# --- the registry ------------------------------------------------------------------------------------


def test_every_policy_kind_a_profile_can_hold_has_a_row_on_the_page() -> None:
    kinds = {f"{module_key}:{c.key}" for module_key, c in registry.get_profile_contributors() if module_key == TRACEABILITY_MODULE_KEY}

    assert kinds <= set(governance_overview.PROFILE_KIND_ROW)
    assert set(governance_overview.PROFILE_KIND_ROW.values()) <= {spec.key for spec in governance_overview._SPECS}


# --- the holder search -------------------------------------------------------------------------------


def test_the_holder_search_names_the_first_holders_and_counts_the_rest(world: Programme) -> None:
    db = SessionLocal()
    try:
        ids = {uuid_lib.UUID(world.owner["id"]), uuid_lib.UUID(world.delivery["id"]), uuid_lib.UUID(world.user_id)}
        found = permission_holders.find_holders(db, ids, lambda _user: True, shown=1, examined=10)
        bounded = permission_holders.find_holders(db, ids, lambda _user: True, shown=1, examined=2)
        none = permission_holders.find_holders(db, ids, lambda _user: False)
    finally:
        db.close()

    assert len(found.names) == 1 and found.more == 2 and found.complete is True
    assert len(bounded.names) == 1 and bounded.more == 1 and bounded.complete is False
    assert none.names == () and none.more == 0
