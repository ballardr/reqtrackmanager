"""Tests for traceability matrices and coverage (`matrices`, `matrix_view`, `matrix_router`, `coverage`): gating and
permissions, saved and built-in definitions (validation, profiles, the nested fallback, hiding, audit, bundles), the
chain table and grid generated from links (gaps, inherited links, records the viewer cannot open, list filters, paging),
files (formula guard, personal data, audit), coverage, and that generating does not cost more with more records."""

from __future__ import annotations

import csv
import io
import json
import uuid
import zipfile

from sqlalchemy import event, select

from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.relationship import ArtefactLink
from app.modules.stakeholders.tests.test_stakeholder_api import _create_project_stakeholder
from app.modules.traceability import bundle, matrices
from app.modules.traceability.tests.test_governance_profiles import _create
from app.modules.traceability.tests.test_traceability_exceptions import Scenario as ExceptionScenario
from app.modules.traceability.tests.test_traceability_rules import Scenario, _add_rule, _body, _leaf, _member
from tests.conftest import auth_headers, create_org_user, login
from tests.db_helpers import must_get
from tests.link_world import ACTION, REQ, World

ORG = "/api/v1/orgs/{org}/modules/traceability"
PROJECT = "/api/v1/projects/{project}/modules/traceability"
BUILT_IN = str(matrices.BUILT_IN_ID)


def _level(artefact_type=REQ, subtype=None, **extra) -> dict:
    return {"targets": [{"artefact_type": artefact_type, "subtype": subtype}], **extra}


def _definition(*levels, rows=None) -> dict:
    return {"rows": rows or {"artefact_type": REQ, "subtype": "Business Requirement"}, "levels": list(levels)}


def _chain_definition() -> dict:
    """Business requirements, the stakeholder requirements derived from them, then the project requirements."""
    return _definition(
        _level(subtype="Stakeholder Requirement", direction="incoming"),
        _level(subtype="Project Requirement", direction="incoming"),
    )


class Matrix(Scenario):
    """Two business requirements: B1 with two stakeholder requirements (one with a project requirement), B2 with none."""

    def __init__(self, client, admin_token, name: str) -> None:
        super().__init__(client, admin_token, name)
        self.b1 = self.requirement("Business Requirement", "B1")
        self.b2 = self.requirement("Business Requirement", "B2")
        self.s1 = self.requirement("Stakeholder Requirement", "S1")
        self.s2 = self.requirement("Stakeholder Requirement", "S2")
        self.p1 = self.requirement("Project Requirement", "P1")
        self.link_s1 = self.world.link((REQ, self.s1), (REQ, self.b1), self.derives)
        self.world.link((REQ, self.s2), (REQ, self.b1), self.derives)
        self.link_p1 = self.world.link((REQ, self.p1), (REQ, self.s1), self.derives)

    def url(self, suffix: str = "", project: dict | None = None) -> str:
        return PROJECT.format(project=(project or self.project)["id"]) + suffix

    def get(self, suffix: str, status=200, token=None, project=None):
        resp = self.client.get(self.url(suffix, project), headers=auth_headers(token or self.world.token))
        assert resp.status_code == status, resp.text
        return resp

    def post(self, suffix: str, body: dict, status=200, token=None, project=None):
        resp = self.client.post(self.url(suffix, project), json=body, headers=auth_headers(token or self.world.token))
        assert resp.status_code == status, resp.text
        return resp

    def view(self, definition: dict | None = None, params: str = "", status=200, token=None, project=None) -> dict:
        return self.post(
            f"/matrix-view{params}", {"definition": definition or _chain_definition()}, status, token, project,
        ).json()

    def save(self, name="Trace down", definition: dict | None = None, status=201, project=None, token=None) -> dict:
        return self.post(
            "/matrices", {"name": name, "definition": definition or _chain_definition()}, status, token, project,
        ).json()

    def listed(self, project=None, token=None) -> list[dict]:
        return self.get("/matrices", project=project, token=token).json()["matrices"]

    def part(self, key: str, enabled: bool) -> None:
        resp = self.client.put(
            ORG.format(org=self.world.org["id"]) + f"/subcomponents/{key}", json={"enabled": enabled},
            headers=auth_headers(self.world.token),
        )
        assert resp.status_code == 200, resp.text


