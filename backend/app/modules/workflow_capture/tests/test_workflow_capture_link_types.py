"""
Module: modules.workflow_capture.tests.test_workflow_capture_link_types

The shared "Addresses" link type: what Workflow Capture adds to it, and the migration that widens an existing one.

Dependencies: the live test database (downgraded and upgraded again by the migration test), `_helpers`.
"""

import uuid

from alembic import command
from app.database import SessionLocal
from app.modules.registry import get_all_link_type_seeds
from app.modules.workflow_capture.tests._helpers import (
    add_step,
    built_workflow,
    link,
    project_base,
    setup,
)
from app.services.link_types import ensure_org_link_type
from tests.conftest import auth_headers, build_alembic_config, create_component_and_category


def test_addresses_gains_workflow_sources_and_no_further_targets(client, admin_token):
    seed = get_all_link_type_seeds()["Addresses"]
    assert {"workflow", "workflow_step"} <= set(seed.allowed_source_types or ())
    assert set(seed.allowed_target_types or ()) == {"pain_point", "risk"}

    org, project, token = setup(client, admin_token, "WF Link Type Co")
    base = project_base(project["id"])
    workflow, *_ = built_workflow(client, token, base)
    step = add_step(client, token, base, workflow["id"], "Check the order")
    component, category = create_component_and_category(client, token, project["id"])
    requirement = client.post(
        f"/api/v1/projects/{project['id']}/requirements",
        json={"name": "Approval", "component_id": component, "category_id": category}, headers=auth_headers(token),
    ).json()
    refused = link(
        client, token, project["id"], "workflow_step", step["id"], "requirement", requirement["id"], "Addresses", org["id"],
    )
    assert refused.status_code in (400, 409, 422), refused.text


def test_the_migration_widens_an_existing_restricted_addresses_type(client, admin_token):
    org, _, _ = setup(client, admin_token, "WF Link Migration Co")
    organization_id = uuid.UUID(org["id"])
    with SessionLocal() as db:
        existing = ensure_org_link_type(db, organization_id, "Addresses")
        existing.allowed_source_types = ["decision"]
        existing.allowed_target_types = ["pain_point"]
        db.commit()

    command.downgrade(build_alembic_config(), "0219")
    command.upgrade(build_alembic_config(), "head")

    with SessionLocal() as db:
        widened = ensure_org_link_type(db, organization_id, "Addresses")
        assert widened.allowed_source_types == ["decision", "workflow", "workflow_step"]
        assert widened.allowed_target_types == ["pain_point"]


def test_supersedes_is_a_workflow_to_workflow_link_made_only_by_the_module():
    seed = get_all_link_type_seeds()["Supersedes"]
    assert {"workflow"} <= set(seed.allowed_source_types or ()) and {"workflow"} <= set(seed.allowed_target_types or ())
    assert seed.dedicated_endpoint


def test_the_migration_widens_an_existing_restricted_supersedes_type(client, admin_token):
    org, _, _ = setup(client, admin_token, "WF Supersedes Migration Co")
    organization_id = uuid.UUID(org["id"])
    with SessionLocal() as db:
        existing = ensure_org_link_type(db, organization_id, "Supersedes")
        existing.allowed_source_types = ["decision"]
        existing.allowed_target_types = ["decision"]
        db.commit()

    command.downgrade(build_alembic_config(), "0219")
    command.upgrade(build_alembic_config(), "head")

    with SessionLocal() as db:
        widened = ensure_org_link_type(db, organization_id, "Supersedes")
        assert widened.allowed_source_types == ["decision", "workflow"]
        assert widened.allowed_target_types == ["decision", "workflow"]
