"""
Module: tests.test_call_behaviour

Pins what a tool call reports and changes:
- a successful response with no body (a delete answers 204) is a success result, not a failure to parse JSON;
- an empty list or an absent value is a visible result (`[]`, `null`), never a response with no content;
- a module tool that merges sends the record's current values for every field the caller left out, the caller's
  values for the rest, and an explicit `null` for a nullable field the caller cleared;
- `update_requirement` clears a field only on an explicit `null`.

No running backend is needed: `httpx.AsyncClient` and `server._call_backend` are replaced. The write tool is called in
a subprocess that starts the server with `MCP_WRITES_ENABLED` set, as `test_alias_tools` does.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastmcp import Client

import server as srv

SERVER_DIR = Path(__file__).resolve().parent.parent
ORG = "00000000-0000-0000-0000-000000000001"
PROJECT = "11111111-1111-1111-1111-111111111111"
RECORD = "22222222-2222-2222-2222-222222222222"


@pytest.fixture(autouse=True)
def _reset_module_tool_state(monkeypatch):
    monkeypatch.setattr(srv, "MCP_WRITES_ENABLED", True)
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._module_tools_last_refresh = time.monotonic()  # no manifest refresh during a call
    yield
    for name in list(srv._registered_module_tools):
        srv.mcp.local_provider.remove_tool(name)
    srv._registered_module_tools.clear()
    srv._module_tools_last_refresh = float("-inf")


def _register(*entries: dict) -> None:
    srv._apply_module_tool_manifest(srv._parse_module_tool_manifest(list(entries)))


def _entry(name: str, method: str, **overrides) -> dict:
    entry = {
        "name": name, "description": "Fixture.", "method": method, "mutates": method != "GET",
        "path_template": "/api/v1/orgs/{organization_id}/modules/fixture/things/{thing_id}",
        "params": [
            {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "org"},
            {"name": "thing_id", "type": "uuid", "required": True, "in": "path", "description": "thing"},
        ],
    }
    entry.update(overrides)
    return entry


def _transport_returning(*responses: httpx.Response):
    """An `httpx.AsyncClient` replacement answering each request, in order, with the next response."""
    queue = list(responses)
    client = AsyncMock()
    client.request = AsyncMock(side_effect=lambda *a, **k: queue.pop(0))
    return patch.object(
        srv.httpx, "AsyncClient",
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=client), __aexit__=AsyncMock(return_value=False)),
    )


def _response(status: int, **kwargs) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", "http://backend"), **kwargs)


@pytest.mark.asyncio
async def test_a_response_without_a_body_is_a_success_result():
    with patch.object(srv, "_forward_auth_header", return_value={}), _transport_returning(_response(204)):
        response = await srv._call_backend("DELETE", "/api/v1/anything")
    assert response.json() == {"success": True}


@pytest.mark.asyncio
async def test_a_bodiless_download_is_left_alone():
    download = _response(200, headers={"content-disposition": 'attachment; filename="a.zip"'})
    with patch.object(srv, "_forward_auth_header", return_value={}), _transport_returning(download):
        response = await srv._call_backend("GET", "/api/v1/anything")
    assert response.content == b""


@pytest.mark.asyncio
async def test_a_module_delete_tool_reports_success_after_a_204():
    _register(_entry("fixture_delete_thing", "DELETE"))
    with patch.object(srv, "_forward_auth_header", return_value={}), _transport_returning(_response(204)):
        async with Client(srv.mcp) as client:
            result = await client.call_tool("fixture_delete_thing", {"organization_id": ORG, "thing_id": RECORD})
    assert json.loads(result.content[0].text) == {"success": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(("toolset", "names_the_module"), [("fixture", True), ("stages", False)])
async def test_a_not_found_answer_from_a_module_tool_names_the_module_but_a_core_tool_does_not(toolset, names_the_module):
    _register(_entry("fixture_get_thing", "GET", toolset=toolset))
    with patch.object(srv, "_forward_auth_header", return_value={}), _transport_returning(_response(404)):
        async with Client(srv.mcp) as client:
            result = await client.call_tool(
                "fixture_get_thing", {"organization_id": ORG, "thing_id": RECORD}, raise_on_error=False
            )
    text = result.content[0].text
    assert "does not exist, or you don't have access" in text
    assert ("may not be enabled for this project" in text) is names_the_module
    assert ("get_project_configuration" in text) is names_the_module


@pytest.mark.asyncio
async def test_an_empty_list_from_a_module_tool_is_visible():
    _register(_entry("fixture_list_things", "GET", path_template="/api/v1/orgs/{organization_id}/modules/fixture/things",
                     params=[{"name": "organization_id", "type": "uuid", "required": True, "in": "path"}]))
    with patch.object(srv, "_forward_auth_header", return_value={}), _transport_returning(_response(200, json=[])):
        async with Client(srv.mcp) as client:
            result = await client.call_tool("fixture_list_things", {"organization_id": ORG})
    assert [block.text for block in result.content] == ["[]"]


@pytest.mark.asyncio
async def test_an_empty_list_and_an_absent_value_from_a_hand_written_tool_are_visible():
    async with Client(srv.mcp) as client:
        with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_response(200, json=[]))):
            empty = await client.call_tool("list_organizations", {})
        with patch.object(srv, "_call_backend", new=AsyncMock(return_value=_response(200, json=[{"id": "x"}]))):
            filled = await client.call_tool("list_organizations", {})
    assert [block.text for block in empty.content] == ["[]"]
    assert json.loads(filled.content[0].text) == [{"id": "x"}]


@pytest.mark.asyncio
async def test_a_tool_returning_nothing_reads_null():
    async def nothing() -> dict | None:
        return None

    srv.mcp.tool(nothing, name="zz_returns_nothing")
    try:
        async with Client(srv.mcp) as client:
            result = await client.call_tool("zz_returns_nothing", {})
    finally:
        srv.mcp.local_provider.remove_tool("zz_returns_nothing")
    assert [block.text for block in result.content] == ["null"]


def test_merge_with_current_keeps_what_the_caller_left_out():
    current = {"title": "Old", "owner": {"type": "user", "id": "u", "label": "A"}, "impact": "", "source": None, "extra": 1}
    merged = srv.merge_with_current(current, ("title", "owner", "impact", "source", "change_note"), {"title": "New"})
    assert merged == {"title": "New", "owner": current["owner"], "impact": ""}


def test_merge_with_current_lets_an_explicit_null_clear():
    current = {"title": "Old", "owner": {"type": "user", "id": "u"}}
    assert srv.merge_with_current(current, ("title", "owner"), {"owner": None}) == {"title": "Old", "owner": None}


def test_merge_with_current_refuses_a_record_that_is_not_an_object():
    with pytest.raises(RuntimeError):
        srv.merge_with_current([], ("title",), {})


_MERGE_PARAMS = [
    {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "org"},
    {"name": "thing_id", "type": "uuid", "required": True, "in": "path", "description": "thing"},
    {"name": "title", "type": "string", "required": False, "in": "body", "description": "t"},
    {"name": "impact", "type": "string", "required": False, "in": "body", "description": "i"},
    {"name": "owner", "type": "object", "required": False, "in": "body", "description": "o", "nullable": True},
]


@pytest.mark.asyncio
async def test_a_merging_tool_reads_the_record_and_sends_the_merged_body():
    _register(_entry("fixture_update_thing", "PUT", params=_MERGE_PARAMS,
                     merge_path="/api/v1/orgs/{organization_id}/modules/fixture/things/{thing_id}",
                     merge_fields=["title", "impact", "owner", "date_identified"]))
    current = {"title": "Old", "impact": "High", "owner": {"type": "user", "id": "u"}, "date_identified": "2026-01-02",
               "unrelated": "x"}
    calls: list[tuple] = []

    async def backend(method, path, **kwargs):
        calls.append((method, path, kwargs.get("json")))
        return _response(200, json=current if method == "GET" else {"ok": True})

    path = f"/api/v1/orgs/{ORG}/modules/fixture/things/{RECORD}"
    async with Client(srv.mcp) as client:
        with patch.object(srv, "_call_backend", new=backend):
            await client.call_tool("fixture_update_thing", {"organization_id": ORG, "thing_id": RECORD, "title": "New"})
            await client.call_tool(
                "fixture_update_thing", {"organization_id": ORG, "thing_id": RECORD, "owner": None, "impact": ""}
            )
    assert calls[0] == ("GET", path, None)
    assert calls[1] == ("PUT", path, {
        "title": "New", "impact": "High", "owner": {"type": "user", "id": "u"}, "date_identified": "2026-01-02",
    })
    assert calls[3] == ("PUT", path, {
        "title": "Old", "impact": "", "owner": None, "date_identified": "2026-01-02",
    })


@pytest.mark.asyncio
async def test_a_tool_that_does_not_merge_makes_no_read():
    _register(_entry("fixture_update_thing", "PUT", params=_MERGE_PARAMS))
    backend = AsyncMock(return_value=_response(200, json={"ok": True}))
    async with Client(srv.mcp) as client:
        with patch.object(srv, "_call_backend", new=backend):
            await client.call_tool("fixture_update_thing", {"organization_id": ORG, "thing_id": RECORD, "title": "New"})
    assert [call.args[0] for call in backend.await_args_list] == ["PUT"]


_CURRENT = {
    "name": "Bus", "reasoning": "", "clarification": "", "description": "",
    "component_id": "44444444-4444-4444-4444-444444444444", "category_id": "55555555-5555-5555-5555-555555555555",
    "owner": {"type": "user", "id": "77777777-7777-7777-7777-777777777777"},
    "target_stage_id": None, "level": "requirement", "custom_fields": {},
    "review_date": "2026-12-31", "review_lead_days": 7,
    "reviewer": {"type": "user", "id": "88888888-8888-8888-8888-888888888888"},
}

_SCRIPT = textwrap.dedent(
    """
    import asyncio, json
    import httpx
    from fastmcp import Client
    import server

    calls = []

    async def fake(method, path, **kwargs):
        calls.append({"method": method, "json": kwargs.get("json")})
        return httpx.Response(200, json=%(current)r, request=httpx.Request(method, "http://backend"))

    server._call_backend = fake

    async def main():
        async with Client(server.mcp) as client:
            args = {"project_id": %(p)r, "requirement_id": %(r)r}
            await client.call_tool("update_requirement", {**args, "name": "Bus 2"})
            await client.call_tool(
                "update_requirement", {**args, "review_date": None, "review_lead_days": None, "reviewer": None}
            )
            await client.call_tool("update_requirement", {**args, "type_id": None})
        print(json.dumps([c["json"] for c in calls if c["method"] == "PUT"]))

    asyncio.run(main())
    """
) % {"current": _CURRENT, "p": PROJECT, "r": RECORD}


def test_update_requirement_clears_a_field_only_on_an_explicit_null():
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SERVER_DIR)!r})\n{_SCRIPT}"],
        capture_output=True, text=True, env={**os.environ, "MCP_WRITES_ENABLED": "true"}, check=False, cwd=SERVER_DIR,
    )
    assert done.returncode == 0, done.stderr
    kept, cleared, type_cleared = json.loads(done.stdout.strip().splitlines()[-1])
    assert kept["name"] == "Bus 2"
    assert (kept["review_date"], kept["review_lead_days"], kept["reviewer"]) == (
        "2026-12-31", 7, _CURRENT["reviewer"],
    )
    assert "type_id" not in kept
    assert (cleared["review_date"], cleared["review_lead_days"], cleared["reviewer"]) == (None, None, None)
    assert cleared["name"] == "Bus"
    assert type_cleared["type_id"] is None
