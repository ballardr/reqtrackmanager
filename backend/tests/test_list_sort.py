"""Tests for the one list sort (`services.list_sort`): a Sort by key and an Order that every record list's export,
grid and record-list report follow, the default of code ascending, the numeric reading of a code (`DEC-2` before
`DEC-10`), a key the list does not offer being ignored, and the two paged lists (requirements, change requests)
accepting the same four keys.

Each test builds its own organisation (`tests.link_world.World`), so none depends on state left by another test.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from app.database import SessionLocal
from app.models.project import Project
from app.modules.registry import RecordColumn, RecordFilters, RecordTableProvider, SortRequest, get_record_table_providers
from app.services.list_sort import (
    COMMON_KEYS,
    ListSort,
    canonical_key,
    code_order_columns,
    natural_key,
    order_records,
)
from app.services.record_tables import sorted_records
from tests.conftest import auth_headers
from tests.link_world import World


@pytest.fixture
def world(client, admin_token) -> World:
    return World(client, admin_token, "Sort Org", context_strategy=True)


class _Row:
    def __init__(self, id_: int, value) -> None:
        self.id, self.value = id_, value


def _ids(rows) -> list[int]:
    return [r.id for r in rows]


# --- the ordering rules --------------------------------------------------------------------------------------------


def test_text_orders_case_insensitively_and_digit_runs_by_value():
    texts = ["REQ-10", "req-2", "REQ-1", "Req-9"]
    assert sorted(texts, key=natural_key) == ["REQ-1", "req-2", "Req-9", "REQ-10"]
    assert sorted(["b", "A", "a1", "a"], key=natural_key) == ["A", "a", "a1", "b"]


def test_a_missing_value_sorts_last_ascending_and_first_descending():
    rows = [_Row(1, "b"), _Row(2, None), _Row(3, "a"), _Row(4, "")]
    assert _ids(order_records(rows, lambda r: r.value)) == [3, 1, 2, 4]
    assert _ids(order_records(rows, lambda r: r.value, descending=True)) == [2, 4, 1, 3]


def test_equal_values_keep_a_fixed_order_so_a_page_never_repeats_or_skips_a_row():
    rows = [_Row(5, "x"), _Row(3, "x"), _Row(4, "x"), _Row(1, "x")]
    assert _ids(order_records(rows, lambda r: r.value)) == [1, 3, 4, 5]
    # Descending reverses the values, not the ties: equal rows still read in their own order.
    assert _ids(order_records(rows, lambda r: r.value, descending=True)) == [1, 3, 4, 5]
    mixed = [_Row(1, "b"), _Row(2, "a"), _Row(3, "b"), _Row(4, "a")]
    assert _ids(order_records(mixed, lambda r: r.value, descending=True)) == [1, 3, 2, 4]
    # A tie order of the caller's own (a code) comes before the id.
    assert _ids(order_records(mixed, lambda r: "same", tie_of=lambda r: -r.id)) == [4, 3, 2, 1]


def test_numbers_and_instants_order_by_value_not_as_text():
    rows = [_Row(1, 10), _Row(2, 9), _Row(3, 100)]
    assert _ids(order_records(rows, lambda r: r.value)) == [2, 1, 3]
    early, late = datetime(2026, 1, 1, tzinfo=UTC).timestamp(), datetime(2026, 11, 1, tzinfo=UTC).timestamp()
    assert _ids(order_records([_Row(1, late), _Row(2, early)], lambda r: r.value)) == [2, 1]


def test_the_sort_parameters_are_read_leniently():
    assert ListSort.read("code", "desc") == ListSort(key="code", descending=True)
    assert ListSort.read("unique_code", "asc") == ListSort(key="code", descending=False)
    assert ListSort.read("created_at", "sideways") == ListSort(key="created", descending=False)
    assert ListSort.read(None, "desc") == ListSort(key=None, descending=True)
    assert ListSort.read("x" * 200, "asc").key is None
    assert canonical_key("updated_at") == "modified"


# --- the database order of a code ---------------------------------------------------------------------------------


def test_the_database_orders_a_code_by_prefix_then_number():
    from sqlalchemy import String as SaString
    from sqlalchemy import column as sa_column
    from sqlalchemy import select, values

    codes = ["DEC-10", "DEC-2", "ADR-3", "dec-1", "NOPE"]
    table = values(sa_column("code", SaString), name="t").data([(c,) for c in codes])
    db = SessionLocal()
    try:
        ordered = list(db.scalars(select(table.c.code).order_by(*code_order_columns(table.c.code))))
    finally:
        db.close()
    assert ordered == ["ADR-3", "dec-1", "DEC-2", "DEC-10", "NOPE"]


# --- the export, grid and report of a list follow the sort -------------------------------------------------------------


def _decision_codes(world: World, project: dict, **params) -> list[str]:
    resp = world.client.get(
        f"/api/v1/projects/{project['id']}/records/decision/export", params=params, headers=auth_headers(world.token),
    )
    assert resp.status_code == 200, resp.text
    return [row["code"] for row in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))]


def _decisions(world: World) -> dict:
    world.enable("decisions")
    project = world.project()
    for code in ("DEC-10", "DEC-2", "DEC-1"):
        world.decision(project, code)
    return project


def test_the_default_order_is_code_ascending_with_numbers_by_value(world):
    project = _decisions(world)
    assert _decision_codes(world, project) == ["DEC-1", "DEC-2", "DEC-10"]


def test_code_descending_reverses_it(world):
    project = _decisions(world)
    assert _decision_codes(world, project, sort="code", order="desc") == ["DEC-10", "DEC-2", "DEC-1"]


def test_title_sorts_by_the_titles_column_and_a_column_key_by_its_cell_text(world):
    project = _decisions(world)
    assert _decision_codes(world, project, sort="title", order="desc") == ["DEC-10", "DEC-2", "DEC-1"]
    assert _decision_codes(world, project, sort="status") == ["DEC-1", "DEC-2", "DEC-10"]  # one status: the code breaks ties by id order


def test_created_and_modified_follow_the_time_the_row_was_written(world):
    project = _decisions(world)
    db = SessionLocal()
    try:
        from app.modules.decisions.models import Decision

        rows = {d.unique_code: d for d in db.query(Decision).filter(Decision.project_id == project["id"])}
        rows["DEC-2"].created_at = datetime(2020, 1, 1, tzinfo=UTC)
        rows["DEC-10"].created_at = datetime(2021, 1, 1, tzinfo=UTC)
        rows["DEC-1"].created_at = datetime(2022, 1, 1, tzinfo=UTC)
        rows["DEC-1"].updated_at = datetime(2020, 6, 1, tzinfo=UTC)
        rows["DEC-2"].updated_at = datetime(2021, 6, 1, tzinfo=UTC)
        rows["DEC-10"].updated_at = datetime(2022, 6, 1, tzinfo=UTC)
        db.commit()
    finally:
        db.close()
    assert _decision_codes(world, project, sort="created") == ["DEC-2", "DEC-10", "DEC-1"]
    assert _decision_codes(world, project, sort="created", order="desc") == ["DEC-1", "DEC-10", "DEC-2"]
    assert _decision_codes(world, project, sort="modified") == ["DEC-1", "DEC-2", "DEC-10"]
    assert _decision_codes(world, project, sort="updated_at", order="desc") == ["DEC-10", "DEC-2", "DEC-1"]


def test_an_unknown_key_or_order_is_ignored_and_the_default_applies(world):
    project = _decisions(world)
    assert _decision_codes(world, project, sort="nonsense", order="desc") == ["DEC-1", "DEC-2", "DEC-10"]
    assert _decision_codes(world, project, sort="code", order="sideways") == ["DEC-1", "DEC-2", "DEC-10"]


def test_the_grid_lists_its_rows_in_the_requested_order(world):
    project = _decisions(world)
    resp = world.client.get(
        f"/api/v1/projects/{project['id']}/records/decision/grid", params={"sort": "code", "order": "desc"},
        headers=auth_headers(world.token),
    )
    assert resp.status_code == 200, resp.text
    assert [r["code"] for r in resp.json()["rows"]] == ["DEC-10", "DEC-2", "DEC-1"]


def test_the_record_list_report_follows_the_lists_sort(world):
    project = _decisions(world)
    resp = world.client.get(
        f"/api/v1/projects/{project['id']}/reports/record-list",
        params={"record_type": "decision", "format": "csv", "sort": "code", "order": "desc"}, headers=auth_headers(world.token),
    )
    assert resp.status_code == 200, resp.text
    codes = [row["code"] for row in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))]
    assert codes == ["DEC-10", "DEC-2", "DEC-1"]


# --- every registered type offers the four keys -----------------------------------------------------------------------


def test_every_record_type_offers_code_title_created_and_modified(world):
    """A provider's title column exists, and a type whose rows are not plain records gives its own times."""
    project = world.project()
    db = SessionLocal()
    try:
        row = db.get(Project, uuid.UUID(project["id"]))
        for artefact_type, provider in get_record_table_providers().items():
            keys = {c.key for c in provider.columns(db, row)}
            assert provider.title_column in keys, f"{artefact_type}: no column {provider.title_column!r} for the Title sort"
            missing = set(provider.sort_aliases.values()) - keys - SHARED_COLUMNS
            assert not missing, f"{artefact_type}: sort_aliases points at {sorted(missing)}, which are not columns"
    finally:
        db.close()


