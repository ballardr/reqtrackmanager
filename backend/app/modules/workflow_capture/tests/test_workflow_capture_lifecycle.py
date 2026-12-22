"""
Module: modules.workflow_capture.tests.test_workflow_capture_lifecycle

A workflow's states: who may make each move, the optional review step, changes during a review and their guard, the
lock on an Approved workflow and the revision that lifts it, kept versions, restore and discard. Each test builds its own
organisation.
"""

from __future__ import annotations

from sqlalchemy import event

from app.database import SessionLocal, engine
from app.modules.workflow_capture.health import measure_workflows
from app.modules.workflow_capture.tests._helpers import (
    add_member,
    add_step,
    approve,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    grant_project_role,
    link,
    org_base,
    project_base,
    setup,
    skip_review,
    start_revision,
)
from tests.conftest import auth_headers, create_component_and_category


def _move(client, token, base: str, workflow_id: str, to: str, comment: str = "", row_version: int | None = None):
    if row_version is None:
        row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/transition", json={"to": to, "row_version": row_version, "comment": comment},
        headers=auth_headers(token),
    )


def _moved(client, token, base: str, workflow_id: str, to: str, comment: str = "") -> dict:
    resp = _move(client, token, base, workflow_id, to, comment)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _versions(client, token, base: str, workflow_id: str) -> list[dict]:
    resp = client.get(f"{base}/workflows/{workflow_id}/versions", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _rename_step(client, token, base: str, step_id: str, name: str) -> None:
    current = client.get(f"{base}/steps/{step_id}", headers=auth_headers(token)).json()
    resp = client.put(
        f"{base}/steps/{step_id}", json={"row_version": current["row_version"], "name": name}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _names(shown: dict) -> list[str]:
    return [s["name"] for s in shown["content"]["steps"]]


def _person(client, token, org, project, email: str, *roles: str) -> str:
    """A project member holding `roles`; returns their token."""
    user_id, member = add_member(client, token, org["id"], project["id"], email)
    for role in roles:
        grant_project_role(client, token, project["id"], user_id, role)
    return member


def _end_move(client, token, project_id: str, workflow_id: str, move: str, body: dict | None = None):
    """A standard end-state move (`withdraw`, `reinstate`, `restart`) of the project's workflow through the generic route."""
    return client.post(
        f"/api/v1/projects/{project_id}/artefacts/workflow/{workflow_id}/{move}", json=body or {}, headers=auth_headers(token),
    )


def _actions(workflow_id: str) -> list[str]:
    return [e.action for e in audit_events(workflow_id)]


# --- Moves -----------------------------------------------------------------


def test_with_the_review_step_off_an_approver_approves_a_draft_directly(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Direct Co")
    base = project_base(project["id"])
    skip_review(client, token, project["id"])
    workflow, *_ = built_workflow(client, token, base)
    shown = detail(client, token, base, workflow["id"])
    assert shown["allowed_next_statuses"] == ["approved"]
    assert shown["review_step"] is False
    assert _move(client, token, base, workflow["id"], "under_review").status_code == 409
    member = _person(client, token, org, project, "wf.direct@example.com", "workflow_author")
    # An author who is not an approver may not approve, even with the review step off.
    assert _move(client, member, base, workflow["id"], "approved").status_code == 403

    approved = _moved(client, token, base, workflow["id"], "approved")
    assert (approved["status"], approved["has_pending_revision"]) == ("approved", False)
    assert [(v["version_no"], v["event"]) for v in _versions(client, token, base, workflow["id"])] == [(1, "approved")]
    assert "approved" in _actions(workflow["id"])


def test_the_review_step_is_on_by_default_and_approval_cannot_be_switched_off(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Review Step Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    shown = detail(client, token, base, workflow["id"])
    assert (shown["review_step"], shown["allowed_next_statuses"]) == (True, ["under_review"])
    assert _move(client, token, base, workflow["id"], "approved").status_code == 409
    # The approval setting and Save and activate no longer exist: a workflow is always approved by an approver.
    assert client.get(f"{base}/approval-settings", headers=auth_headers(token)).status_code == 404
    assert client.put(f"{base}/approval-settings", json={"approval_required": False}, headers=auth_headers(token)).status_code == 404
    made = client.post(f"{base}/workflows", json={"title": "Held", "activate": True}, headers=auth_headers(token))
    assert made.status_code == 201, made.text
    assert made.json()["status"] == "draft"


def test_with_approval_an_approver_activates_what_an_author_submitted(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Approve Co")
    base = project_base(project["id"])
    author = _person(client, token, org, project, "wf.author@example.com", "workflow_author")
    approver = _person(client, token, org, project, "wf.approver@example.com", "workflow_approver")
    workflow, *_ = built_workflow(client, author, base)

    assert _move(client, author, base, workflow["id"], "approved").status_code == 409
    submitted = _moved(client, author, base, workflow["id"], "under_review")
    assert submitted["allowed_next_statuses"] == ["draft"]
    assert _move(client, author, base, workflow["id"], "approved").status_code == 403
    assert _move(client, approver, base, workflow["id"], "under_review").status_code == 409

    assert detail(client, approver, base, workflow["id"])["return_needs_comment"] is True
    assert detail(client, author, base, workflow["id"])["return_needs_comment"] is False
    # Returning someone else's submission needs a comment.
    assert _move(client, approver, base, workflow["id"], "draft").status_code == 400
    _moved(client, approver, base, workflow["id"], "draft", "Name the second step")
    _moved(client, author, base, workflow["id"], "under_review")
    _moved(client, author, base, workflow["id"], "draft")
    _moved(client, author, base, workflow["id"], "under_review")
    assert _moved(client, approver, base, workflow["id"], "approved")["status"] == "approved"

    events = [v["event"] for v in reversed(_versions(client, token, base, workflow["id"]))]
    assert events == ["submitted", "returned", "submitted", "withdrawn", "submitted", "approved"]
    assert [a for a in _actions(workflow["id"]) if a in ("returned_to_draft", "withdrawn", "approved")] == [
        "returned_to_draft", "withdrawn", "approved",
    ]


def test_an_approval_keeps_an_approved_version_that_a_revision_serves(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Approved Version Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    _moved(client, token, base, workflow["id"], "under_review")
    _moved(client, token, base, workflow["id"], "approved")
    kept = _versions(client, token, base, workflow["id"])
    assert [(v["version_no"], v["event"]) for v in kept] == [(2, "approved"), (1, "submitted")]

    start_revision(client, token, base, workflow["id"])
    _rename_step(client, token, base, first["id"], "Raise a purchase order")
    shown = detail(client, token, base, workflow["id"])
    # The revision serves the approved copy; no further copy is kept for it.
    assert shown["revision"]["approved_version_no"] == 2
    assert [v["event"] for v in _versions(client, token, base, workflow["id"])] == ["approved", "submitted"]


def test_the_list_carries_each_workflows_kept_version_count(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Version Count Co")
    base = project_base(project["id"])
    kept, *_ = built_workflow(client, token, base)
    untouched = create_workflow(client, token, base, "Never submitted")
    _moved(client, token, base, kept["id"], "under_review")
    _moved(client, token, base, kept["id"], "approved")

    def counts() -> dict[str, int]:
        resp = client.get(f"{base}/workflows", headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
        return {row["id"]: row["version_count"] for row in resp.json()}

    assert counts() == {kept["id"]: 2, untouched["id"]: 0}
    start_revision(client, token, base, kept["id"])
    # A revision serves the approved copy and keeps none of its own until it moves again.
    assert counts()[kept["id"]] == 2
    assert detail(client, token, base, kept["id"])["version_count"] == 2


def test_the_creator_approves_unless_separation_is_turned_on(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Separation Co")
    base = project_base(project["id"])
    both = _person(client, token, org, project, "wf.both@example.com", "workflow_author", "workflow_approver")
    own = create_workflow(client, both, base, "Own work")
    _moved(client, both, base, own["id"], "under_review")
    _moved(client, both, base, own["id"], "approved")
    assert "self_approved" in _actions(own["id"])

    turned_on = client.put(
        f"/api/v1/projects/{project['id']}/approval-separation/workflow", json={"separate_approver": True},
        headers=auth_headers(token),
    )
    assert turned_on.status_code == 200, turned_on.text
    second = create_workflow(client, both, base, "More work")
    _moved(client, both, base, second["id"], "under_review")
    refused = _move(client, both, base, second["id"], "approved")
    assert refused.status_code == 403, refused.text
    assert detail(client, both, base, second["id"])["status"] == "under_review"


def _review_settings(client, token, base: str, **body):
    """Reads the review guard setting, or writes it when a body is given."""
    headers = auth_headers(token)
    if not body:
        resp = client.get(f"{base}/review-settings", headers=headers)
    else:
        resp = client.put(f"{base}/review-settings", json=body, headers=headers)
    return resp


def _separate_approver(client, token, project_id: str) -> None:
    resp = client.put(
        f"/api/v1/projects/{project_id}/approval-separation/workflow", json={"separate_approver": True},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def test_a_change_during_review_keeps_the_workflow_in_review(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Review Edit Co")
    base = project_base(project["id"])
    workflow, first, second = built_workflow(client, token, base)
    submitted = _moved(client, token, base, workflow["id"], "under_review")

    _rename_step(client, token, base, first["id"], "Raise a purchase order")
    _rename_step(client, token, base, second["id"], "Approve the order")
    shown = detail(client, token, base, workflow["id"])
    assert shown["status"] == "under_review"
    assert (shown["review_guarded"], shown["changed_since_submission"]) == (False, False)
    # An approval of the page read before the change is refused.
    stale = _move(client, token, base, workflow["id"], "approved", row_version=submitted["row_version"])
    assert stale.status_code == 409, stale.text
    # One event for each person who changes it, however many changes they make.
    assert _actions(workflow["id"]).count("changed_in_review") == 1
    assert "Raise a purchase order" in _names(_moved(client, token, base, workflow["id"], "approved"))


def test_an_unguarded_review_lets_a_person_approve_what_they_changed(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Unguarded Co")
    base = project_base(project["id"])
    _separate_approver(client, token, project["id"])
    approver = _person(client, token, org, project, "wf.editing.approver@example.com", "workflow_author",
                       "workflow_approver")
    workflow, first, _ = built_workflow(client, token, base)
    _moved(client, token, base, workflow["id"], "under_review")
    _rename_step(client, approver, base, first["id"], "Raise a purchase order")
    assert _moved(client, approver, base, workflow["id"], "approved")["status"] == "approved"


def test_a_guarded_review_flags_changes_and_holds_their_editor_to_approval_separation(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Guarded Co")
    base = project_base(project["id"])
    _separate_approver(client, token, project["id"])
    editor = _person(client, token, org, project, "wf.guard.editor@example.com", "workflow_author",
                     "workflow_approver")
    other = _person(client, token, org, project, "wf.guard.other@example.com", "workflow_approver")
    workflow, first, _ = built_workflow(client, token, base)
    _moved(client, token, base, workflow["id"], "under_review")
    _rename_step(client, editor, base, first["id"], "Raise a purchase order")

    # Turning the guard on covers a review already open.
    assert _review_settings(client, token, base, review_guard=True).status_code == 200
    shown = detail(client, other, base, workflow["id"])
    assert (shown["review_guarded"], shown["changed_since_submission"]) == (True, True)
    refused = _move(client, editor, base, workflow["id"], "approved")
    assert refused.status_code == 403, refused.text
    assert _moved(client, other, base, workflow["id"], "approved")["changed_since_submission"] is False


def test_a_new_submission_forgets_who_changed_the_last_review(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Resubmit Co")
    base = project_base(project["id"])
    _separate_approver(client, token, project["id"])
    assert _review_settings(client, token, base, review_guard=True).status_code == 200
    editor = _person(client, token, org, project, "wf.resubmit@example.com", "workflow_author", "workflow_approver")
    workflow, first, _ = built_workflow(client, token, base)
    _moved(client, token, base, workflow["id"], "under_review")
    _rename_step(client, editor, base, first["id"], "Raise a purchase order")
    _moved(client, token, base, workflow["id"], "draft")
    assert _moved(client, token, base, workflow["id"], "under_review")["changed_since_submission"] is False
    assert _moved(client, editor, base, workflow["id"], "approved")["status"] == "approved"


def test_the_review_guard_is_inherited_down_the_project_tree_and_can_be_locked(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Guard Tree Co")
    child = client.post(
        "/api/v1/projects",
        json={
            "organization_id": org["id"], "name": "WF Guard Tree Child", "summary": "",
            "parent_project_id": project["id"],
        },
        headers=auth_headers(token),
    )
    assert child.status_code == 201, child.text
    base, child_base = project_base(project["id"]), project_base(child.json()["id"])

    first = _review_settings(client, token, child_base).json()
    assert (first["review_guard"], first["source"], first["own_review_guard"]) == (False, "default", None)
    assert _review_settings(client, token, base, review_guard=True).status_code == 200
    inherited = _review_settings(client, token, child_base).json()
    assert (inherited["review_guard"], inherited["source"]) == (True, "parent_project")
    own = _review_settings(client, token, child_base, review_guard=False).json()
    assert (own["review_guard"], own["source"]) == (False, "project")

    locked = _review_settings(client, token, org_base(org["id"]), review_guard=True, locked=True)
    assert locked.status_code == 200, locked.text
    bound = _review_settings(client, token, child_base).json()
    assert (bound["review_guard"], bound["source"], bound["locked"]) == (True, "organization", True)
    assert _review_settings(client, token, child_base, review_guard=False).status_code == 409

    sections = client.get(f"/api/v1/projects/{project['id']}/configuration", headers=auth_headers(token))
    assert sections.status_code == 200, sections.text
    assert "review_guard" in sections.text


def test_only_those_who_manage_the_project_set_its_review_guard(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Guard Rights Co")
    base = project_base(project["id"])
    author = _person(client, token, org, project, "wf.guard.author@example.com", "workflow_author")
    assert _review_settings(client, author, base).status_code == 200
    assert _review_settings(client, author, base, review_guard=True).status_code == 403
    assert _review_settings(client, author, org_base(org["id"]), review_guard=True).status_code == 403


# --- Revisions -------------------------------------------------------------


def test_an_approved_workflow_is_read_only_until_a_revision_starts_and_readers_keep_the_approved_version(
    client, admin_token,
):
    org, project, token = setup(client, admin_token, "WF Revision Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    approve(client, token, base, workflow["id"])
    reader = _person(client, token, org, project, "wf.reader@example.com")

    # Setting the owner is not a change of what was approved.
    version = detail(client, token, base, workflow["id"])["row_version"]
    user_id = client.get("/api/v1/auth/me", headers=auth_headers(token)).json()["id"]
    owned = client.put(
        f"{base}/workflows/{workflow['id']}", json={"row_version": version, "owner": {"type": "user", "id": user_id}},
        headers=auth_headers(token),
    )
    assert owned.json()["status"] == "approved", owned.text

    # Every other change is refused, and the refusal names the way forward.
    current = client.get(f"{base}/steps/{first['id']}", headers=auth_headers(token)).json()
    refused = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": current["row_version"], "name": "Raise a purchase order"},
        headers=auth_headers(token),
    )
    assert (refused.status_code, refused.json()["detail"]) == (409, "This workflow is approved. Start a revision to change it.")
    assert detail(client, token, base, workflow["id"])["revision"] is None

    draft = start_revision(client, token, base, workflow["id"])
    assert (draft["status"], draft["has_pending_revision"]) == ("draft", True)
    _rename_step(client, token, base, first["id"], "Raise a purchase order")
    add_step(client, token, base, workflow["id"], "File the order")
    draft = detail(client, token, base, workflow["id"])
    assert draft["revision"] == {"approved_version_no": 2}
    assert draft["shown_version"] is None
    assert _names(draft) == ["Raise a purchase order", "Approve the order", "File the order"]

    served = detail(client, reader, base, workflow["id"])
    assert served["revision"] == {"approved_version_no": 2}
    assert served["shown_version"]["version_no"] == 2 and served["shown_version"]["is_served"]
    assert _names(served) == ["Raise the order", "Approve the order"]
    assert served["step_count"] == 2 and len(served["content"]["flows"]) == 1
    switched = client.get(f"{base}/workflows/{workflow['id']}?view=draft", headers=auth_headers(reader)).json()
    assert _names(switched) == _names(draft)
    assert _actions(workflow["id"]).count("revision_started") == 1
    assert client.delete(f"{base}/workflows/{workflow['id']}", headers=auth_headers(token)).status_code == 409


def test_a_revision_starts_only_from_an_approved_workflow_and_by_an_author(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Start Revision Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    headers = auth_headers(token)
    version = detail(client, token, base, workflow["id"])["row_version"]
    draft = client.post(f"{base}/workflows/{workflow['id']}/start-revision", json={"row_version": version}, headers=headers)
    assert draft.status_code == 409, draft.text
    approve(client, token, base, workflow["id"])
    approver = _person(client, token, org, project, "wf.reviser@example.com", "workflow_approver")
    version = detail(client, token, base, workflow["id"])["row_version"]
    stale = client.post(f"{base}/workflows/{workflow['id']}/start-revision", json={"row_version": version - 1}, headers=headers)
    assert stale.status_code == 409, stale.text
    # An approver who may not author workflows may not start a revision.
    refused = client.post(
        f"{base}/workflows/{workflow['id']}/start-revision", json={"row_version": version}, headers=auth_headers(approver),
    )
    assert refused.status_code == 403, refused.text
    started = start_revision(client, token, base, workflow["id"])
    assert started["status"] == "draft"
    again = client.post(f"{base}/workflows/{workflow['id']}/start-revision", json={"row_version": started["row_version"]}, headers=headers)
    assert again.status_code == 409, again.text


def test_a_project_reads_only_the_approved_version_of_an_organisation_workflow_under_revision(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Org Revision Co")
    base, shared = project_base(project["id"]), org_base(org["id"])
    headers = auth_headers(token)
    workflow, first, _ = built_workflow(client, token, shared, "Company process")
    approve(client, token, shared, workflow["id"])
    start_revision(client, token, shared, workflow["id"])
    _rename_step(client, token, shared, first["id"], "Not yet approved")
    added = add_step(client, token, shared, workflow["id"], "Only in the draft")

    seen = client.get(f"{base}/workflows/{workflow['id']}?view=draft", headers=headers).json()
    assert (seen["status"], seen["revision"], seen["has_pending_revision"]) == ("approved", None, False)
    assert _names(seen) == ["Raise the order", "Approve the order"]
    assert seen["allowed_next_statuses"] == []
    assert client.get(f"{base}/steps/{first['id']}", headers=headers).json()["name"] == "Raise the order"
    assert client.get(f"{base}/steps/{added['id']}", headers=headers).status_code == 404
    assert client.get(f"{base}/workflows/{workflow['id']}/versions", headers=headers).status_code == 404
    assert _move(client, token, base, workflow["id"], "archived", row_version=seen["row_version"]).status_code == 404


def test_discarding_a_revision_returns_the_approved_content(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Discard Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base)
    approve(client, token, base, workflow["id"])
    before = detail(client, token, base, workflow["id"])
    start_revision(client, token, base, workflow["id"])

    assert client.delete(f"{base}/steps/{second['id']}", headers=headers).status_code == 204
    _rename_step(client, token, base, first["id"], "Changed")
    add_step(client, token, base, workflow["id"], "Extra")
    version = detail(client, token, base, workflow["id"])["row_version"]
    resp = client.post(
        f"{base}/workflows/{workflow['id']}/discard-revision", json={"row_version": version}, headers=headers,
    )
    assert resp.status_code == 200, resp.text
    after = resp.json()
    assert (after["status"], after["has_pending_revision"], after["revision"]) == ("approved", False, None)
    assert [(s["unique_code"], s["name"]) for s in after["content"]["steps"]] == [
        (s["unique_code"], s["name"]) for s in before["content"]["steps"]
    ]
    assert len(after["content"]["flows"]) == 1
    assert _versions(client, token, base, workflow["id"])[0]["event"] == "discarded"
    assert "revision_discarded" in _actions(workflow["id"])
    again = client.post(
        f"{base}/workflows/{workflow['id']}/discard-revision", json={"row_version": after["row_version"]}, headers=headers,
    )
    assert again.status_code == 409


def test_withdrawing_ends_a_revision_and_restarting_gives_a_draft(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Archive Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    approve(client, token, base, workflow["id"])
    started = _moved(client, token, base, workflow["id"], "draft")
    assert started["has_pending_revision"] is True
    _rename_step(client, token, base, first["id"], "Changed")
    archived = _moved(client, token, base, workflow["id"], "archived")
    assert (archived["status"], archived["has_pending_revision"]) == ("withdrawn", False)
    restarted = _end_move(client, token, project["id"], workflow["id"], "restart")
    assert restarted.status_code == 200, restarted.text
    original = detail(client, token, base, workflow["id"])
    assert (original["status"], original["has_pending_revision"]) == ("withdrawn", False)
    copy = detail(client, token, base, restarted.json()["restarted_as"]["id"])
    assert (copy["status"], copy["has_pending_revision"]) == ("draft", False)
    assert [a for a in _actions(workflow["id"]) if a in ("revision_started", "revision_discarded", "withdrawn", "restarted")] == [
        "revision_started", "revision_discarded", "withdrawn", "restarted",
    ]


# --- Versions and restore --------------------------------------------------


def _restore(client, token, base: str, workflow_id: str, version_id: str, **body):
    row_version = detail(client, token, base, workflow_id)["row_version"]
    return client.post(
        f"{base}/workflows/{workflow_id}/versions/{version_id}/restore", json={"row_version": row_version, **body},
        headers=auth_headers(token),
    )


def test_restore_revives_a_deleted_step_with_its_code_and_lands_as_a_draft(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Restore Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, first, second = built_workflow(client, token, base)
    saved = client.post(f"{base}/workflows/{workflow['id']}/versions", json={"comment": "Before"}, headers=headers)
    assert saved.status_code == 201, saved.text
    version = saved.json()
    assert (version["event"], version["comment"], [s["name"] for s in version["content"]["steps"]]) == (
        "saved", "Before", ["Raise the order", "Approve the order"],
    )

    assert client.delete(f"{base}/steps/{second['id']}", headers=headers).status_code == 204
    resp = _restore(client, token, base, workflow["id"], version["id"])
    assert resp.status_code == 200, resp.text
    restored = resp.json()
    assert restored["status"] == "draft"
    shown = restored["content"]
    assert [(s["id"], s["unique_code"], s["name"]) for s in shown["steps"]] == [
        (first["id"], first["unique_code"], first["name"]), (second["id"], second["unique_code"], second["name"]),
    ]
    assert len(shown["flows"]) == 1
    kept = _versions(client, token, base, workflow["id"])
    assert [v["event"] for v in kept] == ["before_restore", "saved"]
    # A code given to a revived step is not given to another.
    third = add_step(client, token, base, workflow["id"], "Third")
    assert third["unique_code"] not in (first["unique_code"], second["unique_code"])


def test_restore_asks_what_to_do_with_a_linked_step_the_version_lacks(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Restore Links Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, *_ = built_workflow(client, token, base)
    version = client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers).json()
    later = add_step(client, token, base, workflow["id"], "Linked later")
    component, category = create_component_and_category(client, token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Approval", "component_id": component, "category_id": category}, headers=headers,
    ).json()
    made = link(
        client, token, project["id"], "requirement", requirement["id"], "workflow_step", later["id"], "Implements", org["id"],
    )
    assert made.status_code == 201, made.text

    refused = _restore(client, token, base, workflow["id"], version["id"])
    assert refused.status_code == 409, refused.text
    assert (refused.json()["detail"]["code"], refused.json()["detail"]["steps"]) == ("steps_in_use", [later["unique_code"]])
    assert len(_versions(client, token, base, workflow["id"])) == 1

    kept = _restore(client, token, base, workflow["id"], version["id"], linked_steps="keep")
    assert kept.status_code == 200, kept.text
    assert _names(kept.json()) == ["Raise the order", "Approve the order", "Linked later"]
    deleted = _restore(client, token, base, workflow["id"], version["id"], linked_steps="delete")
    assert deleted.status_code == 200, deleted.text
    assert _names(deleted.json()) == ["Raise the order", "Approve the order"]
    graph = client.get(
        f"/api/v1/projects/{project['id']}/artefacts/requirement/{requirement['id']}/link-graph", headers=headers,
    )
    assert "Linked later" not in graph.text


def test_versions_and_restore_need_the_right_to_change_the_workflow(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Version Rights Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    version = client.post(
        f"{base}/workflows/{workflow['id']}/versions", json={}, headers=auth_headers(token),
    ).json()
    reader = _person(client, token, org, project, "wf.versions@example.com")
    headers = auth_headers(reader)
    assert len(_versions(client, reader, base, workflow["id"])) == 1
    assert client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers).status_code == 403
    assert _restore(client, reader, base, workflow["id"], version["id"]).status_code == 403
    other = create_workflow(client, token, base, "Other")
    wrong = client.get(f"{base}/workflows/{other['id']}/versions/{version['id']}", headers=auth_headers(token))
    assert wrong.status_code == 404


def test_a_restored_picture_the_workflow_no_longer_holds_becomes_its_text(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Restore Picture Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow = create_workflow(client, token, base, "Illustrated")
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00"
        b"\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    file_id = client.post(
        f"{base}/workflows/{workflow['id']}/files", files={"file": ("board.png", png, "image/png")}, headers=headers,
    ).json()["id"]
    resp = client.put(
        f"{base}/workflows/{workflow['id']}",
        json={"row_version": 1, "description": f"See ![The board](attachment:{file_id})"}, headers=headers,
    )
    assert resp.status_code == 200, resp.text
    version = client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers).json()
    cleared = client.put(
        f"{base}/workflows/{workflow['id']}",
        json={"row_version": resp.json()["row_version"], "description": "Nothing"}, headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert client.delete(f"{base}/workflows/{workflow['id']}/files/{file_id}", headers=headers).status_code == 204
    restored = _restore(client, token, base, workflow["id"], version["id"])
    assert restored.status_code == 200, restored.text
    assert restored.json()["description"] == "See The board"


def test_the_version_list_costs_the_same_however_many_versions_there_are(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Version Cost Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    workflow, *_ = built_workflow(client, token, base)

    def cost() -> int:
        statements: list[str] = []

        def record(conn, cursor, statement, *args):
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", record)
        try:
            _versions(client, token, base, workflow["id"])
        finally:
            event.remove(engine, "before_cursor_execute", record)
        return len(statements)

    def save() -> None:
        assert client.post(f"{base}/workflows/{workflow['id']}/versions", json={}, headers=headers).status_code == 201

    save()
    first = cost()
    for _ in range(5):
        save()
    assert cost() == first


def test_health_counts_workflows_with_an_approved_version_and_configuration_shows_the_settings(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Health Co")
    base = project_base(project["id"])
    create_workflow(client, token, base, "Draft only")
    revised = create_workflow(client, token, base, "Revised")
    approve(client, token, base, revised["id"])
    _moved(client, token, base, revised["id"], "draft")
    live = create_workflow(client, token, base, "Live")
    approve(client, token, base, live["id"])
    gone = create_workflow(client, token, base, "Gone")
    _moved(client, token, base, gone["id"], "archived")
    db = SessionLocal()
    try:
        measured = measure_workflows(db, project["id"])
    finally:
        db.close()
    assert (measured.total, measured.done) == (3, 2)

    section = client.get(
        f"/api/v1/projects/{project['id']}/configuration?section=workflow_capture.flow_check", headers=auth_headers(token),
    )
    assert section.status_code == 200, section.text
    assert '"content_rule"' in section.text
    assert "approval_required" not in client.get(
        f"/api/v1/projects/{project['id']}/configuration", headers=auth_headers(token),
    ).text
