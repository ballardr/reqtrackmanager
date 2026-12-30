"""
Module: tests.test_family_tools

Unit tests for the generic family tools beside the record tools: reports (`list_reports`, `run_report`), record parts
(`list_record_parts` and the other four), settings (`list_settings`, `get_setting`, `update_setting`), vocabularies
(`list_vocabularies`, `list_vocabulary_entries` and the three entry tools) and `find_tools`.

Covers the family manifest, mapping the generic arguments onto the typed tool's parameters (scope, the parent record's
identifier, the part's, a setting's target, extra path values as fields), refusing what a member does not offer with what it
does, and the typed tools a family retires being reachable only through the generic tools.

No running backend is needed: the manifests are fed to the registration functions and `server._call_backend` is patched
where a proxied request is checked. Every test resets the module-level state it touches.
"""

from __future__ import annotations

import json
import time
from unittest.mock import AsyncMock, patch

import pytest
from fastmcp.tools import ToolResult

import server as srv

PROJECT = "22222222-2222-2222-2222-222222222222"
ORG = "44444444-4444-4444-4444-444444444444"
THING = "33333333-3333-3333-3333-333333333333"
PART = "55555555-5555-5555-5555-555555555555"
ENTRY = "66666666-6666-6666-6666-666666666666"
_BASE = "/api/v1/projects/{project_id}/modules/fixture"
_ORG_BASE = "/api/v1/orgs/{organization_id}/modules/fixture"


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _param(name: str, where: str, *, required: bool = False, kind: str = "string", **extra) -> dict:
    return {"name": name, "type": kind, "required": required, "in": where, "description": f"{name}.", **extra}


_PROJECT = _param("project_id", "path", required=True, kind="uuid")
_ORGANIZATION = _param("organization_id", "path", required=True, kind="uuid")
_THING = _param("thing_id", "path", required=True, kind="uuid")
_PART = _param("part_id", "path", required=True, kind="uuid")
_ENTRY = _param("kind_id", "path", required=True, kind="uuid")


def _tool(name: str, method: str, path: str, params: list[dict], **extra) -> dict:
    return {
        "name": f"fixture_{name}", "description": f"{name}.", "method": method, "path_template": path,
        "mutates": method != "GET", "toolset": "fixture", "params": params, **extra,
    }


def _manifest(*, retire: bool = False) -> list[dict]:
    mark = {"listed": not retire}
    return [
        _tool("list_parts", "GET", f"{_BASE}/things/{{thing_id}}/parts", [_PROJECT, _THING, _param("status", "query")], **mark),
        _tool(
            "add_part", "POST", f"{_BASE}/things/{{thing_id}}/parts",
            [_PROJECT, _THING, _param("name", "body", required=True)], **mark,
        ),
        _tool(
            "edit_part", "PUT", f"{_BASE}/things/{{thing_id}}/parts/{{part_id}}",
            [_PROJECT, _THING, _PART, _param("name", "body"), _param("note", "body", nullable=True)],
            merge_path=f"{_BASE}/things/{{thing_id}}/parts/{{part_id}}", merge_fields=["name", "note"], **mark,
        ),
        _tool("drop_part", "DELETE", f"{_BASE}/parts/{{part_id}}", [_PROJECT, _PART], **mark),
        _tool("get_policy", "GET", f"{_BASE}/policy", [_PROJECT], **mark),
        _tool(
            "set_policy", "PUT", f"{_BASE}/policy/{{kind}}",
            [_PROJECT, _param("kind", "path", required=True), _param("level", "body", required=True)], **mark,
        ),
        _tool(
            "get_profile", "GET", f"{_ORG_BASE}/profiles/{{profile_id}}/policy",
            [_ORGANIZATION, _param("profile_id", "path", required=True, kind="uuid")], **mark,
        ),
        _tool("list_kinds", "GET", f"{_ORG_BASE}/kinds", [_ORGANIZATION], **mark),
        _tool("get_kind", "GET", f"{_ORG_BASE}/kinds/{{kind_id}}", [_ORGANIZATION, _ENTRY], **mark),
        _tool("add_kind", "POST", f"{_ORG_BASE}/kinds", [_ORGANIZATION, _param("name", "body", required=True)], **mark),
        _tool(
            "rename_kind", "PATCH", f"{_ORG_BASE}/kinds/{{kind_id}}",
            [_ORGANIZATION, _ENTRY, _param("name", "body", required=True)], **mark,
        ),
        _tool("drop_kind", "DELETE", f"{_ORG_BASE}/kinds/{{kind_id}}", [_ORGANIZATION, _ENTRY], **mark),
        _tool("get_register_report", "GET", f"{_BASE}/reports/register", [_PROJECT, _param("year", "query", kind="integer")], **mark),
        _tool("list_slots", "GET", f"{_BASE}/slots", [_PROJECT], **mark),
        _tool(
            "set_slot", "POST", f"{_BASE}/slots",
            [_PROJECT, _param("slot", "body", required=True), _param("days", "body", required=True, kind="integer")], **mark,
        ),
        _tool(
            "drop_slot", "DELETE", f"{_BASE}/slots/{{slot}}",
            [_PROJECT, _param("slot", "path", required=True), _param("move_to", "query")], **mark,
        ),
    ]