def test_every_record_model_with_a_code_has_the_times_the_created_and_modified_sorts_read():
    """Created and Modified read the record's own `created_at` and `updated_at`: every model that carries a human-readable
    `unique_code` has both, or its provider supplies the keys itself."""
    from app.database import Base

    # A requirement alias is shown inside its requirement's row, never as a list of its own.
    not_listed = {"RequirementAlias"}
    missing = []
    for mapper in Base.registry.mappers:
        columns = set(mapper.columns.keys())
        if mapper.class_.__name__ not in not_listed and "unique_code" in columns and {"created_at", "updated_at"} - columns:
            missing.append(mapper.class_.__name__)
    assert missing == [], f"no created_at/updated_at on: {missing}"


# --- every sort a list offers on screen reaches its export ----------------------------------------------------------


@dataclass(frozen=True)
class _Screen:
    """Where a type's list declares the keys it can be sorted by.

    Attributes:
        path: The page, relative to `frontend/src`.
        constant: The `*_SORT_KEYS` array, or `None` for a list built on `RecordListView`, whose keys are its shared
            columns and each column of the page that has a `sortValue`.
    """

    path: str
    constant: str | None = None


_PEOPLE = _Screen("modules/stakeholders/PeopleListView.tsx")
#: The lists each type is shown in.
SCREENS: dict[str, tuple[_Screen, ...]] = {
    "requirement": (_Screen("pages/RequirementsPage.tsx", "SORT_KEYS"),),
    "requirement_action": (_Screen("pages/ProjectActionsPage.tsx", "ACTION_SORT_KEYS"),),
    "change_request": (_Screen("pages/ChangeRequestsPage.tsx", "SORT_KEYS"),),
    "architecture_element": (_Screen("modules/architecture/architectureSort.ts", "ELEMENT_SORT_KEYS"),),
    "architecture_connection": (_Screen("modules/architecture/architectureSort.ts", "CONNECTION_SORT_KEYS"),),
    "architecture_diagram": (_Screen("modules/architecture/architectureSort.ts", "DIAGRAM_SORT_KEYS"),),
    "architecture_state_machine_diagram": (_Screen("modules/architecture/architectureSort.ts", "DIAGRAM_SORT_KEYS"),),
    "architecture_state": (_Screen("modules/architecture/architectureSort.ts", "STATE_SORT_KEYS"),),
    "compliance_evidence": (_Screen("modules/compliance/EvidencePanel.tsx", "EVIDENCE_SORT_KEYS"),),
    "decision": (_Screen("modules/decisions/ProjectDecisionsPage.tsx", "DECISION_SORT_KEYS"),),
    "engagement": (_Screen("modules/stakeholders/ProjectEngagementsPage.tsx"),),
    "enhancement_request": (_Screen("modules/product_feedback/requestListState.ts", "REQUEST_SORT_KEYS"),),
    "guiding_principle": (_Screen("modules/context_strategy/contextStrategySort.ts", "GUIDING_PRINCIPLE_SORT_KEYS"),),
    "open_question": (_Screen("modules/context_strategy/contextStrategySort.ts", "OPEN_QUESTION_SORT_KEYS"),),
    "pain_point": (_Screen("modules/context_strategy/contextStrategySort.ts", "PAIN_POINT_SORT_KEYS"),),
    "persona": (_Screen("modules/stakeholders/PersonaListView.tsx"), _PEOPLE),
    "risk": (_Screen("modules/risk_management/ProjectRisksPage.tsx", "RISK_SORT_KEYS"),),
    "stakeholder": (_Screen("modules/stakeholders/StakeholderListView.tsx"), _PEOPLE),
    "stakeholder_group": (_PEOPLE,),
    "stakeholder_need": (_Screen("modules/stakeholders/NeedListView.tsx"),),
    "strategy": (_Screen("modules/context_strategy/contextStrategySort.ts", "STRATEGY_SORT_KEYS"),),
    "traceability_exception": (_Screen("modules/traceability/ExceptionsTab.tsx", "SORT_KEYS"),),
    "workflow": (_Screen("modules/workflow_capture/workflowSort.ts", "WORKFLOW_SORT_KEYS"),),
    "workflow_step": (_Screen("modules/workflow_capture/WorkflowOutline.tsx", "STEP_SORT_KEYS"),),
}
#: The types whose export is offered beside no sortable list of their own, with what shows them instead.
NO_SORTED_LIST = {
    "compliance_requirement": "The clauses of a standard are shown as its document tree, in the order of the document.",
    "project_compliance_requirement": "The assessments of a standard are shown as its document tree.",
    "compliance_required_action_assessment": "Outstanding actions are grouped by standard and clause, in document order.",
    "research_finding": "Findings are cards inside their engagement.",
}
#: Columns the engine adds to every type that has the feature, so a provider's own columns do not list them.
SHARED_COLUMNS = {"external_refs", "placements", "review_date"}
_FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
needs_frontend_sources = pytest.mark.skipif(
    not _FRONTEND.is_dir(), reason="frontend sources are not available (backend-only image)"
)


