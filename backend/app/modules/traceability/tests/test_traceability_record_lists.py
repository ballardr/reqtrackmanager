"""Tests for what traceability matrices add to record lists (`modules.traceability.record_lists`,
`services.record_extensions`): the link columns in exports, the requirements report and the extensions endpoint, with
their access rule and their effect on import, and the **Orphans only** filter on lists, exports and the requirements
list. None of it needs traceability rules."""

from __future__ import annotations

import csv
import io
import uuid

from sqlalchemy import event

from app.database import SessionLocal, engine
from app.modules.traceability.tests.test_traceability_rules import Scenario, _member
from app.services import relationships
from tests.conftest import auth_headers
from tests.link_world import ACTION, REQ

PARTS = "/api/v1/orgs/{org}/modules/traceability/subcomponents/{key}"
DERIVES, SOURCE = "links_derives_from", "links_is_the_source_of"


def _part(scenario: Scenario, key: str, enabled: bool) -> None:
    resp = scenario.client.put(
        PARTS.format(org=scenario.world.org["id"], key=key), json={"enabled": enabled},
        headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == 200, resp.text


def _derives_from(scenario: Scenario) -> uuid.UUID:
    return uuid.UUID(scenario.world.link_types_by_name()["Derives from"]["id"])


def _pair(scenario: Scenario) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """`(child, parent, lonely)`: the child derives from the parent; the lonely requirement has no link."""
    parent = scenario.requirement("Business Requirement", "Parent need")
    child = scenario.requirement("Project Requirement", "Child need")
    lonely = scenario.requirement("Project Requirement", "Lonely need")
    scenario.world.link((REQ, child), (REQ, parent), _derives_from(scenario))
    return child, parent, lonely


def _codes(scenario: Scenario, project: dict | None = None) -> dict[str, str]:
    project = project or scenario.project
    rows = scenario.client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(scenario.world.token))
    assert rows.status_code == 200, rows.text
    return {r["id"]: r["unique_code"] for r in rows.json()}


def _export(scenario: Scenario, record_type="requirement", params="", token=None, project=None) -> list[dict[str, str]]:
    project = project or scenario.project
    resp = scenario.client.get(
        f"/api/v1/projects/{project['id']}/records/{record_type}/export{params}",
        headers=auth_headers(token or scenario.world.token),
    )
    assert resp.status_code == 200, resp.text
    return list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))


# --- link columns ----------------------------------------------------------------------------------