_FAMILIES = {
    "parts": [{
        "record_type": "thing", "part": "item", "module": "fixture", "label": "Item", "summary": "An item of a thing.",
        "parent_param": "thing_id", "id_param": "part_id",
        "operations": {
            "list": "fixture_list_parts", "create": "fixture_add_part", "update": "fixture_edit_part",
            "delete": "fixture_drop_part",
        },
    }],
    "settings": [
        {
            "setting": "fixture.policy", "module": "fixture", "label": "Policy", "summary": "The policy.", "scope": "project",
            "id_param": "", "operations": {"get": "fixture_get_policy", "update": "fixture_set_policy"},
        },
        {
            "setting": "fixture.profile_policy", "module": "fixture", "label": "Profile policy", "summary": "Per profile.",
            "scope": "organization", "id_param": "profile_id", "operations": {"get": "fixture_get_profile"},
        },
    ],
    "vocabularies": [{
        "vocabulary": "fixture.kinds", "module": "fixture", "label": "Kinds", "summary": "The kinds.", "scope": "organization",
        "owner_param": "", "id_param": "kind_id",
        "operations": {"list": "fixture_list_kinds", "get": "fixture_get_kind", "create": "fixture_add_kind", "delete": "fixture_drop_kind"},
        "changes": {"rename": "fixture_rename_kind"},
    }, {
        "vocabulary": "fixture.slots", "module": "fixture", "label": "Slots", "summary": "Rows keyed by a name.", "scope": "project",
        "owner_param": "", "id_param": "slot",
        "operations": {"list": "fixture_list_slots", "create": "fixture_set_slot", "delete": "fixture_drop_slot"},
        "changes": {},
    }],
    "reports": [{
        "report": "fixture.register", "module": "fixture", "title": "Register", "description": "The register.",
        "tool": "fixture_get_register_report", "params": [],
    }],
}


def _reset() -> None:
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._hidden_module_tools.clear()
    srv._record_types.clear()
    srv._apply_family_manifest([])
    srv._module_tools_last_refresh = float("-inf")


@pytest.fixture(autouse=True)
def _state(monkeypatch):
    """Writes on, every module on, no module tool or family left behind."""
    _reset()
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)

    async def all_enabled(scope: str, scope_id: str):
        return None

    monkeypatch.setattr(srv, "_fetch_enabled_modules", all_enabled)
    yield
    _reset()


def _load(*, retire: bool = False) -> None:
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest(_manifest(retire=retire)))
    srv._apply_family_manifest(srv._parse_family_manifest(_FAMILIES))
    srv._module_tools_last_refresh = time.monotonic()


async def _call(name: str, **arguments):
    """Calls a tool and returns its payload (the JSON text of a tool result, parsed)."""
    tool = await srv.mcp.get_tool(name)
    result = await tool.fn(**arguments)
    return json.loads(result.content[0].text) if isinstance(result, ToolResult) else result


def _backend(payload=None):
    return patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response(payload if payload is not None else {"ok": True})))


