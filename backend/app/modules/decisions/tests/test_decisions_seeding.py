"""
Tests for Decision Management's two seeding hooks, asserted through the database.
- `module._seed_org_defaults` (`on_org_created`): every new organisation gets the five default
  `DecisionTypeDefinition` rows regardless of module enablement; a project is seeded with none (it shows the
  organisation's list).
- `module._seed_org_templates` (`on_org_created_with_choices`): a new
  organisation gets one template per selected ADR pack, through `POST /orgs`.
"""

from __future__ import annotations

from app.database import SessionLocal
from app.modules.decisions.models import DecisionTemplateDefinition, DecisionTypeDefinition, ProjectDecisionType
from app.modules.decisions.service import DECISION_TEMPLATE_PACKS, DEFAULT_DECISION_TYPES
from tests.conftest import auth_headers, create_org_admin_in, create_project


def _decision_type_names(organization_id: str) -> set[str]:
    db = SessionLocal()
    try:
        rows = db.query(DecisionTypeDefinition.name).filter(DecisionTypeDefinition.organization_id == organization_id).all()
    finally:
        db.close()
    return {name for (name,) in rows}


def _project_type_row_count(project_id: str) -> int:
    db = SessionLocal()
    try:
        return db.query(ProjectDecisionType).filter(ProjectDecisionType.project_id == project_id).count()
    finally:
        db.close()


def _decision_template_names(organization_id: str) -> set[str]:
    db = SessionLocal()
    try:
        rows = db.query(DecisionTemplateDefinition.name).filter(
            DecisionTemplateDefinition.organization_id == organization_id
        ).all()
    finally:
        db.close()
    return {name for (name,) in rows}


def test_creating_an_organisation_seeds_the_default_decision_types(client, admin_token):
    org, _org_admin_token = create_org_admin_in(client, admin_token, "Decision types Seeding Test Co")

    assert _decision_type_names(org["id"]) == set(DEFAULT_DECISION_TYPES)


def test_creating_a_project_seeds_no_decision_type_rows_of_its_own(client, admin_token):
    # A project shows the organisation's list; a row of its own appears only when it changes or uses a type.
    org, org_admin_token = create_org_admin_in(client, admin_token, "Decision types Project Seeding Test Co")
    parent = create_project(client, org_admin_token, org["id"], "Decision types Seeding Parent", can_be_parent=True)
    child = create_project(client, org_admin_token, org["id"], "Decision types Seeding Child", parent_project_id=parent["id"])

    assert _project_type_row_count(parent["id"]) == 0
    assert _project_type_row_count(child["id"]) == 0


def test_creating_an_org_with_no_module_choice_keys_field_seeds_every_default_template(client, admin_token):
    resp = client.post(
        "/api/v1/orgs", json={"name": "Decision templates Default Seeding Co"}, headers=auth_headers(admin_token)
    )
    assert resp.status_code == 201, resp.text
    org_id = resp.json()["id"]

    assert _decision_template_names(org_id) == {pack.name for pack in DECISION_TEMPLATE_PACKS}


def test_creating_an_org_with_empty_module_choice_keys_seeds_no_templates(client, admin_token):
    resp = client.post(
        "/api/v1/orgs",
        json={"name": "Decision templates Opt-Out Co", "module_choice_keys": []},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 201, resp.text
    org_id = resp.json()["id"]

    assert _decision_template_names(org_id) == set()


def test_creating_an_org_with_one_module_choice_key_seeds_only_that_template(client, admin_token):
    madr_pack = next(pack for pack in DECISION_TEMPLATE_PACKS if "MADR" in pack.name)
    resp = client.post(
        "/api/v1/orgs",
        json={"name": "Decision templates Partial Seeding Co", "module_choice_keys": [madr_pack.choice_key]},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 201, resp.text
    org_id = resp.json()["id"]

    assert _decision_template_names(org_id) == {madr_pack.name}


def test_org_creation_choices_endpoint_lists_the_three_template_packs(client, admin_token):
    resp = client.get("/api/v1/orgs/creation-choices", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    keys = {option["key"] for option in resp.json()}
    assert keys >= {pack.choice_key for pack in DECISION_TEMPLATE_PACKS}
