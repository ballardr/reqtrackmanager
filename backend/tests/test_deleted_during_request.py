"""
Tests of requests that overlap a change to the record they work on.

- A record deleted while a request runs answers 404, and a write that finds its row gone answers 409, never 500.
- Two transactions that create the same organisation's link types in different orders both succeed.
"""

import threading
import uuid

from sqlalchemy import delete, select

from app.database import SessionLocal
from app.models.action_type import ActionTypeDefinition
from app.models.organization import Organization
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.routers import action_types, artefact_links
from app.services import link_types
from app.services.org_deletion import delete_organization_cascade
from tests.conftest import auth_headers, create_org_admin_in, create_project


def test_renaming_a_row_deleted_meanwhile_is_a_conflict(client, admin_token, monkeypatch):
    org, org_token = create_org_admin_in(client, admin_token, "Rename Race")
    headers = auth_headers(org_token)
    project = create_project(client, org_token, org["id"], "Race")
    base = f"/api/v1/projects/{project['id']}/action-types"
    action_type_id = client.get(base, headers=headers).json()[0]["id"]
    original = action_types.log_event

    def delete_then_log(*args, **kwargs):
        with SessionLocal() as other:
            other.execute(delete(ActionTypeDefinition).where(ActionTypeDefinition.id == uuid.UUID(action_type_id)))
            other.commit()
        original(*args, **kwargs)

    monkeypatch.setattr(action_types, "log_event", delete_then_log)

    response = client.patch(f"{base}/{action_type_id}", json={"name": "Renamed"}, headers=headers)

    assert response.status_code == 409, response.text


def test_a_project_deleted_meanwhile_is_not_found(client, admin_token, monkeypatch):
    org, org_token = create_org_admin_in(client, admin_token, "Delete Race")
    headers = auth_headers(org_token)
    project = create_project(client, org_token, org["id"], "Race")
    requirement_url = f"/api/v1/projects/{project['id']}"
    component = client.post(f"{requirement_url}/components", json={"name": "Software", "prefix": "SW"}, headers=headers).json()
    category = client.post(
        f"{requirement_url}/categories", headers=headers,
        json={"name": "Functional", "prefix": "FN", "component_id": component["id"]},
    ).json()
    requirement = client.post(
        f"{requirement_url}/requirements", headers=headers,
        json={"name": "Raced", "component_id": component["id"], "category_id": category["id"]},
    )
    assert requirement.status_code == 201, requirement.text
    original = artefact_links.ensure_org_seeds

    def delete_then_seed(db, organization_id):
        with SessionLocal() as other:
            organization = other.get(Organization, organization_id)
            assert organization is not None
            delete_organization_cascade(other, organization_id)
            other.delete(organization)
            other.commit()
        original(db, organization_id)

    monkeypatch.setattr(artefact_links, "ensure_org_seeds", delete_then_seed)

    response = client.get(
        f"{requirement_url}/artefacts/requirement/{requirement.json()['id']}/link-types", headers=headers,
    )

    assert response.status_code == 404, response.text


def test_link_types_created_in_opposite_orders_do_not_deadlock(client, admin_token):
    org, _ = create_org_admin_in(client, admin_token, "Seed Order")
    organization_id = uuid.UUID(org["id"])
    names = ("First raced type", "Second raced type")
    failures: list[BaseException] = []

    def create_in_reverse() -> None:
        try:
            with SessionLocal() as db:
                for name in reversed(names):
                    link_types.ensure_org_link_type(db, organization_id, name)
                db.commit()
        except BaseException as exc:  # reported by the assertion below
            failures.append(exc)

    other = threading.Thread(target=create_in_reverse)
    with SessionLocal() as db:
        link_types.ensure_org_link_type(db, organization_id, names[0])
        other.start()
        other.join(timeout=1)  # the other transaction reaches the point where it must wait for this one
        link_types.ensure_org_link_type(db, organization_id, names[1])
        db.commit()
    other.join(timeout=20)

    assert not other.is_alive()
    assert failures == []
    with SessionLocal() as db:
        stored = db.scalars(
            select(RequirementLinkTypeDefinition.forward_name).where(
                RequirementLinkTypeDefinition.organization_id == organization_id,
                RequirementLinkTypeDefinition.forward_name.in_(names),
            )
        ).all()
    assert sorted(stored) == sorted(names)
