"""
Record type names in a project's own terminology (`services.reading_terms`).

Covers the word forms, that a project which renames a requirement, change request and stage reads those names wherever
the server names the record type, that other projects and requests outside a project read the built-in names, and that
a person refused by a project learns none of its terms.
"""

# module-ownership-ok: terminology is a core mechanism; Traceability is the sample module

from __future__ import annotations

import uuid

import pytest

from app.services import reading_terms
from tests.conftest import auth_headers, create_component_and_category, create_org_admin_in, create_project

TERMS = {"requirement": "Spec", "change_request": "ECR", "stage": "Phase"}


@pytest.mark.parametrize(
    ("artefact_type", "name", "expected"),
    [
        ("requirement", "Requirement", "Spec"),
        ("requirement", "Requirements", "Specs"),
        ("change_request", "Change requests", "ECRs"),
        ("project_stage", "Project stages", "Project Phases"),
        ("component_stage", "Component stage", "Component Phase"),
        ("component_stage_state", "Component statuses", "Component statuses"),
        ("project", "Project", "Project"),
        ("decision", "Decision", "Decision"),
        # A compliance requirement is another noun and keeps its name.
        ("compliance_requirement", "Requirement", "Requirement"),
    ],
)
def test_a_record_type_takes_the_terms_being_read(artefact_type, name, expected):
    with reading_terms.reading_as(TERMS):
        assert reading_terms.type_name(artefact_type, name) == expected
    assert reading_terms.type_name(artefact_type, name) == name


def test_a_plural_term_ending_in_y():
    with reading_terms.reading_as({"requirement": "story"}):
        assert reading_terms.type_name("requirement", "Requirements") == "Stories"


@pytest.mark.parametrize(
    ("name", "noun", "with_article"),
    [
        ("Requirement", "requirement", "a requirement"),
        ("ECR", "ECR", "an ECR"),
        ("Action", "action", "an action"),
        ("User story", "user story", "a user story"),
    ],
)
def test_a_name_inside_a_sentence(name, noun, with_article):
    assert reading_terms.type_noun(name) == noun
    assert reading_terms.a_type_noun(name) == with_article


