"""A group's change history (`services.group_audit`, `group_membership`, `group_history`): every change from every
source records one entry, the history is readable by administrators and managers only, and it survives the group."""

import csv
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.organization import Organization, OrgGroup
from app.services.oidc_provisioning import find_or_provision_user, sync_org_groups_from_claims
from tests.conftest import (
    auth_headers,
    create_org_admin_in,
    create_org_group,
    create_org_user,
    create_project,
    create_project_group,
    login,
)


def _org(client, admin_token, name):
    org, token = create_org_admin_in(client, admin_token, name)
    return org["id"], token


def _user(client, token, org_id, local):
    user_id = create_org_user(client, token, org_id, f"{local}@example.com")
    return user_id, login(client, f"{local}@example.com", "Password123!")


def _history(client, token, url, **params):
    resp = client.get(url, params={"order": "asc", **params}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()["entries"]


def _changes(entries):
    return [(e["change"], e["source"]) for e in entries]


def _org_history(client, token, org_id, group_id, **params):
    return _history(client, token, f"/api/v1/orgs/{org_id}/groups/{group_id}/history", **params)


def test_manual_changes_to_an_org_group_record_one_entry_each(client, admin_token):
    org_id, token = _org(client, admin_token, "History Manual Org")
    group_id = create_org_group(client, token, org_id, "Team")
    nested = create_org_group(client, token, org_id, "Nested")
    person_id, _ = _user(client, token, org_id, "alice")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"

    client.post(f"{base}/members", json={"user_id": person_id}, headers=auth_headers(token))
    client.post(f"{base}/members", json={"user_id": person_id}, headers=auth_headers(token))  # no effect: no entry
    client.post(f"{base}/members", json={"member_org_group_id": nested}, headers=auth_headers(token))
    client.delete(f"{base}/members/{person_id}", headers=auth_headers(token))
    client.delete(f"{base}/members/{person_id}", headers=auth_headers(token))  # no effect: no entry

    entries = _org_history(client, token, org_id, group_id)
    assert _changes(entries) == [
        ("created", "manual"), ("member_added", "manual"), ("member_added", "manual"), ("member_removed", "manual"),
    ]
    added_person, added_group, removed = entries[1], entries[2], entries[3]
    assert added_person["member"]["id"] == person_id and added_person["member"]["type"] == "user"
    assert added_group["member"]["id"] == nested and added_group["member"]["type"] == "org_group"
    assert removed["before"]["member_id"] == person_id and removed["after"] is None
    assert all(e["actor"] is not None and e["group_name"] == "Team" for e in entries)


def test_managers_settings_and_roles_are_recorded(client, admin_token):
    org_id, token = _org(client, admin_token, "History Managers Org")
    group_id = create_org_group(client, token, org_id, "Team")
    manager_id, _ = _user(client, token, org_id, "boss")
    base = f"/api/v1/orgs/{org_id}/groups/{group_id}"

    client.post(f"{base}/managers", json={"principal": {"type": "user", "id": manager_id}, "may_appoint": False}, headers=auth_headers(token))
    entry_id = client.get(f"{base}/managers", headers=auth_headers(token)).json()["managers"][0]["id"]
    client.patch(f"{base}/managers/{entry_id}", json={"may_appoint": True}, headers=auth_headers(token))
    client.patch(base, json={"idp_synced_group_name": "dir-team", "granted_org_role": "project_creator"}, headers=auth_headers(token))
    # The same values again record no entry.
    client.patch(base, json={"idp_synced_group_name": "dir-team", "granted_org_role": "project_creator"}, headers=auth_headers(token))
    client.delete(f"{base}/managers/{entry_id}", headers=auth_headers(token))

    entries = _org_history(client, token, org_id, group_id)
    assert [e["change"] for e in entries] == [
        "created", "manager_added", "manager_changed", "settings_changed", "manager_removed",
    ]
    changed = entries[2]
    assert changed["before"]["may_appoint"] is False and changed["after"]["may_appoint"] is True
    assert entries[3]["after"]["idp_synced_group_name"] == "dir-team" and entries[3]["before"]["idp_synced_group_name"] is None
    assert entries[1]["member"]["id"] == manager_id
    assert {e["category"] for e in entries} == {"settings", "managers"}


def test_project_group_changes_and_roles_are_recorded_and_the_group_outlives_its_history_view(client, admin_token):
    org_id, token = _org(client, admin_token, "History Project Org")
    project = create_project(client, token, org_id, "History Project")
    person_id, _ = _user(client, token, org_id, "bob")
    org_group = create_org_group(client, token, org_id, "Org team")
    group_id = create_project_group(client, token, project["id"], "Reviewers")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"

    client.post(f"{base}/members", json={"user_id": person_id}, headers=auth_headers(token))
    client.post(f"{base}/members", json={"org_group_id": org_group}, headers=auth_headers(token))
    client.post(f"{base}/roles", json={"role": "stakeholder"}, headers=auth_headers(token))
    client.delete(f"{base}/roles/stakeholder", headers=auth_headers(token))
    client.delete(f"{base}/members/{person_id}", headers=auth_headers(token))

    entries = _history(client, token, f"{base}/history")
    assert [e["change"] for e in entries] == [
        "created", "member_added", "member_added", "role_granted", "role_revoked", "member_removed",
    ]
    assert entries[3]["role_label"] == "Stakeholder" and entries[3]["role_kind"] == "project"
    assert entries[1]["member"]["id"] == person_id
    assert entries[2]["member"]["type"] == "org_group"
    assert all(e["project_id"] == project["id"] for e in entries)

    client.delete(base, headers=auth_headers(token))
    assert client.get(f"{base}/history", headers=auth_headers(token)).status_code == 404

    everything = _history(client, token, f"/api/v1/orgs/{org_id}/group-history")
    mine = [e for e in everything if e["group_id"] == group_id]
    assert mine[-1]["change"] == "deleted" and mine[-1]["group_exists"] is False
    assert {e["group_name"] for e in mine} == {"Reviewers"}


def test_a_source_project_added_to_a_project_group_is_listed_by_its_name(client, admin_token):
    org_id, token = _org(client, admin_token, "History Source Org")
    project = create_project(client, token, org_id, "History Target")
    source = create_project(client, token, org_id, "History Source")
    group_id = create_project_group(client, token, project["id"], "Everyone in the source")
    base = f"/api/v1/projects/{project['id']}/groups/{group_id}"

    added = client.post(f"{base}/members", json={"source_project_id": source["id"]}, headers=auth_headers(token))
    assert added.status_code == 204, added.text
    client.delete(f"{base}/members/{source['id']}", headers=auth_headers(token))

    entries = _history(client, token, f"{base}/history")
    assert [e["change"] for e in entries] == ["created", "member_added", "member_removed"]
    assert [e["member_project_name"] for e in entries] == [None, "History Source", "History Source"]
    assert entries[1]["member"] is None
    assert any(e["member_project_name"] == "History Source" for e in _history(client, token, f"/api/v1/orgs/{org_id}/group-history"))


def test_directory_provisioning_records_who_was_added_removed_and_renamed(client, admin_token):
    org_id, token = _org(client, admin_token, "History Scim Org")
    scim = client.post(f"/api/v1/orgs/{org_id}/scim-token", headers=auth_headers(token)).json()["token"]
    first_id, _ = _user(client, token, org_id, "carol")
    second_id, _ = _user(client, token, org_id, "dave")
    group = client.post(
        "/scim/v2/Groups", json={"displayName": "Directory team", "members": [{"value": first_id}]},
        headers=auth_headers(scim),
    ).json()
    client.patch(
        f"/scim/v2/Groups/{group['id']}",
        json={"Operations": [
            {"op": "add", "path": "members", "value": [{"value": second_id}]},
            {"op": "remove", "path": f'members[value eq "{first_id}"]'},
            {"op": "replace", "path": "displayName", "value": "Directory crew"},
        ]},
        headers=auth_headers(scim),
    )

    entries = _org_history(client, token, org_id, group["id"])
    assert _changes(entries) == [
        ("created", "directory"), ("member_added", "directory"), ("member_added", "directory"),
        ("member_removed", "directory"), ("renamed", "directory"),
    ]
    assert all(e["actor"] is None for e in entries)
    assert entries[-1]["before"] == {"name": "Directory team"} and entries[-1]["after"] == {"name": "Directory crew"}
    assert entries[3]["member"]["id"] == first_id

    client.delete(f"/scim/v2/Groups/{group['id']}", headers=auth_headers(scim))
    everything = _history(client, token, f"/api/v1/orgs/{org_id}/group-history")
    assert everything[-1]["change"] == "deleted" and everything[-1]["source"] == "directory"
    assert all(e["change"] != "scim_replaced" for e in everything)


def test_single_sign_on_group_sync_records_additions_and_removals():
    db = SessionLocal()
    try:
        org = Organization(name="History Sso Org")
        db.add(org)
        db.flush()
        group = OrgGroup(organization_id=org.id, name="Engineering", idp_synced_group_name="eng-team")
        db.add(group)
        db.flush()
        user = find_or_provision_user(
            db, {"sub": "history-sso-subject", "email": "historysso@example.com", "email_verified": True},
            issuer="https://idp-a.example.com/realms/tenant",
            org=Organization(name="Transient", oidc_issuer_url="https://idp-a.example.com/realms/tenant", sso_enabled=True),
        )
        sync_org_groups_from_claims(db, user, org, {"groups": ["eng-team"]})
        sync_org_groups_from_claims(db, user, org, {"groups": ["eng-team"]})
        sync_org_groups_from_claims(db, user, org, {"groups": ["other"]})
        db.commit()
        events = list(db.scalars(
            select(AuditEvent).where(AuditEvent.entity_id == str(group.id)).order_by(AuditEvent.created_at, AuditEvent.id)
        ))
        assert [(e.action, e.detail["source"], e.actor_id, e.organization_id) for e in events] == [
            ("member_added", "sso", None, org.id), ("member_removed", "sso", None, org.id),
        ]
        assert events[0].detail["member_id"] == str(user.id)
    finally:
        db.close()


def test_leaving_the_organisation_records_each_membership_and_manager_entry_lost(client, admin_token):
    org_id, token = _org(client, admin_token, "History Leaving Org")
    person_id, _ = _user(client, token, org_id, "erin")
    project = create_project(client, token, org_id, "Leaving Project")
    org_group = create_org_group(client, token, org_id, "Org team", users=[person_id])
    project_group = create_project_group(client, token, project["id"], "Project team", users=[person_id])
    client.post(
        f"/api/v1/orgs/{org_id}/groups/{org_group}/managers",
        json={"principal": {"type": "user", "id": person_id}, "may_appoint": False}, headers=auth_headers(token),
    )

    assert client.delete(f"/api/v1/orgs/{org_id}/users/{person_id}/membership", headers=auth_headers(token)).status_code == 204

    org_entries = _org_history(client, token, org_id, org_group)
    removal = [e for e in org_entries if e["change"] in ("member_removed", "manager_removed")]
    assert [(e["change"], e["source"]) for e in removal] == [
        ("member_removed", "organisation_membership"), ("manager_removed", "organisation_membership"),
    ]
    project_entries = _history(client, token, f"/api/v1/projects/{project['id']}/groups/{project_group}/history")
    assert project_entries[-1]["change"] == "member_removed" and project_entries[-1]["source"] == "organisation_membership"


def test_deleting_a_group_records_what_it_takes_from_the_groups_around_it(client, admin_token):
    org_id, token = _org(client, admin_token, "History Delete Org")
    child = create_org_group(client, token, org_id, "Child")
    parent = create_org_group(client, token, org_id, "Parent", nested=[child])
    project = create_project(client, token, org_id, "Delete Project")
    project_group = create_project_group(client, token, project["id"], "Holder")
    client.post(
        f"/api/v1/projects/{project['id']}/groups/{project_group}/members", json={"org_group_id": child},
        headers=auth_headers(token),
    )

    assert client.delete(f"/api/v1/orgs/{org_id}/groups/{child}", headers=auth_headers(token)).status_code == 204

    parent_entries = _org_history(client, token, org_id, parent)
    assert parent_entries[-1]["change"] == "member_removed" and parent_entries[-1]["member"]["id"] == child
    holder_entries = _history(client, token, f"/api/v1/projects/{project['id']}/groups/{project_group}/history")
    assert holder_entries[-1]["change"] == "member_removed"
    everything = _history(client, token, f"/api/v1/orgs/{org_id}/group-history")
    deleted = [e for e in everything if e["change"] == "deleted"]
    assert [(e["group_name"], e["group_exists"]) for e in deleted] == [("Child", False)]


def test_a_template_copy_records_its_groups_roles_and_members_with_the_template_source(client, admin_token):
    org_id, token = _org(client, admin_token, "History Template Org")
    person_id, _ = _user(client, token, org_id, "frank")
    template = create_project(client, token, org_id, "Template")
    group = create_project_group(client, token, template["id"], "Standing team", users=[person_id])
    client.post(f"/api/v1/projects/{template['id']}/groups/{group}/roles", json={"role": "member"}, headers=auth_headers(token))
    client.patch(f"/api/v1/projects/{template['id']}", json={"is_template": True}, headers=auth_headers(token))
    created = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "Copy", "summary": "", "template_project_id": template["id"]},
        headers=auth_headers(token),
    ).json()

    groups = client.get(f"/api/v1/projects/{created['id']}/groups", headers=auth_headers(token)).json()
    copy_id = next(g["id"] for g in groups if g["name"] == "Standing team")
    entries = _history(client, token, f"/api/v1/projects/{created['id']}/groups/{copy_id}/history")
    assert _changes(entries) == [
        ("created", "template"), ("role_granted", "template"), ("member_added", "template"),
    ]


