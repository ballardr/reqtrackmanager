"""
Module: tests.test_record_expectations_tools

Unit tests for what a create tells the caller about the project's expectations: `outstanding` in the result of
`create_record`, `create_requirement`, `copy_record` and `create_artefact_link` (present, limited, absent when nothing is
outstanding, never a failure of the create), and the `links` a create stores with the record.

The write tools exist only in write mode, so the server module is loaded once with `MCP_WRITES_ENABLED` set, under a name of
its own; `_call_backend` is replaced by a fake that answers by path.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastmcp")

from fastmcp.tools import ToolResult  # noqa: E402

PROJECT = "22222222-2222-2222-2222-222222222222"
RECORD = "33333333-3333-3333-3333-333333333333"
OTHER = "44444444-4444-4444-4444-444444444444"
LINK_TYPE = "55555555-5555-5555-5555-555555555555"
BASE = f"/api/v1/projects/{PROJECT}"
EXPECTATIONS = "/expectations"
LINK = {"link_type_id": LINK_TYPE, "other_type": "decision", "other_id": OTHER}


@pytest.fixture(scope="module")
def srv():
    """The server module in write mode, with one record type of a fixture module."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MCP_WRITES_ENABLED", "true")
        path = Path(__file__).resolve().parent.parent / "server.py"
        spec = importlib.util.spec_from_file_location("server_write_mode", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["server_write_mode"] = module
        spec.loader.exec_module(module)
    params = [
        {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "P."},
        {"name": "title", "type": "string", "required": True, "in": "body", "description": "T."},
    ]
    module._apply_module_tool_manifest(module._parse_module_tool_manifest([{
        "name": "fixture_create_thing", "description": "Create.", "method": "POST", "mutates": True, "toolset": "fixture",
        "path_template": "/api/v1/projects/{project_id}/modules/fixture/things", "params": params, "listed": False,
        "record_type": "thing", "record_operation": "create",
    }]))
    module._record_types["thing"] = module._RecordTypeSpec(
        record_type="thing", module="fixture", label="Thing", summary="", id_param="thing_id",
        operations={"create": "fixture_create_thing"}, moves={},
    )
    yield module
    del sys.modules["server_write_mode"]


class _Backend:
    """Answers each request by path and records it."""

    def __init__(self, entries, created=None) -> None:
        self.entries = entries
        self.created = created or {"id": RECORD, "title": "T"}
        self.calls: list[tuple[str, str, dict]] = []

    async def __call__(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if path.endswith(EXPECTATIONS):
            if isinstance(self.entries, BaseException):
                raise self.entries
            if self.entries == "slow":
                await asyncio.sleep(5)
            return _Response({"entries": self.entries})
        if path in (f"{BASE}/artefacts/thing", f"{BASE}/artefacts/requirement"):
            return _Response({"record": self.created, "links": [{"id": "link"}]})
        return _Response(self.created)


class _Response:
    def __init__(self, payload) -> None:
        self._payload = payload

    def json(self):
        return self._payload


def _link_need(*types: str, maximum: int | None = None) -> dict:
    return {"kind": "link", "maximum": maximum, "records": [{"type": kind} for kind in types], "link_types": []}


def _entries(count: int) -> list[dict]:
    return [{"name": f"Rule {n}", "level": "blocking", "needs": _link_need("decision")} for n in range(count)]


async def _call(srv, backend, name: str, /, **arguments):
    srv._call_backend = backend
    result = await (await srv.mcp.get_tool(name)).fn(**arguments)
    return json.loads(result.content[0].text) if isinstance(result, ToolResult) else result


CREATES = {
    "create_record": {"project_id": PROJECT, "record_type": "thing", "fields": {"title": "T"}},
    "create_requirement": {"project_id": PROJECT, "name": "N", "component_id": OTHER, "category_id": OTHER},
    "copy_record": {"project_id": PROJECT, "record_type": "thing", "code": "THG-001"},
    "create_artefact_link": {
        "project_id": PROJECT, "artefact_type": "thing", "artefact_id": RECORD, "direction": "outgoing", **LINK,
    },
}
TYPES = {"create_requirement": "requirement"}


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", CREATES)
async def test_a_write_returns_what_is_outstanding_for_its_record(srv, tool):
    backend = _Backend(_entries(2))
    result = await _call(srv, backend, tool, **CREATES[tool])
    assert result["id"] == RECORD
    assert (result["outstanding"]["total"], result["outstanding"]["entries"]) == (2, _entries(2))
    assert "never link to, or create, a record only to satisfy a rule" in result["outstanding"]["next_step"]
    method, path, kwargs = backend.calls[-1]
    assert (method, path) == ("GET", f"{BASE}/artefacts/{TYPES.get(tool, 'thing')}{EXPECTATIONS}")
    assert kwargs["params"] == {"record_id": RECORD}


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", CREATES)
async def test_it_is_absent_when_nothing_is_outstanding_or_the_caller_may_not_read_it(srv, tool):
    for entries in ([], PermissionError("403"), LookupError("404")):
        assert "outstanding" not in await _call(srv, _Backend(entries), tool, **CREATES[tool])


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", CREATES)
async def test_a_failed_or_slow_read_never_fails_the_write(srv, tool, monkeypatch):
    monkeypatch.setattr(srv, "_OUTSTANDING_TIMEOUT", 0.05)
    for entries in (RuntimeError("500"), ValueError("400"), "slow"):
        result = await _call(srv, _Backend(entries), tool, **CREATES[tool])
        assert result["id"] == RECORD
        assert "could not be read" in result["outstanding"]["note"] and "entries" not in result["outstanding"]


@pytest.mark.asyncio
async def test_the_next_step_comes_first_and_names_the_calls_that_read_the_records_to_link(srv):
    entries = [
        {"needs": {"kind": "group", "match": "any", "items": [_link_need("requirement"), _link_need("decision", "pain_point")]}},
        {"needs": _link_need("decision")}, {"needs": _link_need("strategy", maximum=0)},
        {"needs": {"kind": "field", "key": "owner", "label": "Owner"}},
    ]
    told = (await _call(srv, _Backend(entries), "create_record", **CREATES["create_record"]))["outstanding"]
    assert next(iter(told)) == "next_step"
    assert "call `list_requirements` and `list_records` with `record_type` `decision`, `pain_point` (once" in told["next_step"]
    assert "`strategy`" not in told["next_step"] and told["next_step"].endswith("Fill in: Owner.")


@pytest.mark.asyncio
async def test_a_long_list_is_limited_and_points_to_the_tool(srv):
    result = (await _call(srv, _Backend(_entries(7)), "create_record", **CREATES["create_record"]))["outstanding"]
    assert (result["total"], len(result["entries"])) == (7, 5)
    assert result["next_step"].endswith("2 more: `get_record_expectations`.")


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["create_record", "create_requirement"])
async def test_links_are_sent_with_the_record_in_one_request(srv, tool):
    backend = _Backend([])
    result = await _call(srv, backend, tool, **CREATES[tool], links=[LINK, {**LINK, "direction": "incoming", "other_project_id": OTHER}])
    assert result["created_links"] == [{"id": "link"}]
    writes = [call for call in backend.calls if call[0] == "POST"]
    assert [path for _, path, _ in writes] == [f"{BASE}/artefacts/{TYPES.get(tool, 'thing')}"]
    body = writes[0][2]["json"]
    assert body["links"] == [{**LINK, "direction": "outgoing"}, {**LINK, "direction": "incoming", "other_project_id": OTHER}]
    assert "project_id" not in body["fields"] and (body["fields"].get("title") or body["fields"].get("name"))


@pytest.mark.asyncio
@pytest.mark.parametrize("link, reason", [
    ({"other_type": "decision", "other_id": OTHER}, r"links\[1\] must have link_type_id"),
    ({**LINK, "to": "DEC-001"}, r"links\[1\] must have link_type_id"),
    ({**LINK, "other_id": "DEC-001"}, r"links\[1\]\.other_id"),
    ({**LINK, "direction": "both"}, r"links\[1\]\.direction"),
])
async def test_a_malformed_link_is_refused_before_anything_is_created(srv, link, reason):
    backend = _Backend([])
    with pytest.raises(ValueError, match=reason):
        await _call(srv, backend, "create_record", **CREATES["create_record"], links=[link])
    assert backend.calls == []


@pytest.mark.asyncio
async def test_a_refused_link_is_reported_as_the_failure_of_the_create(srv):
    async def refuse(method, path, **_kwargs):
        raise ValueError("ReqTrackManager rejected this request (409): Nothing was created. Link 1 of 1: Already linked.")

    with pytest.raises(ValueError, match="Nothing was created. Link 1 of 1"):
        await _call(srv, refuse, "create_record", **CREATES["create_record"], links=[LINK])


def test_the_guidance_forbids_an_invented_link(srv):
    assert "a link made only to satisfy a rule is worse than a gap" in srv.mcp.instructions
    assert "get_record_expectations" in srv.mcp.instructions


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "match", "hits", "hinted"), [
    ("battery cell display", "contains", [], True), ("battery", "contains", [], False),
    ("battery cell", "phrase", [], False), ("battery cell", "contains", [{"code": "DEC-009"}], False),
])
async def test_an_empty_search_of_several_words_says_that_every_word_must_match(srv, query, match, hits, hinted):
    async def backend(method, path, **kwargs):
        return _Response({"hits": [dict(hit) for hit in hits], "total": len(hits)})

    found = await _call(srv, backend, "search_records", query=query, match=match)
    assert ("hint" in found) is hinted
