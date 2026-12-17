"""
Module: modules.workflow_capture.tests.test_workflow_capture_shown_version

Showing one kept version in place of the live content (`version_id` on the detail and the flow check): the content, title
and settings come from the version and the answer names it (`shown_version`), the live record's state stays live, a version
of another workflow or of another owner's workflow is a 404, and nothing is written. Each test has its own organisation.
"""

from __future__ import annotations

from app.modules.workflow_capture.tests._helpers import (
    approve,
    built_workflow,
    detail,
    org_base,
    project_base,
    setup,
    start_revision,
)
from tests.conftest import auth_headers


def _names(body: dict) -> list[str]:
    return [step["name"] for step in body["content"]["steps"]]


def _versions(client, token, base: str, workflow_id: str) -> list[dict]:
    resp = client.get(f"{base}/workflows/{workflow_id}/versions", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _shown(client, token, base: str, workflow_id: str, version_id: str, path: str = ""):
    return client.get(f"{base}/workflows/{workflow_id}{path}", params={"version_id": version_id}, headers=auth_headers(token))


def _revised(client, token, base: str, title: str = "Order goods") -> tuple[dict, dict]:
    """An approved workflow with a draft revision that renames its first step: `(workflow, renamed first step)`."""
    workflow, first, _ = built_workflow(client, token, base, title)
    approve(client, token, base, workflow["id"])
    start_revision(client, token, base, workflow["id"])
    renamed = client.put(
        f"{base}/steps/{first['id']}", json={"row_version": first["row_version"], "name": "Raise the request"},
        headers=auth_headers(token),
    )
    assert renamed.status_code == 200, renamed.text
    return workflow, renamed.json()


def test_a_kept_version_is_shown_with_its_own_content_and_named(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Shown Version Co")
    base = project_base(project["id"])
    workflow, _ = _revised(client, token, base)
    live = detail(client, token, base, workflow["id"])
    assert live["shown_version"] is None and "Raise the request" in _names(live)

    kept = _versions(client, token, base, workflow["id"])
    served = next(version for version in kept if version["is_served"])
    shown = _shown(client, token, base, workflow["id"], served["id"])
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert "Raise the order" in _names(body) and "Raise the request" not in _names(body)
    assert body["shown_version"] == served
    # The record's state is the live one; only the content comes from the version.
    assert (body["status"], body["row_version"], body["has_pending_revision"]) == (
        live["status"], live["row_version"], True,
    )
    assert body["revision"] == {"approved_version_no": served["version_no"]}

    older = [version for version in kept if not version["is_served"]]
    assert older, "the submission is kept as an older version"
    other = _shown(client, token, base, workflow["id"], older[0]["id"]).json()
    assert other["shown_version"] == older[0]
    assert detail(client, token, base, workflow["id"])["row_version"] == live["row_version"]


def test_the_version_asked_for_wins_over_the_view_and_a_reader_is_shown_the_served_version_by_default(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Shown Default Co")
    base = project_base(project["id"])
    workflow, _ = _revised(client, token, base)
    served = next(version for version in _versions(client, token, base, workflow["id"]) if version["is_served"])
    asked = client.get(
        f"{base}/workflows/{workflow['id']}", params={"version_id": served["id"], "view": "draft"}, headers=auth_headers(token),
    ).json()
    assert asked["shown_version"]["id"] == served["id"] and "Raise the order" in _names(asked)

    approved_view = client.get(f"{base}/workflows/{workflow['id']}", params={"view": "approved"}, headers=auth_headers(token)).json()
    assert approved_view["shown_version"]["is_served"] is True
    draft_view = client.get(f"{base}/workflows/{workflow['id']}", params={"view": "draft"}, headers=auth_headers(token)).json()
    assert draft_view["shown_version"] is None


def test_the_flow_check_reads_the_version_asked_for(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Shown Check Co")
    base = project_base(project["id"])
    workflow, renamed = _revised(client, token, base)
    served = next(version for version in _versions(client, token, base, workflow["id"]) if version["is_served"])
    # Remove the only connection from the live revision: the version asked for still has it.
    flows = detail(client, token, base, workflow["id"])["content"]["flows"]
    for flow in flows:
        assert client.delete(f"{base}/workflows/{workflow['id']}/flows/{flow['id']}", headers=auth_headers(token)).status_code in (200, 204)
    live = client.get(f"{base}/workflows/{workflow['id']}/check", headers=auth_headers(token)).json()
    kept = client.get(
        f"{base}/workflows/{workflow['id']}/check", params={"version_id": served["id"]}, headers=auth_headers(token),
    ).json()
    assert kept["error_count"] == 0
    assert live["error_count"] + live["warning_count"] >= kept["error_count"] + kept["warning_count"]
    assert renamed["name"] == "Raise the request"


def test_a_version_of_another_workflow_or_owner_is_not_found(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Shown Refused Co")
    base = project_base(project["id"])
    first, _ = _revised(client, token, base, "First")
    second, _ = _revised(client, token, base, "Second")
    foreign = _versions(client, token, base, second["id"])[0]
    missing = "00000000-0000-0000-0000-000000000000"
    for version_id in (foreign["id"], missing):
        assert _shown(client, token, base, first["id"], version_id).status_code == 404
        assert _shown(client, token, base, first["id"], version_id, "/check").status_code == 404

    # A project reads its organisation's workflow as the version still served and never asks for another.
    organisation = built_workflow(client, token, org_base(org["id"]), "Organisation order")[0]
    approve(client, token, org_base(org["id"]), organisation["id"])
    own_version = _versions(client, token, org_base(org["id"]), organisation["id"])[0]
    refused = _shown(client, token, base, organisation["id"], own_version["id"])
    assert refused.status_code == 404, refused.text
    plain = detail(client, token, base, organisation["id"])
    assert plain["shown_version"] is None
