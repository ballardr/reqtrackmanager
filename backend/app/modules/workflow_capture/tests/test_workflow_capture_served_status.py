"""
Module: modules.workflow_capture.tests.test_workflow_capture_served_status

The status a list shows and filters on is the one readers see: an Approved workflow with a pending revision is Approved
(its revision's own stage stays `status`), not Draft. Covers the status filter and the export column. Each test builds its
own organisation.
"""

from __future__ import annotations

import csv
import io

from app.modules.workflow_capture.tests._helpers import (
    approve,
    built_workflow,
    create_workflow,
    move_to,
    project_base,
    revising_workflow,
    setup,
    start_revision,
)
from tests.conftest import auth_headers


def _titles(client, token, base: str, **params) -> set[str]:
    resp = client.get(f"{base}/workflows", params=params, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {w["title"] for w in resp.json()}


def test_a_pending_revision_is_listed_and_filtered_as_approved(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Served Status Co")
    base = project_base(project["id"])
    revising_workflow(client, token, base, "Revised")
    approved, _, _ = built_workflow(client, token, base, "Plain approved")
    approve(client, token, base, approved["id"])
    create_workflow(client, token, base, "Never approved")

    assert _titles(client, token, base, status="approved") == {"Revised", "Plain approved"}
    assert _titles(client, token, base, status="draft") == {"Never approved"}

    listed = {w["title"]: w for w in client.get(f"{base}/workflows", headers=auth_headers(token)).json()}
    assert (listed["Revised"]["status"], listed["Revised"]["has_pending_revision"]) == ("draft", True)


def test_a_pending_revision_in_review_is_still_approved_and_the_export_reads_approved(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Served Export Co")
    base = project_base(project["id"])
    revising = revising_workflow(client, token, base, "Revised under review")
    submitted = move_to(client, token, base, revising["id"], "under_review")
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "under_review"
    assert "Revised under review" in _titles(client, token, base, status="approved")
    assert "Revised under review" not in _titles(client, token, base, status="under_review")

    resp = client.get(
        f"/api/v1/projects/{project['id']}/records/workflow/export", headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    rows = list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert {r["title"]: r["status"] for r in rows}["Revised under review"] == "Approved"


def test_a_revision_that_is_discarded_returns_to_the_stored_status(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Served Discard Co")
    base = project_base(project["id"])
    workflow, _, _ = built_workflow(client, token, base, "Round trip")
    approve(client, token, base, workflow["id"])
    started = start_revision(client, token, base, workflow["id"])
    assert "Round trip" in _titles(client, token, base, status="approved")
    discarded = client.post(
        f"{base}/workflows/{workflow['id']}/discard-revision", json={"row_version": started["row_version"]},
        headers=auth_headers(token),
    )
    assert discarded.status_code == 200, discarded.text
    assert _titles(client, token, base, status="approved") == {"Round trip"}
    assert _titles(client, token, base, status="draft") == set()


def test_search_and_call_targets_read_a_pending_revision_as_approved(client, admin_token):
    _, project, token = setup(client, admin_token, "WF Served Search Co")
    base = project_base(project["id"])
    headers = auth_headers(token)
    revised = revising_workflow(client, token, base, "Zanzibar revised")
    caller = create_workflow(client, token, base, "Zanzibar caller")

    resp = client.post(
        "/api/v1/search", json={"q": "Zanzibar", "scope": "project", "project_id": project["id"]}, headers=headers,
    )
    assert resp.status_code == 200, resp.text
    hits = {hit["id"]: hit for hit in resp.json()["hits"]}
    assert (hits[revised["id"]]["status"], hits[revised["id"]]["status_label"]) == ("approved", "Approved")
    assert hits[caller["id"]]["status"] == "draft"

    targets = client.get(f"{base}/workflows/{caller['id']}/call-targets", headers=headers)
    assert targets.status_code == 200, targets.text
    assert {t["workflow_id"]: t["status"] for t in targets.json()}[revised["id"]] == "approved"