def screen_keys(screen: _Screen) -> set[str]:
    """The sort keys a list declares, read from its source."""
    source = (_FRONTEND / screen.path).read_text(encoding="utf-8")
    if screen.constant is None:
        listed = (_FRONTEND / "modules/stakeholders/RecordListView.tsx").read_text(encoding="utf-8")
        block = re.search(r"const sortValues: .*?= \{(.*?)\n  \};", listed, re.S)
        assert block, "RecordListView no longer declares sortValues"
        # A page that does not pass the property has no such column: the key is in the list but nothing offers it.
        needs = {"type": "typeName=", "scope": "scopeLabels=", "status": "statusLabel=", "visibility": "onShowHidden="}
        shared = [k for k in re.findall(r"^    (\w+):", block.group(1), re.M) if needs.get(k, "") in source]
        own = [
            key for key, rest in re.findall(r'key: "([\w-]+)"(.*?)(?=key: "|\Z)', source, re.S) if "sortValue:" in rest
        ]
        assert own, f"{screen.path}: no column with a sortValue"
        return {*shared, *own, *COMMON_KEYS} - {"title"}
    found = re.search(rf"const {screen.constant} = \[(.*?)\] as const", source, re.S)
    assert found, f"{screen.path}: no {screen.constant}"
    named = re.findall(r'"([\w-]+)"', found.group(1))
    named += [
        value for name in re.findall(r"(?<![\w.])([A-Z_]+)(?=,)", found.group(1))
        for value in re.findall(rf'const {name} = "([\w-]+)"', source)
    ]
    return {canonical_key(k) or k for k in named} | {"created", "modified"}


