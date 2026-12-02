"""
Module: tests.test_call_timeout

Unit tests for how long the MCP server waits for the backend: a tool call is given the longer limit, so a slow
computed read (coverage, a matrix, health checks) is not abandoned while the web client would still be waiting for it.
No backend is needed.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

pytest.importorskip("fastmcp")

import server  # noqa: E402 - needs fastmcp, checked above


def test_a_tool_call_waits_as_long_as_the_web_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """`_call_backend` builds its client with the tool call limit, not the sign-in limit."""
    limits: list[float] = []
    real_client = httpx.AsyncClient

    def client(*, timeout: float) -> httpx.AsyncClient:
        limits.append(timeout)
        return real_client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})), timeout=timeout)

    monkeypatch.setattr(server.httpx, "AsyncClient", client)
    monkeypatch.setattr(server, "_forward_auth_header", lambda: {"Authorization": "Bearer token"})
    asyncio.run(server._call_backend("GET", "/api/v1/orgs"))
    assert limits == [server._TOOL_CALL_TIMEOUT]
    assert server._TOOL_CALL_TIMEOUT == 120.0
