"""Tests for governance profiles a project owns (`profiles`, `profile_resolution`, `profile_access`, `project_router`):
who may create and manage one, that it reaches only its own subtree, its three modes, the order against organisation
profiles, its policy reaching a child, the organisation's control (the eighth kind), the module hold, required groups and
their right-to-grant check, the notice to the managers of reached projects, audit and the bundle."""

from __future__ import annotations

import uuid as uuid_lib

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.project import Project
from app.modules.traceability import bundle, profile_resolution
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.models import GovernanceProfile, GovernanceProfileTarget
from app.modules.traceability.profiles import PROFILE_CHANGED_TYPE
from app.modules.traceability.tests.test_governance_enforced_hold import _in_effect, _switch
from app.modules.traceability.tests.test_governance_profiles import _choose
from app.modules.traceability.tests.test_governance_required_groups import STAKEHOLDER, World
from tests.conftest import auth_headers, create_org_user, create_project, login

REQ = "requirement"
KIND = "governance_profile"


def _module(project_id: str, tail: str = "") -> str:
    return f"/api/v1/projects/{project_id}/modules/{TRACEABILITY_MODULE_KEY}{tail}"


class Programme(World):
    """A programme project with a nested delivery project, an unrelated project, a manager of the programme's governance
    and a manager of the delivery project."""

    def __init__(self, client, admin_token, name: str) -> None:
        super().__init__(client, admin_token, name)
        self.parent = create_project(client, self.token, self.org_id, "Programme", can_be_parent=True)
        self.child = create_project(client, self.token, self.org_id, "Delivery", parent_project_id=self.parent["id"])
        self.other = create_project(client, self.token, self.org_id, "Elsewhere")
        self.owner = self._person(self.parent["id"], "governance_manager")
        self.delivery = self._person(self.child["id"], "project_manager")

    def _person(self, project_id: str, role: str) -> dict:
        email = f"p27_{uuid_lib.uuid4().hex[:8]}@example.com"
        user_id = create_org_user(self.client, self.token, self.org_id, email)
        resp = self.client.post(
            f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": "member"}, headers=self.headers,
        )
        assert resp.status_code == 204, resp.text
        if role == "governance_manager":
            granted = self.client.post(
                f"/api/v1/projects/{project_id}/members/{user_id}/module-roles",
                json={"module_key": TRACEABILITY_MODULE_KEY, "role_key": role}, headers=self.headers,
            )
        else:
            granted = self.client.post(
                f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=self.headers,
            )
        assert granted.status_code == 204, granted.text
        return {"id": user_id, "headers": auth_headers(login(self.client, email, "Password123!"))}

    def own(self, project_id: str, name="Programme policy", *, mode="enforced", target_kind="all_projects", targets=(),
            status=201, headers=None, description="") -> dict:
        resp = self.client.post(
            _module(project_id, "/own-profiles"),
            json={"name": name, "description": description, "mode": mode, "target_kind": target_kind, "targets": list(targets)},
            headers=headers or self.owner["headers"],
        )
        assert resp.status_code == status, resp.text
        return resp.json()

    def owned(self, project_id: str, headers=None) -> dict:
        resp = self.client.get(_module(project_id, "/own-profiles"), headers=headers or self.owner["headers"])
        assert resp.status_code == 200, resp.text
        return resp.json()

    def profile_url(self, profile_id: str, tail: str = "") -> str:
        return f"/api/v1/orgs/{self.org_id}/modules/{TRACEABILITY_MODULE_KEY}/profiles/{profile_id}{tail}"

    def send(self, method: str, url: str, status: int, headers=None, **kwargs) -> dict:
        resp = self.client.request(method, url, headers=headers or self.owner["headers"], **kwargs)
        assert resp.status_code == status, f"{method} {url}: {resp.status_code} {resp.text}"
        return resp.json() if resp.content else {}

    def outcomes(self, project_id: str, headers=None) -> dict[str, dict]:
        resp = self.client.get(_module(project_id, "/profiles"), headers=headers or self.headers)
        assert resp.status_code == 200, resp.text
        return {p["name"]: p for p in resp.json()["profiles"]}

    def control(self, *kinds: str, exemptions=(), status: int = 200) -> dict:
        resp = self.client.put(
            f"/api/v1/orgs/{self.org_id}/modules/{TRACEABILITY_MODULE_KEY}/definition-control",
            json={"settings": [{"kind": k, "allowed": False, "inherit": False} for k in kinds], "exemptions": list(exemptions)},
            headers=self.headers,
        )
        assert resp.status_code == status, resp.text
        return resp.json()


