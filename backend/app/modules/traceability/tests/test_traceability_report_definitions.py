"""Tests for the Traceability report-designer definitions T1 (matrices), T2 (coverage) and T3 (exceptions).

They run through the generated routes (`.../reports/{slug}`) and are checked against what the screens and files of the
module state: the matrix file export's rows, the coverage read's counts, the exception list's rows. Access follows the
viewer (fail closed without one), and each report is gated by its sub-component.
"""

from __future__ import annotations

from app.database import SessionLocal
from app.models.organization import Organization
from app.modules.traceability.reports_definitions import (
    REPORT_DEFINITIONS,
    collect_coverage,
    collect_exceptions,
    collect_matrices,
)
from app.modules.traceability.tests.test_traceability_exceptions import Scenario as ExceptionScenario
from app.modules.traceability.tests.test_traceability_matrices import Matrix, _csv
from app.services.report_framework import ReportContext
from tests.conftest import auth_headers

MATRICES = "/reports/traceability-matrices"
COVERAGE = "/reports/traceability-coverage"
EXCEPTIONS = "/reports/traceability-exceptions"


def _report(scenario: Matrix, slug: str, status: int = 200, **params) -> dict:
    resp = scenario.client.get(
        scenario.url(slug), params=params, headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == status, resp.text
    return resp.json()


def _section(report: dict, key: str) -> dict:
    return next(s for s in report["sections"] if s["key"] == key)


def _column(section: dict, name: str) -> list[str]:
    index = section["columns"].index(name)
    return [row[index] for row in section["rows"]]


def test_the_definitions_are_declared_for_their_sub_components():
    by_key = {d.key: d for d in REPORT_DEFINITIONS}
    assert set(by_key) == {"t1", "t2", "t3", "t4"}
    assert by_key["t1"].subcomponent == "traceability_matrices"
    assert by_key["t2"].subcomponent == "traceability_matrices"
    assert by_key["t3"].subcomponent == "traceability_exceptions"
    assert {d.key for d in REPORT_DEFINITIONS if d.org_level} == {"t4"}


def test_a_matrix_report_has_the_rows_of_the_matrix_file_export(client, admin_token):
    matrix = Matrix(client, admin_token, "Report Matrix Rows Org")
    saved = matrix.save()
    report = _report(matrix, MATRICES, matrix_id=saved["id"])
    assert [s["title"] for s in report["sections"]] == ["Trace down"]
    exported = _csv(matrix.get(f"/matrices/{saved['id']}/export?format=csv").content)
    section = report["sections"][0]
    assert section["columns"] == exported[0]
    assert section["rows"] == exported[1:]
    assert {m["label"]: m["value"] for m in report["metrics"]}["Rows"] == len(exported) - 1


def test_a_matrix_report_without_a_choice_lists_every_matrix_in_effect_and_a_grid_or_gaps_view_applies(client, admin_token):
    matrix = Matrix(client, admin_token, "Report Matrix All Org")
    matrix.save()
    every = _report(matrix, MATRICES)
    assert "Trace down" in [section["title"] for section in every["sections"]]
    gaps = _report(matrix, MATRICES, gaps_only=True)
    assert all(len(g["rows"]) <= len(e["rows"]) for g, e in zip(gaps["sections"], every["sections"], strict=True))
    assert any("Only the rows with a gap" in note for note in gaps["notes"])


def test_a_matrix_the_grid_layout_cannot_show_is_left_out_with_its_reason(client, admin_token):
    matrix = Matrix(client, admin_token, "Report Matrix Grid Org")
    saved = matrix.save()
    report = _report(matrix, MATRICES, matrix_id=saved["id"], layout="grid")
    assert report["sections"] == []
    assert any("Trace down is left out" in note for note in report["notes"])
    assert {m["label"]: m["value"] for m in report["metrics"]}["Left out"] == 1


def test_the_coverage_report_counts_what_the_coverage_read_counts(client, admin_token):
    matrix = Matrix(client, admin_token, "Report Coverage Org")
    matrix.save()
    expected = matrix.get("/coverage").json()
    report = _report(matrix, COVERAGE)
    types = _section(report, "types")
    for found in expected["types"]:
        row = types["rows"][_column(types, "Record type").index(found["label"])]
        assert row[types["columns"].index("Records")] == str(found["total"])
        assert row[types["columns"].index("Orphans")] == str(found["orphans"])
    reach = _section(report, "matrices")
    assert {m["name"] for m in expected["matrices"] if m["columns"]} <= set(_column(reach, "Matrix"))
    assert [s["key"] for s in report["sections"]] == ["types", "rules", "matrices"]


def test_a_run_for_no_known_viewer_lists_nothing_in_every_report():
    ctx = ReportContext(module_key="traceability", organization=Organization(name="Org"), projects=[])
    with SessionLocal() as db:
        for collect in (collect_matrices, collect_coverage, collect_exceptions):
            result = collect(db, ctx)
            assert all(not section.rows for section in result.sections)
            assert any("no known person" in note for note in result.notes)


def test_the_exceptions_report_lists_each_exception_with_its_approval(client, admin_token):
    s = ExceptionScenario(client, admin_token, "Report Exceptions Org")
    raised = s.request()
    s.act(raised, "approve", comment="Agreed")
    resp = client.get(
        f"/api/v1/projects/{s.project['id']}/modules/traceability{EXCEPTIONS}", headers=auth_headers(s.world.token),
    )
    assert resp.status_code == 200, resp.text
    section = _section(resp.json(), "exceptions")
    assert _column(section, "Code") == [raised["unique_code"]]
    assert _column(section, "Status") == ["Approved"]
    assert _column(section, "In force") == ["Yes"]
    assert _column(section, "Rule") == [s.rule["name"]]
    assert section["rows"][0][section["columns"].index("Record")].startswith("Requirement:")

    pending = client.get(
        f"/api/v1/projects/{s.project['id']}/modules/traceability{EXCEPTIONS}", params={"status": "under_review"},
        headers=auth_headers(s.world.token),
    )
    assert _section(pending.json(), "exceptions")["rows"] == []


def test_the_reports_follow_their_sub_components(client, admin_token):
    matrix = Matrix(client, admin_token, "Report Gate Org")
    matrix.part("traceability_matrices", False)
    _report(matrix, MATRICES, status=404)
    _report(matrix, COVERAGE, status=404)
    matrix.part("traceability_matrices", True)
    _report(matrix, COVERAGE)