def _project(client, token, org_id, name, terms=None) -> str:
    project = create_project(client, token, org_id, name)
    if terms:
        resp = client.put(f"/api/v1/projects/{project['id']}/terminology", json={"terminology": terms}, headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
    return project["id"]


def _enable_governance(client, token, org_id) -> None:
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/traceability", json={"enabled": True, "default_project_enabled": True},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text


def _names(client, token, project_id) -> dict:
    """The record type names several server surfaces give for one project."""
    base = f"/api/v1/projects/{project_id}"

    def get(path: str):
        resp = client.get(f"{base}{path}", headers=auth_headers(token))
        assert resp.status_code == 200, f"{path}: {resp.text}"
        return resp.json()

    health = get("/modules/traceability/health")
    lifecycles = get("/lifecycles")
    catalogue = get("/overview-catalogue")
    return {
        "health": {c["artefact_type"]: c["label"] for c in health["categories"]},
        "lifecycles": {row["artefact_type"]: row["label"] for row in lifecycles["lifecycles"]},
        "record_types": {row["type"]: row["label"] for row in catalogue["record_types"]},
        "metrics": {row["key"]: row["label"] for row in catalogue["metrics"]},
    }


def test_a_projects_terms_reach_the_record_type_names_it_reads(client, admin_token, org_id):
    _enable_governance(client, admin_token, org_id)
    renamed = _project(client, admin_token, org_id, "Renamed Terms", TERMS)
    plain = _project(client, admin_token, org_id, "Built In Terms")

    names = _names(client, admin_token, renamed)
    assert names["health"]["requirement"] == "Specs"
    assert names["health"]["change_request"] == "ECRs"
    assert names["health"]["project_stage"] == "Project Phases"
    assert names["lifecycles"]["requirement"] == "Spec"
    assert names["record_types"]["requirement"] == "Specs"
    assert names["metrics"]["requirement_count"] == "Specs"

    # The next request, for another project, reads the built-in names.
    names = _names(client, admin_token, plain)
    assert names["health"]["requirement"] == "Requirements"
    assert names["lifecycles"]["requirement"] == "Requirement"
    assert names["record_types"]["requirement"] == "Requirements"


def test_link_types_and_export_files_use_the_projects_terms(client, admin_token, org_id):
    renamed = _project(client, admin_token, org_id, "Renamed Links", TERMS)
    resp = client.get(f"/api/v1/projects/{renamed}/artefact-link-rules", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    assert "\"Spec\"" in resp.text and "\"Requirement\"" not in resp.text

    resp = client.get(f"/api/v1/projects/{renamed}/records/requirement/export", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    assert "specs.csv" in resp.headers["Content-Disposition"]


def test_search_in_one_project_names_types_in_its_terms_and_across_projects_in_the_built_in_ones(client, admin_token, org_id):
    renamed = _project(client, admin_token, org_id, "Searched Terms", TERMS)

    component_id, category_id = create_component_and_category(client, admin_token, renamed)
    created = client.post(
        f"/api/v1/projects/{renamed}/requirements",
        json={"name": "Searchable pelican", "reason": "Test.", "component_id": component_id, "category_id": category_id},
        headers=auth_headers(admin_token),
    )
    assert created.status_code == 201, created.text

    def hit_type_names(body: dict) -> set[str]:
        resp = client.post("/api/v1/search", json={"q": "pelican", **body}, headers=auth_headers(admin_token))
        assert resp.status_code == 200, resp.text
        return {hit["type_label"] for hit in resp.json()["hits"]}

    assert hit_type_names({"scope": "project", "project_id": renamed}) == {"Spec"}
    assert hit_type_names({"scope": "all"}) == {"Requirement"}


def test_a_refused_person_learns_none_of_a_projects_terms(client, admin_token, org_id):
    renamed = _project(client, admin_token, org_id, "Private Terms", {"requirement": "Zyzzyva"})
    _, outsider = create_org_admin_in(client, admin_token, "Outsider Terms Org")
    for path in ("/lifecycles", "/artefact-link-rules", "/records/requirement/export", "/overview-catalogue"):
        resp = client.get(f"/api/v1/projects/{renamed}{path}", headers=auth_headers(outsider))
        assert resp.status_code in (401, 403, 404), f"{path}: {resp.status_code}"
        assert "zyzzyva" not in resp.text.lower()


def test_an_access_check_for_another_project_loads_no_terms(client, admin_token, org_id):
    """Only the project the request path names may supply terms."""
    renamed = _project(client, admin_token, org_id, "Other Project Terms", TERMS)
    from app.database import SessionLocal

    token = reading_terms.begin_request(f"/api/v1/projects/{uuid.uuid4()}/lifecycles")
    db = SessionLocal()
    try:
        reading_terms.access_granted(db, uuid.UUID(renamed))
        assert reading_terms.type_name("requirement", "Requirement") == "Requirement"
    finally:
        db.close()
        reading_terms.end_request(token)


def test_the_built_in_matrix_is_named_in_the_projects_terms(client, admin_token, org_id):
    _enable_governance(client, admin_token, org_id)
    renamed = _project(client, admin_token, org_id, "Matrix Terms", TERMS)
    plain = _project(client, admin_token, org_id, "Matrix Built In")

    def built_in(project_id: str) -> dict:
        resp = client.get(f"/api/v1/projects/{project_id}/modules/traceability/matrices", headers=auth_headers(admin_token))
        assert resp.status_code == 200, resp.text
        return next(m for m in resp.json()["matrices"] if m["source"] == "built_in")

    assert built_in(renamed)["name"] == "Specs to actions"
    assert built_in(renamed)["description"] == "Each spec with the actions linked to it."
    assert built_in(plain)["name"] == "Requirements to actions"
    assert built_in(plain)["description"] == "Each requirement with the actions linked to it."