def test_the_family_manifest_parses_each_kind_and_skips_a_malformed_entry():
    parsed = srv._parse_family_manifest({**_FAMILIES, "parts": [*_FAMILIES["parts"], {"record_type": "broken"}]})
    assert sorted(item.kind for item in parsed) == ["part", "report", "setting", "setting", "vocabulary", "vocabulary"]
    part = next(item for item in parsed if item.kind == "part")
    assert part.key == "thing.item" and part.parent_param == "thing_id" and part.id_param == "part_id"
    assert next(item for item in parsed if item.key == "fixture.kinds").changes == {"rename": "fixture_rename_kind"}
    assert next(item for item in parsed if item.kind == "report").operations == {"run": "fixture_get_register_report"}


@pytest.mark.asyncio
async def test_list_reports_gives_each_report_with_its_parameters_and_run_report_maps_them_to_the_route():
    _load()
    (entry,) = await _call("list_reports", project_id=PROJECT)
    assert entry["report"] == "fixture.register" and entry["title"] == "Register"
    assert entry["parameters"]["properties"]["year"]["type"] == "integer"
    with _backend({"key": "r"}) as call:
        assert await _call("run_report", project_id=PROJECT, report="fixture.register", parameters={"year": 2026}) == {"key": "r"}
    assert call.call_args.args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/reports/register")
    assert call.call_args.kwargs["params"] == {"year": 2026}


@pytest.mark.asyncio
async def test_a_report_that_does_not_exist_is_refused_with_the_keys_and_a_parameter_it_does_not_take_with_the_ones_it_does():
    _load()
    with pytest.raises(ValueError, match="fixture.register"):
        await _call("run_report", project_id=PROJECT, report="fixture.nope")
    with pytest.raises(ValueError, match="accepts: year"):
        await _call("run_report", project_id=PROJECT, report="fixture.register", parameters={"month": 1})


@pytest.mark.asyncio
async def test_a_report_of_a_module_that_is_off_is_not_listed(monkeypatch):
    _load()

    async def only_other(scope: str, scope_id: str):
        return frozenset({"other"})

    monkeypatch.setattr(srv, "_fetch_enabled_modules", only_other)
    assert await _call("list_reports", project_id=PROJECT) == []


@pytest.mark.asyncio
async def test_a_part_list_sends_the_parent_record_and_filters_and_a_part_call_without_the_record_is_refused():
    _load()
    with _backend([{"id": PART}]) as call:
        result = await _call(
            "list_record_parts", project_id=PROJECT, record_type="thing", part="item", record_id=THING, filters={"status": "open"},
        )
    assert result == [{"id": PART}]
    assert call.call_args.args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/parts")
    assert call.call_args.kwargs["params"] == {"status": "open"}
    with pytest.raises(ValueError, match="'record_id' is required"):
        await _call("list_record_parts", project_id=PROJECT, record_type="thing", part="item")


@pytest.mark.asyncio
async def test_a_part_is_added_edited_with_the_current_values_kept_and_removed_through_its_own_identifier():
    _load()
    with _backend({"id": PART}) as call:
        await _call("create_record_part", project_id=PROJECT, record_type="thing", part="item", record_id=THING, fields={"name": "A"})
    assert call.call_args.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/parts")
    assert call.call_args.kwargs["json"] == {"name": "A"}
    current = _Response({"name": "A", "note": "old"})
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=current)) as call:
        await _call(
            "update_record_part", project_id=PROJECT, record_type="thing", part="item", record_id=THING, part_id=PART,
            fields={"name": "B"},
        )
    assert call.call_args_list[-1].kwargs["json"] == {"name": "B", "note": "old"}
    with _backend({"success": True}) as call:
        await _call("delete_record_part", project_id=PROJECT, record_type="thing", part="item", part_id=PART)
    assert call.call_args.args[:2] == ("DELETE", f"/api/v1/projects/{PROJECT}/modules/fixture/parts/{PART}")


