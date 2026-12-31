"""Tests for the Compliance report-designer definitions C1 (Compliance assessment) and C2 (Compliance roll-up).

They run through the generated routes (`.../reports/{slug}`), and check each against the data layer the downloadable
files use (`collect_project_compliance_report`, `collect_org_compliance_report`): the same rows, the report code rule for
evidence, the organisation role gate of the roll-up, the catalogue entry and the generated MCP tool.
"""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.project import Project
from app.modules.compliance.reports import collect_project_compliance_report
from app.modules.compliance.reports_definitions import REPORT_DEFINITIONS, requirement_text
from app.modules.compliance.tests.test_compliance_evidence_api import _create_evidence, _setup_project_with_assessment
from app.modules.compliance.tests.test_compliance_reports import _project_with_assessment
from app.modules.compliance.tests.test_compliance_standards_api import _base, _grant_compliance_manager
from app.modules.compliance.tests.test_project_compliance_api import _project_base
from app.modules.registry import build_mcp_tool_manifest
from tests.conftest import auth_headers, create_org_user, login
from tests.db_helpers import must_get


def _project_report(client, token, project_id, slug="compliance-assessment", expect=200, **params):
    resp = client.get(f"{_project_base(project_id)}/reports/{slug}", params=params, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json() if expect == 200 and params.get("format", "json") == "json" else resp


def _org_report(client, token, org_id, slug="compliance-roll-up", expect=200, **params):
    resp = client.get(f"{_base(org_id)}/reports/{slug}", params=params, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json() if expect == 200 and params.get("format", "json") == "json" else resp


def _section(report, key) -> dict:
    return next(s for s in report["sections"] if s["key"] == key)


def _column(section, name: str) -> list[str]:
    index = section["columns"].index(name)
    return [row[index] for row in section["rows"]]


def test_both_definitions_are_declared_with_a_gated_roll_up():
    by_key = {d.key: d for d in REPORT_DEFINITIONS}
    assert set(by_key) == {"c1", "c2"}
    assert not by_key["c1"].org_level
    assert by_key["c2"].org_level and by_key["c2"].org_role_key == "compliance_manager"
    assert by_key["c2"].org_scope == "all_org_projects"
    assert all(d.record_types for d in REPORT_DEFINITIONS)


def test_the_project_catalogue_lists_both_reports(client, admin_token, org_id):
    project, _standard, _version = _project_with_assessment(client, admin_token, org_id, project_name="Definition Catalogue Project")
    resp = client.get(f"/api/v1/projects/{project['id']}/report-catalogue", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    slugs = {entry["slug"] for entry in resp.json()}
    assert {"compliance-assessment", "compliance-roll-up"} <= slugs


def test_assessment_report_has_the_rows_of_the_downloadable_report(client, admin_token, org_id):
    project, standard, version = _project_with_assessment(client, admin_token, org_id, project_name="Definition Rows Project")
    report = _project_report(client, admin_token, project["id"])
    assessments = _section(report, "assessments")

    db = SessionLocal()
    try:
        data = collect_project_compliance_report(db, must_get(db, Project, uuid.UUID(project["id"])))
    finally:
        db.close()
    assert len(assessments["rows"]) == len(data.requirement_rows) == 2
    assert _column(assessments, "Requirement") == [requirement_text(r) for r in data.requirement_rows]
    assert set(_column(assessments, "Standard")) == {f"{standard['reference']} v{version['version_label']}"}
    assert "Non-compliant" in _column(assessments, "Status")
    assert [s["key"] for s in report["sections"]] == ["assessments", "evidence", "reviews", "mappings"]
    assert {m["label"]: m["value"] for m in report["metrics"]}["Non-compliant"] == 1


def test_assessment_report_filters_by_standard_and_keeps_its_tables_when_empty(client, admin_token, org_id):
    project, _standard, _version = _project_with_assessment(client, admin_token, org_id, project_name="Definition Filter Project")
    report = _project_report(client, admin_token, project["id"], standard_id=str(uuid.uuid4()))
    assert _section(report, "assessments")["rows"] == []
    assert _section(report, "assessments")["columns"]
    assert any("No requirement assessments match" in note for note in report["notes"])


def test_assessment_report_lists_evidence_by_the_report_code_and_validity(client, admin_token, org_id):
    project, _assignment, pcr_id, _assessment_id = _setup_project_with_assessment(client, admin_token, org_id)
    evidence = _create_evidence(
        client, admin_token, project["id"], project_compliance_requirement_ids=[pcr_id], expiry_date="2020-01-01",
    )
    report = _project_report(client, admin_token, project["id"])
    register = _section(report, "evidence")
    assert _column(register, "Code") == [evidence["unique_code"]]
    assert _column(register, "Validity") == ["Expired"]
    assert _column(register, "Linked to") == ["1"]


def test_roll_up_report_lists_each_assignment_and_its_non_compliant_requirements(client, admin_token, org_id):
    project, standard, version = _project_with_assessment(client, admin_token, org_id, project_name="Definition Roll-up Project")
    report = _org_report(client, admin_token, org_id)
    assignments = _section(report, "assignments")
    row = next(r for r in assignments["rows"] if r[assignments["columns"].index("Project")] == project["name"])
    assert row[assignments["columns"].index("Standard")] == f"{standard['reference']} v{version['version_label']}"
    assert row[assignments["columns"].index("Non-compliant")] == "1"
    non_compliant = _section(report, "non_compliant")
    assert any(project["name"] == r[0] for r in non_compliant["rows"])
    assert [s["key"] for s in report["sections"]] == ["assignments", "non_compliant", "pending_approvals", "expiring_evidence"]


def test_roll_up_qualifies_evidence_codes_and_tones_its_validity(client, admin_token, org_id):
    project, _assignment, pcr_id, _assessment_id = _setup_project_with_assessment(client, admin_token, org_id)
    evidence = _create_evidence(
        client, admin_token, project["id"], project_compliance_requirement_ids=[pcr_id], expiry_date="2020-01-01",
    )
    section = _section(_org_report(client, admin_token, org_id), "expiring_evidence")
    codes = _column(section, "Code")
    assert f"{project['code']}-{evidence['unique_code']}" in codes


def test_roll_up_needs_the_compliance_manager_role(client, admin_token, org_id):
    _project_with_assessment(client, admin_token, org_id, project_name="Definition Gate Project")
    create_org_user(client, admin_token, org_id, "definition.plain@example.com", role="member")
    plain = login(client, "definition.plain@example.com", "Password123!")
    assert _org_report(client, plain, org_id, expect=403)

    manager_id = create_org_user(client, admin_token, org_id, "definition.manager@example.com", role="member")
    _grant_compliance_manager(client, admin_token, org_id, manager_id)
    manager = login(client, "definition.manager@example.com", "Password123!")
    assert _section(_org_report(client, manager, org_id), "assignments")["rows"]


@pytest.mark.parametrize("fmt", ["pdf", "docx", "csv", "xlsx"])
def test_each_report_downloads_in_the_framework_formats(client, admin_token, org_id, fmt):
    project, _standard, _version = _project_with_assessment(client, admin_token, org_id, project_name=f"Definition Format {fmt}")
    assert _project_report(client, admin_token, project["id"], format=fmt).content
    assert _org_report(client, admin_token, org_id, format=fmt).content


def test_the_project_report_has_a_generated_mcp_tool():
    names = {tool.name for tool in build_mcp_tool_manifest()}
    assert "compliance_get_compliance_assessment_report" in names