def test_importing_a_project_records_its_groups_and_roles_with_the_import_source(client, admin_token):
    org_id, token = _org(client, admin_token, "History Import Org")
    project = create_project(client, token, org_id, "Export me")
    group = create_project_group(client, token, project["id"], "Exported team")
    client.post(f"/api/v1/projects/{project['id']}/groups/{group}/roles", json={"role": "stakeholder"}, headers=auth_headers(token))
    bundle = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token)).content
    assert zipfile.is_zipfile(io.BytesIO(bundle))

    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": "Imported"},
        files={"file": ("bundle.zip", bundle, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    project_id = imported.json()["project"]["id"] if "project" in imported.json() else imported.json()["id"]
    groups = client.get(f"/api/v1/projects/{project_id}/groups", headers=auth_headers(token)).json()
    new_id = next(g["id"] for g in groups if g["name"] == "Exported team")
    entries = _history(client, token, f"/api/v1/projects/{project_id}/groups/{new_id}/history")
    assert _changes(entries) == [("created", "import"), ("role_granted", "import")]


def test_who_may_read_a_groups_history(client, admin_token):
    org_id, token = _org(client, admin_token, "History Access Org")
    other_org, other_token = _org(client, admin_token, "History Other Org")
    manager_id, manager = _user(client, token, org_id, "manager1")
    _, plain = _user(client, token, org_id, "plain1")
    group_id = create_org_group(client, token, org_id, "Team")
    client.post(
        f"/api/v1/orgs/{org_id}/groups/{group_id}/managers",
        json={"principal": {"type": "user", "id": manager_id}, "may_appoint": False}, headers=auth_headers(token),
    )
    url = f"/api/v1/orgs/{org_id}/groups/{group_id}/history"

    assert client.get(url, headers=auth_headers(token)).status_code == 200
    assert client.get(url, headers=auth_headers(manager)).status_code == 200
    assert client.get(url, headers=auth_headers(plain)).status_code == 403
    assert client.get(f"/api/v1/orgs/{other_org}/groups/{group_id}/history", headers=auth_headers(other_token)).status_code == 404
    assert client.get(f"/api/v1/orgs/{org_id}/group-history", headers=auth_headers(manager)).status_code == 403
    assert client.get(f"/api/v1/orgs/{org_id}/group-history", headers=auth_headers(token)).status_code == 200

    project = create_project(client, token, org_id, "Access Project")
    project_group = create_project_group(client, token, project["id"], "Reviewers")
    project_url = f"/api/v1/projects/{project['id']}/groups/{project_group}/history"
    client.post(
        f"/api/v1/projects/{project['id']}/groups/{project_group}/managers",
        json={"principal": {"type": "user", "id": manager_id}, "may_appoint": False}, headers=auth_headers(token),
    )
    assert client.get(project_url, headers=auth_headers(manager)).status_code == 200
    assert client.get(project_url, headers=auth_headers(plain)).status_code in (403, 404)


def test_the_history_filters_by_kind_person_and_time(client, admin_token):
    org_id, token = _org(client, admin_token, "History Filter Org")
    first_id, _ = _user(client, token, org_id, "gina")
    second_id, _ = _user(client, token, org_id, "hank")
    group_id = create_org_group(client, token, org_id, "Team", users=[first_id, second_id])
    client.post(
        f"/api/v1/orgs/{org_id}/groups/{group_id}/managers",
        json={"principal": {"type": "user", "id": first_id}, "may_appoint": False}, headers=auth_headers(token),
    )

    membership = _org_history(client, token, org_id, group_id, category="membership")
    assert [e["change"] for e in membership] == ["member_added", "member_added"]
    assert [e["change"] for e in _org_history(client, token, org_id, group_id, category=["managers", "settings"])] == [
        "created", "manager_added",
    ]
    named = _org_history(client, token, org_id, group_id, person=second_id)
    assert [e["member"]["id"] for e in named] == [second_id]
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert _org_history(client, token, org_id, group_id, since=future) == []
    unknown = client.get(
        f"/api/v1/orgs/{org_id}/groups/{group_id}/history", params={"category": "nonsense"}, headers=auth_headers(token),
    )
    assert unknown.status_code == 422


def test_entries_before_the_current_shape_are_still_listed(client, admin_token):
    org_id, token = _org(client, admin_token, "History Legacy Org")
    person_id, _ = _user(client, token, org_id, "ivy")
    group_id = create_org_group(client, token, org_id, "Team")
    db = SessionLocal()
    try:
        for action, detail in (("member_added", {"user_id": person_id}), ("member_removed", {"member_id": person_id})):
            db.add(AuditEvent(
                entity_type="org_group", entity_id=group_id, action=action, actor_id=None, organization_id=uuid.UUID(org_id),
                detail=detail, created_at=datetime.now(UTC),
            ))
        db.commit()
    finally:
        db.close()
    entries = _org_history(client, token, org_id, group_id)
    legacy = [e for e in entries if e["change"] in ("member_added", "member_removed")]
    assert [(e["change"], e["source"], e["member"]["id"]) for e in legacy] == [
        ("member_added", "manual", person_id), ("member_removed", "manual", person_id),
    ]


def test_events_hold_identifiers_and_never_names_or_addresses(client, admin_token):
    org_id, token = _org(client, admin_token, "History Identifiers Org")
    person_id, _ = _user(client, token, org_id, "jill")
    group_id = create_org_group(client, token, org_id, "Team", users=[person_id])
    db = SessionLocal()
    try:
        events = list(db.scalars(select(AuditEvent).where(AuditEvent.entity_id == group_id).order_by(AuditEvent.created_at, AuditEvent.id)))
        text = " ".join(str(e.detail) for e in events)
        assert "jill@example.com" not in text and "jill" not in text.replace("member_id", "")
    finally:
        db.close()


def test_the_history_exports_as_guarded_csv_and_records_one_event(client, admin_token):
    org_id, token = _org(client, admin_token, "History Export Org")
    group_id = create_org_group(client, token, org_id, "=HYPERLINK(1)")
    person_id, _ = _user(client, token, org_id, "kate")
    client.post(f"/api/v1/orgs/{org_id}/groups/{group_id}/members", json={"user_id": person_id}, headers=auth_headers(token))

    resp = client.get(f"/api/v1/orgs/{org_id}/groups/{group_id}/history/export", headers=auth_headers(token))
    assert resp.status_code == 200 and "text/csv" in resp.headers["content-type"]
    body = resp.content.decode("utf-8-sig")
    lines = body.splitlines()
    assert lines[0].startswith("Time (UTC),Group,Group type,Kind,Change,Source")
    rows = list(csv.reader(io.StringIO(body)))
    assert len(lines) == 3 and rows[1][1] == "'=HYPERLINK(1)"
    assert not any(cell.startswith(("=", "+", "-", "@")) for row in rows[1:] for cell in row)
    db = SessionLocal()
    try:
        exported = list(db.scalars(
            select(AuditEvent).where(AuditEvent.action == "group_history_exported").order_by(AuditEvent.created_at, AuditEvent.id)
        ))
        assert len(exported) == 1 and exported[0].detail["rows"] == 2
        assert "kate" not in str(exported[0].detail)
    finally:
        db.close()
    everything = client.get(f"/api/v1/orgs/{org_id}/group-history/export", headers=auth_headers(token))
    assert everything.status_code == 200


def test_the_project_history_names_the_person_a_group_event_concerns(client, admin_token):
    org_id, token = _org(client, admin_token, "History Project Page Org")
    project = create_project(client, token, org_id, "Page Project")
    person_id, _ = _user(client, token, org_id, "lena")
    group_id = create_project_group(client, token, project["id"], "Reviewers", users=[person_id])

    changes = client.get(
        f"/api/v1/projects/{project['id']}/changes", params={"entity_type": "project_group"}, headers=auth_headers(token),
    ).json()
    added = [c for c in changes if c["action"] == "member_added" and c["entity_id"] == group_id]
    assert [c["detail"]["member_label"] for c in added] == ["lena"]
    group_history = _history(client, token, f"/api/v1/projects/{project['id']}/groups/{group_id}/history")
    assert [e["member"]["label"] for e in group_history if e["change"] == "member_added"] == ["lena"]


def test_the_project_history_names_the_source_project_of_a_group_event(client, admin_token):
    org_id, token = _org(client, admin_token, "History Source Page Org")
    project = create_project(client, token, org_id, "Page Target")
    source = create_project(client, token, org_id, "Page Source")
    group_id = create_project_group(client, token, project["id"], "Everyone in the source")
    client.post(
        f"/api/v1/projects/{project['id']}/groups/{group_id}/members", json={"source_project_id": source["id"]}, headers=auth_headers(token),
    )

    changes = client.get(
        f"/api/v1/projects/{project['id']}/changes", params={"entity_type": "project_group"}, headers=auth_headers(token),
    )
    assert changes.status_code == 200, changes.text
    added = [c for c in changes.json() if c["action"] == "member_added" and c["entity_id"] == group_id]
    assert [c["detail"]["member_label"] for c in added] == ["Page Source"]
