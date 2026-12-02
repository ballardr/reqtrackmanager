"""
Module: tests.test_transport

Pins the HTTP transport of the MCP server:
- `/mcp` and `/mcp/` (and every other route with a trailing slash) answer directly, never with a redirect, so a client
  does not re-send its access token to a redirect target built from the wrong scheme;
- the forwarded scheme and client address are honoured from the trusted peers only, in both the IPv4 and the
  IPv4-mapped IPv6 spelling the dual-stack listener reports;
- the sign-in page shows the configured public address, or the address of the request, and a malformed setting is refused.

No backend or network is needed: the ASGI application is called in-process.
"""

from __future__ import annotations

import httpx
import pytest
import uvicorn
from starlette.middleware import Middleware as StarletteMiddleware
from starlette.requests import Request

import server as srv
import transport

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}
MCP_HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _app():
    """The server's HTTP application with the same middleware `server.py` starts it with."""
    return srv.mcp.http_app(middleware=[StarletteMiddleware(transport.TrailingSlashMiddleware)])


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
async def test_mcp_endpoint_answers_with_and_without_the_trailing_slash(path: str) -> None:
    """Both spellings initialise a session; neither is redirected, even when the proxy says the request was HTTPS."""
    app = _app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp.example") as client:
            response = await client.post(path, json=INITIALIZE, headers={**MCP_HEADERS, "x-forwarded-proto": "https"})
    assert response.status_code == 200
    assert "location" not in response.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/health/", "/login/"])
async def test_other_routes_are_not_redirected_for_a_trailing_slash(path: str) -> None:
    """The sign-in routes and the health check are served directly as well."""
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp.example") as client:
        response = await client.get(path)
    assert response.status_code == 200
    assert "location" not in response.headers


@pytest.mark.asyncio
async def test_root_and_unknown_paths_keep_their_status() -> None:
    """The root path is left alone and an unknown path is still 404, with or without the slash."""
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp.example") as client:
        unknown = await client.get("/nothing/here/")
        root = await client.get("/")
    assert unknown.status_code == 404
    assert root.status_code == 404


@pytest.mark.asyncio
async def test_trailing_slash_middleware_rewrites_path_and_raw_path() -> None:
    """A path ending in a slash reaches the application without it; the root and a path without one are unchanged."""
    seen: list[tuple[str, bytes | None]] = []

    async def app(scope, receive, send):
        seen.append((scope["path"], scope.get("raw_path")))

    middleware = transport.TrailingSlashMiddleware(app)
    for path in ("/mcp/", "/mcp", "/", "/a/b//"):
        await middleware({"type": "http", "path": path, "raw_path": path.encode()}, None, None)
    assert seen == [("/mcp", b"/mcp"), ("/mcp", b"/mcp"), ("/", b"/"), ("/a/b", b"/a/b")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "127.0.0.1,::ffff:127.0.0.1"),
        ("10.1.2.3", "10.1.2.3,::ffff:10.1.2.3"),
        ("10.1.2.3, 10.1.2.4", "10.1.2.3,10.1.2.4,::ffff:10.1.2.3,::ffff:10.1.2.4"),
        ("10.1.2.3,::ffff:10.1.2.3", "10.1.2.3,::ffff:10.1.2.3"),
        ("172.29.0.0/16", "172.29.0.0/16"),
        ("fd00::1", "fd00::1"),
        ("*", "*"),
    ],
)
def test_forwarded_allow_ips_adds_the_ipv4_mapped_form(raw: str | None, expected: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each IPv4 address is also listed in the form the dual-stack listener reports; networks and IPv6 are unchanged."""
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    assert transport.forwarded_allow_ips(raw) == expected


def test_forwarded_allow_ips_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The setting is the same variable the backend reads."""
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "192.0.2.7")
    assert transport.uvicorn_options() == {"proxy_headers": True, "forwarded_allow_ips": "192.0.2.7,::ffff:192.0.2.7"}


async def _scheme_seen_from(peer: str, monkeypatch: pytest.MonkeyPatch, allowed: str) -> tuple[str, str | None]:
    """The scheme and client host the application sees for a request from `peer` claiming to be forwarded HTTPS."""
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", allowed)
    seen: list[dict] = []

    async def app(scope, receive, send):
        seen.append(scope)

    config = uvicorn.Config(app, **transport.uvicorn_options(), lifespan="off")
    config.load()
    scope = {
        "type": "http",
        "scheme": "http",
        "client": (peer, 40000),
        "headers": [(b"x-forwarded-proto", b"https"), (b"x-forwarded-for", b"203.0.113.9")],
    }
    await config.loaded_app(scope, None, None)
    return seen[0]["scheme"], (seen[0]["client"] or (None,))[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("peer", ["10.1.2.3", "::ffff:10.1.2.3"])
async def test_forwarded_headers_are_honoured_from_a_trusted_peer(peer: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A peer on the list, in either spelling, sets the scheme and the client address."""
    assert await _scheme_seen_from(peer, monkeypatch, "10.1.2.3") == ("https", "203.0.113.9")


@pytest.mark.asyncio
@pytest.mark.parametrize("peer", ["10.9.9.9", "::ffff:10.9.9.9", "2001:db8::1"])
async def test_forwarded_headers_are_ignored_from_any_other_peer(peer: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A peer not on the list cannot choose the scheme or the client address."""
    scheme, client = await _scheme_seen_from(peer, monkeypatch, "10.1.2.3")
    assert scheme == "http"
    assert client == peer


def _request(base: str = "http://mcp-server:8100") -> Request:
    """A request whose base URL is `base`."""
    host = base.split("//", 1)[1]
    scope = {
        "type": "http",
        "scheme": base.split(":", 1)[0],
        "server": (host, 80),
        "path": "/login",
        "root_path": "",
        "headers": [(b"host", host.encode())],
    }
    return Request(scope)


def test_sign_in_page_uses_the_configured_public_address(monkeypatch: pytest.MonkeyPatch) -> None:
    """The configured address wins over the request, so a proxy that hides its scheme cannot show `http://`."""
    monkeypatch.setattr(srv, "MCP_SERVER_PUBLIC_URL", "https://mcp.example.com")
    assert srv._mcp_url_for(_request()) == "https://mcp.example.com/mcp"


def test_sign_in_page_falls_back_to_the_request_address(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no setting the address is the one the request arrived on."""
    monkeypatch.setattr(srv, "MCP_SERVER_PUBLIC_URL", None)
    assert srv._mcp_url_for(_request("https://mcp.example.com")) == "https://mcp.example.com/mcp"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, None), ("", None), ("  ", None), ("https://mcp.example.com/", "https://mcp.example.com"), ("http://localhost:8100", "http://localhost:8100")],
)
def test_public_url_setting_is_normalised(raw: str | None, expected: str | None) -> None:
    """A blank value is no setting, and a trailing slash is dropped."""
    assert transport.validated_public_url(raw) == expected


@pytest.mark.parametrize("raw", ["mcp.example.com", "ftp://mcp.example.com", "https://", "https://mcp.example.com/?a=1", "https://mcp.example.com/#x"])
def test_public_url_setting_is_refused_when_malformed(raw: str) -> None:
    """A value that is not an http(s) address fails at start-up."""
    with pytest.raises(ValueError, match="MCP_SERVER_PUBLIC_URL"):
        transport.validated_public_url(raw)