def test_every_type_with_a_table_says_which_list_sorts_it():
    assert set(SCREENS) | set(NO_SORTED_LIST) == set(get_record_table_providers())


@needs_frontend_sources
@pytest.mark.parametrize("artefact_type", sorted(SCREENS))
def test_every_sort_a_list_offers_is_honoured_by_its_export(world, artefact_type):
    """A key the export does not know is ignored, so the file would come out in code order while the screen shows another:
    each key of the list's own sort is a column, an alias or a value the provider reads."""
    project = world.project()
    db = SessionLocal()
    try:
        provider = get_record_table_providers()[artefact_type]
        columns = {c.key for c in provider.columns(db, db.get(Project, uuid.UUID(project["id"])))} | SHARED_COLUMNS
    finally:
        db.close()
    offered = {*COMMON_KEYS, *columns, *provider.sort_keys, *provider.sort_lookups, *provider.sort_aliases}
    for screen in SCREENS[artefact_type]:
        missing = screen_keys(screen) - offered
        assert not missing, (
            f"{artefact_type}: {screen.path} sorts by {sorted(missing)}, which its export ignores. Add the key to the"
            " RecordTableProvider (sort_aliases, sort_keys or sort_lookups)."
        )


def _provider(**extra) -> RecordTableProvider:
    """A provider over `_Row`s with a text and a number column, for the reading rules alone."""
    return RecordTableProvider(
        label="Rows", columns=lambda db, project: [], list_records=lambda *_: [], find=lambda *_: None,
        code_of=lambda row: f"ROW-{row.id}", **extra,
    )