@pytest.fixture
def world(client, admin_token):
    return Programme(client, admin_token, f"Project Profiles {uuid_lib.uuid4().hex[:8]}")


def _notifications(user_id: str) -> list[Notification]:
    db = SessionLocal()
    try:
        return list(db.scalars(select(Notification).where(
            Notification.user_id == uuid_lib.UUID(user_id), Notification.type == PROFILE_CHANGED_TYPE,
        ).order_by(Notification.created_at, Notification.id)))
    finally:
        db.close()


# --- who may create and manage one -----------------------------------------------------------------


def test_a_project_governance_manager_creates_a_profile_the_project_owns(world):
    created = world.own(world.parent["id"], description="Programme-wide policy")
    assert created["owner_project_id"] == world.parent["id"] and created["owner_project_name"] == "Programme"
    assert created["mode"] == "enforced" and created["target_kind"] == "all_projects"
    listed = world.owned(world.parent["id"])
    assert listed["can_define"] is True and [p["name"] for p in listed["profiles"]] == ["Programme policy"]
    # It is not one of the organisation's profiles.
    org_list = world.send(
        "GET", f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/profiles", 200, headers=world.headers,
    )
    assert org_list == []


def test_creating_needs_the_project_governance_atom_of_that_project(world):
    # A person with no role in the project does not see it at all; a member without the atom is refused.
    world.own(world.parent["id"], status=404, headers=world.delivery["headers"])
    world.own(world.parent["id"], status=404, headers=auth_headers(world.user_token))
    world.own(world.child["id"], status=404)  # the programme's manager holds nothing in the delivery project
    member = world._person(world.parent["id"], "stakeholder")
    world.own(world.parent["id"], status=403, headers=member["headers"])
    assert world.client.get(_module(world.parent["id"], "/own-profiles"), headers=member["headers"]).status_code == 403


