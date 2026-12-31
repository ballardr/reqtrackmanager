"""
Module: tests.test_module_tools

Unit tests for the module-contributed MCP tools mechanism (server.py, "Module-contributed tools"): manifest parsing,
building and registering a `_DeclarativeModuleTool`, path/query/body parameter mapping (a path value is URL-encoded),
the `MCP_WRITES_ENABLED` gate on mutating tools, and the add/remove diff `_apply_module_tool_manifest` performs
across refreshes.

No running backend is needed: the manifest response is faked (`server.httpx.AsyncClient` is patched) and
`server._call_backend` is patched where a proxied request shape is checked.

Every test resets the module-level registration state (`_registered_module_tools`, `_module_tools_last_refresh`) and
deregisters the tools it added: the tool registry is process-global and shared with `test_server.py`, whose
`test_tools_are_discoverable` asserts an exact tool-name set."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

import server as srv


class _FakeResponse:
    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"status {self.status_code}")  # noqa: TRY002

    @property
    def is_error(self) -> bool:
        return self.status_code >= 400


def _manifest_entry(**overrides) -> dict:
    entry = {
        "name": "fixture_list_things",
        "description": "Lists fixture things.",
        "method": "GET",
        "path_template": "/api/v1/orgs/{organization_id}/modules/fixture/things",
        "mutates": False,
        "params": [
            {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "org id"},
        ],
    }
    entry.update(overrides)
    return entry


@pytest.fixture(autouse=True)
def _reset_module_tool_state():
    """Ensures every test starts from (and leaves behind) zero registered
    module tools and a forced-stale refresh clock, regardless of what a
    prior test in the same session registered."""
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._module_tools_last_refresh = float("-inf")
    yield
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._module_tools_last_refresh = float("-inf")


def _patched_manifest_response(entries):
    """Patches the HTTP client so the tool manifest returns `entries`, the record types none and the families none."""

    async def get(url, **_kwargs):
        if url.endswith(srv.MODULE_FAMILIES_MANIFEST_PATH):
            return _FakeResponse(200, {})
        if url.endswith(srv.MODULE_RECORD_TYPES_MANIFEST_PATH):
            return _FakeResponse(200, [])
        return _FakeResponse(200, entries)

    return patch.object(
        srv.httpx, "AsyncClient",
        return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=AsyncMock(get=AsyncMock(side_effect=get))),
            __aexit__=AsyncMock(return_value=False),
        ),
    )


def test_parse_module_tool_manifest_skips_malformed_entry():
    entries = [_manifest_entry(), {"name": "broken"}]  # missing required keys
    specs = srv._parse_module_tool_manifest(entries)
    assert [s.name for s in specs] == ["fixture_list_things"]


def test_parse_module_tool_manifest_maps_param_fields():
    specs = srv._parse_module_tool_manifest([_manifest_entry()])
    (spec,) = specs
    assert spec.mutates is False
    (param,) = spec.params
    assert param.name == "organization_id"
    assert param.location == "path"
    assert param.required is True


def test_input_schema_uses_only_json_schema_types():
    """A client that validates tool schemas refuses a property typed `uuid`; the aliases map to formatted strings."""
    params = tuple(
        srv._ModuleToolParam(name=n, type=t, required=False, description="d", location="body")
        for n, t in (("a", "uuid"), ("b", "string"), ("c", "date"), ("d", "datetime"), ("e", "array"), ("f", "mystery"))
    )
    props = srv._json_schema_for_params(params)["properties"]
    assert props["a"] == {"type": "string", "format": "uuid", "description": "d"}
    assert props["b"] == {"type": "string", "description": "d"}
    assert props["c"]["format"] == "date" and props["d"]["format"] == "date-time"
    assert props["e"]["type"] == "array"
    assert "type" not in props["f"]


@pytest.mark.asyncio
async def test_apply_manifest_registers_a_get_tool():
    specs = srv._parse_module_tool_manifest([_manifest_entry()])
    srv._apply_module_tool_manifest(specs)
    assert "fixture_list_things" in srv._registered_module_tools
    tools = await srv.mcp.list_tools()
    assert any(t.name == "fixture_list_things" for t in tools)


@pytest.mark.asyncio
async def test_apply_manifest_excludes_mutating_tool_when_writes_disabled(monkeypatch):
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", False)
    specs = srv._parse_module_tool_manifest([_manifest_entry(name="fixture_create_thing", method="POST", mutates=True)])
    srv._apply_module_tool_manifest(specs)
    assert "fixture_create_thing" not in srv._registered_module_tools
    tools = await srv.mcp.list_tools()
    assert not any(t.name == "fixture_create_thing" for t in tools)


@pytest.mark.asyncio
async def test_apply_manifest_includes_mutating_tool_when_writes_enabled(monkeypatch):
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)
    specs = srv._parse_module_tool_manifest([_manifest_entry(name="fixture_create_thing", method="POST", mutates=True)])
    srv._apply_module_tool_manifest(specs)
    assert "fixture_create_thing" in srv._registered_module_tools


def test_apply_manifest_removes_a_tool_no_longer_in_the_manifest():
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([_manifest_entry()]))
    assert "fixture_list_things" in srv._registered_module_tools
    srv._apply_module_tool_manifest([])
    assert "fixture_list_things" not in srv._registered_module_tools


@pytest.mark.asyncio
async def test_declarative_tool_url_encodes_path_params_and_maps_query_and_body(monkeypatch):
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)  # this tool mutates
    entry = _manifest_entry(
        name="fixture_create_thing", method="POST", mutates=True,
        params=[
            {"name": "organization_id", "type": "uuid", "required": True, "in": "path"},
            {"name": "search", "type": "string", "required": False, "in": "query"},
            {"name": "name", "type": "string", "required": True, "in": "body"},
        ],
        path_template="/api/v1/orgs/{organization_id}/modules/fixture/things",
    )
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([entry]))

    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_FakeResponse(201, {"id": "abc"}))) as mock_call:
        tool = srv._registered_module_tools
        assert "fixture_create_thing" in tool
        registered_tool = await srv.mcp.get_tool("fixture_create_thing")
        await registered_tool.run({"organization_id": "org/../evil", "search": "q", "name": "widget"})

    args, kwargs = mock_call.call_args
    assert args[0] == "POST"
    # Path-segment injection characters are URL-encoded, not passed through raw.
    assert args[1] == "/api/v1/orgs/org%2F..%2Fevil/modules/fixture/things"
    assert kwargs["params"] == {"search": "q"}
    assert kwargs["json"] == {"name": "widget"}


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [".", "..", ""])
async def test_a_path_value_that_is_a_dot_segment_is_refused_before_any_request(monkeypatch, value):
    """The HTTP client resolves `..`, so a text path value must never be able to address a different route."""
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)
    entry = _manifest_entry(
        name="fixture_delete_policy", method="DELETE", mutates=True,
        params=[
            {"name": "organization_id", "type": "uuid", "required": True, "in": "path"},
            {"name": "artefact_type", "type": "string", "required": True, "in": "path"},
        ],
        path_template="/api/v1/orgs/{organization_id}/modules/fixture/policies/{artefact_type}",
    )
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([entry]))
    tool = await srv.mcp.get_tool("fixture_delete_policy")
    with patch.object(srv, "_call_backend", new=AsyncMock()) as mock_call:
        with pytest.raises(ValueError, match="artefact_type"):
            await tool.run({"organization_id": "11111111-1111-1111-1111-111111111111", "artefact_type": value})
    mock_call.assert_not_called()


@pytest.mark.asyncio
async def test_record_code_tools_refuse_a_dot_segment_and_encode_the_rest():
    """A record code is text put in a path: `..` is refused, `?` and `#` stay inside the segment."""
    organization_id = "11111111-1111-1111-1111-111111111111"
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_FakeResponse(200, {}))) as mock_call:
        with pytest.raises(ValueError, match="qualified_code"):
            await srv.get_record_by_code("..", organization_id)
        mock_call.assert_not_called()
        await srv.get_record_by_code("REQ-001?x=1#y", organization_id)
    assert mock_call.call_args.args[1].endswith("/records/by-code/REQ-001%3Fx%3D1%23y")


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", [".", ".."])
async def test_login_information_of_a_dot_segment_slug_makes_no_request(slug):
    """The slug comes from an unauthenticated page address."""
    with patch.object(srv.httpx, "AsyncClient") as client:
        assert await srv._get_org_login_info(slug) is None
    client.assert_not_called()


@pytest.mark.asyncio
async def test_nullable_body_param_sends_an_explicit_null_and_others_drop_it(monkeypatch):
    """`null` clears a field or follows an ancestor: a nullable body parameter sends it, any other drops it."""
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)
    entry = _manifest_entry(
        name="fixture_set_policy", method="PUT", mutates=True,
        params=[
            {"name": "organization_id", "type": "uuid", "required": True, "in": "path"},
            {"name": "settings", "type": "object", "required": False, "in": "body", "nullable": True},
            {"name": "label", "type": "string", "required": False, "in": "body"},
        ],
        path_template="/api/v1/orgs/{organization_id}/modules/fixture/policy",
    )
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([entry]))
    tool = await srv.mcp.get_tool("fixture_set_policy")
    schema = tool.parameters["properties"]
    assert schema["settings"]["anyOf"] == [{"type": "object"}, {"type": "null"}]
    assert schema["label"]["type"] == "string"

    org = "00000000-0000-0000-0000-000000000001"
    with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_FakeResponse(200, {}))) as mock_call:
        await tool.run({"organization_id": org, "settings": None, "label": None})
        assert mock_call.call_args.kwargs["json"] == {"settings": None}
        await tool.run({"organization_id": org})
        assert mock_call.call_args.kwargs["json"] is None


@pytest.mark.asyncio
async def test_declarative_tool_raises_clean_error_on_missing_required_param():
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest([_manifest_entry()]))
    registered_tool = await srv.mcp.get_tool("fixture_list_things")
    with pytest.raises(ValueError, match="Missing required argument 'organization_id'"):
        await registered_tool.run({})


@pytest.mark.asyncio
async def test_apply_manifest_does_not_reregister_an_unchanged_tool():
    specs = srv._parse_module_tool_manifest([_manifest_entry()])
    srv._apply_module_tool_manifest(specs)
    registered_before = await srv.mcp.local_provider.get_tool("fixture_list_things")
    srv._apply_module_tool_manifest(specs)  # identical manifest again
    registered_after = await srv.mcp.local_provider.get_tool("fixture_list_things")
    assert registered_before is registered_after  # never replaced, so never even a duplicate-warning log


@pytest.mark.asyncio
async def test_maybe_refresh_module_tools_skips_when_no_auth_header(monkeypatch):
    monkeypatch.setattr(srv, "_forward_auth_header", lambda: (_ for _ in ()).throw(srv.AuthenticationRequiredError("no token")))
    await srv._maybe_refresh_module_tools()
    assert srv._registered_module_tools == {}
    assert srv._module_tools_last_refresh == float("-inf")


@pytest.mark.asyncio
async def test_maybe_refresh_module_tools_registers_tools_from_a_real_fetch(monkeypatch):
    monkeypatch.setattr(srv, "_forward_auth_header", lambda: {"Authorization": "Bearer faketoken"})
    with _patched_manifest_response([_manifest_entry()]):
        await srv._maybe_refresh_module_tools()
    assert "fixture_list_things" in srv._registered_module_tools
    assert srv._module_tools_last_refresh > 0.0


@pytest.mark.asyncio
async def test_maybe_refresh_module_tools_does_not_refetch_within_the_refresh_window(monkeypatch):
    monkeypatch.setattr(srv, "_forward_auth_header", lambda: {"Authorization": "Bearer faketoken"})
    with _patched_manifest_response([_manifest_entry()]) as patched:
        await srv._maybe_refresh_module_tools()
        await srv._maybe_refresh_module_tools()
        assert patched.call_count == 1