@pytest.mark.asyncio
@pytest.mark.parametrize("given", [{"part_id": PART}, {"fields": {"part_id": PART}}])
async def test_a_part_that_links_an_existing_record_takes_its_id_as_the_part_or_as_a_field(monkeypatch, given):
    _load()
    attach = _tool("attach_part", "POST", f"{_BASE}/things/{{thing_id}}/attached", [
        _PROJECT, _THING, _param("part_id", "body", required=True, kind="uuid"),
    ])
    monkeypatch.setitem(srv._hidden_module_tools, "fixture_add_part", srv._parse_module_tool_manifest([attach])[0])
    monkeypatch.delitem(srv._registered_module_tools, "fixture_add_part", raising=False)
    with _backend({"id": PART}) as call:
        await _call("create_record_part", project_id=PROJECT, record_type="thing", part="item", record_id=THING, **given)
    assert call.call_args.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/attached")
    assert call.call_args.kwargs["json"] == {"part_id": PART}


@pytest.mark.asyncio
async def test_a_part_that_does_not_exist_is_refused_with_the_parts_of_the_type_and_an_operation_it_lacks_with_the_ones_it_has():
    _load()
    with pytest.raises(ValueError, match="Its parts are: item"):
        await _call("list_record_parts", project_id=PROJECT, record_type="thing", part="nope", record_id=THING)
    with pytest.raises(ValueError, match="types that have parts are: thing"):
        await _call("list_record_parts", project_id=PROJECT, record_type="other", part="item")
    with pytest.raises(ValueError, match="does not offer operation 'get'.*create, delete, list, update"):
        await _call("get_record_part", project_id=PROJECT, record_type="thing", part="item", part_id=PART, record_id=THING)
    with pytest.raises(ValueError, match="Unknown field"):
        await _call(
            "create_record_part", project_id=PROJECT, record_type="thing", part="item", record_id=THING, fields={"colour": "x"},
        )
    with pytest.raises(ValueError, match="valid UUID|UUID"):
        await _call("delete_record_part", project_id=PROJECT, record_type="thing", part="item", part_id="not-a-uuid")


@pytest.mark.asyncio
async def test_a_type_with_only_parts_is_listed_and_described_with_no_operations():
    _load()
    (entry,) = await _call("list_record_types", project_id=PROJECT)
    assert entry["record_type"] == "thing" and entry["operations"] == []
    assert entry["parts"] == [{"part": "item", "summary": "An item of a thing.", "operations": ["create", "delete", "list", "update"]}]
    described = await _call("describe_record_type", record_type="thing")
    assert described["operations"] == {} and set(described["parts"]["item"]["operations"]) == {"list", "create", "update", "delete"}
    fields = described["parts"]["item"]["operations"]["update"]["fields"]
    assert set(fields["properties"]) == {"name", "note"}


@pytest.mark.asyncio
async def test_a_setting_is_read_and_changed_and_a_path_value_the_update_takes_is_a_field():
    _load()
    with _backend({"level": "x"}) as call:
        assert await _call("get_setting", project_id=PROJECT, setting="fixture.policy") == {"level": "x"}
    assert call.call_args.args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/policy")
    with _backend({"level": "must"}) as call:
        await _call("update_setting", project_id=PROJECT, setting="fixture.policy", fields={"kind": "risk", "level": "must"})
    assert call.call_args.args[:2] == ("PUT", f"/api/v1/projects/{PROJECT}/modules/fixture/policy/risk")
    assert call.call_args.kwargs["json"] == {"level": "must"}
    with pytest.raises(ValueError, match="Missing required argument 'kind'"):
        await _call("update_setting", project_id=PROJECT, setting="fixture.policy", fields={"level": "must"})


@pytest.mark.asyncio
async def test_a_setting_that_belongs_to_a_record_takes_it_as_the_target():
    _load()
    profile = "77777777-7777-7777-7777-777777777777"
    with _backend({"ok": True}) as call:
        await _call("get_setting", organization_id=ORG, setting="fixture.profile_policy", target=profile)
    assert call.call_args.args[:2] == ("GET", f"/api/v1/orgs/{ORG}/modules/fixture/profiles/{profile}/policy")
    with pytest.raises(ValueError, match="'target' is required"):
        await _call("get_setting", organization_id=ORG, setting="fixture.profile_policy")
    with pytest.raises(ValueError, match="does not offer operation 'update'"):
        await _call("update_setting", organization_id=ORG, setting="fixture.profile_policy", target=profile, fields={})