def test_only_the_owning_projects_managers_manage_it_and_an_organisation_manager_does_not(world):
    created = world.own(world.parent["id"])
    url = world.profile_url(created["id"])
    assert world.send("GET", url, 200)["name"] == "Programme policy"
    world.send("PATCH", url, 200, json={"description": "Changed"})
    world.send("GET", url, 403, headers=world.delivery["headers"])
    world.send("PATCH", url, 403, headers=world.delivery["headers"], json={"description": "Taken"})
    world.send("DELETE", url, 403, headers=world.delivery["headers"])
    world.send("GET", url, 403, headers=auth_headers(world.user_token))
    # An organisation profile is not the programme manager's to change.
    org_profile = world.profile(name="Organisation policy")
    world.send("GET", world.profile_url(org_profile["id"]), 403)
    world.send("PATCH", world.profile_url(org_profile["id"]), 403, json={"description": "Taken"})
    world.send("POST", f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/profiles", 403, json={"name": "X", "mode": "enforced"})


def test_a_profile_of_another_project_is_not_found_through_the_choice_routes(world):
    created = world.own(world.parent["id"])
    url = _module(world.other["id"], f"/profiles/{created['id']}/choice")
    assert world.client.put(url, json={"opted_in": None}, headers=world.headers).status_code == 404


def test_names_are_unique_within_an_owner_and_may_repeat_across_owners(world):
    world.profile(name="Shared name")
    world.own(world.parent["id"], "Shared name")
    world.own(world.parent["id"], "shared NAME", status=409)
    world.own(world.parent["id"], "   ", status=422)
    other_owner = world._person(world.other["id"], "governance_manager")
    world.own(world.other["id"], "Shared name", headers=other_owner["headers"])


# --- reach ---------------------------------------------------------------------------------------


def test_a_profile_reaches_its_owner_and_the_projects_nested_in_it_only(world):
    created = world.own(world.parent["id"])
    assert world.outcomes(world.parent["id"])["Programme policy"]["outcome"] == "enforced"
    seen = world.outcomes(world.child["id"])["Programme policy"]
    assert seen["outcome"] == "enforced" and seen["owner_project_name"] == "Programme"
    assert "Programme policy" not in world.outcomes(world.other["id"])
    detail = world.send("GET", world.profile_url(created["id"]), 200)
    assert sorted(p["project_name"] for p in detail["projects"]) == ["Delivery", "Programme"]


def test_targets_and_exemptions_must_lie_in_the_owners_subtree(world):
    created = world.own(world.parent["id"], target_kind="selected_projects", targets=[{"project_id": world.child["id"]}])
    assert world.outcomes(world.parent["id"]).get("Programme policy") is None
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == "enforced"
    world.send(
        "PUT", world.profile_url(created["id"], "/targets"), 422,
        json={"target_kind": "selected_projects", "targets": [{"project_id": world.other["id"]}]},
    )
    world.own(
        world.parent["id"], "Wrong target", target_kind="selected_projects", targets=[{"project_id": world.other["id"]}],
        status=422,
    )
    world.send(
        "POST", world.profile_url(created["id"], "/exemptions"), 422,
        json={"project_id": world.other["id"], "include_children": False, "reason": "No"},
    )
    world.send(
        "POST", world.profile_url(created["id"], "/exemptions"), 200,
        json={"project_id": world.child["id"], "include_children": False, "reason": "Pilot"},
    )
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == "exempt"


def test_a_project_moved_out_of_the_subtree_stops_being_reached(world):
    world.own(world.parent["id"])
    assert "Programme policy" in world.outcomes(world.child["id"])
    moved = world.client.patch(f"/api/v1/projects/{world.child['id']}", json={"parent_project_id": None}, headers=world.headers)
    assert moved.status_code == 200, moved.text
    assert "Programme policy" not in world.outcomes(world.child["id"])
    assert "Programme policy" in world.outcomes(world.parent["id"])


@pytest.mark.parametrize(("mode", "before", "choice", "after"), [
    ("default", "default", False, "opted_out"),
    ("opt_in", "available", True, "opted_in"),
])
def test_default_and_opt_in_profiles_take_the_childs_own_choice(world, mode, before, choice, after):
    created = world.own(world.parent["id"], mode=mode)
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == before
    _choose(world.client, world.token, world.child["id"], created["id"], choice)
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == after


def test_an_enforced_profile_takes_no_choice(world):
    created = world.own(world.parent["id"])
    _choose(world.client, world.token, world.child["id"], created["id"], False, status=409)


# --- order and policy ------------------------------------------------------------------------------


def test_organisation_profiles_apply_before_projects_and_are_named_for_their_owner(world):
    world.profile(name="Organisation policy")
    world.own(world.parent["id"], "Programme policy")
    db = SessionLocal()
    try:
        applied = profile_resolution.applicable_profiles(db, uuid_lib.UUID(world.child["id"]))
    finally:
        db.close()
    assert [a.name for a in applied] == ["Organisation policy", "Programme policy (Programme)"]
    assert applied[0].owner_project_id is None and str(applied[1].owner_project_id) == world.parent["id"]


def test_a_profiles_approval_policy_reaches_the_child_and_names_its_source(world):
    created = world.own(world.parent["id"])
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 200, json={"roles": [STAKEHOLDER]})
    got = world.client.get(_module(world.child["id"], "/approval-policies"), headers=world.headers).json()
    entry = next(t for t in got["types"] if t["artefact_type"] == REQ)
    assert [(e["role"]["key"], e["sources"]) for e in entry["effective"]] == [("stakeholder", ["Programme policy (Programme)"])]
    unrelated = world.client.get(_module(world.other["id"], "/approval-policies"), headers=world.headers).json()
    assert next(t for t in unrelated["types"] if t["artefact_type"] == REQ)["effective"] == []


