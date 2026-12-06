"""
Tests of requests that overlap a change to the record they work on.

- A record deleted while a request runs answers 404, and a write that finds its row gone answers 409, never 500.
- Two transactions that create the same organisation's link types in different orders both succeed.
- A write that deadlocks with the deletion of its organisation answers 409, never 500, and the deletion completes.
- Any other failure of a request whose project or organisation has been deleted answers 404 and is logged without the
  failure's message; the same failure while they exist is raised.
"""

import threading
import time
import uuid

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import OperationalError

from app.database import SessionLocal
from app.models.action_type import ActionTypeDefinition
from app.models.organization import Organization
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.routers import action_types, artefact_links
from app.routers.orgs import groups as org_groups
from app.routers.requirements import core as requirement_routes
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


def _wait_for_a_blocked_transaction() -> None:
    """Returns once a transaction of the test database is waiting for a lock.

    Raises:
        AssertionError: When none waits within ten seconds.
    """
    waiting = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")
    for _ in range(200):
        with SessionLocal() as db:
            if db.execute(waiting).scalar_one():
                return
        time.sleep(0.05)
    raise AssertionError("No transaction came to wait for a lock.")


def test_a_write_that_deadlocks_with_the_deletion_of_its_organisation_is_a_conflict(client, admin_token, monkeypatch):
    org, org_token = create_org_admin_in(client, admin_token, "Deadlock Race")
    headers = auth_headers(org_token)
    project = create_project(client, org_token, org["id"], "Race")
    base = f"/api/v1/projects/{project['id']}"
    component = client.post(f"{base}/components", json={"name": "Software", "prefix": "SW"}, headers=headers).json()
    category = client.post(
        f"{base}/categories", headers=headers, json={"name": "Functional", "prefix": "FN", "component_id": component["id"]},
    ).json()
    created = client.post(
        f"{base}/requirements", headers=headers, json={"name": "Raced", "component_id": component["id"], "category_id": category["id"]},
    )
    assert created.status_code == 201, created.text
    failures: list[BaseException] = []

    def delete_organisation() -> None:
        try:
            with SessionLocal() as other:
                organization = other.get(Organization, uuid.UUID(org["id"]))
                assert organization is not None
                delete_organization_cascade(other, organization.id)
                other.delete(organization)
                other.commit()
        except BaseException as exc:  # reported by the assertion below
            failures.append(exc)

    deletion = threading.Thread(target=delete_organisation)
    original = requirement_routes.log_event

    def delete_while_saving(*args, **kwargs):
        # The edit holds its requirement's lock; the deletion takes the project's and then waits for the requirement.
        deletion.start()
        _wait_for_a_blocked_transaction()
        # Past the deletion's own deadlock check (`deadlock_timeout`, one second), so the edit's check finds the cycle.
        time.sleep(1.5)
        original(*args, **kwargs)

    monkeypatch.setattr(requirement_routes, "log_event", delete_while_saving)

    me = client.get("/api/v1/auth/me", headers=headers).json()
    response = client.put(
        f"{base}/requirements/{created.json()['id']}", headers=headers,
        json={"name": "Edited", "component_id": component["id"], "category_id": category["id"], "owner": {"type": "user", "id": me["id"]}},
    )
    assert deletion.ident is not None, f"The edit did not reach its audit entry: {response.status_code} {response.text}"
    deletion.join(timeout=30)

    assert response.status_code == 409, response.text
    assert "Try again" in response.json()["detail"]
    assert not deletion.is_alive()
    assert failures == []
    with SessionLocal() as db:
        assert db.get(Organization, uuid.UUID(org["id"])) is None


def test_another_database_fault_is_not_reported_as_a_conflict(client, admin_token, monkeypatch):
    org, org_token = create_org_admin_in(client, admin_token, "Database Fault")
    headers = auth_headers(org_token)
    project = create_project(client, org_token, org["id"], "Fault")
    base = f"/api/v1/projects/{project['id']}/action-types"
    action_type_id = client.get(base, headers=headers).json()[0]["id"]

    def fail(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, RuntimeError("the connection was lost"))

    monkeypatch.setattr(action_types, "log_event", fail)

    with pytest.raises(OperationalError):
        client.patch(f"{base}/{action_type_id}", json={"name": "Renamed"}, headers=headers)


def _delete_organisation(organization_id: uuid.UUID) -> None:
    """Deletes an organisation and what it owns, as its deletion route does."""
    with SessionLocal() as db:
        organization = db.get(Organization, organization_id)
        assert organization is not None
        delete_organization_cascade(db, organization_id)
        db.delete(organization)
        db.commit()


@pytest.mark.parametrize("scoped_to", ["project", "organisation"])
def test_a_failure_in_a_deleted_project_or_organisation_is_not_found(client, admin_token, monkeypatch, caplog, scoped_to):
    org, org_token = create_org_admin_in(client, admin_token, f"Gone {scoped_to}")
    headers = auth_headers(org_token)
    project = create_project(client, org_token, org["id"], "Gone")
    module, name, url = (
        (action_types, "resolve_effective_action_types", f"/api/v1/projects/{project['id']}/action-types")
        if scoped_to == "project"
        else (org_groups, "get_effective_org_roles", f"/api/v1/orgs/{org['id']}/groups")
    )
    assert client.get(url, headers=headers).status_code == 200

    # A value made at run time, as a statement's would be: the log may quote the source line, never this.
    value = f"held-by-the-failure-{uuid.uuid4().hex}"

    def delete_then_fail(*args, **kwargs):
        _delete_organisation(uuid.UUID(org["id"]))
        raise KeyError(value)

    monkeypatch.setattr(module, name, delete_then_fail)

    response = client.get(url, headers={**headers, "Origin": "http://localhost:3000"})

    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "The record no longer exists."}
    assert "KeyError" in caplog.text and value not in caplog.text


def test_a_failure_in_a_project_that_exists_is_raised(client, admin_token, monkeypatch):
    org, org_token = create_org_admin_in(client, admin_token, "Still Here")
    project = create_project(client, org_token, org["id"], "Here")

    def fail(*args, **kwargs):
        raise KeyError("a defect")

    monkeypatch.setattr(action_types, "resolve_effective_action_types", fail)

    with pytest.raises(KeyError):
        client.get(f"/api/v1/projects/{project['id']}/action-types", headers=auth_headers(org_token))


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