@pytest.mark.asyncio
async def test_list_settings_names_the_settings_and_with_a_key_gives_the_fields_of_each_operation():
    _load()
    entries = await _call("list_settings", project_id=PROJECT)
    assert [entry["setting"] for entry in entries] == ["fixture.policy", "fixture.profile_policy"]
    assert entries[1]["target"] == "profile_id" and entries[0]["target"] is None
    (one,) = await _call("list_settings", project_id=PROJECT, setting="fixture.policy")
    assert set(one["fields"]) == {"get", "update"}
    assert set(one["fields"]["update"]["fields"]["properties"]) == {"kind", "level"}


@pytest.mark.asyncio
async def test_a_vocabulary_lists_reads_adds_changes_and_deletes_its_entries():
    _load()
    with _backend([{"id": ENTRY}]) as call:
        await _call("list_vocabulary_entries", organization_id=ORG, vocabulary="fixture.kinds")
    assert call.call_args.args[:2] == ("GET", f"/api/v1/orgs/{ORG}/modules/fixture/kinds")
    with _backend({"id": ENTRY}) as call:
        await _call("list_vocabulary_entries", organization_id=ORG, vocabulary="fixture.kinds", entry_id=ENTRY)
    assert call.call_args.args[:2] == ("GET", f"/api/v1/orgs/{ORG}/modules/fixture/kinds/{ENTRY}")
    with _backend({"id": ENTRY}) as call:
        await _call("create_vocabulary_entry", organization_id=ORG, vocabulary="fixture.kinds", fields={"name": "New"})
    assert call.call_args.args[:2] == ("POST", f"/api/v1/orgs/{ORG}/modules/fixture/kinds")
    with _backend({"id": ENTRY}) as call:
        await _call(
            "update_vocabulary_entry", organization_id=ORG, vocabulary="fixture.kinds", entry_id=ENTRY, change="rename",
            fields={"name": "Renamed"},
        )
    assert call.call_args.args[:2] == ("PATCH", f"/api/v1/orgs/{ORG}/modules/fixture/kinds/{ENTRY}")
    with _backend({"success": True}) as call:
        await _call("delete_vocabulary_entry", organization_id=ORG, vocabulary="fixture.kinds", entry_id=ENTRY)
    assert call.call_args.args[:2] == ("DELETE", f"/api/v1/orgs/{ORG}/modules/fixture/kinds/{ENTRY}")


@pytest.mark.asyncio
async def test_a_vocabulary_keyed_by_a_name_takes_the_name_as_a_body_field_on_create_and_as_the_entry_on_delete():
    _load()
    with _backend({"slot": "risk"}) as call:
        await _call("create_vocabulary_entry", project_id=PROJECT, vocabulary="fixture.slots", fields={"slot": "risk", "days": 30})
    assert call.call_args.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/slots")
    assert call.call_args.kwargs["json"] == {"slot": "risk", "days": 30}
    with _backend({"success": True}) as call:
        await _call("delete_vocabulary_entry", project_id=PROJECT, vocabulary="fixture.slots", entry_id="risk")
    assert call.call_args.args[:2] == ("DELETE", f"/api/v1/projects/{PROJECT}/modules/fixture/slots/risk")
    (described,) = await _call("list_vocabularies", project_id=PROJECT, vocabulary="fixture.slots")
    create = described["fields"]["operations"]["create"]
    assert set(create["fields"]["properties"]) == {"slot", "days"} and create["identifiers"] == []
    assert described["fields"]["operations"]["delete"]["identifiers"] == ["entry_id"]


@pytest.mark.asyncio
async def test_a_vocabulary_delete_takes_the_fields_its_route_needs_and_describes_them():
    _load()
    with _backend({"success": True}) as call:
        await _call(
            "delete_vocabulary_entry", project_id=PROJECT, vocabulary="fixture.slots", entry_id="risk", fields={"move_to": "task"},
        )
    assert call.call_args.args[:2] == ("DELETE", f"/api/v1/projects/{PROJECT}/modules/fixture/slots/risk")
    assert call.call_args.kwargs["params"] == {"move_to": "task"}
    (described,) = await _call("list_vocabularies", project_id=PROJECT, vocabulary="fixture.slots")
    assert set(described["fields"]["operations"]["delete"]["fields"]["properties"]) == {"move_to"}
    with pytest.raises(ValueError, match="Unknown field"):
        await _call("delete_vocabulary_entry", project_id=PROJECT, vocabulary="fixture.slots", entry_id="risk", fields={"nope": 1})