# --- the module hold ------------------------------------------------------------------------------


def test_an_enforced_project_profile_keeps_the_module_on_in_the_projects_it_reaches(world):
    _switch(world, world.child["id"], False)
    assert _in_effect(world.child["id"])[0] is False
    created = world.own(world.parent["id"])
    assert _in_effect(world.child["id"])[0] is True
    refused = world.client.put(
        _module(world.child["id"], "/enablement"), json={"enabled": False}, headers=world.headers,
    )
    assert refused.status_code == 409 and "Programme policy (Programme)" in refused.text
    world.send("DELETE", world.profile_url(created["id"]), 204)
    assert _in_effect(world.child["id"])[0] is False


# --- the organisation's control ---------------------------------------------------------------------


def test_the_organisation_can_stop_projects_defining_profiles(world):
    created = world.own(world.parent["id"])
    world.control(KIND)
    assert world.outcomes(world.child["id"]).get("Programme policy") is None
    listed = world.owned(world.parent["id"])
    assert listed["can_define"] is False and "organisation setting" in listed["decided_by"]
    assert [p["name"] for p in listed["profiles"]] == ["Programme policy"]  # kept
    world.own(world.parent["id"], "Another", status=409)
    world.send("PATCH", world.profile_url(created["id"]), 409, json={"description": "Changed"})
    world.send("PUT", world.profile_url(created["id"], "/targets"), 409, json={"target_kind": "all_projects", "targets": []})
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 409, json={"roles": [STAKEHOLDER]})
    # Removing stays possible, and allowing the project again brings the profile back.
    world.control(KIND, exemptions=[{
        "project_id": world.parent["id"], "allows": True, "include_children": True, "inherit": False, "kinds": [KIND],
        "reason": "Programme office",
    }])
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == "enforced"
    world.control(KIND)
    world.send("DELETE", world.profile_url(created["id"]), 204)
    assert world.owned(world.parent["id"])["profiles"] == []


def test_a_kind_the_project_may_not_define_cannot_be_set_in_its_profiles(world):
    created = world.own(world.parent["id"])
    world.control("approval")
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 409, json={"roles": [STAKEHOLDER]})
    world.send("PUT", world.profile_url(created["id"], "/lifecycle/skip"), 200, json={"forbidden": True})


def test_a_refused_child_is_still_bound_by_its_parents_profile(world):
    world.own(world.parent["id"])
    world.control(KIND, exemptions=[{
        "project_id": world.parent["id"], "allows": True, "include_children": False, "inherit": False, "kinds": [KIND],
        "reason": "Programme office",
    }])
    assert world.outcomes(world.child["id"])["Programme policy"]["outcome"] == "enforced"
    kinds = {k["kind"]: k for k in world.client.get(
        f"/api/v1/projects/{world.child['id']}/definition-control", headers=world.headers,
    ).json()["kinds"]}
    assert kinds[KIND]["allowed"] is False and kinds[KIND]["inheritable"] is False and kinds[KIND]["can_share"] is False


def test_the_previews_name_the_profiles_that_would_stop_applying(world):
    world.own(world.parent["id"])
    resp = world.client.post(
        f"/api/v1/orgs/{world.org_id}/modules/{TRACEABILITY_MODULE_KEY}/definition-control/preview",
        json={"settings": [{"kind": KIND, "allowed": False, "inherit": True}], "exemptions": []}, headers=world.headers,
    )
    assert resp.status_code == 200, resp.text
    changes = [c for c in resp.json()["changes"] if c["kind"] == KIND]
    assert {(c["project_name"], tuple(c["items"])) for c in changes} == {
        ("Programme", ("Programme policy",)), ("Delivery", ("Programme policy",)),
    }


