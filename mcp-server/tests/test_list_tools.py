"""
Tests for the response size of the list tools: `list_requirements` returns one page of summaries (with the total and
whether more follow, and the full record on request), refuses a bad page, and `list_artefact_link_types` lists each
artefact type once.

No running backend is needed: `server._call_backend` is replaced.
"""

from __future__ import annotations

import httpx
import pytest

import server

PROJECT = "11111111-1111-1111-1111-111111111111"
RECORD = "22222222-2222-2222-2222-222222222222"


def _requirement(number: int) -> dict:
    return {
        "id": f"00000000-0000-0000-0000-{number:012d}", "unique_code": f"REQ-{number:03d}", "name": f"Requirement {number}",
        "reasoning": "long reasoning " * 50, "clarification": "long clarification", "description": "long description",
        "status": "draft", "is_locked": False, "is_completed": False, "type_name": None, "owner": {"type": "user", "id": RECORD},
        "component_id": RECORD, "category_id": RECORD, "target_stage_id": RECORD, "level": "requirement", "phase_name": None,
        "keywords": [], "is_archived": False, "updated_at": "2026-12-03T00:00:00Z", "custom_fields": {"a": 1}, "creator_id": RECORD,
    }


async def _call(monkeypatch, tool: str, payload: object, headers: dict | None = None, **arguments):
    seen: list[dict] = []

    async def fake(method, path, **kwargs):
        seen.append({"method": method, "path": path, "params": kwargs.get("params")})
        return httpx.Response(200, json=payload, headers=headers or {})

    monkeypatch.setattr(server, "_call_backend", fake)
    return await (await server.mcp.get_tool(tool)).fn(PROJECT, **arguments), seen


@pytest.mark.asyncio
async def test_list_requirements_returns_summaries_with_the_total(monkeypatch):
    result, seen = await _call(monkeypatch, "list_requirements", [_requirement(1), _requirement(2)], {"X-Total-Count": "5"})
    assert result["total"] == 5 and result["has_more"] is True and result["offset"] == 0 and result["limit"] == 50
    first = result["requirements"][0]
    assert set(first) == set(server.REQUIREMENT_SUMMARY_FIELDS)
    assert "reasoning" not in first and "custom_fields" not in first
    assert seen[0]["params"]["limit"] == 50 and seen[0]["params"]["offset"] == 0


@pytest.mark.asyncio
async def test_the_last_page_has_no_more(monkeypatch):
    result, seen = await _call(monkeypatch, "list_requirements", [_requirement(4), _requirement(5)], {"X-Total-Count": "5"}, offset=3, limit=2)
    assert result["has_more"] is False
    assert seen[0]["params"]["offset"] == 3 and seen[0]["params"]["limit"] == 2


@pytest.mark.asyncio
async def test_detail_returns_the_full_record(monkeypatch):
    result, _ = await _call(monkeypatch, "list_requirements", [_requirement(1)], {"X-Total-Count": "1"}, detail=True)
    assert result["requirements"][0]["reasoning"].startswith("long reasoning") and result["has_more"] is False


@pytest.mark.asyncio
async def test_an_empty_list_is_a_page_with_no_requirements(monkeypatch):
    result, _ = await _call(monkeypatch, "list_requirements", [], {"X-Total-Count": "0"})
    assert result == {"total": 0, "offset": 0, "limit": 50, "has_more": False, "requirements": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
async def test_a_bad_page_is_refused_before_any_backend_call(monkeypatch, arguments):
    async def fail(*args, **kwargs):
        raise AssertionError("the backend must not be called")

    monkeypatch.setattr(server, "_call_backend", fail)
    with pytest.raises(ValueError):
        await (await server.mcp.get_tool("list_requirements")).fn(PROJECT, **arguments)


@pytest.mark.asyncio
async def test_link_types_list_each_artefact_type_once(monkeypatch):
    types = [
        {"type": "requirement", "label": "Requirement", "can_create": True},
        {"type": "decision", "label": "Decision", "can_create": False},
    ]
    options = [
        {"link_type_id": "a", "direction": "outgoing", "phrase": "Related to", "other_types": types},
        {"link_type_id": "b", "direction": "incoming", "phrase": "Depends on", "other_types": [types[0]]},
    ]
    result, _ = await _call(monkeypatch, "list_artefact_link_types", options, artefact_type="requirement", artefact_id=RECORD)
    assert [o["other_types"] for o in result["options"]] == [["requirement", "decision"], ["requirement"]]
    assert result["record_types"] == types