@pytest.mark.asyncio
async def test_a_change_the_vocabulary_does_not_offer_is_refused_with_the_ones_it_does():
    _load()
    with pytest.raises(ValueError, match="does not offer change 'zap'. The changes are: rename"):
        await _call("update_vocabulary_entry", organization_id=ORG, vocabulary="fixture.kinds", entry_id=ENTRY, change="zap")
    with pytest.raises(ValueError, match="The keys are: fixture.kinds"):
        await _call("list_vocabularies", project_id=PROJECT, vocabulary="fixture.nope")


@pytest.mark.asyncio
async def test_list_vocabularies_gives_the_scope_the_operations_and_with_a_key_the_fields():
    _load()
    entries = await _call("list_vocabularies", project_id=PROJECT)
    entry = next(item for item in entries if item["vocabulary"] == "fixture.kinds")
    assert entry["scope"] == "organization" and entry["operations"] == ["create", "delete", "get", "list"]
    assert entry["changes"] == ["rename"] and "fields" not in entry
    (one,) = await _call("list_vocabularies", project_id=PROJECT, vocabulary="fixture.kinds")
    assert set(one["fields"]["operations"]["create"]["fields"]["properties"]) == {"name"}
    assert set(one["fields"]["changes"]) == {"rename"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool", "key"), [("list_vocabularies", "vocabulary"), ("list_settings", "setting")])
async def test_the_listing_tools_take_an_organisation_in_place_of_a_project(monkeypatch, tool, key):
    """An organisation vocabulary or setting is looked up with the same argument its other tools take."""
    asked: list[tuple[str, str]] = []

    async def only_other(scope: str, scope_id: str) -> frozenset[str]:
        asked.append((scope, scope_id))
        return frozenset({"other"})

    monkeypatch.setattr(srv, "_fetch_enabled_modules", only_other)
    _load()
    entries = await _call(tool, organization_id=ORG)
    assert asked == [("organization", ORG)]
    assert not [entry for entry in entries if entry[key].startswith("fixture.")]


@pytest.mark.asyncio
async def test_retired_typed_tools_are_unlisted_and_every_family_call_still_works():
    _load(retire=True)
    names = {tool.name for tool in await srv.mcp.list_tools()}
    assert not {name for name in names if name.startswith("fixture_")}
    assert {"run_report", "list_record_parts", "get_setting", "list_vocabulary_entries", "find_tools"} <= names
    with _backend({"level": "x"}) as call:
        await _call("get_setting", project_id=PROJECT, setting="fixture.policy")
    assert call.call_args.args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/policy")


@pytest.mark.asyncio
async def test_find_tools_returns_the_best_matches_with_their_schemas_and_validates_the_query():
    _load()
    found = await _call("find_tools", query="vocabulary entry")
    names = [item["name"] for item in found]
    assert names[0] in {"list_vocabulary_entries", "create_vocabulary_entry", "update_vocabulary_entry", "delete_vocabulary_entry"}
    assert all(item["input_schema"]["type"] == "object" for item in found)
    assert len(await _call("find_tools", query="vocabulary", limit=2)) == 2
    assert await _call("find_tools", query="zzzzqqqq") == []
    with pytest.raises(ValueError, match="at least one word"):
        await _call("find_tools", query=" a ")


@pytest.mark.asyncio
async def test_find_tools_also_finds_a_part_setting_vocabulary_or_report_and_names_the_tools_and_arguments_that_reach_it():
    _load()
    (part,) = (item for item in await _call("find_tools", query="item of a thing") if item.get("member") == "part")
    assert part["key"] == "thing.item" and part["arguments"] == {"record_type": "thing", "part": "item"}
    assert part["tools"] == ["create_record_part", "delete_record_part", "list_record_parts", "update_record_part"]
    setting = [item for item in await _call("find_tools", query="policy") if item.get("member") == "setting"]
    assert {item["key"] for item in setting} >= {"fixture.policy"} and setting[0]["arguments"] == {"setting": setting[0]["key"]}
    (report,) = (item for item in await _call("find_tools", query="register") if item.get("member") == "report")
    assert report["tools"] == ["run_report"] and report["arguments"] == {"report": "fixture.register"}


# --- Negative cases: the caller's own rights decide ---------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("create_record_part", {"project_id": PROJECT, "record_type": "thing", "part": "item", "record_id": THING, "fields": {"name": "A"}}),
        ("update_setting", {"project_id": PROJECT, "setting": "fixture.policy", "fields": {"kind": "risk", "level": "must"}}),
        ("delete_vocabulary_entry", {"organization_id": ORG, "vocabulary": "fixture.kinds", "entry_id": ENTRY}),
        ("run_report", {"project_id": PROJECT, "report": "fixture.register"}),
    ],
)
async def test_a_refusal_by_the_backend_reaches_the_caller_and_nothing_is_retried_or_widened(tool, arguments):
    _load()
    refused = AsyncMock(side_effect=PermissionError("You do not have permission."))
    with patch.object(srv, "_call_backend", new=refused):
        with pytest.raises(PermissionError, match="permission"):
            await _call(tool, **arguments)
    assert refused.await_count == 1