# --- required groups ----------------------------------------------------------------------------------


def test_a_required_group_in_a_project_profile_needs_the_right_to_grant_in_every_project_it_reaches(world):
    created = world.own(
        world.parent["id"], target_kind="selected_projects", targets=[{"project_id": world.parent["id"]}],
    )
    url = world.profile_url(created["id"], "/required-groups")
    body = {"org_group_id": world.org_group, "group_name": None, "roles": [STAKEHOLDER]}
    # The programme's governance manager cannot grant roles there: the check applies whatever the organisation chose.
    refused = world.client.post(url, json=body, headers=world.owner["headers"])
    assert refused.status_code == 403 and "may not grant" in refused.text
    # Once they may grant roles in the programme, the same request is accepted.
    granted = world.client.post(
        f"/api/v1/projects/{world.parent['id']}/roles", json={"user_id": world.owner["id"], "role": "project_manager"},
        headers=world.headers,
    )
    assert granted.status_code == 204, granted.text
    assert world.client.post(url, json=body, headers=world.owner["headers"]).status_code == 201


def test_a_required_group_reaching_later_projects_needs_the_right_organisation_wide(world):
    created = world.own(world.parent["id"])  # the whole subtree, projects created later included
    body = {"org_group_id": world.org_group, "group_name": None, "roles": [STAKEHOLDER]}
    refused = world.client.post(world.profile_url(created["id"], "/required-groups"), json=body, headers=world.owner["headers"])
    assert refused.status_code == 403 and "projects created later" in refused.text


# --- telling the reached projects -------------------------------------------------------------------------


def test_the_managers_of_reached_projects_are_told_but_the_actor_and_owner_are_not(world):
    created = world.own(world.parent["id"])
    told = _notifications(world.delivery["id"])
    assert len(told) == 1 and "Programme policy" in told[0].title and "Delivery" in told[0].body
    assert _notifications(world.owner["id"]) == []
    world.send("PATCH", world.profile_url(created["id"]), 200, json={"description": "Changed"})
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 200, json={"roles": [STAKEHOLDER]})
    assert len(_notifications(world.delivery["id"])) == 3
    world.send("DELETE", world.profile_url(created["id"]), 204)
    assert len(_notifications(world.delivery["id"])) == 4


def test_an_organisation_profile_notifies_nobody(world):
    world.profile(name="Organisation policy")
    assert _notifications(world.delivery["id"]) == []


# --- audit ---------------------------------------------------------------------------------------------


def test_every_change_is_audited_in_the_owning_projects_log(world):
    created = world.own(world.parent["id"])
    world.send("PATCH", world.profile_url(created["id"]), 200, json={"description": "Changed"})
    db = SessionLocal()
    try:
        events = list(db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "governance_profile", AuditEvent.entity_id == created["id"],
        ).order_by(AuditEvent.created_at)))
    finally:
        db.close()
    assert [e.action for e in events] == ["created", "updated"]
    assert {str(e.project_id) for e in events} == {world.parent["id"]}


def test_deleting_the_owner_project_removes_its_profiles(world):
    created = world.own(world.parent["id"])
    db = SessionLocal()
    try:
        project = db.get(Project, uuid_lib.UUID(world.parent["id"]))
        assert project is not None
        db.delete(project)
        db.commit()
        assert db.get(GovernanceProfile, uuid_lib.UUID(created["id"])) is None
    finally:
        db.close()


# --- bundles -----------------------------------------------------------------------------------------------


