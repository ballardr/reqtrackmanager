"""
`scripts/seed_stale_samples.py`: the seeded stale draft is a draft that the stale policy reads as idle for longer than its
reminder threshold, and seeding sets no other organisation's or project's policy. The API call is answered by the test
application's own endpoint so the policy it sets is the real one.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from app.database import SessionLocal
from app.seeding.http import web
from app.services import record_staleness
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import seed_stale_samples  # noqa: E402


class _Answer:
    """The part of a response `seed_stale_sample` reads."""

    def raise_for_status(self) -> None:
        """A successful answer."""


def test_the_seeded_draft_is_stale_under_the_policy_the_seed_sets(client, admin_token, monkeypatch):
    org, token = create_org_admin_in(client, admin_token, "Seed Stale Org")
    project = create_project(client, token, org["id"], "Seed Stale Project")
    other = create_project(client, token, org["id"], "Untouched Project")
    component_id, category_id = create_component_and_category(client, token, project["id"])
    created = client.post(
        f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(token),
        json={"name": "Seeded draft", "component_id": component_id, "category_id": category_id},
    )
    assert created.status_code == 201, created.text

    def post(url, json, headers, timeout):  # noqa: ANN001 - mirrors requests' signature
        response = client.post(url.removeprefix("http://test"), json=json, headers=auth_headers(token))
        assert response.status_code == 200, response.text
        return _Answer()

    # The target is replaced, never a method of the client: undoing a patched method would leave it bound to the live server.
    monkeypatch.setattr(web, "target", SimpleNamespace(post=post))
    seed_stale_samples.seed_stale_sample("http://test/api/v1", {}, project["id"], created.json()["id"])

    db = SessionLocal()
    try:
        assert record_staleness.count_stale(db, UUID(project["id"])) == [("requirement", 1, 0)]
        assert record_staleness.count_stale(db, UUID(other["id"])) == []
    finally:
        db.close()
