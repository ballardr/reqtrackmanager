"""
Module: tests.test_record_tools

Unit tests for the generic record tools (`list_record_types`, `describe_record_type`, `list_records`, `get_record`,
`create_record`, `update_record`, `transition_record`): the record-type manifest, resolving a record type's own tool,
mapping `record_id` and `fields` onto that tool's parameters, refusing a field or a move the type does not offer, and the
typed tools a record type retires being reachable only through the generic tools.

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
THING = "33333333-3333-3333-3333-333333333333"
_BASE = "/api/v1/projects/{project_id}/modules/fixture/things"


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _param(name: str, where: str, *, required: bool = False, kind: str = "string", **extra) -> dict:
    return {"name": name, "type": kind, "required": required, "in": where, "description": f"{name}.", **extra}


_PROJECT = _param("project_id", "path", required=True, kind="uuid")
_ID = _param("thing_id", "path", required=True, kind="uuid")


def _tool(name: str, method: str, path: str, params: list[dict], **extra) -> dict:
    return {
        "name": f"fixture_{name}", "description": f"{name}.", "method": method, "path_template": path,
        "mutates": method != "GET", "toolset": "fixture", "params": params, **extra,
    }


def _manifest(*, retire: bool = False) -> list[dict]:
    mark = {"listed": not retire}
    return [
        _tool("list_things", "GET", _BASE, [_PROJECT, _param("status", "query")], record_type="thing", record_operation="list", **mark),
        _tool("get_thing", "GET", f"{_BASE}/{{thing_id}}", [_PROJECT, _ID], record_type="thing", record_operation="get", **mark),
        _tool(
            "create_thing", "POST", _BASE,
            [_PROJECT, _param("title", "body", required=True), _param("detail", "body")],
            record_type="thing", record_operation="create", **mark,
        ),
        _tool(
            "update_thing", "PUT", f"{_BASE}/{{thing_id}}",
            [_PROJECT, _ID, _param("title", "body"), _param("detail", "body", nullable=True)],
            merge_path=f"{_BASE}/{{thing_id}}", merge_fields=["title", "detail"],
            record_type="thing", record_operation="update", **mark,
        ),
        _tool(
            "approve_thing", "POST", f"{_BASE}/{{thing_id}}/approve", [_PROJECT, _ID, _param("comment", "body")],
            record_type="thing", record_operation="move:approve", **mark,
        ),
    ]


_COMMENTS = [
    _tool("list_thing_comments", "GET", f"{_BASE}/{{thing_id}}/comments", [_PROJECT, _ID], record_type="thing", record_operation="list_comments"),
    _tool(
        "add_thing_comment", "POST", f"{_BASE}/{{thing_id}}/comments", [_PROJECT, _ID, _param("body", "body", required=True)],
        record_type="thing", record_operation="add_comment",
    ),
]

_RECORD_TYPES = [
    {
        "record_type": "thing", "module": "fixture", "label": "Thing", "summary": "A thing.", "id_param": "thing_id",
        "operations": {
            "list": "fixture_list_things", "get": "fixture_get_thing", "create": "fixture_create_thing",
            "update": "fixture_update_thing",
        },
        "moves": {"approve": "fixture_approve_thing"},
    },
]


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
    """Writes on, every module on, no module tool or record type left behind."""
    _reset()
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)

    async def all_enabled(scope: str, scope_id: str):
        return None

    monkeypatch.setattr(srv, "_fetch_enabled_modules", all_enabled)
    yield
    _reset()


def _load(*, retire: bool = False) -> None:
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest(_manifest(retire=retire)))
    srv._record_types.update({item.record_type: item for item in srv._parse_record_type_manifest(_RECORD_TYPES)})
    srv._module_tools_last_refresh = time.monotonic()


async def _call(name: str, **arguments):
    """Calls a tool and returns its payload (the JSON text of a tool result, parsed)."""
    tool = await srv.mcp.get_tool(name)
    result = await tool.fn(**arguments)
    return json.loads(result.content[0].text) if isinstance(result, ToolResult) else result


def test_the_record_type_manifest_parses_and_skips_a_malformed_entry():
    parsed = srv._parse_record_type_manifest([*_RECORD_TYPES, {"record_type": "broken"}])
    assert [item.record_type for item in parsed] == ["thing"]
    assert parsed[0].operations["get"] == "fixture_get_thing" and parsed[0].moves == {"approve": "fixture_approve_thing"}


@pytest.mark.asyncio
async def test_a_retired_typed_tool_is_not_listed_but_its_generic_call_works():
    _load(retire=True)
    names = {tool.name for tool in await srv.mcp.list_tools()}
    assert not {"fixture_list_things", "fixture_get_thing", "fixture_create_thing", "fixture_update_thing"} & names
    assert {"list_records", "get_record", "create_record", "update_record", "transition_record"} <= names
    assert "fixture" in (srv._module_toolsets() or set())  # the module's toolset is known although every tool is hidden
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response({"id": THING}))) as call:
        result = await _call("get_record", project_id=PROJECT, record_type="thing", record_id=THING)
    assert result == {"id": THING}
    assert call.call_args.args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}")


@pytest.mark.asyncio
async def test_an_unretired_typed_tool_stays_listed_beside_the_generic_ones():
    _load()
    names = {tool.name for tool in await srv.mcp.list_tools()}
    assert {"fixture_list_things", "list_records"} <= names


@pytest.mark.asyncio
async def test_list_record_types_names_each_type_with_its_operations_and_moves():
    _load()
    (entry,) = await _call("list_record_types", project_id=PROJECT)
    assert entry == {
        "record_type": "thing", "label": "Thing", "summary": "A thing.", "module": "fixture",
        "operations": ["list", "get", "create", "update"], "moves": ["approve"], "parts": [],
    }


@pytest.mark.asyncio
async def test_list_record_types_leaves_out_a_module_that_is_off_for_the_project(monkeypatch):
    _load()

    async def only_other(scope: str, scope_id: str):
        return frozenset({"other"})

    monkeypatch.setattr(srv, "_fetch_enabled_modules", only_other)
    assert await _call("list_record_types", project_id=PROJECT) == []


@pytest.mark.asyncio
async def test_describe_record_type_gives_fields_without_the_scope_and_identifier():
    _load()
    description = await _call("describe_record_type", record_type="thing")
    create = description["operations"]["create"]["fields"]
    assert sorted(create["properties"]) == ["detail", "title"] and create["required"] == ["title"]
    assert "project_id" not in description["operations"]["update"]["fields"]["properties"]
    assert "thing_id" not in description["operations"]["get"]["fields"]["properties"]
    assert description["operations"]["create"]["changes_data"] is True
    assert description["moves"]["approve"]["fields"]["properties"] == {"comment": {"type": "string", "description": "comment."}}


@pytest.mark.asyncio
async def test_a_record_type_that_is_not_reachable_names_the_types_that_are():
    _load()
    with pytest.raises(ValueError, match="'risk' is not reachable.*thing"):
        await _call("get_record", project_id=PROJECT, record_type="risk", record_id=THING)


@pytest.mark.asyncio
async def test_list_records_sends_the_filters_as_query_parameters_and_refuses_an_unknown_one():
    _load()
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response([{"id": THING}]))) as call:
        assert await _call("list_records", project_id=PROJECT, record_type="thing", filters={"status": "draft"}) == [{"id": THING}]
    assert call.call_args.kwargs["params"] == {"status": "draft"}
    with pytest.raises(ValueError, match="Unknown field.*'colour'.*accepts: status.*describe_record_type"):
        await _call("list_records", project_id=PROJECT, record_type="thing", filters={"colour": "red"})


@pytest.mark.asyncio
async def test_get_record_needs_a_record_id_that_is_a_uuid():
    _load()
    with pytest.raises(ValueError, match="record_id"):
        await _call("get_record", project_id=PROJECT, record_type="thing", record_id="not-a-uuid")


@pytest.mark.asyncio
async def test_create_record_sends_the_fields_as_the_typed_tools_body():
    _load(retire=True)
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response({"id": THING}))) as call:
        await _call("create_record", project_id=PROJECT, record_type="thing", fields={"title": "T", "detail": "D"})
    created = call.call_args_list[0]
    assert created.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things")
    assert created.kwargs["json"] == {"title": "T", "detail": "D"}


@pytest.mark.asyncio
async def test_create_record_refuses_a_field_the_type_does_not_take_and_a_missing_required_one():
    _load()
    with pytest.raises(ValueError, match="Unknown field.*'project_id'"):
        await _call("create_record", project_id=PROJECT, record_type="thing", fields={"title": "T", "project_id": PROJECT})
    with pytest.raises(ValueError, match="Missing required argument 'title'"):
        await _call("create_record", project_id=PROJECT, record_type="thing", fields={"detail": "D"})


@pytest.mark.asyncio
async def test_update_record_keeps_the_fields_it_is_not_given_and_clears_a_nullable_one_on_null():
    _load()
    current = {"title": "Old", "detail": "Keep"}
    with patch.object(srv, "_call_backend", new=AsyncMock(side_effect=[_Response(current), _Response({})])) as call:
        await _call("update_record", project_id=PROJECT, record_type="thing", record_id=THING, fields={"title": "New"})
    assert call.call_args_list[1].kwargs["json"] == {"title": "New", "detail": "Keep"}
    with patch.object(srv, "_call_backend", new=AsyncMock(side_effect=[_Response(current), _Response({})])) as call:
        await _call("update_record", project_id=PROJECT, record_type="thing", record_id=THING, fields={"detail": None})
    assert call.call_args_list[1].kwargs["json"] == {"title": "Old", "detail": None}


@pytest.mark.asyncio
async def test_transition_record_calls_the_move_route_and_refuses_an_unknown_move():
    _load(retire=True)
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response({"status": "approved"}))) as call:
        await _call(
            "transition_record", project_id=PROJECT, record_type="thing", record_id=THING, move="approve",
            fields={"comment": "Fine."},
        )
    assert call.call_args.args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/approve")
    assert call.call_args.kwargs["json"] == {"comment": "Fine."}
    with pytest.raises(ValueError, match="move 'ship'.*The moves are: approve"):
        await _call("transition_record", project_id=PROJECT, record_type="thing", record_id=THING, move="ship")


@pytest.mark.asyncio
async def test_a_move_with_no_fields_sends_an_empty_body_where_the_route_takes_one():
    _load()
    record = {"project_id": PROJECT, "record_type": "thing", "record_id": THING}
    for tool, extra, body in (("transition_record", {"move": "approve"}, {}), ("get_record", {}, None)):
        with patch.object(srv, "_call_backend", AsyncMock(return_value=_Response({"id": THING}))) as call:
            await _call(tool, **record, **extra)
        assert call.call_args.kwargs["json"] == body


@pytest.mark.asyncio
async def test_an_operation_the_type_does_not_offer_is_refused_with_the_ones_it_does():
    _load()
    srv._record_types["thing"] = srv._RecordTypeSpec(
        record_type="thing", module="fixture", label="Thing", summary="", id_param="thing_id",
        operations={"list": "fixture_list_things"}, moves={},
    )
    with pytest.raises(ValueError, match="does not offer operation 'create'.*The operations are: list"):
        await _call("create_record", project_id=PROJECT, record_type="thing", fields={"title": "T"})


@pytest.mark.asyncio
async def test_a_route_that_answers_not_found_says_the_module_may_be_off():
    _load()
    with patch.object(srv, "_call_backend", new=AsyncMock(side_effect=LookupError("Not found."))):
        with pytest.raises(LookupError, match="fixture module may not be enabled"):
            await _call("get_record", project_id=PROJECT, record_type="thing", record_id=THING)


def _load_with_own_comments() -> None:
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([*_manifest(), *_COMMENTS]))
    own_comments = {"list_comments": "fixture_list_thing_comments", "add_comment": "fixture_add_thing_comment"}
    types = [{**_RECORD_TYPES[0], "operations": {**_RECORD_TYPES[0]["operations"], **own_comments}}]
    srv._record_types.update({item.record_type: item for item in srv._parse_record_type_manifest(types)})


@pytest.mark.asyncio
async def test_comments_of_a_type_with_its_own_comment_tools_go_through_them():
    _load_with_own_comments()
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response([]))) as call:
        await _call("list_record_comments", project_id=PROJECT, record_type="thing", record_id=THING)
        await _call("add_record_comment", project_id=PROJECT, record_type="thing", record_id=THING, body="Hello")
    assert call.call_args_list[0].args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/comments")
    assert call.call_args_list[1].args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/modules/fixture/things/{THING}/comments")
    assert call.call_args_list[1].kwargs["json"] == {"body": "Hello"}


@pytest.mark.asyncio
async def test_comments_of_any_other_type_use_the_shared_comment_route():
    _load()
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_Response({}))) as call:
        await _call("list_record_comments", project_id=PROJECT, record_type="thing", record_id=THING)
        await _call("add_record_comment", project_id=PROJECT, record_type="requirement", record_id=THING, body="Hello")
    assert call.call_args_list[0].args[:2] == ("GET", f"/api/v1/projects/{PROJECT}/artefacts/thing/{THING}/comments")
    assert call.call_args_list[1].args[:2] == ("POST", f"/api/v1/projects/{PROJECT}/artefacts/requirement/{THING}/comments")
    assert call.call_args_list[1].kwargs["json"] == {"body": "Hello"}


@pytest.mark.asyncio
async def test_an_empty_comment_is_refused_before_a_request_is_made():
    _load()
    with patch.object(srv, "_call_backend", new=AsyncMock()) as call, pytest.raises(ValueError, match="body must not be empty"):
        await _call("add_record_comment", project_id=PROJECT, record_type="thing", record_id=THING, body="  ")
    call.assert_not_called()