def test_a_projects_own_profiles_travel_in_its_bundle_and_not_the_organisations(world):
    created = world.own(world.parent["id"], mode="default")
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 200, json={"roles": [STAKEHOLDER]})
    db = SessionLocal()
    try:
        project = db.get(Project, uuid_lib.UUID(world.parent["id"]))
        assert project is not None
        exported, _files = bundle.export_project_data(db, project)
        entries = exported[bundle.OWN_PROFILES_KEY]
        assert [e["name"] for e in entries] == ["Programme policy"]
        assert entries[0]["mode"] == "default" and entries[0]["contributions"]
        org = db.get(Organization, uuid_lib.UUID(world.org_id))
        assert org is not None
        assert bundle.export_org_data(db, org)[bundle.PROFILES_KEY] == []
    finally:
        db.close()


def _owned_by(project_id: str) -> dict[str, dict]:
    """The profiles a project owns by name, with the mode, target kind, own target and approval row count."""
    db = SessionLocal()
    try:
        out = {}
        # query-order-ok: fills a dict keyed by profile name
        for profile in db.scalars(select(GovernanceProfile).where(GovernanceProfile.project_id == uuid_lib.UUID(project_id))):
            targets = db.scalars(select(GovernanceProfileTarget).where(GovernanceProfileTarget.profile_id == profile.id)).all()
            out[profile.name] = {
                "mode": profile.mode, "target_kind": profile.target_kind,
                "targets": sorted((str(t.project_id) == project_id, t.include_children) for t in targets),
            }
        return out
    finally:
        db.close()


def test_a_project_export_and_import_round_trips_its_own_profiles(world):
    created = world.own(
        world.parent["id"], "Selected", mode="opt_in", target_kind="selected_projects",
        targets=[{"project_id": world.parent["id"], "include_children": True}],
    )
    world.own(world.parent["id"], "Whole", mode="default")
    world.send("PUT", world.profile_url(created["id"], f"/approval/{REQ}"), 200, json={"roles": [STAKEHOLDER]})
    exported = world.client.get(f"/api/v1/projects/{world.parent['id']}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    imported = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org_id, "name": "Programme copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=world.headers,
    )
    assert imported.status_code == 201, imported.text
    copy_id = imported.json()["id"] if "id" in imported.json() else imported.json()["project"]["id"]
    assert _owned_by(copy_id) == _owned_by(world.parent["id"]) == {
        "Selected": {"mode": "opt_in", "target_kind": "selected_projects", "targets": [(True, True)]},
        "Whole": {"mode": "default", "target_kind": "all_projects", "targets": []},
    }
    copied = {p["name"]: p for p in world.owned(copy_id, headers=world.headers)["profiles"]}
    assert {c["key"]: c["count"] for c in copied["Selected"]["contributions"]}["traceability:approval"] == 1


def test_an_import_into_a_project_that_may_not_define_profiles_keeps_them_and_says_so(world):
    world.own(world.parent["id"])
    exported = world.client.get(f"/api/v1/projects/{world.parent['id']}/export", headers=world.headers)
    world.control(KIND)
    imported = world.client.post(
        "/api/v1/projects/import", data={"organization_id": world.org_id, "name": "Refused copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=world.headers,
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    copy_id = body["id"] if "id" in body else body["project"]["id"]
    assert list(_owned_by(copy_id)) == ["Programme policy"]
    assert world.outcomes(copy_id).get("Programme policy") is None


def test_an_organisation_export_and_import_carries_every_projects_profiles(world, admin_token):
    world.own(world.parent["id"])
    exported = world.client.get(f"/api/v1/orgs/{world.org_id}/export", headers=world.headers)
    assert exported.status_code == 200, exported.text
    resp = world.client.post(
        "/api/v1/orgs/import", data={"name": f"Imported {uuid_lib.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    imported_org = body.get("id") or body["organization"]["id"]
    db = SessionLocal()
    try:
        found = db.execute(
            select(GovernanceProfile.name, Project.name).join(Project, Project.id == GovernanceProfile.project_id)
            .where(GovernanceProfile.organization_id == uuid_lib.UUID(imported_org))
        ).tuples().all()
    finally:
        db.close()
    assert found == [("Programme policy", "Programme")]