def test_an_export_adds_a_column_for_each_link_direction_the_records_use(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Columns Org")
    child, parent, lonely = _pair(scenario)
    codes = _codes(scenario)

    rows = {r["code"]: r for r in _export(scenario)}

    assert rows[codes[str(child)]][DERIVES] == codes[str(parent)]
    assert rows[codes[str(parent)]][SOURCE] == codes[str(child)]
    assert rows[codes[str(lonely)]][DERIVES] == "" and rows[codes[str(lonely)]][SOURCE] == ""
    # Only the link types in use become columns, however many the organisation defines.
    assert sorted(k for k in rows[codes[str(child)]] if k.startswith("links_")) == [DERIVES, SOURCE]


def test_the_columns_follow_a_renamed_link_type(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Rename Org")
    child, _parent, _lonely = _pair(scenario)
    resp = client.patch(
        f"/api/v1/orgs/{scenario.world.org['id']}/link-types/{_derives_from(scenario)}",
        json={"forward_name": "Derived from", "reverse_name": "Source of"}, headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == 200, resp.text

    row = next(r for r in _export(scenario) if r["code"] == _codes(scenario)[str(child)])

    assert "links_derived_from" in row and DERIVES not in row


def test_no_columns_while_the_matrices_part_is_off_and_none_need_rules(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Part Org")
    _pair(scenario)
    _part(scenario, "traceability_rules", False)
    assert any(DERIVES in r for r in _export(scenario))
    _part(scenario, "traceability_matrices", False)
    assert not any(k.startswith("links_") for r in _export(scenario) for k in r)


def test_an_exported_file_with_link_columns_imports_without_writing_them(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Import Org")
    _pair(scenario)
    content = client.get(
        f"/api/v1/projects/{scenario.project['id']}/records/requirement/export", headers=auth_headers(scenario.world.token),
    ).content

    resp = client.post(
        f"/api/v1/projects/{scenario.project['id']}/records/requirement/import",
        files={"file": ("r.csv", content, "text/csv")}, headers=auth_headers(scenario.world.token),
    )

    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["ignored_columns"][DERIVES] == "Calculated or controlled elsewhere; not imported."
    assert (result["created"], result["updated"], result["failed"]) == (0, 0, 0)


def test_a_linked_record_the_viewer_cannot_open_is_counted_and_not_named(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Hidden Org")
    world = scenario.world
    programme = world.project("Programme")
    subsystem = world.project("Subsystem", parent=programme)
    upstream = scenario.requirement("Business Requirement", "Upstream", programme)
    local = scenario.requirement("Project Requirement", "Local", subsystem)
    world.link(
        (REQ, local), (REQ, upstream), _derives_from(scenario),
        source_project_id=uuid.UUID(subsystem["id"]), target_project_id=uuid.UUID(programme["id"]),
    )
    member = _member(client, world.token, world.org["id"], subsystem["id"], "stakeholder")
    upstream_code = _codes(scenario, programme)[str(upstream)]

    as_admin = _export(scenario, project=subsystem)[0]
    as_member = _export(scenario, token=member, project=subsystem)[0]

    assert upstream_code in as_admin[DERIVES]
    assert as_member[DERIVES] == "(1 not shown)"


def test_the_requirements_report_carries_the_link_columns(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Report Org")
    child, parent, _lonely = _pair(scenario)
    codes = _codes(scenario)
    url = f"/api/v1/projects/{scenario.project['id']}/reports"

    resp = client.post(url, json={"format": "csv"}, headers=auth_headers(scenario.world.token))
    assert resp.status_code == 200, resp.text
    rows = {r["ID"]: r for r in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))}

    assert rows[codes[str(child)]]["Derives from"] == codes[str(parent)]
    assert rows[codes[str(parent)]]["Is the source of"] == codes[str(child)]
    document = client.post(url, json={"format": "html"}, headers=auth_headers(scenario.world.token))
    assert document.status_code == 200, document.text
    assert f"Derives from: {codes[str(parent)]}" in document.text


def test_the_record_list_report_and_the_grid(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Record List Org")
    _pair(scenario)
    base = f"/api/v1/projects/{scenario.project['id']}"
    report = client.get(f"{base}/reports/record-list?record_type=requirement", headers=auth_headers(scenario.world.token))
    assert report.status_code == 200, report.text
    assert "Derives from" in report.json()["sections"][0]["columns"]
    grid = client.get(f"{base}/records/requirement/grid", headers=auth_headers(scenario.world.token))
    assert grid.status_code == 200, grid.text
    assert not [c for c in grid.json()["columns"] if c["key"].startswith("links_")]


# --- the extensions endpoint -----------------------------------------------------------------------


def test_the_extensions_of_a_list_name_its_filters_values_and_flags(client, admin_token):
    scenario = Scenario(client, admin_token, "Extensions Org")
    child, parent, lonely = _pair(scenario)
    url = f"/api/v1/projects/{scenario.project['id']}/records/requirement/extensions"

    resp = client.get(
        url, params={"record_id": [str(child), str(lonely), str(uuid.uuid4())]}, headers=auth_headers(scenario.world.token),
    )

    assert resp.status_code == 200, resp.text
    found = resp.json()
    assert [(f["key"], f["badge"]) for f in found["filters"]] == [("orphans", "Orphan")]
    assert [c["label"] for c in found["columns"]] == ["Derives from"]
    assert set(found["rows"]) == {str(child), str(lonely)}
    assert found["rows"][str(child)]["cells"][DERIVES]["references"][0]["record_id"] == str(parent)
    assert found["rows"][str(child)]["flags"] == [] and found["rows"][str(lonely)]["flags"] == ["orphans"]


# --- orphans ---------------------------------------------------------------------------------------


def _listed(scenario: Scenario, params: str, status=200):
    resp = scenario.client.get(
        f"/api/v1/projects/{scenario.project['id']}/requirements{params}", headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code == status, resp.text
    return resp


def test_the_orphan_filter_narrows_the_requirements_list_its_pages_and_its_export(client, admin_token):
    scenario = Scenario(client, admin_token, "Orphan Org")
    _child, _parent, lonely = _pair(scenario)

    assert [r["id"] for r in _listed(scenario, "?record_filter=orphans").json()] == [str(lonely)]
    page = _listed(scenario, "?record_filter=orphans&limit=1&offset=0")
    assert (page.headers["X-Total-Count"], page.headers["X-Total-Unfiltered-Count"]) == ("1", "3")
    assert [r["code"] for r in _export(scenario, params="?record_filter=orphans")] == [_codes(scenario)[str(lonely)]]


def test_a_link_to_an_archived_record_leaves_an_orphan_and_an_untyped_link_does_not(client, admin_token):
    scenario = Scenario(client, admin_token, "Orphan Archived Org")
    child, parent, lonely = _pair(scenario)
    action = scenario.world.action(scenario.project)
    scenario.world.link((ACTION, action), (REQ, lonely))
    resp = client.delete(f"/api/v1/projects/{scenario.project['id']}/requirements/{parent}", headers=auth_headers(scenario.world.token))
    assert resp.status_code in (200, 204), resp.text

    assert [r["id"] for r in _listed(scenario, "?record_filter=orphans").json()] == [str(child)]


def test_one_live_record_behind_many_archived_ones_is_no_orphan_and_few_links_are_read_to_find_out(client, admin_token):
    scenario = Scenario(client, admin_token, "Orphan Many Links Org")
    derives = _derives_from(scenario)
    source = scenario.requirement("Project Requirement", "Source")
    others = [scenario.requirement("Business Requirement", f"Need {n}") for n in range(6)]
    for other in others:
        scenario.world.link((REQ, source), (REQ, other), derives)
    for other in others[:-1]:
        scenario.client.delete(
            f"/api/v1/projects/{scenario.project['id']}/requirements/{other}", headers=auth_headers(scenario.world.token),
        )

    assert _listed(scenario, "?record_filter=orphans").json() == []
    with SessionLocal() as db:
        first = relationships.first_link_rows_by_record(db, REQ, [source, others[0]], first=2)
        every = relationships.link_rows_by_record(db, REQ, [source, others[0]])
        actions_only = relationships.first_link_rows_by_record(db, REQ, [source], first=2, other_types=(ACTION,))
    assert first[source] == every[source][:2] and first[others[0]] == every[others[0]]
    assert actions_only == {}


def test_other_record_lists_take_the_same_filter(client, admin_token):
    scenario = Scenario(client, admin_token, "Orphan Actions Org")
    child, _parent, _lonely = _pair(scenario)
    linked, free = scenario.world.action(scenario.project, "Linked"), scenario.world.action(scenario.project, "Free")
    scenario.world.link((ACTION, linked), (REQ, child))

    resp = client.get(
        f"/api/v1/projects/{scenario.project['id']}/actions?record_filter=orphans", headers=auth_headers(scenario.world.token),
    )

    assert resp.status_code == 200, resp.text
    assert [a["id"] for a in resp.json()] == [str(free)]


def test_a_filter_the_list_does_not_offer_is_refused(client, admin_token):
    scenario = Scenario(client, admin_token, "Orphan Refused Org")
    _pair(scenario)
    assert "does not offer" in _listed(scenario, "?record_filter=nonsense", 422).json()["detail"]
    _part(scenario, "traceability_matrices", False)
    _listed(scenario, "?record_filter=orphans", 422)
    resp = client.get(
        f"/api/v1/projects/{scenario.project['id']}/actions?record_filter=orphans", headers=auth_headers(scenario.world.token),
    )
    assert resp.status_code in (200, 422)
    export = client.get(
        f"/api/v1/projects/{scenario.project['id']}/records/requirement/export?record_filter=orphans",
        headers=auth_headers(scenario.world.token),
    )
    assert export.status_code == 422, export.text


def test_the_statements_of_an_export_do_not_grow_with_the_linked_records(client, admin_token):
    scenario = Scenario(client, admin_token, "Link Flat Org")
    target = scenario.requirement("Business Requirement", "Target")

    def add(count: int) -> None:
        for _ in range(count):
            source = scenario.requirement("Project Requirement", f"P{uuid.uuid4().hex[:6]}")
            scenario.world.link((REQ, source), (REQ, target), _derives_from(scenario))

    def statements() -> int:
        seen: list[str] = []
        listener = lambda conn, cursor, statement, *args: seen.append(statement)  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            _export(scenario, params="?record_filter=orphans")
            _export(scenario)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    add(3)
    statements()  # the first run primes anything the process caches
    few = statements()
    add(12)
    many = statements()
    assert few == many, (few, many)
