"""Tests for the review date of a workflow (`services.record_reviews`): set and read, the CSV column, the project bundle
and removal with the workflow."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models.record_review import RecordReview
from app.modules.workflow_capture.tests._helpers import create_workflow, project_base, setup
from tests.conftest import auth_headers

TODAY = datetime.now(UTC).date()
TYPE = "workflow"


def _url(project_id: str, record_id: str) -> str:
    return f"/api/v1/projects/{project_id}/artefacts/{TYPE}/{record_id}/review"


def _review_row(db, workflow_id: str) -> RecordReview | None:
    """The workflow's review row, `None` when it has none."""
    return db.scalars(
        select(RecordReview).where(RecordReview.artefact_id == uuid.UUID(workflow_id)).order_by(RecordReview.id)
    ).first()


def test_a_workflow_has_a_review_date_that_travels_in_the_csv_and_the_bundle(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Review Co")
    workflow = create_workflow(client, token, project_base(project["id"]))
    due = (TODAY + timedelta(days=33)).isoformat()
    put = client.put(_url(project["id"], workflow["id"]), json={"review_date": due}, headers=auth_headers(token))
    assert put.status_code == 200, put.text

    exported = client.get(
        f"/api/v1/projects/{project['id']}/records/{TYPE}/export", params={"format": "csv"}, headers=auth_headers(token),
    )
    assert exported.status_code == 200, exported.text
    header, row = exported.text.splitlines()[:2]
    assert "review_date" in header.split(",") and due in row

    bundle = client.get(f"/api/v1/projects/{project['id']}/export", headers=auth_headers(token))
    assert bundle.status_code == 200, bundle.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Imported workflow reviews"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    new_project = imported.json()["project"]
    workflows = client.get(f"{project_base(new_project['id'])}/workflows", headers=auth_headers(token)).json()
    assert len(workflows) == 1
    restored = client.get(_url(new_project["id"], workflows[0]["id"]), headers=auth_headers(token)).json()
    assert restored["review_date"] == due


def test_deleting_a_workflow_removes_its_review_row(client, admin_token):
    _org, project, token = setup(client, admin_token, "WF Review Delete Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    due = (TODAY + timedelta(days=5)).isoformat()
    client.put(_url(project["id"], workflow["id"]), json={"review_date": due}, headers=auth_headers(token))
    with SessionLocal() as db:
        assert _review_row(db, workflow["id"]) is not None
    deleted = client.delete(f"{base}/workflows/{workflow['id']}", headers=auth_headers(token))
    assert deleted.status_code in (200, 204), deleted.text
    with SessionLocal() as db:
        assert _review_row(db, workflow["id"]) is None
