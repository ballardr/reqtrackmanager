"""
Tests for toolset filtering (`toolsets.py` and its wiring in `server.py`): parsing and validating a selection, which
tools a selection shows, a hidden tool refusing a call, modules that are off for the default scope, and two concurrent
sessions with different selections on one server.

The server is exercised over its real streamable HTTP application in-process (`httpx.ASGITransport`), so headers and
the `?toolsets=` option reach the middleware as they do from a client. No backend is needed: module tools are
registered from a fake manifest and the module-state read is replaced.
"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager

import httpx
import pytest

import server as srv
import toolset_filter
import toolsets
from toolsets import (
    CORE_TOOLSETS,
    GENERIC_TOOLS,
    HAND_WRITTEN_KEPT_TYPED,
    HAND_WRITTEN_TOOLSETS,
    PRESET_TOOL_CAP,
    PRESETS,
    UnknownToolsetError,
    check_cap,
    is_visible,
    resolve_selection,
)

ORGANIZATION = "11111111-1111-1111-1111-111111111111"
PROJECT = "22222222-2222-2222-2222-222222222222"
_HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _entry(name: str, toolset: str, method: str = "GET") -> dict:
    return {
        "name": name, "description": f"{name}.", "method": method, "path_template": "/api/v1/projects/{project_id}/x",
        "mutates": method != "GET", "toolset": toolset,
        "params": [{"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "p"}],
    }


@pytest.fixture(autouse=True)
def _module_tools():
    """Registers one tool for each of two fake modules, and leaves no module tool behind."""
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    specs = srv._parse_module_tool_manifest([_entry("alpha_list_things", "alpha"), _entry("beta_list_things", "beta")])
    srv._apply_module_tool_manifest(specs)
    srv._module_tools_last_refresh = time.monotonic()  # fresh: a list call does not try to reach a backend
    yield
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._module_tools_last_refresh = float("-inf")


# --- Parsing and validation ----------------------------------------------------------------------------------------


def test_nothing_requested_means_every_toolset():
    assert resolve_selection(None, {"alpha"}) is None
    assert resolve_selection("", {"alpha"}) is None
    assert resolve_selection(" , ", {"alpha"}) is None
    assert resolve_selection("all", {"alpha"}) is None
    assert resolve_selection("reports, ALL", {"alpha"}) is None


def test_names_are_trimmed_and_case_insensitive():
    assert resolve_selection(" Reports , alpha", {"alpha"}) == frozenset({"reports", "alpha"})


def test_an_unknown_name_is_an_error_that_lists_the_toolsets():
    with pytest.raises(UnknownToolsetError) as caught:
        resolve_selection("reports,bogus", {"alpha"})
    message = str(caught.value)
    assert "'bogus'" in message and "alpha" in message and "requirements" in message and "all" in message


def test_a_name_that_is_not_a_valid_key_is_an_error_even_before_modules_are_known():
    with pytest.raises(UnknownToolsetError):
        resolve_selection("../etc", None)


def test_too_many_names_and_a_long_name_are_bounded():
    with pytest.raises(UnknownToolsetError):
        resolve_selection(",".join(f"t{n}" for n in range(toolsets.MAX_SELECTED_TOOLSETS + 1)), None)
    with pytest.raises(UnknownToolsetError) as caught:
        resolve_selection("x" * 5000, None)
    assert len(str(caught.value)) < 400


def test_a_non_core_name_is_accepted_until_the_modules_are_known():
    assert resolve_selection("alpha", None) == frozenset({"alpha"})


def test_the_always_toolset_is_the_lookups_and_is_always_visible():
    assert [key for key, toolset in CORE_TOOLSETS.items() if toolset.always] == ["projects"]
    assert is_visible("projects", frozenset({"reports"}), None)
    assert is_visible("reports", frozenset({"reports"}), None)
    assert not is_visible("changes", frozenset({"reports"}), None)


def test_the_generic_record_tools_come_with_a_module_and_not_with_core_toolsets_alone():
    assert [key for key, toolset in CORE_TOOLSETS.items() if toolset.with_modules] == [
        "records", "record_parts", "module_settings", "module_reports",
    ]
    assert not is_visible("records", frozenset({"reports", "stages"}), None)
    assert is_visible("records", frozenset({"reports", "alpha"}), None)
    assert is_visible("records", None, None)
    assert is_visible("records", frozenset({"alpha"}), frozenset({"alpha"}))


def test_a_module_off_for_the_default_scope_is_hidden_even_when_selected():
    assert not is_visible("alpha", frozenset({"alpha"}), frozenset({"beta"}))
    assert not is_visible("alpha", None, frozenset({"beta"}))
    assert is_visible("alpha", None, None)
    assert is_visible("changes", None, frozenset())


def test_a_tool_without_a_toolset_is_listed_only_when_nothing_is_selected():
    assert is_visible(None, None, None)
    assert not is_visible(None, frozenset({"reports"}), None)


# --- Every tool has a toolset --------------------------------------------------------------------------------------


def test_every_tool_written_in_the_server_has_a_known_toolset():
    written = {tool.name for tool in asyncio.run(srv.mcp.list_tools())} - set(srv._registered_module_tools)
    assert written <= set(HAND_WRITTEN_TOOLSETS), sorted(written - set(HAND_WRITTEN_TOOLSETS))
    assert set(HAND_WRITTEN_TOOLSETS.values()) <= set(CORE_TOOLSETS)
    if srv.MCP_WRITES_ENABLED:
        assert set(HAND_WRITTEN_TOOLSETS) <= written, sorted(set(HAND_WRITTEN_TOOLSETS) - written)


def test_every_tool_written_in_the_server_is_a_generic_tool_or_kept_typed_with_a_reason():
    written = set(HAND_WRITTEN_TOOLSETS)
    kept = [name for names in HAND_WRITTEN_KEPT_TYPED.values() for name in names]
    assert len(kept) == len(set(kept)), "a tool is kept typed for two reasons"
    assert not set(kept) & GENERIC_TOOLS, "a generic tool is also kept typed"
    assert written == set(kept) | GENERIC_TOOLS, sorted(written ^ (set(kept) | GENERIC_TOOLS))
    assert all(reason.strip() for reason in HAND_WRITTEN_KEPT_TYPED)


def test_the_generic_family_tools_are_in_the_toolsets_that_come_with_a_module():
    for name in GENERIC_TOOLS - {"find_tools"}:
        assert CORE_TOOLSETS[HAND_WRITTEN_TOOLSETS[name]].with_modules, name
    assert HAND_WRITTEN_TOOLSETS["find_tools"] == "projects" and CORE_TOOLSETS["projects"].always


def test_every_core_toolset_holds_a_tool_written_in_the_server_or_declared_in_the_backend():
    # A toolset with no hand-written tool holds declared ones only (the backend's `test_mcp_core_tools` checks those).
    declared_only = {"actions"}
    assert set(HAND_WRITTEN_TOOLSETS.values()) | declared_only == set(CORE_TOOLSETS)
    assert not declared_only & set(HAND_WRITTEN_TOOLSETS.values())


def test_the_toolset_of_a_declared_tool_is_the_one_the_manifest_gave():
    assert srv._toolset_of("alpha_list_things") == "alpha"
    assert srv._toolset_of("list_stages") == "stages"
    assert srv._toolset_of("no_such_tool") is None


# --- Over HTTP -----------------------------------------------------------------------------------------------------


def _parse(response: httpx.Response) -> dict:
    text = response.text
    if "data:" in text:
        text = next(line[5:] for line in text.splitlines() if line.startswith("data:"))
    return json.loads(text)


class _Connection:
    """One MCP session over the in-process application, with its own headers and URL."""

    def __init__(self, client: httpx.AsyncClient, headers: dict, url: str) -> None:
        self.client, self.url = client, url
        self.headers = {**_HEADERS, "authorization": "Bearer test", **headers}
        self._next_id = 1

    async def open(self) -> _Connection:
        response = await self.client.post(self.url, headers=self.headers, json={
            "jsonrpc": "2.0", "id": self._request_id(), "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
        })
        self.headers["mcp-session-id"] = response.headers["mcp-session-id"]
        await self.client.post(self.url, headers=self.headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def _request_id(self) -> int:
        """A request id no other request of the session has used, so concurrent calls are told apart."""
        self._next_id += 1
        return self._next_id

    async def rpc(self, method: str, params: dict | None = None) -> dict:
        return _parse(await self.client.post(
            self.url, headers=self.headers,
            json={"jsonrpc": "2.0", "id": self._request_id(), "method": method, "params": params or {}},
        ))

    async def names(self) -> set[str]:
        return {tool["name"] for tool in (await self.rpc("tools/list"))["result"]["tools"]}


@asynccontextmanager
async def _serve(monkeypatch):
    """The in-process application behind an HTTP client; module state is read from the fake `enabled`."""

    async def enabled(scope: str, scope_id: str):
        return frozenset({"alpha"}) if scope_id == PROJECT else None

    monkeypatch.setattr(srv, "_fetch_enabled_modules", enabled)
    app = srv.mcp.http_app(transport="http")
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            yield http


async def _open(client: httpx.AsyncClient, headers: dict | None = None, url: str = "/mcp") -> _Connection:
    return await _Connection(client, headers or {}, url).open()


@pytest.mark.asyncio
async def test_no_selection_lists_every_tool(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client)).names()
        assert {"list_stages", "list_change_requests", "alpha_list_things", "beta_list_things", "list_projects"} <= names


@pytest.mark.asyncio
async def test_the_header_selects_toolsets_and_keeps_the_lookups(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-reqtrack-toolsets": "stages"})).names()
        assert names == {"list_organizations", "list_projects", "get_project", "find_tools", "list_stages"}


@pytest.mark.asyncio
async def test_the_query_option_selects_toolsets_and_a_module_by_its_key(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, url="/mcp?toolsets=beta,changes")).names()
        assert "beta_list_things" in names and "list_change_requests" in names and "list_projects" in names
        assert "alpha_list_things" not in names and "list_stages" not in names


@pytest.mark.asyncio
async def test_the_header_wins_over_the_query_option(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-reqtrack-toolsets": "stages"}, url="/mcp?toolsets=changes")).names()
        assert "list_stages" in names and "list_change_requests" not in names


@pytest.mark.asyncio
async def test_all_lists_every_tool(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-reqtrack-toolsets": "all"})).names()
        assert {"list_stages", "alpha_list_things", "beta_list_things"} <= names


@pytest.mark.asyncio
async def test_an_unknown_toolset_is_refused_with_the_available_names(monkeypatch):
    async with _serve(monkeypatch) as client:
        response = await (await _open(client, {"x-reqtrack-toolsets": "stages,bogus"})).rpc("tools/list")
        assert response["error"]["code"] == -32602
        assert "'bogus'" in response["error"]["message"] and "alpha" in response["error"]["message"]


# --- Presets and the tool cap --------------------------------------------------------------------------------------


def test_a_preset_selects_its_toolsets_and_adds_to_the_named_ones():
    assert resolve_selection(None, None, "governance") == frozenset(PRESETS["governance"].toolsets)
    assert resolve_selection("stages", None, " Governance ") == frozenset({"stages", *PRESETS["governance"].toolsets})
    assert resolve_selection(None, None, "") is None and resolve_selection(None, None, None) is None


def test_an_unknown_preset_is_refused_with_the_available_presets():
    with pytest.raises(UnknownToolsetError, match="Unknown preset 'bogus'.*compliance.*governance"):
        resolve_selection(None, None, "bogus")


def test_every_preset_names_core_toolsets_or_valid_module_keys_and_fits_the_cap_of_its_description():
    for preset in PRESETS.values():
        assert preset.description and preset.toolsets
        assert all(toolsets._KEY_PATTERN.fullmatch(name) for name in preset.toolsets), preset.key
    assert PRESET_TOOL_CAP == 128


def test_check_cap_names_the_cap_the_count_and_the_presets():
    assert check_cap(10, None) is None and check_cap(10, 10) is None
    message = check_cap(300, 128)
    assert "300" in message and "128" in message and "X-Reqtrack-Preset" in message and "governance" in message


@pytest.mark.asyncio
async def test_the_preset_header_and_option_select_its_toolsets(monkeypatch):
    async with _serve(monkeypatch) as client:
        from_header = await (await _open(client, {"x-reqtrack-preset": "reporting"})).names()
        assert "list_report_layouts" in from_header and "list_requirements" in from_header
        assert "list_stages" not in from_header and "list_projects" in from_header and "list_records" not in from_header
        from_option = await (await _open(client, url="/mcp?preset=reporting")).names()
        assert from_option == from_header


@pytest.mark.asyncio
async def test_selecting_a_module_adds_the_generic_record_tools(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-reqtrack-toolsets": "alpha"})).names()
        assert {"alpha_list_things", "list_record_types", "list_records", "list_projects"} <= names
        assert "list_stages" not in names


@pytest.mark.asyncio
async def test_an_unknown_preset_is_a_clear_error(monkeypatch):
    async with _serve(monkeypatch) as client:
        response = await (await _open(client, {"x-reqtrack-preset": "bogus"})).rpc("tools/list")
        assert response["error"]["code"] == -32602 and "Unknown preset" in response["error"]["message"]


@pytest.mark.asyncio
async def test_a_list_longer_than_the_declared_cap_is_refused_naming_the_cap(monkeypatch):
    async with _serve(monkeypatch) as client:
        response = await (await _open(client, {"x-reqtrack-tool-cap": "20"})).rpc("tools/list")
        assert response["error"]["code"] == -32602
        message = response["error"]["message"]
        assert "20" in message and "preset" in message
        by_option = await (await _open(client, url="/mcp?tool_cap=20")).rpc("tools/list")
        assert by_option["error"]["message"] == message


@pytest.mark.asyncio
async def test_a_selection_within_the_declared_cap_is_listed_and_a_malformed_cap_is_ignored(monkeypatch):
    async with _serve(monkeypatch) as client:
        within = await (await _open(client, {"x-reqtrack-toolsets": "stages", "x-reqtrack-tool-cap": "200"})).names()
        assert "list_stages" in within
        everything = await (await _open(client, {"x-reqtrack-tool-cap": "many"})).names()
        assert "list_stages" in everything and "list_change_requests" in everything


@pytest.mark.asyncio
async def test_a_hidden_tool_cannot_be_called(monkeypatch):
    async with _serve(monkeypatch) as client:
        reached: list[str] = []

        async def backend(method, path, **kwargs):
            reached.append(path)
            return httpx.Response(200, json=[])

        monkeypatch.setattr(srv, "_call_backend", backend)
        connection = await _open(client, {"x-reqtrack-toolsets": "changes"})
        refused = (await connection.rpc("tools/call", {"name": "list_stages", "arguments": {"project_id": PROJECT}}))["result"]
        assert refused["isError"] is True
        assert "not available" in refused["content"][0]["text"] and "changes" in refused["content"][0]["text"]
        assert reached == []
        shown = (await connection.rpc("tools/call", {"name": "list_change_requests", "arguments": {"project_id": PROJECT}}))["result"]
        assert not shown.get("isError") and reached


@pytest.mark.asyncio
async def test_a_module_off_for_the_default_project_is_omitted_without_a_selection(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-default-project-id": PROJECT})).names()
        assert "alpha_list_things" in names and "beta_list_things" not in names and "list_stages" in names


@pytest.mark.asyncio
async def test_an_unreadable_module_state_hides_nothing(monkeypatch):
    async with _serve(monkeypatch) as client:
        names = await (await _open(client, {"x-default-organization-id": ORGANIZATION})).names()
        assert {"alpha_list_things", "beta_list_things"} <= names


@pytest.mark.asyncio
async def test_two_concurrent_sessions_keep_their_own_selection(monkeypatch):
    async with _serve(monkeypatch) as client:
        first = await _open(client, {"x-reqtrack-toolsets": "stages"})
        second = await _open(client, {"x-reqtrack-toolsets": "changes"})
        plain = await _open(client)
        results = await asyncio.gather(*(c.names() for c in (first, second, plain, first, second)))
        assert results[0] == results[3] and results[1] == results[4]
        assert "list_stages" in results[0] and "list_change_requests" not in results[0]
        assert "list_change_requests" in results[1] and "list_stages" not in results[1]
        assert {"list_stages", "list_change_requests"} <= results[2]


@pytest.mark.asyncio
async def test_the_module_state_is_cached_per_caller(monkeypatch):
    async with _serve(monkeypatch) as client:
        reads: list[str] = []

        async def enabled(scope: str, scope_id: str):
            reads.append(scope_id)
            return frozenset({"alpha"})

        monkeypatch.setattr(srv, "_fetch_enabled_modules", enabled)
        toolsets_cache = next(m for m in srv.mcp.middleware if isinstance(m, toolset_filter.ToolsetMiddleware))._cache
        toolsets_cache._entries.clear()
        mine = await _open(client, {"x-default-project-id": PROJECT})
        await mine.names()
        await mine.names()
        assert reads == [PROJECT]
        other = await _open(client, {"x-default-project-id": PROJECT, "authorization": "Bearer someone-else"})
        await other.names()
        assert reads == [PROJECT, PROJECT]
