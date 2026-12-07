"""Delegated group managers (`services.group_managers`): who may change a group's members, who may appoint managers,
the guards a manager meets, the audit trail and the cleanup when a person or group goes away."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.group_manager import GroupManager
from app.models.organization import OrgGroup
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    direct_project_roles,
    login,
)


def _org(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    return org["id"], token


def _user(client, token, org_id, local):
    """Creates an organisation member; returns (user id, session token)."""
    user_id = create_org_user(client, token, org_id, f"{local}@example.com")
    return user_id, login(client, f"{local}@example.com", "Password123!")


def _add_manager(client, token, base, principal_type, principal_id, may_appoint=False):
    return client.post(
        f"{base}/managers", json={"principal": {"type": principal_type, "id": principal_id}, "may_appoint": may_appoint},
        headers=auth_headers(token),
    )


def _members(client, token, base, user_id):
    return client.post(f"{base}/members", json={"user_id": user_id}, headers=auth_headers(token))


def _events(group_id, action):
    db = SessionLocal()
    try:
        return list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == group_id, AuditEvent.action == action)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ))
    finally:
        db.close()


def _entries(group_id):
    db = SessionLocal()
    try:
        return list(db.scalars(
            select(GroupManager).where(
                (GroupManager.org_group_id == group_id) | (GroupManager.project_group_id == group_id)
            ).order_by(GroupManager.created_at, GroupManager.id)
        ))
    finally:
        db.close()


def test_org_group_manager_maintains_members_and_nothing_else(client, admin_token):
    org_id, token = _org(client, admin_token, "Manager Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    manager_id, manager = _user(client, token, org_id, "mgr1")
    member_id, _ = _user(client, token, org_id, "member1")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"

    assert _members(client, manager, base, member_id).status_code == 403
    assert _add_manager(client, token, base, "user", manager_id).status_code == 201

    assert _members(client, manager, base, member_id).status_code == 204
    assert client.delete(f"{base}/members/{member_id}", headers=auth_headers(manager)).status_code == 204
    assert client.delete(base, headers=auth_headers(manager)).status_code == 403
    assert client.patch(base, json={"idp_synced_group_name": None, "granted_org_role": None}, headers=auth_headers(manager)).status_code == 403
    assert [e.detail["member_id"] for e in _events(group_id, "member_added")] == [member_id]


def test_manager_without_the_right_to_appoint_may_only_remove_themselves(client, admin_token):
    org_id, token = _org(client, admin_token, "Appoint Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    first_id, first = _user(client, token, org_id, "first")
    second_id, _ = _user(client, token, org_id, "second")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    entry = _add_manager(client, token, base, "user", first_id).json()

    assert _add_manager(client, first, base, "user", second_id).status_code == 403
    assert client.patch(f"{base}/managers/{entry['id']}", json={"may_appoint": True}, headers=auth_headers(first)).status_code == 403
    assert client.delete(f"{base}/managers/{entry['id']}", headers=auth_headers(first)).status_code == 204
    assert _entries(group_id) == []


def test_the_right_to_appoint_can_be_passed_on_and_every_change_is_audited(client, admin_token):
    org_id, token = _org(client, admin_token, "Pass On Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    first_id, first = _user(client, token, org_id, "first")
    second_id, second = _user(client, token, org_id, "second")
    third_id, _ = _user(client, token, org_id, "third")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    _add_manager(client, token, base, "user", first_id, may_appoint=True)

    assert _add_manager(client, first, base, "user", second_id, may_appoint=True).status_code == 201
    assert _add_manager(client, second, base, "user", third_id).status_code == 201
    listed = client.get(f"{base}/managers", headers=auth_headers(second)).json()
    assert listed["can_appoint"] is True and listed["can_change_members"] is True
    assert [m["principal"]["id"] for m in listed["managers"]] == [first_id, second_id, third_id]

    third_entry = listed["managers"][2]["id"]
    changed = client.patch(f"{base}/managers/{third_entry}", json={"may_appoint": True}, headers=auth_headers(second))
    assert changed.status_code == 200 and changed.json()["may_appoint"] is True
    assert client.delete(f"{base}/managers/{third_entry}", headers=auth_headers(second)).status_code == 204

    assert len(_events(group_id, "manager_added")) == 3
    assert _events(group_id, "manager_changed")[0].detail["before"]["may_appoint"] is False
    assert _events(group_id, "manager_removed")[0].detail["manager_id"] == third_id
    assert _events(group_id, "manager_added")[1].actor_id is not None


def test_a_group_as_manager_means_its_effective_members(client, admin_token):
    org_id, token = _org(client, admin_token, "Group Manager Org Co")
    target = create_org_group(client, token, org_id, "Target")
    managers_group = create_org_group(client, token, org_id, "Leads")
    inner = create_org_group(client, token, org_id, "Inner")
    lead_id, lead = _user(client, token, org_id, "lead")
    member_id, _ = _user(client, token, org_id, "plain")
    create_org_group(client, token, org_id, "Unused")
    client.post(f"/api/v1/orgs/{org_id}/groups/{managers_group}/members", json={"member_org_group_id": inner}, headers=auth_headers(token))
    client.post(f"/api/v1/orgs/{org_id}/groups/{inner}/members", json={"user_id": lead_id}, headers=auth_headers(token))
    base = f"/api/v1/orgs/{org_id}/groups/{target}"

    assert _members(client, lead, base, member_id).status_code == 403
    assert _add_manager(client, token, base, "org_group", managers_group).status_code == 201
    assert _members(client, lead, base, member_id).status_code == 204


def test_managing_a_group_does_not_extend_to_nested_groups(client, admin_token):
    org_id, token = _org(client, admin_token, "Nested Manager Org Co")
    parent = create_org_group(client, token, org_id, "Parent")
    child = create_org_group(client, token, org_id, "Child", nested=())
    client.post(f"/api/v1/orgs/{org_id}/groups/{parent}/members", json={"member_org_group_id": child}, headers=auth_headers(token))
    manager_id, manager = _user(client, token, org_id, "parentmgr")
    person_id, _ = _user(client, token, org_id, "person")
    _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{parent}", "user", manager_id)

    assert _members(client, manager, f"/api/v1/orgs/{org_id}/groups/{parent}", person_id).status_code == 204
    assert _members(client, manager, f"/api/v1/orgs/{org_id}/groups/{child}", person_id).status_code == 403


def test_a_manager_may_add_themselves_and_the_nesting_guards_still_apply(client, admin_token):
    org_id, token = _org(client, admin_token, "Guard Org Co")
    group_a = create_org_group(client, token, org_id, "A")
    group_b = create_org_group(client, token, org_id, "B")
    manager_id, manager = _user(client, token, org_id, "selfadd")
    base_a = f"/api/v1/orgs/{org_id}/groups/{group_a}"
    _add_manager(client, token, base_a, "user", manager_id)
    _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{group_b}", "org_group", group_a)

    assert _members(client, manager, base_a, manager_id).status_code == 204
    nest = lambda parent, child: client.post(  # noqa: E731
        f"/api/v1/orgs/{org_id}/groups/{parent}/members", json={"member_org_group_id": child}, headers=auth_headers(manager),
    )
    assert nest(group_a, group_a).status_code == 400
    other_org, other_token = _org(client, admin_token, "Foreign Guard Org Co")
    foreign = create_org_group(client, other_token, other_org, "Foreign")
    assert nest(group_a, foreign).status_code in (400, 404)


def test_only_people_and_groups_of_the_organisation_can_be_managers(client, admin_token):
    org_id, token = _org(client, admin_token, "Principal Org Co")
    other_org, other_token = _org(client, admin_token, "Principal Other Co")
    group_id = create_org_group(client, token, org_id, "Team")
    outsider_id = create_org_user(client, other_token, other_org, "outsider@example.com")
    foreign_group = create_org_group(client, other_token, other_org, "Foreign")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"

    assert _add_manager(client, token, base, "user", outsider_id).status_code == 400
    assert _add_manager(client, token, base, "org_group", foreign_group).status_code == 400
    assert _add_manager(client, token, base, "org_group", group_id).status_code == 201  # the group itself
    assert client.get(f"{base}/managers", headers=auth_headers(other_token)).status_code == 403


def test_a_project_group_cannot_manage_an_organisation_group(client, admin_token):
    org_id, token = _org(client, admin_token, "Project Group Mgr Org Co")
    project = create_project(client, token, org_id, "Project")
    project_group = create_project_group(client, token, project["id"], "Pg")
    group_id = create_org_group(client, token, org_id, "Team")
    assert _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{group_id}", "project_group", project_group).status_code == 400


def test_a_deactivated_account_cannot_be_named_a_manager(client, admin_token):
    org_id, token = _org(client, admin_token, "Inactive Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    user_id, _ = _user(client, token, org_id, "gone")
    resp = client.post(f"/api/v1/orgs/{org_id}/users/{user_id}/deactivate", headers=auth_headers(token))
    assert resp.status_code in (200, 204), resp.text
    assert _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{group_id}", "user", user_id).status_code == 409


def test_a_directory_synced_group_keeps_its_people_but_not_its_nesting_and_managers(client, admin_token):
    org_id, token = _org(client, admin_token, "Synced Org Co")
    group_id = create_org_group(client, token, org_id, "Synced")
    nested = create_org_group(client, token, org_id, "Nested")
    manager_id, manager = _user(client, token, org_id, "syncmgr")
    person_id, _ = _user(client, token, org_id, "syncperson")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id)
    db = SessionLocal()
    try:
        group = db.get(OrgGroup, group_id)
        group.idp_synced_group_name = "directory-team"
        db.commit()
    finally:
        db.close()

    for who in (token, manager):
        assert _members(client, who, base, person_id).status_code == 409
    assert client.get(f"{base}/managers", headers=auth_headers(manager)).json()["synced"] is True
    nest = client.post(f"{base}/members", json={"member_org_group_id": nested}, headers=auth_headers(manager))
    assert nest.status_code == 204


def test_entries_go_with_the_person_the_group_and_the_organisation_membership(client, admin_token):
    org_id, token = _org(client, admin_token, "Cleanup Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    manager_group = create_org_group(client, token, org_id, "Leads")
    user_id, _ = _user(client, token, org_id, "leaver")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    _add_manager(client, token, base, "user", user_id)
    _add_manager(client, token, base, "org_group", manager_group)
    assert len(_entries(group_id)) == 2

    assert client.delete(f"/api/v1/orgs/{org_id}/groups/{manager_group}", headers=auth_headers(token)).status_code == 204
    assert len(_entries(group_id)) == 1
    assert client.delete(f"/api/v1/orgs/{org_id}/users/{user_id}/membership", headers=auth_headers(token)).status_code == 204
    assert _entries(group_id) == []
    assert client.delete(base, headers=auth_headers(token)).status_code == 204


def test_group_lists_say_how_many_managers_a_group_has(client, admin_token):
    org_id, token = _org(client, admin_token, "Count Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    manager_id, _ = _user(client, token, org_id, "counted")
    _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{group_id}", "user", manager_id)
    rows = client.get(f"/api/v1/orgs/{org_id}/groups", headers=auth_headers(token)).json()
    assert {r["name"]: r["manager_count"] for r in rows}["Team"] == 1
    updated = client.patch(
        f"/api/v1/orgs/{org_id}/groups/{group_id}", json={"idp_synced_group_name": None, "granted_org_role": None},
        headers=auth_headers(token),
    )
    assert updated.status_code == 200 and updated.json()["manager_count"] == 1


def test_the_access_a_group_grants_is_listed_for_administrators_and_managers_only(client, admin_token):
    org_id, token = _org(client, admin_token, "Access Org Co")
    project = create_project(client, token, org_id, "Granted Project")
    group_id = create_org_group(client, token, org_id, "Team")
    parent_id = create_org_group(client, token, org_id, "Parent")
    client.post(f"/api/v1/orgs/{org_id}/groups/{parent_id}/members", json={"member_org_group_id": group_id}, headers=auth_headers(token))
    client.post(f"/api/v1/projects/{project['id']}/group-roles", json={"org_group_id": parent_id, "role": "stakeholder"}, headers=auth_headers(token))
    manager_id, manager = _user(client, token, org_id, "accessmgr")
    _, plain = _user(client, token, org_id, "accessplain")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id)

    access = client.get(f"{base}/managers", headers=auth_headers(manager)).json()["access"]
    assert [(a["label"], a["project_name"], a["via"]) for a in access] == [
        ("Stakeholder", "Granted Project", "through the group Parent"),
    ]
    assert client.get(f"{base}/managers", headers=auth_headers(plain)).json()["access"] is None


def test_groups_i_manage_lists_organisation_and_project_groups(client, admin_token):
    org_id, token = _org(client, admin_token, "Managed List Org Co")
    project = create_project(client, token, org_id, "Listed Project")
    org_group = create_org_group(client, token, org_id, "Org Team")
    member_id, _ = _user(client, token, org_id, "listed")
    project_group = create_project_group(client, token, project["id"], "Project Team", users=[member_id])
    manager_id, manager = _user(client, token, org_id, "listmgr")
    _add_manager(client, token, f"/api/v1/orgs/{org_id}/groups/{org_group}", "user", manager_id)
    _add_manager(client, token, f"/api/v1/projects/{project['id']}/groups/{project_group}", "user", manager_id)

    rows = client.get(f"/api/v1/orgs/{org_id}/managed-groups", headers=auth_headers(manager)).json()
    assert [(r["kind"], r["name"]) for r in rows] == [("org_group", "Org Team"), ("project_group", "Project Team")]
    assert rows[1]["project_name"] == "Listed Project"
    assert [m["id"] for m in rows[1]["members"]] == [member_id]
    assert client.get(f"/api/v1/orgs/{org_id}/managed-groups", headers=auth_headers(token)).json() == []


def test_project_group_manager_without_a_project_role(client, admin_token):
    org_id, token = _org(client, admin_token, "Project Mgr Org Co")
    project = create_project(client, token, org_id, "Managed Project")
    other_project = create_project(client, token, org_id, "Other Project")
    group_id = create_project_group(client, token, project["id"], "Team")
    other_group = create_project_group(client, token, other_project["id"], "Other Team")
    manager_id, manager = _user(client, token, org_id, "pgmgr")
    person_id, _ = _user(client, token, org_id, "pgperson")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"

    assert _members(client, manager, base, person_id).status_code == 403
    assert _add_manager(client, token, base, "user", manager_id).status_code == 201

    assert _members(client, manager, base, person_id).status_code == 204
    assert client.delete(f"{base}/members/{person_id}", headers=auth_headers(manager)).status_code == 204
    assert client.delete(base, headers=auth_headers(manager)).status_code == 403
    assert client.post(f"{base}/roles", json={"role": "member"}, headers=auth_headers(manager)).status_code == 403
    assert _members(client, manager, f"/api/v1/projects/{other_project['id']}/groups/{other_group}", person_id).status_code == 403
    assert client.get(f"{base}/managers", headers=auth_headers(manager)).json()["can_change_members"] is True
    assert [e.project_id is not None for e in _events(group_id, "member_added")] == [True]


def test_project_group_manager_cannot_add_a_project_roster_or_a_foreign_group(client, admin_token):
    org_id, token = _org(client, admin_token, "Roster Org Co")
    project = create_project(client, token, org_id, "Roster Project")
    source = create_project(client, token, org_id, "Source Project")
    group_id = create_project_group(client, token, project["id"], "Team")
    manager_id, manager = _user(client, token, org_id, "rostermgr")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id)

    resp = client.post(f"{base}/members", json={"source_project_id": source["id"]}, headers=auth_headers(manager))
    assert resp.status_code == 403
    assert client.post(f"{base}/members", json={"source_project_id": source["id"]}, headers=auth_headers(token)).status_code == 204
    assert client.delete(f"{base}/members/{source['id']}", headers=auth_headers(manager)).status_code == 403

    other_project = create_project(client, token, org_id, "Other")
    other_group = create_project_group(client, token, other_project["id"], "Other Team")
    assert _add_manager(client, token, base, "project_group", other_group).status_code == 400
    sibling = create_project_group(client, token, project["id"], "Sibling")
    assert _add_manager(client, token, base, "project_group", sibling).status_code == 201


def test_a_manager_cannot_remove_the_last_project_manager_through_a_manager_group(client, admin_token):
    org_id, token = _org(client, admin_token, "Last Manager Org Co")
    project = create_project(client, token, org_id, "Last Manager Project")
    group_id = create_project_group(client, token, project["id"], "Managers Group")
    manager_user, manager = _user(client, token, org_id, "lastmgr")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"
    assert client.post(f"{base}/members", json={"user_id": manager_user}, headers=auth_headers(token)).status_code == 204
    assert client.post(f"{base}/roles", json={"role": "project_manager"}, headers=auth_headers(token)).status_code == 204
    _add_manager(client, token, base, "user", manager_user)
    for creator_id, roles in direct_project_roles(project["id"]).items():
        if "project_manager" in roles:
            resp = client.delete(f"/api/v1/projects/{project['id']}/roles/{creator_id}/project_manager", headers=auth_headers(token))
            assert resp.status_code == 204, resp.text

    refused = client.delete(f"{base}/members/{manager_user}", headers=auth_headers(manager))
    assert refused.status_code == 400
    assert "at least one project manager" in refused.text


def _managers_by_group(client, token, org_id):
    """`group name -> sorted (principal label, may_appoint)` for every organisation group."""
    out = {}
    for group in client.get(f"/api/v1/orgs/{org_id}/groups", headers=auth_headers(token)).json():
        listed = client.get(f"/api/v1/orgs/{org_id}/groups/{group['id']}/managers", headers=auth_headers(token)).json()
        out[group["name"]] = sorted((m["principal"]["label"], m["may_appoint"]) for m in listed["managers"])
    return out


def test_organisation_bundle_carries_group_managers(client, admin_token):
    org_id, token = _org(client, admin_token, "Bundle Managers Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    leads = create_org_group(client, token, org_id, "Leads")
    manager_id, _ = _user(client, token, org_id, "bundlemgr")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id, may_appoint=True)
    _add_manager(client, token, base, "org_group", leads)
    expected = _managers_by_group(client, token, org_id)
    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(token))
    assert exported.status_code == 200

    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Bundle Managers Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    assert _managers_by_group(client, token, imported.json()["organization"]["id"]) == expected


def test_project_bundle_carries_group_managers_that_are_groups_but_not_people(client, admin_token):
    org_id, token = _org(client, admin_token, "Project Bundle Managers Org Co")
    project = create_project(client, token, org_id, "Source")
    org_team = create_org_group(client, token, org_id, "Org Team")
    group_id = create_project_group(client, token, project["id"], "Team")
    sibling = create_project_group(client, token, project["id"], "Sibling")
    manager_id, _ = _user(client, token, org_id, "projbundlemgr")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id)
    _add_manager(client, token, base, "org_group", org_team, may_appoint=True)
    _add_manager(client, token, base, "project_group", sibling)
    exported = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert exported.status_code == 200

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": "Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    new_project = imported.json()["project"]["id"]
    groups = {g["name"]: g for g in client.get(f"/api/v1/projects/{new_project}/groups", headers=auth_headers(token)).json()}
    listed = client.get(f"/api/v1/projects/{new_project}/groups/{groups['Team']['id']}/managers", headers=auth_headers(token)).json()
    assert sorted((m["principal"]["label"], m["may_appoint"]) for m in listed["managers"]) == [("Org Team", True), ("Sibling", False)]
    assert any("people are not named from a bundle" in w for w in imported.json().get("warnings", []))


def test_a_project_created_from_a_template_copies_its_group_managers(client, admin_token):
    org_id, token = _org(client, admin_token, "Template Managers Org Co")
    template = create_project(client, token, org_id, "Template")
    assert client.patch(f"/api/v1/projects/{template['id']}", json={"is_template": True}, headers=auth_headers(token)).status_code == 200
    group_id = create_project_group(client, token, template["id"], "Team")
    sibling = create_project_group(client, token, template["id"], "Sibling")
    manager_id, _ = _user(client, token, org_id, "tplmgr")
    base = f"/api/v1/projects/{template['id']}/groups/{group_id}"
    _add_manager(client, token, base, "user", manager_id, may_appoint=True)
    _add_manager(client, token, base, "project_group", sibling)

    created = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "Child", "summary": "", "template_project_id": template["id"]},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    child = created.json()["id"]
    groups = {g["name"]: g for g in client.get(f"/api/v1/projects/{child}/groups", headers=auth_headers(token)).json()}
    listed = client.get(f"/api/v1/projects/{child}/groups/{groups['Team']['id']}/managers", headers=auth_headers(token)).json()
    assert sorted(m["principal"]["id"] for m in listed["managers"]) == sorted([manager_id, groups["Sibling"]["id"]])
    assert groups["Sibling"]["id"] != sibling


def test_project_group_lists_count_managers_and_a_viewer_reads_them_without_the_access_list(client, admin_token):
    org_id, token = _org(client, admin_token, "Project Count Org Co")
    project = create_project(client, token, org_id, "Counted Project")
    group_id = create_project_group(client, token, project["id"], "Team")
    manager_id, manager = _user(client, token, org_id, "pcountmgr")
    viewer_id, viewer = _user(client, token, org_id, "pcountviewer")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"
    granted = client.post(
        f"/api/v1/projects/{project['id']}/roles", json={"user_id": viewer_id, "role": "member"}, headers=auth_headers(token),
    )
    assert granted.status_code == 204
    assert client.post(f"{base}/roles", json={"role": "member"}, headers=auth_headers(token)).status_code == 204
    _add_manager(client, token, base, "user", manager_id)

    rows = client.get(f"/api/v1/projects/{project['id']}/groups", headers=auth_headers(token)).json()
    assert {r["name"]: r["manager_count"] for r in rows}["Team"] == 1
    seen = client.get(f"{base}/managers", headers=auth_headers(viewer)).json()
    assert seen["can_change_members"] is False and seen["can_appoint"] is False and seen["access"] is None
    assert [m["principal"]["id"] for m in seen["managers"]] == [manager_id]
    held = client.get(f"{base}/managers", headers=auth_headers(manager)).json()["access"]
    assert [(a["label"], a["project_name"]) for a in held] == [("Member", "Counted Project")]


def test_a_personal_access_token_cannot_change_members_or_managers(client, admin_token):
    org_id, token = _org(client, admin_token, "Group Token Org Co")
    group_id = create_org_group(client, token, org_id, "Team")
    user_id, _ = _user(client, token, org_id, "tokenperson")
    created = client.post("/api/v1/me/pats", json={"name": "ci", "allowed_organization_ids": [org_id]}, headers=auth_headers(token))
    assert created.status_code in (200, 201), created.text
    pat = created.json()["token"]
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"

    assert _members(client, pat, base, user_id).status_code == 403
    assert _add_manager(client, pat, base, "user", user_id).status_code == 403
    assert _entries(group_id) == []


def test_a_group_lists_its_members_by_name_for_whoever_may_change_them(client, admin_token):
    org_id, token = _org(client, admin_token, "Member List Org Co")
    project = create_project(client, token, org_id, "Member List Project")
    org_group = create_org_group(client, token, org_id, "Org Team")
    member_id, _ = _user(client, token, org_id, "listedmember")
    outsider_id, outsider = _user(client, token, org_id, "listedoutsider")
    manager_id, manager = _user(client, token, org_id, "listedmanager")
    project_group = create_project_group(client, token, project["id"], "Project Team", users=[member_id])
    org_base = f"/api/v1/orgs/{org_id}/groups/{org_group}"
    project_base = f"/api/v1/projects/{project['id']}/groups/{project_group}"
    assert _members(client, token, org_base, member_id).status_code == 204

    for base in (org_base, project_base):
        rows = client.get(f"{base}/members", headers=auth_headers(token)).json()
        assert [(r["type"], r["id"]) for r in rows] == [("user", member_id)]
        assert rows[0]["label"]
        assert client.get(f"{base}/members", headers=auth_headers(outsider)).status_code == 403
        assert _add_manager(client, token, base, "user", manager_id).status_code == 201
        assert [r["id"] for r in client.get(f"{base}/members", headers=auth_headers(manager)).json()] == [member_id]
    assert outsider_id