_NAME = RecordColumn("name", "Name", lambda _t, row: str(row.value), sensitivity="personal")
_WEIGHT = RecordColumn("weight", "Weight", lambda _t, row: "" if row.value is None else str(row.value), kind="number")


def _ordered(provider: RecordTableProvider, columns: list[RecordColumn], rows: list[_Row], key: str) -> list[int]:
    """The ids of `rows` as `sorted_records` orders them by `key`."""
    request = SortRequest(db=cast(Any, None), owner=None, records=rows, prepared=None, filters=RecordFilters())
    return _ids(sorted_records(provider, columns, ListSort(key=key), request))


def test_a_number_column_orders_by_value():
    rows = [_Row(1, 7.5), _Row(2, 7.25), _Row(3, None), _Row(4, 10)]
    assert _ordered(_provider(), [_WEIGHT], rows, "weight") == [2, 1, 4, 3]


def test_an_alias_orders_as_its_column_and_not_at_all_when_the_policy_withholds_it():
    rows = [_Row(1, "Zoe"), _Row(2, "Ada")]
    provider = _provider(sort_aliases={"who": "name"})
    assert _ordered(provider, [_NAME], rows, "who") == [2, 1]
    assert _ordered(provider, [], rows, "who") == [1, 2]


def test_a_lookup_runs_once_and_only_for_its_own_key():
    calls = []

    def values(request: SortRequest) -> dict[int, int]:
        calls.append(len(request.records))
        return {1: 5, 3: 2}

    rows = [_Row(1, "a"), _Row(2, "b"), _Row(3, "c")]
    provider = _provider(sort_lookups={"uses": values})
    assert _ordered(provider, [_NAME], rows, "name") == [1, 2, 3]
    assert calls == []
    assert _ordered(provider, [_NAME], rows, "uses") == [3, 1, 2]  # a record the lookup does not name sorts last
    assert calls == [3]