@pytest.mark.asyncio
async def test_a_family_call_changes_nothing_when_the_caller_is_refused_before_the_request():
    _load()
    with _backend() as call:
        with pytest.raises(ValueError):
            await _call("update_setting", project_id=PROJECT, setting="fixture.policy", fields={"level": "must"})
        with pytest.raises(ValueError):
            await _call("create_vocabulary_entry", organization_id=ORG, vocabulary="fixture.kinds", fields={"colour": "x"})
    call.assert_not_awaited()


def test_a_write_the_server_is_not_in_write_mode_for_is_not_registered(monkeypatch):
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", False)
    specs = srv._parse_module_tool_manifest(_manifest())
    srv._apply_module_tool_manifest(specs)
    assert "fixture_get_policy" in srv._registered_module_tools
    assert "fixture_set_policy" not in srv._registered_module_tools and "fixture_add_part" not in srv._registered_module_tools


@pytest.mark.asyncio
async def test_an_empty_list_is_answered_with_an_empty_array_text_and_not_null():
    _load()
    tool = await srv.mcp.get_tool("list_record_parts")
    with _backend([]):
        result = await tool.fn(project_id=PROJECT, record_type="thing", part="item", record_id=THING)
    assert isinstance(result, ToolResult) and result.content[0].text == "[]"
    found = await (await srv.mcp.get_tool("find_tools")).fn(query="zzzzqqqq")
    assert found.content[0].text == "[]"


@pytest.mark.asyncio
async def test_a_part_that_links_an_existing_record_takes_its_id_on_create_and_describes_the_identifiers():
    link = _tool("link_item", "POST", f"{_BASE}/things/{{thing_id}}/items/{{part_id}}", [_PROJECT, _THING, _PART])
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([*_manifest(), link]))
    families = {**_FAMILIES, "parts": [{**_FAMILIES["parts"][0], "part": "linked", "operations": {"create": "fixture_link_item"}}]}
    srv._apply_family_manifest(srv._parse_family_manifest(families))
    srv._module_tools_last_refresh = time.monotonic()
    with _backend({"linked": True}) as call:
        await _call(
            "create_record_part", project_id=PROJECT, record_type="thing", part="linked", record_id=THING, part_id=PART,
        )
    assert call.call_args.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/items/{PART}")
    with pytest.raises(ValueError, match="part_id"):
        await _call("create_record_part", project_id=PROJECT, record_type="thing", part="linked", record_id=THING)
    described = await _call("describe_record_type", record_type="thing")
    assert described["parts"]["linked"]["operations"]["create"]["identifiers"] == ["record_id", "part_id"]


@pytest.mark.asyncio
async def test_a_part_whose_create_takes_no_record_to_link_refuses_a_part_id():
    _load()
    with pytest.raises(ValueError, match="takes no 'part_id'"):
        await _call(
            "create_record_part", project_id=PROJECT, record_type="thing", part="item", record_id=THING, part_id=PART,
            fields={"name": "A"},
        )
