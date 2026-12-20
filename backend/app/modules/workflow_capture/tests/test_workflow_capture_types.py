"""
Module: modules.workflow_capture.tests.test_workflow_capture_types

The workflow type: the organisation's seeded list and a project's view of it (own additions, overrides, hiding and
restoring), a workflow holding one type (create, change, clear, the Approved lock and the audit trail), the type rule
(Optional, Required to submit or approve, Required when created), the list filter, the record-table column, versions,
copies and publishing, the project and organisation bundles, and the approval right and rule options a type scopes.
Each test builds its own organisation.
"""

from __future__ import annotations

import csv
import io
import uuid

from app.database import SessionLocal
from app.modules import registry
from app.modules.workflow_capture.models import Workflow, WorkflowTypeDefinition
from app.modules.workflow_capture.tests._helpers import (
    add_member,
    approve,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    make_valid,
    move_to,
    org_base,
    project_base,
    setup,
    skip_review,
    start_revision,
)
from tests.conftest import auth_headers, create_project

SEEDED = ["Data flow", "User interaction", "People and systems"]


def _types(client, token, base: str) -> dict[str, dict]:
    """The list a form offers at `base`, by name."""
    resp = client.get(f"{base}/workflow-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {row["name"]: row for row in resp.json()}


def _with_type(client, token, base: str, title: str, type_name: str, **fields) -> dict:
    return create_workflow(client, token, base, title, workflow_type_id=_types(client, token, base)[type_name]["id"], **fields)


def _set_rule(client, token, base: str, rule: str | None):
    resp = client.put(f"{base}/type-settings", json={"type_rule": rule}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _update(client, token, base: str, workflow_id: str, **fields):
    current = detail(client, token, base, workflow_id)
    return client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": current["row_version"], **fields}, headers=auth_headers(token),
    )


def test_a_new_organisation_offers_three_types_and_its_projects_offer_them_too(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Seeded Co")
    listed = client.get(f"{org_base(org['id'])}/workflow-types", headers=auth_headers(token))
    assert listed.status_code == 200, listed.text
    assert [row["name"] for row in listed.json()] == SEEDED
    assert all(row["definition"] for row in listed.json())
    offered = client.get(f"{project_base(project['id'])}/workflow-types", headers=auth_headers(token)).json()
    assert [row["name"] for row in offered] == SEEDED
    assert all(row["is_enabled"] for row in offered)


def test_a_workflow_holds_one_type_shown_by_name_with_its_definition(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Hold Co")
    base = project_base(project["id"])
    created = _with_type(client, token, base, "Order goods", "Data flow")
    assert created["workflow_type_name"] == "Data flow"
    shown = detail(client, token, base, created["id"])
    assert shown["workflow_type_name"] == "Data flow"
    assert shown["workflow_type_definition"]
    assert shown["workflow_type_id"] == created["workflow_type_id"]
    untyped = create_workflow(client, token, base, "No type")
    assert (untyped["workflow_type_id"], untyped["workflow_type_name"]) == (None, None)


def test_a_type_is_changed_and_cleared_as_an_audited_change(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Change Co")
    base = project_base(project["id"])
    workflow = _with_type(client, token, base, "Order goods", "Data flow")
    other = _types(client, token, base)["User interaction"]["id"]
    resp = _update(client, token, base, workflow["id"], workflow_type_id=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["workflow_type_name"] == "User interaction"
    assert _update(client, token, base, workflow["id"], title="Renamed").json()["workflow_type_name"] == "User interaction"
    cleared = _update(client, token, base, workflow["id"], workflow_type_id=None)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["workflow_type_name"] is None
    changes = [e.detail["type"] for e in audit_events(workflow["id"]) if e.detail and "type" in e.detail]
    assert changes[0] == "Data flow"
    assert changes[1:] == [
        {"before": "Data flow", "after": "User interaction"}, {"before": "User interaction", "after": None},
    ]


def test_a_type_that_the_list_does_not_offer_is_refused(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Refuse Co")
    other_org, other_project, other_token = setup(client, admin_token, "WFT Refuse Other Co")
    base = project_base(project["id"])
    foreign = _types(client, other_token, project_base(other_project["id"]))["Data flow"]["id"]
    resp = client.post(
        f"{base}/workflows", json={"title": "Order goods", "workflow_type_id": foreign}, headers=auth_headers(token),
    )
    assert resp.status_code == 400, resp.text
    resp = client.post(
        f"{base}/workflows", json={"title": "Order goods", "workflow_type_id": "11111111-1111-1111-1111-111111111111"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 400, resp.text


def test_the_type_of_an_approved_workflow_is_locked_until_a_revision_starts(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Lock Co")
    base = project_base(project["id"])
    workflow = _with_type(client, token, base, "Order goods", "Data flow")
    built, _first, _second = built_workflow(client, token, base, "Locked")
    make_valid(client, token, base, built["id"])
    skip_review(client, token, project["id"])
    typed = _update(client, token, base, built["id"], workflow_type_id=_types(client, token, base)["Data flow"]["id"])
    assert typed.status_code == 200, typed.text
    approve(client, token, base, built["id"])
    refused = _update(client, token, base, built["id"], workflow_type_id=_types(client, token, base)["User interaction"]["id"])
    assert refused.status_code == 409, refused.text
    revision = start_revision(client, token, base, built["id"])
    changed = _update(client, token, base, revision["id"], workflow_type_id=_types(client, token, base)["User interaction"]["id"])
    assert changed.status_code == 200, changed.text
    assert workflow["workflow_type_name"] == "Data flow"


def test_the_type_rule_decides_when_a_workflow_needs_a_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Rule Co")
    base = project_base(project["id"])
    assert _set_rule(client, token, base, None)["type_rule"] == "optional"

    _set_rule(client, token, base, "required_on_create")
    refused = client.post(f"{base}/workflows", json={"title": "No type"}, headers=auth_headers(token))
    assert refused.status_code == 400, refused.text
    assert "type" in refused.json()["detail"].lower()
    assert _with_type(client, token, base, "With type", "Data flow")["workflow_type_name"] == "Data flow"

    _set_rule(client, token, base, "required_to_approve")
    workflow = built_workflow(client, token, base, "Needs a type")[0]
    make_valid(client, token, base, workflow["id"])
    check = client.get(f"{base}/workflows/{workflow['id']}/check", headers=auth_headers(token))
    assert check.status_code == 200, check.text
    assert "The workflow has no type." in [p["message"] for p in check.json()["problems"]]
    assert move_to(client, token, base, workflow["id"], "under_review").status_code != 200
    typed = _update(client, token, base, workflow["id"], workflow_type_id=_types(client, token, base)["Data flow"]["id"])
    assert typed.status_code == 200, typed.text
    assert move_to(client, token, base, workflow["id"], "under_review").status_code == 200

    _set_rule(client, token, base, "optional")
    assert create_workflow(client, token, base, "Optional again")["workflow_type_name"] is None


def test_the_organisation_sets_the_rule_and_may_lock_it(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Org Rule Co")
    org_url = f"{org_base(org['id'])}/type-settings"
    base = project_base(project["id"])
    saved = client.put(org_url, json={"type_rule": "required_on_create", "locked": True}, headers=auth_headers(token))
    assert saved.status_code == 200, saved.text
    seen = client.get(f"{base}/type-settings", headers=auth_headers(token)).json()
    assert (seen["type_rule"], seen["source"], seen["locked"]) == ("required_on_create", "organization", True)
    blocked = client.put(f"{base}/type-settings", json={"type_rule": "optional"}, headers=auth_headers(token))
    assert blocked.status_code == 409, blocked.text


def test_a_project_adds_overrides_hides_and_restores_types(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Vocab Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    own = client.post(f"{base}/workflow-types", json={"name": "Field operation", "definition": "At the site."}, headers=headers)
    assert own.status_code == 201, own.text
    listed = _types(client, token, base)
    assert list(listed) == [*SEEDED, "Field operation"]
    assert listed["Field operation"]["definition"] == "At the site."

    renamed = client.put(f"{base}/workflow-types/{listed['Data flow']['id']}", json={"name": "Data movement"}, headers=headers)
    assert renamed.status_code == 200, renamed.text
    assert "Data movement" in _types(client, token, base)
    in_use = _with_type(client, token, base, "Uses it", "Data movement")
    assert in_use["workflow_type_name"] == "Data movement"

    hidden = client.delete(f"{base}/workflow-types/{_types(client, token, base)['People and systems']['id']}", headers=headers)
    assert hidden.status_code == 204, hidden.text
    assert "People and systems" not in _types(client, token, base)
    restored = client.post(f"{base}/workflow-types/restore", json={"org_type_ids": None}, headers=headers)
    assert restored.status_code == 200, restored.text
    assert "People and systems" in _types(client, token, base)

    refused = client.delete(f"{base}/workflow-types/{_types(client, token, base)['Data movement']['id']}", headers=headers)
    assert refused.status_code in (204, 409)


def test_the_organisation_edits_its_list_and_a_type_in_use_cannot_be_deleted(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Org List Co")
    org_url, headers = f"{org_base(org['id'])}/workflow-types", auth_headers(token)
    created = client.post(org_url, json={"name": "Approval flow", "definition": "Who signs."}, headers=headers)
    assert created.status_code == 201, created.text
    base = project_base(project["id"])
    workflow = _with_type(client, token, base, "Signed", "Approval flow")
    assert workflow["workflow_type_name"] == "Approval flow"
    blocked = client.delete(f"{org_url}/{created.json()['id']}", headers=headers)
    assert blocked.status_code == 409, blocked.text
    renamed = client.patch(f"{org_url}/{created.json()['id']}", json={"name": "Sign-off flow"}, headers=headers)
    assert renamed.status_code == 200, renamed.text
    assert detail(client, token, base, workflow["id"])["workflow_type_name"] == "Sign-off flow"


def test_only_an_organisation_administrator_changes_the_organisations_list(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Gate Co")
    _user, member_token = add_member(client, token, org["id"], project["id"], "wft.member@example.com")
    org_url = f"{org_base(org['id'])}/workflow-types"
    assert client.get(org_url, headers=auth_headers(member_token)).status_code == 200
    denied = client.post(org_url, json={"name": "Mine"}, headers=auth_headers(member_token))
    assert denied.status_code == 403, denied.text
    denied = client.post(f"{project_base(project['id'])}/workflow-types", json={"name": "Mine"}, headers=auth_headers(member_token))
    assert denied.status_code == 403, denied.text


def test_a_child_project_without_types_of_its_own_offers_its_parents(client, admin_token):
    org, parent, token = setup(client, admin_token, "WFT Nest Co")
    child = create_project(client, token, org["id"], "WFT Nest Child", parent_project_id=parent["id"])
    headers = auth_headers(token)
    assert client.post(f"{project_base(parent['id'])}/workflow-types", json={"name": "Parent only"}, headers=headers).status_code == 201
    assert "Parent only" in _types(client, token, project_base(child["id"]))


def test_the_list_filters_by_type_name(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Filter Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    _with_type(client, token, base, "First", "Data flow")
    _with_type(client, token, base, "Second", "User interaction")
    create_workflow(client, token, base, "Third")

    def titles(*names: str) -> list[str]:
        resp = client.get(f"{base}/workflows", params=[("type", n) for n in names], headers=headers)
        assert resp.status_code == 200, resp.text
        return [w["title"] for w in resp.json()]

    assert titles("Data flow") == ["First"]
    assert titles("data flow", "User interaction") == ["First", "Second"]
    assert titles() == ["First", "Second", "Third"]
    assert titles("People and systems") == []


def _rows(client, token, tier: str) -> list[dict]:
    resp = client.get(f"{tier}/export", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


def _import(client, token, tier: str, rows: list[dict]):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return client.post(
        f"{tier}/import", params={"dry_run": "false"},
        files={"file": ("records.csv", out.getvalue().encode("utf-8"), "text/csv")}, headers=auth_headers(token),
    )


def test_the_export_carries_the_type_and_an_import_sets_it_by_name(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Table Co")
    base = project_base(project["id"])
    tier = f"/api/v1/projects/{project['id']}/records/workflow"
    _with_type(client, token, base, "Typed", "Data flow")
    rows = _rows(client, token, tier)
    assert rows[0]["type"] == "Data flow"

    changed = {**rows[0], "type": "User interaction"}
    created = {**rows[0], "code": "", "title": "From a file", "type": "People and systems"}
    resp = _import(client, token, tier, [changed, created])
    assert resp.status_code == 200, resp.text
    after = {r["title"]: r["type"] for r in _rows(client, token, tier)}
    assert after == {"Typed": "User interaction", "From a file": "People and systems"}

    bad = _import(client, token, tier, [{**created, "code": "", "title": "Bad", "type": "No such type"}])
    assert bad.status_code == 200, bad.text
    assert "Bad" not in {r["title"] for r in _rows(client, token, tier)}


def test_a_copy_and_a_kept_version_keep_the_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Copy Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    source = _with_type(client, token, base, "Source", "Data flow")
    copy = client.post(f"{base}/workflows/copy", json={"source_workflow_id": source["id"]}, headers=headers)
    assert copy.status_code == 201, copy.text
    assert copy.json()["workflow_type_name"] == "Data flow"

    kept = client.post(f"{base}/workflows/{source['id']}/versions", json={"comment": "Before"}, headers=headers)
    assert kept.status_code in (200, 201), kept.text
    other = _types(client, token, base)["User interaction"]["id"]
    assert _update(client, token, base, source["id"], workflow_type_id=other).status_code == 200
    version = client.get(f"{base}/workflows/{source['id']}/versions", headers=headers).json()[0]
    restored = client.post(
        f"{base}/workflows/{source['id']}/versions/{version['id']}/restore",
        json={"row_version": detail(client, token, base, source["id"])["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["workflow_type_name"] == "Data flow"


def test_a_restore_clears_a_type_the_project_no_longer_offers(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Cleared Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    own = client.post(f"{base}/workflow-types", json={"name": "Temporary"}, headers=headers)
    assert own.status_code == 201, own.text
    workflow = create_workflow(client, token, base, "Kept", workflow_type_id=_types(client, token, base)["Temporary"]["id"])
    kept = client.post(f"{base}/workflows/{workflow['id']}/versions", json={"comment": "With type"}, headers=headers)
    assert kept.status_code in (200, 201), kept.text
    assert _update(client, token, base, workflow["id"], workflow_type_id=None).status_code == 200
    in_a_version = client.delete(f"{base}/workflow-types/{own.json()['id']}", headers=headers)
    assert in_a_version.status_code == 409, in_a_version.text
    off = client.put(f"{base}/workflow-types/{own.json()['id']}", json={"is_enabled": False}, headers=headers)
    assert off.status_code == 200, off.text
    version = client.get(f"{base}/workflows/{workflow['id']}/versions", headers=headers).json()[0]
    restored = client.post(
        f"{base}/workflows/{workflow['id']}/versions/{version['id']}/restore",
        json={"row_version": detail(client, token, base, workflow["id"])["row_version"]}, headers=headers,
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["workflow_type_name"] is None
    events = [e for e in audit_events(workflow["id"]) if e.action == "version_restored"]
    assert events and (events[-1].detail or {})["type_cleared"] == "Temporary"


def test_publishing_carries_an_organisation_type_and_clears_a_project_only_one(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Publish Co")
    base, shared, headers = project_base(project["id"]), org_base(org["id"]), auth_headers(token)

    def publish(workflow_id: str) -> tuple[dict, dict]:
        wf = detail(client, token, base, workflow_id)
        preview = client.get(f"{base}/workflows/{workflow_id}/publish", params={"source": "draft"}, headers=headers)
        assert preview.status_code == 200, preview.text
        made = client.post(
            f"{base}/workflows/{workflow_id}/publish",
            json={"source": "draft", "mode": "new", "row_version": wf["row_version"], "target_row_version": None},
            headers=headers,
        )
        assert made.status_code == 200, made.text
        return preview.json(), made.json()

    typed = built_workflow(client, token, base, "Org typed")[0]
    assert _update(client, token, base, typed["id"], workflow_type_id=_types(client, token, base)["Data flow"]["id"]).status_code == 200
    preview, made = publish(typed["id"])
    assert preview["cleared_type"] is None
    assert detail(client, token, shared, made["id"])["workflow_type_name"] == "Data flow"

    assert client.post(f"{base}/workflow-types", json={"name": "Project only"}, headers=headers).status_code == 201
    local = built_workflow(client, token, base, "Local typed")[0]
    assert _update(client, token, base, local["id"], workflow_type_id=_types(client, token, base)["Project only"]["id"]).status_code == 200
    preview, made = publish(local["id"])
    assert preview["cleared_type"] == "Project only"
    assert detail(client, token, shared, made["id"])["workflow_type_name"] is None


def test_a_project_bundle_carries_the_types_a_project_added_and_the_type_of_each_workflow(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Bundle Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    assert client.post(
        f"{base}/workflow-types", json={"name": "Field operation", "definition": "At the site."}, headers=headers,
    ).status_code == 201
    hidden = _types(client, token, base)["People and systems"]["id"]
    assert client.delete(f"{base}/workflow-types/{hidden}", headers=headers).status_code == 204
    _with_type(client, token, base, "Own type", "Field operation")
    _with_type(client, token, base, "Org type", "Data flow")

    export = client.get(f"/api/v1/projects/{project['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "WFT Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=headers,
    )
    assert imported.status_code in (200, 201), imported.text
    copy_id = imported.json().get("project", imported.json())["id"]
    copy_base = project_base(copy_id)
    names = _types(client, token, copy_base)
    assert "Field operation" in names and "People and systems" not in names
    assert names["Field operation"]["definition"] == "At the site."
    listed = {w["title"]: w["workflow_type_name"] for w in client.get(f"{copy_base}/workflows", headers=headers).json()}
    assert listed == {"Own type": "Field operation", "Org type": "Data flow"}


def test_an_organisation_bundle_carries_its_types_and_their_workflows(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Org Bundle Co")
    headers = auth_headers(token)
    shared = org_base(org["id"])
    assert client.post(f"{shared}/workflow-types", json={"name": "Approval flow", "definition": "Who signs."}, headers=headers).status_code == 201
    types = {row["name"]: row["id"] for row in client.get(f"{shared}/workflow-types", headers=headers).json()}
    made = client.post(
        f"{shared}/workflows", json={"title": "Shared", "workflow_type_id": types["Approval flow"]}, headers=headers,
    )
    assert made.status_code == 201, made.text
    assert made.json()["workflow_type_name"] == "Approval flow"

    export = client.get(f"/api/v1/orgs/{org['id']}/export", headers=headers)
    assert export.status_code == 200, export.text
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "WFT Org Bundle Copy"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code in (200, 201), imported.text
    copy_id = imported.json().get("organization", imported.json())["id"]
    db = SessionLocal()
    try:
        names = {row.name for row in db.query(WorkflowTypeDefinition).filter(WorkflowTypeDefinition.organization_id == copy_id)}
        assert names == {*SEEDED, "Approval flow"}
        listed = db.query(Workflow).filter(Workflow.organization_id == copy_id).all()
        assert len(listed) == 1 and listed[0].title == "Shared"
        held = db.get(WorkflowTypeDefinition, listed[0].org_type_id)
        assert held is not None and held.name == "Approval flow" and held.definition == "Who signs."
    finally:
        db.close()


def test_an_approval_right_can_name_one_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Approve Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    user_id, user_token = add_member(client, token, org["id"], project["id"], "wft.approver@example.com")
    role = client.post(
        f"/api/v1/orgs/{org['id']}/custom-roles",
        json={
            "name": "Data flow approver", "description": "Approves Data flow workflows.", "scope": "project",
            "permissions": ["workflow:approve_baseline:Data flow"],
        },
        headers=headers,
    )
    assert role.status_code in (200, 201), role.text
    granted = client.post(
        f"/api/v1/orgs/{org['id']}/custom-roles/{role.json()['id']}/users/{user_id}", json={"project_id": project["id"]},
        headers=headers,
    )
    assert granted.status_code in (200, 201, 204), granted.text
    skip_review(client, token, project["id"])

    def ready(title: str, type_name: str) -> dict:
        workflow = built_workflow(client, token, base, title)[0]
        make_valid(client, token, base, workflow["id"])
        assert _update(client, token, base, workflow["id"], workflow_type_id=_types(client, token, base)[type_name]["id"]).status_code == 200
        return workflow

    allowed, refused = ready("Data one", "Data flow"), ready("People one", "People and systems")
    ok = move_to(client, user_token, base, allowed["id"], "approved")
    assert ok.status_code == 200, ok.text
    no = move_to(client, user_token, base, refused["id"], "approved")
    assert no.status_code == 403, no.text
    capabilities = client.get(f"{base}/capabilities", headers=auth_headers(user_token))
    assert capabilities.status_code == 200, capabilities.text
    assert capabilities.json()["approve_workflows"] is True


def test_a_rule_may_name_the_projects_workflow_types(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Rule Options Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    assert client.post(f"{base}/workflow-types", json={"name": "Field operation"}, headers=headers).status_code == 201
    db = SessionLocal()
    try:
        project_names = registry.get_record_subtype_options(db, uuid.UUID(org["id"]), uuid.UUID(project["id"]), "workflow")
        profile_names = registry.get_record_subtype_options(db, uuid.UUID(org["id"]), None, "workflow")
        other = registry.get_record_subtype_options(db, uuid.UUID(org["id"]), uuid.UUID(project["id"]), "requirement")
    finally:
        db.close()
    assert project_names == [*SEEDED, "Field operation"]
    assert profile_names == SEEDED
    assert other is None


def test_the_type_is_a_field_of_a_custom_report(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Report Co")
    base = project_base(project["id"])
    workflow = _with_type(client, token, base, "Reported", "User interaction")
    from app.modules.workflow_capture.report_fields import REPORT_FIELDS

    keys = [f.key for f in REPORT_FIELDS["workflow"].fields]
    assert "workflow_type" in keys
    assert workflow["workflow_type_name"] == "User interaction"


def _traceability_url(project_id: str, suffix: str = "") -> str:
    return f"/api/v1/projects/{project_id}/modules/traceability/rules{suffix}"


def test_a_traceability_rule_limited_to_a_type_counts_only_workflows_of_that_type(client, admin_token):
    org, project, token = setup(client, admin_token, "WFT Rule Scope Co")
    base, headers = project_base(project["id"]), auth_headers(token)
    enabled = client.put(f"/api/v1/orgs/{org['id']}/modules/traceability", json={"enabled": True}, headers=headers)
    assert enabled.status_code == 200, enabled.text
    _with_type(client, token, base, "First data", "Data flow")
    _with_type(client, token, base, "Second data", "Data flow")
    _with_type(client, token, base, "A conversation", "User interaction")
    create_workflow(client, token, base, "Untyped")

    made_rules: list[str] = []

    def in_scope(subtype: str | None) -> int:
        made_rules.append(subtype or "any")
        made = client.post(
            _traceability_url(project["id"]),
            json={
                "name": f"Rule {len(made_rules)} for {subtype}", "source_type": "workflow", "source_subtype": subtype, "level": "informational",
                "requires": {"op": "link", "targets": [{"artefact_type": "requirement", "subtype": None}]},
            },
            headers=headers,
        )
        assert made.status_code == 201, made.text
        shown = client.get(_traceability_url(project["id"], f"/{made.json()['id']}/evaluation"), headers=headers)
        assert shown.status_code == 200, shown.text
        return shown.json()["in_scope"]

    assert in_scope("Data flow") == 2
    assert in_scope("User interaction") == 1
    assert in_scope("People and systems") == 0
    assert in_scope(None) == 4
    renamed = client.put(
        f"{base}/workflow-types/{_types(client, token, base)['Data flow']['id']}", json={"name": "Data movement"}, headers=headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert in_scope("Data flow") == 0
    assert in_scope("Data movement") == 2