def test_priority_orders_low_medium_high_in_the_file_as_on_the_page(world):
    project = world.project()
    url = f"/api/v1/projects/{project['id']}/modules/context_strategy/open-questions"
    for question, priority in (("First", "medium"), ("Second", "high"), ("Third", "low")):
        resp = world.client.post(url, json={"question": question, "priority": priority}, headers=auth_headers(world.token))
        assert resp.status_code == 201, resp.text
    exported = world.client.get(
        f"/api/v1/projects/{project['id']}/records/open_question/export", params={"sort": "priority"}, headers=auth_headers(world.token),
    )
    assert exported.status_code == 200, exported.text
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert [r["question"] for r in rows] == ["Third", "First", "Second"]


# --- the paged lists ---------------------------------------------------------------------------------------------------


def _names(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [r["name"] for r in resp.json()]


def test_requirements_accept_the_four_keys_both_ways(world):
    project = world.project()
    for name in ("Charlie", "Alpha", "Bravo"):
        world.requirement(project, name)
    url = f"/api/v1/projects/{project['id']}/requirements"
    headers = auth_headers(world.token)
    assert _names(world.client.get(url, params={"sort": "title"}, headers=headers)) == ["Alpha", "Bravo", "Charlie"]
    assert _names(world.client.get(url, params={"sort": "title", "order": "desc"}, headers=headers)) == ["Charlie", "Bravo", "Alpha"]
    assert _names(world.client.get(url, params={"sort": "code"}, headers=headers)) == ["Charlie", "Alpha", "Bravo"]
    assert _names(world.client.get(url, params={"sort": "created", "order": "desc"}, headers=headers)) == ["Bravo", "Alpha", "Charlie"]
    assert _names(world.client.get(url, params={"sort": "modified", "order": "desc"}, headers=headers)) == ["Bravo", "Alpha", "Charlie"]
    assert world.client.get(url, params={"sort": "nonsense"}, headers=headers).status_code == 422


def test_a_requirement_edit_moves_it_to_the_top_of_a_modified_newest_first_list(world):
    project = world.project()
    ids = [world.requirement(project, name) for name in ("One", "Two", "Three")]
    headers = auth_headers(world.token)
    url = f"/api/v1/projects/{project['id']}/requirements"
    current = world.client.get(f"{url}/{ids[0]}", headers=headers).json()
    edited = world.client.put(
        f"{url}/{ids[0]}",
        json={
            "name": "One edited", "component_id": current["component_id"], "category_id": current["category_id"],
            "owner": current["owner"],
        },
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert _names(world.client.get(url, params={"sort": "modified", "order": "desc"}, headers=headers))[0] == "One edited"


def test_a_widened_scope_orders_every_projects_rows_together(world):
    parent = world.project("Parent")
    child = world.project("Child", parent=parent)
    world.requirement(parent, "Mango")
    world.requirement(child, "Apple")
    world.requirement(child, "Zebra")
    resp = world.client.get(
        f"/api/v1/projects/{parent['id']}/requirements", params={"sort": "title", "project_scope": "children"},
        headers=auth_headers(world.token),
    )
    assert _names(resp) == ["Apple", "Mango", "Zebra"]


def test_change_requests_accept_the_four_keys(world):
    project = world.project()
    headers = auth_headers(world.token)
    for name in ("Zebra change", "Alpha change", "Mid change"):
        created = world.client.post(
            f"/api/v1/projects/{project['id']}/change-requests",
            json={"kind": "new_requirement", "proposed_name": name, "reason": "because"}, headers=headers,
        )
        assert created.status_code == 201, created.text
    url = f"/api/v1/projects/{project['id']}/change-requests"

    def titles(**params) -> list[str]:
        resp = world.client.get(url, params=params, headers=headers)
        assert resp.status_code == 200, resp.text
        return [r["proposed_name"] for r in resp.json()]

    assert titles(sort="title") == ["Alpha change", "Mid change", "Zebra change"]
    assert titles(sort="code") == ["Zebra change", "Alpha change", "Mid change"]
    assert titles(sort="created", order="desc") == ["Mid change", "Alpha change", "Zebra change"]
    assert titles(sort="modified", order="desc") == ["Mid change", "Alpha change", "Zebra change"]
    assert world.client.get(url, params={"sort": "nonsense"}, headers=headers).status_code == 422