def _titles(rows: list) -> list[list[str | None]]:
    return [[None if cell["record"] is None else cell["record"]["title"] for cell in row] for row in rows]


def _csv(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


# --- gating, permissions and definitions -----------------------------------------------------------


def test_a_profile_matrix_editor_is_offered_the_organisations_types_without_the_rules_part(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Org Options Org")
    url = f"/api/v1/orgs/{matrix.world.org['id']}/modules/traceability/matrices/options"
    found = client.get(url, headers=auth_headers(matrix.world.token))
    assert found.status_code == 200, found.text
    body = found.json()
    assert {"requirement", "requirement_action"} <= {t["artefact_type"] for t in body["types"]}
    assert body["max_levels"] == 5 and body["directions"] == ["outgoing", "incoming", "either"]
    member = _member(client, matrix.world.token, matrix.world.org["id"], matrix.project["id"], "stakeholder")
    assert client.get(url, headers=auth_headers(member)).status_code == 403


def test_the_routes_need_the_matrices_part_and_not_the_rules_part(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Gate Org")
    matrix.part("traceability_rules", False)
    assert matrix.get("/matrices").json()["matrices"]
    matrix.view()
    matrix.get("/coverage")
    matrix.part("traceability_matrices", False)
    matrix.get("/matrices", 404)
    matrix.view(status=404)
    matrix.get("/coverage", 404)


def test_a_member_generates_matrices_and_only_a_traceability_manager_saves_them(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Permission Org")
    saved = matrix.save()
    member = _member(client, matrix.world.token, matrix.world.org["id"], matrix.project["id"], "stakeholder")

    seen = matrix.get("/matrices", token=member).json()
    assert seen["can_manage"] is False and all(not m["can_edit"] for m in seen["matrices"])
    assert matrix.view(token=member)["total_rows"] == 3
    matrix.get(f"/matrices/{saved['id']}/view", token=member)
    matrix.get("/matrices/options", token=member)
    matrix.save("Another", status=403, token=member)
    for call in (
        lambda: client.patch(matrix.url(f"/matrices/{saved['id']}"), json={"name": "X"}, headers=auth_headers(member)),
        lambda: client.delete(matrix.url(f"/matrices/{saved['id']}"), headers=auth_headers(member)),
        lambda: client.post(matrix.url(f"/matrices/{BUILT_IN}/hide"), headers=auth_headers(member)),
    ):
        assert call().status_code == 403


def test_an_invalid_definition_is_refused_with_its_place(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Validation Org")
    for definition, fragment in (
        (_definition(), "1 to 5 columns"),
        (_definition(*[_level() for _ in range(6)]), "1 to 5 columns"),
        (_definition(_level("nonsense")), "is not a record type"),
        (_definition(_level(link_types={"mode": "types", "ids": [str(uuid.uuid4())]})), "not available to this rule"),
        (_definition(_level(), rows={"artefact_type": "nonsense"}), "needs a record type"),
    ):
        refused = matrix.save("Bad", definition, status=422)
        assert fragment in refused["detail"], refused
    assert matrix.save("Trace down")["name"] == "Trace down"
    assert "already exists" in matrix.save("trace down", status=409)["detail"]


def test_changes_to_saved_matrices_are_audited(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Audit Org")
    saved = matrix.save()
    resp = client.patch(matrix.url(f"/matrices/{saved['id']}"), json={"name": "Renamed"}, headers=auth_headers(matrix.world.token))
    assert resp.status_code == 200, resp.text
    assert client.delete(matrix.url(f"/matrices/{saved['id']}"), headers=auth_headers(matrix.world.token)).status_code == 204

    with SessionLocal() as db:
        events = list(db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "governance_traceability_matrix", AuditEvent.entity_id == saved["id"],
        ).order_by(AuditEvent.created_at)))
    assert [(e.action, e.detail and e.detail["name"]) for e in events] == [
        ("created", "Trace down"), ("updated", "Renamed"), ("deleted", "Renamed"),
    ]


def test_the_built_in_matrix_shows_requirements_with_their_actions_and_can_be_hidden(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Built In Org")
    action = matrix.world.action(matrix.project, "Check S1")
    matrix.world.link((ACTION, action), (REQ, matrix.s1))

    built_in = matrix.listed()[0]
    assert (built_in["id"], built_in["source"], built_in["can_hide"], built_in["can_edit"]) == (BUILT_IN, "built_in", True, False)
    rows = matrix.get(f"/matrices/{BUILT_IN}/view").json()["rows"]
    assert ["S1", "Check S1"] in _titles(rows) and ["P1", None] in _titles(rows)
    assert client.delete(matrix.url(f"/matrices/{BUILT_IN}"), headers=auth_headers(matrix.world.token)).status_code == 404

    assert matrix.post(f"/matrices/{BUILT_IN}/hide", {}).json()["hidden"] is True
    assert [c["name"] for c in matrix.get("/coverage").json()["matrices"]] == []
    restored = matrix.post("/matrices/restore", {}).json()["matrices"]
    assert restored[0]["hidden"] is False


def test_profiles_give_matrices_and_a_child_follows_its_parents_until_it_has_its_own(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Profile Org")
    token, org_id = matrix.world.token, matrix.world.org["id"]
    enforced = _create(client, token, org_id, "Regulated", mode="enforced")
    optional = _create(client, token, org_id, "Suggested", mode="default")
    for profile, name in ((enforced, "Mandated"), (optional, "Offered")):
        resp = client.post(
            ORG.format(org=org_id) + f"/profiles/{profile['id']}/matrices",
            json={"name": name, "definition": _definition(_level())}, headers=auth_headers(token),
        )
        assert resp.status_code == 201, resp.text
    parent = matrix.world.project("Parent")
    child = matrix.world.project("Child", parent=parent)
    matrix.save("From parent", _definition(_level()), project=parent)

    by_name = {m["name"]: m for m in matrix.listed(project=child)}
    assert (by_name["Mandated"]["can_hide"], by_name["Offered"]["can_hide"]) == (False, True)
    assert by_name["From parent"]["source"] == "parent_project" and by_name["From parent"]["can_edit"] is False
    matrix.post(f"/matrices/{by_name['Mandated']['id']}/hide", {}, 409, project=child)
    assert matrix.post(f"/matrices/{by_name['Offered']['id']}/hide", {}, project=child).json()["hidden"] is True

    matrix.save("Own", _definition(_level()), project=child)
    names = {m["name"] for m in matrix.listed(project=child)}
    assert "Own" in names and "From parent" not in names


def test_a_profiles_matrix_cannot_be_managed_by_an_ordinary_member(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Org Permission Org")
    profile = _create(client, matrix.world.token, matrix.world.org["id"], "Mine")
    email = f"matrix_{uuid.uuid4().hex[:8]}@example.com"
    create_org_user(client, matrix.world.token, matrix.world.org["id"], email)
    member = login(client, email, "Password123!")
    url = ORG.format(org=matrix.world.org["id"]) + f"/profiles/{profile['id']}/matrices"
    assert client.get(url, headers=auth_headers(member)).status_code == 403
    assert client.post(url, json={"name": "N", "definition": _definition(_level())}, headers=auth_headers(member)).status_code == 403


def test_matrices_travel_in_the_project_and_organisation_bundles(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Bundle Org")
    token, org_id = matrix.world.token, matrix.world.org["id"]
    seeded = matrix.world.link_types_by_name()["Derives from"]
    profile = _create(client, token, org_id, "Regulated", mode="default")
    resp = client.post(
        ORG.format(org=org_id) + f"/profiles/{profile['id']}/matrices",
        json={"name": "Profile matrix", "definition": _definition(_level(link_types={"mode": "types", "ids": [seeded["id"]]}))},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    matrix.save("Own", _definition(_level(link_types={"mode": "types", "ids": [str(matrix.derives)]})))
    listed = {m["name"]: m for m in matrix.listed()}
    matrix.post(f"/matrices/{listed['Profile matrix']['id']}/hide", {})
    matrix.post(f"/matrices/{BUILT_IN}/hide", {})

    content = client.get(f"/api/v1/projects/{matrix.project['id']}/export", headers=auth_headers(token)).content
    data = json.loads(zipfile.ZipFile(io.BytesIO(content)).read("project.json"))
    assert [m["name"] for m in data[bundle.MATRICES_KEY]] == ["Own"]
    assert data[bundle.HIDDEN_MATRICES_KEY] == [{"built_in": True}, {"profile": "Regulated", "matrix": "Profile matrix"}]
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org_id, "name": "Matrix copy"},
        files={"file": ("bundle.zip", content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text
    copied = {m["name"]: m for m in matrix.listed(project=imported.json()["project"])}
    assert copied["Own"]["definition"]["levels"][0]["link_types"]["ids"] == [str(matrix.derives)]
    assert copied["Profile matrix"]["hidden"] and copied[matrices.BUILT_IN_NAME]["hidden"]

    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(token))
    assert exported.status_code == 200, exported.text
    org_data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("org.json"))
    entry = next(e for e in org_data["governance_profiles"] if e["name"] == "Regulated")
    rows = entry["contributions"]["traceability:traceability_matrices"]
    assert rows[0]["definition"]["levels"][0]["link_types"]["ids"] == ["Derives from"]
    new_org = client.post(
        "/api/v1/orgs/import", data={"name": f"Matrix Bundle Imported {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert new_org.status_code in (200, 201), new_org.text
    with SessionLocal() as db:
        from app.modules.traceability.models import GovernanceProfile

        imported_profile = db.scalars(select(GovernanceProfile).where(
            GovernanceProfile.organization_id == uuid.UUID(new_org.json()["organization"]["id"]),
        )).one()
        assert [m.name for m in matrices.profile_matrices(db, imported_profile.id)] == ["Profile matrix"]


def test_a_matrix_whose_link_type_was_removed_says_why_it_is_not_generated(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Problem Org")
    gone = matrix.world.link_type("Doomed", "Back")
    saved = matrix.save("Doomed", _definition(_level(link_types={"mode": "types", "ids": [str(gone)]})))
    resp = client.delete(f"/api/v1/orgs/{matrix.world.org['id']}/link-types/{gone}", headers=auth_headers(matrix.world.token))
    assert resp.status_code in (200, 204), resp.text

    assert next(m for m in matrix.listed() if m["id"] == saved["id"])["problems"]
    assert "not available" in matrix.get(f"/matrices/{saved['id']}/view", 422).json()["detail"]
    coverage = matrix.get("/coverage").json()["matrices"]
    assert next(m for m in coverage if m["matrix_id"] == saved["id"])["columns"] == []


# --- generating ------------------------------------------------------------------------------------


def test_a_chain_table_has_a_row_per_path_and_shows_the_gaps(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Chain Org")

    found = matrix.view()

    assert [c["label"] for c in found["columns"]] == [
        "Requirement (Business Requirement)", "Requirement (Stakeholder Requirement)", "Requirement (Project Requirement)",
    ]
    assert _titles(found["rows"]) == [["B1", "S1", "P1"], ["B1", "S2", None], ["B2", None, None]]
    assert (found["total_rows"], found["gap_rows"], found["first_column_records"]) == (3, 2, 2)
    # A phrase reads from the record before: B1 is the source of S1.
    assert found["rows"][0][1]["phrases"] == ["Is source of"]
    gaps = matrix.view(params="?gaps_only=true")
    assert _titles(gaps["rows"]) == [["B1", "S2", None], ["B2", None, None]] and gaps["total_rows"] == 2
    page = matrix.view(params="?offset=1&limit=1")
    assert _titles(page["rows"]) == [["B1", "S2", None]] and page["total_rows"] == 3


def test_direction_link_type_and_either_direction(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Direction Org")
    stakeholders = {"subtype": "Stakeholder Requirement"}
    assert matrix.view(_definition(_level(direction="outgoing", **stakeholders)))["gap_rows"] == 2
    assert matrix.view(_definition(_level(direction="either", **stakeholders)))["total_rows"] == 3
    other = _definition(_level(link_types={"mode": "types", "ids": [str(matrix.relates)]}, **stakeholders))
    assert matrix.view(other)["gap_rows"] == 2


def test_the_first_column_may_be_limited_by_a_scope_condition(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Scope Org")
    rows = {
        "artefact_type": REQ,
        "applies_when": {"op": "condition", "field": "requirement_type_rank", "operator": "equals", "value": 1},
    }

    found = matrix.view(_definition(_level(), rows=rows))

    assert found["first_column_records"] == 2
    assert {row[0]["record"]["title"] for row in found["rows"]} == {"B1", "B2"}


def test_the_tools_request_but_never_decide_an_exception():
    from app.main import app  # noqa: F401  (routes the manifest is verified against)
    from app.modules.registry import build_mcp_tool_manifest

    tools = {t.name: t for t in build_mcp_tool_manifest() if t.name.startswith("traceability_")}

    assert {
        "traceability_get_traceability_coverage", "traceability_create_traceability_rule",
        "traceability_get_traceability_matrix", "traceability_request_traceability_exception",
    } <= set(tools)
    assert not [name for name in tools if any(word in name for word in ("approve", "reject", "revoke", "delete"))]


def test_a_carried_over_link_reads_as_inherited(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Inherited Org")
    with SessionLocal() as db:
        must_get(db, ArtefactLink, matrix.link_s1).note = "Copied from REQ-900"
        db.commit()

    first = matrix.view()["rows"][0]

    assert [cell["inherited"] for cell in first] == [False, True, False]
    coverage = matrix.save()
    columns = next(
        m for m in matrix.get("/coverage").json()["matrices"] if m["matrix_id"] == coverage["id"]
    )["columns"]
    assert (columns[0]["reached"], columns[0]["inherited"], columns[0]["missing"]) == (1, 0, 1)
    assert (columns[1]["reached"], columns[1]["inherited"], columns[1]["missing"]) == (0, 1, 1)


def test_the_list_filter_narrows_the_first_column(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Filter Org")
    lonely = matrix.requirement("Business Requirement", "B3")

    orphans = matrix.view(params="?record_filter=orphans")

    assert [row[0]["record"]["record_id"] for row in orphans["rows"]] == [str(matrix.b2), str(lonely)]


def test_records_the_viewer_cannot_open_are_counted_and_never_named(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Hidden Org")
    world = matrix.world
    programme = world.project("Programme")
    subsystem = world.project("Subsystem", parent=programme)
    secret = matrix.requirement("Business Requirement", "Programme secret", programme)
    local = matrix.requirement("Stakeholder Requirement", "Local", subsystem)
    world.link(
        (REQ, local), (REQ, secret), matrix.derives,
        source_project_id=uuid.UUID(subsystem["id"]), target_project_id=uuid.UUID(programme["id"]),
    )
    definition = _definition(
        _level(subtype="Business Requirement", direction="outgoing"),
        rows={"artefact_type": REQ, "subtype": "Stakeholder Requirement"},
    )
    member = _member(client, world.token, world.org["id"], subsystem["id"], "stakeholder")

    as_admin = matrix.view(definition, project=subsystem)
    as_member = matrix.view(definition, token=member, project=subsystem)

    assert _titles(as_admin["rows"]) == [["Local", "Programme secret"]]
    assert as_member["rows"][0][1] == {"record": None, "inherited": False, "phrases": [], "not_shown": 1}
    assert as_member["gap_rows"] == 0 and "Programme secret" not in json.dumps(as_member)
    # With cross-project traceability off the matrix is of this project alone.
    matrix.part("cross_project_traceability", False)
    assert matrix.view(definition, project=subsystem)["rows"][0][1]["record"] is None


def test_a_widened_scope_adds_the_first_column_records_of_related_projects(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Scope Widened Org")
    child = matrix.world.project("Child", parent=matrix.project)
    below = matrix.requirement("Business Requirement", "Child business", child)
    derived = matrix.requirement("Stakeholder Requirement", "Child stakeholder", child)
    matrix.world.link((REQ, derived), (REQ, below), matrix.derives)
    definition = _definition(_level(subtype="Stakeholder Requirement", direction="incoming"))

    own = matrix.view(definition)
    wide = matrix.view(definition, "?project_scope=children")

    assert own["first_column_records"] == 2 and wide["first_column_records"] == 3
    assert ["Child business", "Child stakeholder"] in _titles(wide["rows"])
    grid = matrix.view(definition, "?project_scope=children&layout=grid")
    assert "Child stakeholder" in [c["title"] for c in grid["columns"]]
    member = _member(client, matrix.world.token, matrix.world.org["id"], matrix.project["id"], "stakeholder")
    assert matrix.view(definition, "?project_scope=children", token=member)["first_column_records"] == 2


def test_a_matrix_needs_view_on_its_first_columns_type(client, admin_token, monkeypatch):
    from app.modules.traceability import matrix_output

    matrix = Matrix(client, admin_token, "Matrix View Gate Org")
    monkeypatch.setattr(matrix_output, "permission_satisfied", lambda held, wanted: False)
    matrix.view(status=403)


def test_a_grid_lists_every_record_of_both_sides(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Grid Org")
    uncovered = matrix.requirement("Stakeholder Requirement", "S3")
    definition = _definition(_level(subtype="Stakeholder Requirement", direction="incoming"))

    found = matrix.view(definition, "?layout=grid")

    assert [r["title"] for r in found["rows"]] == ["B1", "B2"]
    assert [c["title"] for c in found["columns"]] == ["S1", "S2", "S3"]
    assert sorted((c["row"], c["column"]) for c in found["cells"]) == [(0, 0), (0, 1)]
    assert found["columns"][2]["record_id"] == str(uncovered)
    assert [r["title"] for r in matrix.view(definition, "?layout=grid&gaps_only=true")["rows"]] == ["B2"]
    assert "two columns" in matrix.view(params="?layout=grid", status=422)["detail"]


# --- files -----------------------------------------------------------------------------------------


def test_a_matrix_exports_as_csv_pdf_and_word_and_each_is_audited(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix File Org")
    saved = matrix.save()

    rows = _csv(matrix.get(f"/matrices/{saved['id']}/export?format=csv").content)

    assert rows[0][0] == "Requirement (Business Requirement)"
    assert rows[1][0].endswith(" B1") and rows[1][2].endswith(" P1")
    assert rows[3][1:] == ["—", "—"]
    assert matrix.get(f"/matrices/{saved['id']}/export?format=pdf").content.startswith(b"%PDF")
    assert matrix.get(f"/matrices/{saved['id']}/export?format=docx").content.startswith(b"PK")
    grid = _csv(matrix.post("/matrix-export?layout=grid", {"definition": _definition(_level(direction="incoming"))}).content)
    assert len(grid) == 3 and "Is source of" in grid[1]
    with SessionLocal() as db:
        events = list(db.scalars(select(AuditEvent).where(
            AuditEvent.action == "traceability_matrix_exported", AuditEvent.project_id == uuid.UUID(matrix.project["id"]),
        ).order_by(AuditEvent.created_at)))
    assert [(e.detail or {})["format"] for e in events] == ["csv", "pdf", "docx", "csv"]
    assert "B1" not in json.dumps([e.detail for e in events])


def test_an_exported_cell_is_never_a_formula(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Formula Org")
    matrix.requirement("Business Requirement", "=HYPERLINK(\"x\")")

    content = matrix.post("/matrix-export", {"definition": _chain_definition()}).content

    assert not any(cell.startswith("=") for row in _csv(content) for cell in row)


def test_a_title_holding_personal_data_is_left_out_of_a_file(client, admin_token):
    world = World(client, admin_token, "Matrix Personal Org")
    for module in ("stakeholders", "traceability"):
        resp = client.put(
            f"/api/v1/orgs/{world.org['id']}/modules/{module}", json={"enabled": True, "default_project_enabled": True},
            headers=auth_headers(world.token),
        )
        assert resp.status_code == 200, resp.text
    project = world.project()
    person = _create_project_stakeholder(client, world.token, project["id"], name="Jordan Example")
    requirement = world.requirement(project, "Wanted by a person")
    world.link((REQ, requirement), ("stakeholder", uuid.UUID(person["id"])), world.link_type("Wanted", "Wants"))
    definition = {"rows": {"artefact_type": REQ}, "levels": [_level("stakeholder")]}
    url = PROJECT.format(project=project["id"])

    on_screen = client.post(f"{url}/matrix-view", json={"definition": definition}, headers=auth_headers(world.token))
    exported = client.post(f"{url}/matrix-export", json={"definition": definition}, headers=auth_headers(world.token))

    assert on_screen.status_code == 200 and "Jordan Example" in on_screen.text
    assert exported.status_code == 200, exported.text
    assert "Jordan Example" not in exported.text and "STK-001" in exported.text


# --- coverage --------------------------------------------------------------------------------------


def test_coverage_counts_orphans_rule_standing_and_matrix_reach(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Coverage Org")
    _add_rule(client, matrix.world.token, matrix.project["id"], _body(
        "Stakeholders derive", subtype="Stakeholder Requirement", level="required",
        requires=_leaf(subtype="Business Requirement"),
    ))
    matrix.requirement("Stakeholder Requirement", "S3")
    saved = matrix.save()

    found = matrix.get("/coverage").json()

    requirement = next(t for t in found["types"] if t["artefact_type"] == REQ)
    assert (requirement["total"], requirement["orphans"], requirement["percent_linked"]) == (6, 2, 66)
    rules = requirement["rules"]
    assert (rules["applicable"], rules["complete"], rules["incomplete"], rules["excepted"], rules["percent_complete"]) == (3, 2, 1, 0, 66)
    assert [(r["name"], r["in_scope"], r["met"], r["unmet"]) for r in rules["rules"]] == [("Stakeholders derive", 3, 2, 1)]
    chain = next(m for m in found["matrices"] if m["matrix_id"] == saved["id"])
    assert chain["total"] == 2
    assert [(c["reached"], c["missing"], c["percent_reached"]) for c in chain["columns"]] == [(1, 1, 50), (1, 1, 50)]
    built_in = next(m for m in found["matrices"] if m["matrix_id"] == BUILT_IN)
    assert (built_in["total"], built_in["columns"][0]["reached"]) == (6, 0)

    types_only = matrix.get("/coverage?include=types").json()
    assert types_only["types"] == found["types"] and types_only["matrices"] == []
    matrices_only = matrix.get("/coverage?include=matrices").json()
    assert matrices_only["matrices"] == found["matrices"] and matrices_only["types"] == []
    assert matrix.get("/coverage?include=types&include=matrices").json() == found
    assert matrix.get("/coverage?include=rules", status=422)

    only = matrix.get(f"/coverage?record_type={ACTION}&matrix_id={saved['id']}").json()
    assert [(t["artefact_type"], t["total"], t["percent_linked"]) for t in only["types"]] == [(ACTION, 0, None)]
    assert [m["matrix_id"] for m in only["matrices"]] == [saved["id"]]
    matrix.part("traceability_rules", False)
    off = matrix.get("/coverage").json()
    assert off["rules_available"] is False and all(t["rules"] is None for t in off["types"])


def test_an_excepted_record_is_counted_apart_from_complete(client, admin_token):
    scenario = ExceptionScenario(client, admin_token, "Coverage Excepted Org")
    scenario.act(scenario.request(), "approve")

    resp = client.get(PROJECT.format(project=scenario.project["id"]) + "/coverage", headers=auth_headers(scenario.world.token))

    assert resp.status_code == 200, resp.text
    rules = next(t for t in resp.json()["types"] if t["artefact_type"] == REQ)["rules"]
    assert (rules["applicable"], rules["complete"], rules["excepted"], rules["percent_complete"], rules["percent_excepted"]) == (
        1, 0, 1, 0, 100,
    )


def test_coverage_counts_only_types_the_caller_may_view(client, admin_token, monkeypatch):
    from app.modules.traceability import matrix_router

    matrix = Matrix(client, admin_token, "Coverage Gate Org")
    monkeypatch.setattr(matrix_router, "permission_satisfied", lambda held, wanted: not wanted.startswith("requirement:"))

    found = matrix.get("/coverage").json()

    assert all(t["artefact_type"] != REQ for t in found["types"]) and found["matrices"] == []


# --- cost ------------------------------------------------------------------------------------------


def test_generating_costs_the_same_statements_with_more_records(client, admin_token):
    matrix = Matrix(client, admin_token, "Matrix Flat Org")
    saved = matrix.save()

    def statements() -> int:
        seen: list[str] = []
        listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            matrix.get(f"/matrices/{saved['id']}/view")
            matrix.get(f"/matrices/{saved['id']}/export?format=csv")
            matrix.get(f"/coverage?matrix_id={saved['id']}")
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    statements()
    few = statements()
    for _ in range(10):
        stakeholder = matrix.requirement("Stakeholder Requirement", f"S{uuid.uuid4().hex[:6]}")
        matrix.world.link((REQ, stakeholder), (REQ, matrix.b2), matrix.derives)
        project_level = matrix.requirement("Project Requirement", f"P{uuid.uuid4().hex[:6]}")
        matrix.world.link((REQ, project_level), (REQ, stakeholder), matrix.derives)
    many = statements()
    # Looking for records with no link takes up to three rounds of reads, and fewer once every record is settled.
    assert many <= few, (few, many)
