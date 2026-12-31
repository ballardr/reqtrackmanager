"""
Module: test_context_strategy_pain_point_type_moves

Moving a Pain Point type within a project: only the types whose place changes get a project row. The shared ordering
rules are covered by `tests/test_ordered_moves.py`.
"""

from __future__ import annotations

from sqlalchemy import select

from app.database import SessionLocal
from app.modules.context_strategy.models import ProjectPainPointType
from tests.conftest import auth_headers, create_project


def test_a_moved_pain_point_type_is_stored_only_where_its_place_changed(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Moves pain point types")
    h = auth_headers(admin_token)
    enabled = client.put(f"/api/v1/orgs/{org_id}/modules/context_strategy", json={"enabled": True}, headers=h)
    assert enabled.status_code == 200, enabled.text
    base = f"/api/v1/projects/{project['id']}/modules/context_strategy/pain-point-types"
    before = client.get(base, headers=h).json()
    assert client.post(f"{base}/{before[0]['id']}/move", json={"direction": "down"}, headers=h).status_code == 200
    with SessionLocal() as db:
        assert len(db.scalars(select(ProjectPainPointType).where(ProjectPainPointType.project_id == project["id"])).all()) == 2
