"""Tests for the Strategy type list and the records that carry a type: the organisation's list, a project's view of it
(rename, hide, add), a Strategy of each type, a change of type as a new version, the code prefix and counter of a type,
the retired Future State routes and names, and a bundle or CSV of the earlier Future State format."""

from __future__ import annotations

import csv
import io
import json
import zipfile

from app.modules.context_strategy.tests.test_context_strategy_api import (
    _create_project_future_state,
    _create_project_strategy,
    _org_base,
    _project_base,
    _setup,
)
from app.modules.context_strategy.tests.test_context_strategy_export_import import _export, _import
from tests.conftest import auth_headers, create_project


def _types(client, token, base: str) -> dict[str, dict]:
    """The Strategy types listed at `base` by name."""
    resp = client.get(base + "/strategy-types", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return {row["name"]: row for row in resp.json()}


def test_every_organisation_starts_with_the_strategy_and_future_state_types(client, admin_token):
    org, project, token = _setup(client, admin_token, "Types Default Co")
    org_types = _types(client, token, _org_base(org["id"]))
    assert set(org_types) == {"Strategy", "Future state"}
    assert org_types["Future state"]["code_prefix"] == "FUT" and org_types["Strategy"]["code_prefix"] is None
    assert set(_types(client, token, _project_base(project["id"]))) == {"Strategy", "Future state"}


def test_a_strategy_of_each_type_takes_its_types_code_prefix(client, admin_token):
    _, project, token = _setup(client, admin_token, "Types Codes Co")
    pid = project["id"]
    plain = _create_project_strategy(client, token, pid)
    future = _create_project_future_state(client, token, pid)
    second = _create_project_future_state(client, token, pid, title="Second")
    assert plain["unique_code"].startswith("STR-") and plain["strategy_type_name"] == "Strategy"
    assert future["unique_code"] == "FUT-001" and second["unique_code"] == "FUT-002"
    assert future["strategy_type_name"] == "Future state"


def test_an_objective_is_optional_for_every_type(client, admin_token):
    _, project, token = _setup(client, admin_token, "Types Objective Co")
    resp = client.post(_project_base(project["id"]) + "/strategies", json={"title": "No objective"}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    assert resp.json()["objective"] == ""


def test_changing_the_type_is_a_new_version_and_keeps_the_code(client, admin_token):
    _, project, token = _setup(client, admin_token, "Types Retype Co")
    pid = project["id"]
    future = _create_project_future_state(client, token, pid)
    plain_type = _types(client, token, _project_base(pid))["Strategy"]["id"]
    resp = client.put(
        f"{_project_base(pid)}/strategies/{future['id']}",
        json={"title": future["title"], "strategy_type_id": plain_type, "change_note": "Reclassified"}, headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["strategy_type_name"] == "Strategy" and body["version_number"] == 2
    assert body["unique_code"] == future["unique_code"]
    history = client.get(f"{_project_base(pid)}/strategies/{future['id']}/versions", headers=auth_headers(token)).json()
    assert [v["strategy_type_name"] for v in history] == ["Future state", "Strategy"]


def test_a_project_can_hide_a_type_and_add_one_of_its_own(client, admin_token):
    _, project, token = _setup(client, admin_token, "Types Project Co")
    pid = project["id"]
    base = _project_base(pid)
    listed = _types(client, token, base)
    assert client.delete(f"{base}/strategy-types/{listed['Future state']['id']}", headers=auth_headers(token)).status_code == 204
    assert set(_types(client, token, base)) == {"Strategy"}
    resp = client.post(base + "/strategy-types", json={"name": "Vision", "code_prefix": "VIS"}, headers=auth_headers(token))
    assert resp.status_code == 201, resp.text
    vision = _create_project_strategy(client, token, pid, strategy_type_id=resp.json()["id"])
    assert vision["unique_code"] == "VIS-001" and vision["strategy_type_name"] == "Vision"
    refused = client.post(
        base + "/strategies", json={"title": "Hidden", "strategy_type_id": listed["Future state"]["id"]}, headers=auth_headers(token),
    )
    assert refused.status_code in (400, 404, 422), refused.text


def test_a_prefix_cannot_be_another_record_types_prefix(client, admin_token):
    org, _, token = _setup(client, admin_token, "Types Prefix Co")
    resp = client.post(_org_base(org["id"]) + "/strategy-types", json={"name": "Clash", "code_prefix": "STR"}, headers=auth_headers(token))
    assert resp.status_code in (400, 409, 422), resp.text


def test_the_retired_future_state_routes_are_gone(client, admin_token):
    org, project, token = _setup(client, admin_token, "Types Retired Routes Co")
    headers = auth_headers(token)
    assert client.get(_project_base(project["id"]) + "/future-states", headers=headers).status_code == 404
    assert client.post(_project_base(project["id"]) + "/future-states", json={"title": "x"}, headers=headers).status_code == 404
    assert client.get(_org_base(org["id"]) + "/future-states", headers=headers).status_code == 404


def test_a_link_naming_the_retired_future_state_type_resolves_to_a_strategy(client, admin_token):
    org, project, token = _setup(client, admin_token, "Types Retired Name Co")
    pid = project["id"]
    future = _create_project_future_state(client, token, pid)
    other = _create_project_strategy(client, token, pid)
    link_types = client.get(f"/api/v1/orgs/{org['id']}/link-types", headers=auth_headers(token)).json()
    resp = client.post(
        f"/api/v1/projects/{pid}/artefacts/future_state/{future['id']}/links",
        json={"link_type_id": link_types[0]["id"], "other_type": "future_state", "other_id": other["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["other"]["type"] == "strategy" and resp.json()["other"]["id"] == other["id"]


def _legacy_bundle(bundle: bytes) -> bytes:
    """`bundle` rewritten as a bundle of the earlier format: each Strategy of the type Future state moves to a
    `future_states` section with that record type's own field names, and the type lists are absent."""
    source = zipfile.ZipFile(io.BytesIO(bundle))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "project.json":
                doc = json.loads(data)
                future = [e for e in doc["strategies"] if e.get("strategy_type") == "Future state"]
                doc["strategies"] = [e for e in doc["strategies"] if e.get("strategy_type") != "Future state"]
                dropped = ("objective", "priority", "time_horizon", "strategy_type")
                renamed = {"desired_future_state": "desired_state", "expected_outcomes": "outcomes", "measures_of_success": "success_measures"}
                doc["future_states"] = [
                    {renamed.get(key, key): value for key, value in entry.items() if key not in dropped}
                    for entry in future
                ]
                for key in ("strategy_types", "strategy_project_types", "strategy_hidden_org_types"):
                    doc.pop(key, None)
                data = json.dumps(doc).encode()
            target.writestr(item, data)
    return out.getvalue()


def test_a_project_bundle_of_the_earlier_future_state_format_imports_as_strategies_of_that_type(client, admin_token):
    org, project, token = _setup(client, admin_token, "Types Legacy Bundle Co")
    pid = project["id"]
    _create_project_strategy(client, token, pid)
    _create_project_future_state(client, token, pid, title="Certified platform")
    imported = _import(client, token, org["id"], _legacy_bundle(_export(client, token, pid)), "Legacy Bundle Copy")
    new_id = imported["project"]["id"]
    listing = client.get(_project_base(new_id) + "/strategies", headers=auth_headers(token)).json()
    by_title = {row["title"]: row for row in listing}
    future = by_title["Certified platform"]
    assert future["strategy_type_name"] == "Future state"
    assert future["target_date"] == "2027-06-30" and future["desired_future_state"].startswith("Dual-redundant")
    assert future["expected_outcomes"].startswith("Signed") and future["objective"] == ""


def test_a_csv_of_future_states_imports_as_strategies_of_that_type(client, admin_token):
    _, project, token = _setup(client, admin_token, "Types Csv Co")
    pid = project["id"]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["code", "title", "type", "target_date"])
    writer.writerow(["", "From a file", "Future state", "2029-01-31"])
    url = f"/api/v1/projects/{pid}/records/strategy/import?dry_run=false"
    resp = client.post(url, files={"file": ("future.csv", buffer.getvalue().encode(), "text/csv")}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["created"] == 1, resp.text
    listing = client.get(_project_base(pid) + "/strategies", headers=auth_headers(token)).json()
    assert [(r["title"], r["strategy_type_name"], r["unique_code"]) for r in listing] == [("From a file", "Future state", "FUT-001")]


def test_a_child_project_with_no_types_of_its_own_shows_its_parents_list(client, admin_token):
    org, _, token = _setup(client, admin_token, "Types Nested Co")
    parent = create_project(client, token, org["id"], "Parent", can_be_parent=True)
    base = _project_base(parent["id"])
    future_id = _types(client, token, base)["Future state"]["id"]
    assert client.delete(f"{base}/strategy-types/{future_id}", headers=auth_headers(token)).status_code == 204
    child = create_project(client, token, org["id"], "Child", parent_project_id=parent["id"])
    assert set(_types(client, token, _project_base(child["id"]))) == {"Strategy"}


def test_retired_names_resolve_in_link_type_restrictions_and_rule_targets(client):
    from app.modules.traceability import rule_tree
    from app.services.link_types import normalise_artefact_types

    assert normalise_artefact_types(["future_state", "strategy"], field_name="Source types") == ["strategy"]
    targets = rule_tree.parse_targets([{"artefact_type": "future_state"}], "requires", None)
    assert [(t.artefact_type, t.subtype) for t in targets] == [("strategy", "Future state")]


def test_a_layout_exported_before_the_merge_reads_future_states_as_strategies_of_that_type():
    """The retired name in a saved layout becomes the Strategy type filtered to Future states, with renamed fields, and validates."""
    from app.services.report_layout_bundle import retire_record_types
    from app.services.report_layout_tree import validate_tree

    tree = {
        "schema_version": 1, "family": "document",
        "nodes": [{
            "type": "each", "as": "fs", "source": {"record_type": "future_state", "sort": [{"field": "outcomes"}]},
            "children": [{"type": "text", "text": "{{fs.title}}: {{fs.desired_state}}"}],
        }],
    }
    rewritten = retire_record_types(tree)
    block = rewritten["nodes"][0]
    assert block["source"]["record_type"] == "strategy"
    assert block["source"]["where"] == [{"field": "strategy_type", "op": "eq", "value": "Future state"}]
    assert block["source"]["sort"] == [{"field": "expected_outcomes"}]
    assert block["children"][0]["text"] == "{{fs.title}}: {{fs.desired_future_state}}"
    assert not validate_tree(rewritten, family="document").errors
