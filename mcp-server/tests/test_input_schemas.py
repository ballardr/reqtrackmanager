"""
Module: tests.test_input_schemas

Guards the input schema every tool of this server presents to a client:
- each schema, hand-written tool and module-contributed tool alike, is valid under the JSON Schema 2020-12 meta-schema,
  because a client that validates tool definitions rejects the tool (or the whole list) otherwise;
- a module tool's schema names every parameter, closes the object (`additionalProperties: false`) and carries the
  backend's `enum`, `items` and `null` details;
- an argument a schema does not name is refused, not dropped.

No running backend is needed: the manifest is built from fixtures and `server._call_backend` is patched.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from jsonschema import Draft202012Validator

import server as srv

_PARAM_SHAPES = [
    {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
    {"name": "status", "type": "string", "required": False, "in": "body", "description": "A state.",
     "enum": ["draft", "active"]},
    {"name": "level", "type": "integer", "required": False, "in": "query", "description": "A level.", "enum": [1, 2]},
    {"name": "ids", "type": "array", "required": False, "in": "body", "description": "Ids.",
     "items": {"type": "string", "format": "uuid"}},
    {"name": "rows", "type": "array", "required": False, "in": "body", "description": "Rows.",
     "items": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["a", "b"]}}, "required": ["kind"]}},
    {"name": "due", "type": "date", "required": False, "in": "body", "description": "A date.", "nullable": True},
    {"name": "stamp", "type": "datetime", "required": False, "in": "query", "description": "A time."},
    {"name": "flag", "type": "boolean", "required": False, "in": "body", "description": "A flag."},
    {"name": "settings", "type": "object", "required": False, "in": "body", "description": "Settings.",
     "nullable": True},
    {"name": "weight", "type": "number", "required": False, "in": "body", "description": "A weight."},
]


@pytest.fixture(autouse=True)
def _reset_module_tool_state():
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    yield
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()


def _register_fixture_tool(monkeypatch) -> None:
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)
    entry = {
        "name": "fixture_shapes", "description": "Every parameter shape.", "method": "POST", "mutates": True,
        "path_template": "/api/v1/orgs/{organization_id}/modules/fixture/shapes", "params": _PARAM_SHAPES,
    }
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([entry]))


@pytest.mark.asyncio
async def test_module_tool_schema_is_valid_and_closed(monkeypatch):
    _register_fixture_tool(monkeypatch)
    tool = await srv.mcp.get_tool("fixture_shapes")
    Draft202012Validator.check_schema(tool.parameters)
    assert tool.parameters["additionalProperties"] is False
    assert set(tool.parameters["properties"]) == {p["name"] for p in _PARAM_SHAPES}
    assert tool.parameters["required"] == ["organization_id"]


@pytest.mark.asyncio
async def test_module_tool_schema_carries_enum_items_and_null(monkeypatch):
    _register_fixture_tool(monkeypatch)
    props = (await srv.mcp.get_tool("fixture_shapes")).parameters["properties"]
    assert props["status"]["enum"] == ["draft", "active"]
    assert props["level"]["enum"] == [1, 2]
    assert props["ids"]["items"] == {"type": "string", "format": "uuid"}
    assert props["rows"]["items"]["properties"]["kind"]["enum"] == ["a", "b"]
    assert props["due"]["anyOf"] == [{"type": "string", "format": "date"}, {"type": "null"}]
    validator = Draft202012Validator((await srv.mcp.get_tool("fixture_shapes")).parameters)
    assert validator.is_valid({"organization_id": "00000000-0000-0000-0000-000000000001", "status": "draft"})
    assert not validator.is_valid({"organization_id": "x", "status": "other"})
    assert not validator.is_valid({"organization_id": "x", "unknown": 1})


@pytest.mark.asyncio
async def test_module_tool_refuses_an_unknown_argument_without_calling_the_backend(monkeypatch):
    _register_fixture_tool(monkeypatch)
    tool = await srv.mcp.get_tool("fixture_shapes")
    with patch.object(srv, "_call_backend", new=AsyncMock()) as call:
        with pytest.raises(ValueError, match=r"Unknown argument\(s\) 'stauts'"):
            await tool.run({"organization_id": "00000000-0000-0000-0000-000000000001", "stauts": "draft"})
    call.assert_not_called()


@pytest.mark.asyncio
async def test_every_registered_tool_has_a_valid_closed_schema(monkeypatch):
    """The hand-written tools and the module tool fixture both pass the meta-schema and reject unnamed arguments."""
    _register_fixture_tool(monkeypatch)
    tools = await srv.mcp.list_tools()
    assert len(tools) > 90
    invalid = []
    open_schema = []
    for tool in tools:
        try:
            Draft202012Validator.check_schema(tool.parameters)
        except Exception as error:  # noqa: BLE001 - the failure message names the tool
            invalid.append(f"{tool.name}: {error}")
        if tool.parameters.get("additionalProperties") is not False:
            open_schema.append(tool.name)
    assert invalid == []
    assert open_schema == []
