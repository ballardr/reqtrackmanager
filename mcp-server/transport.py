"""
Module: transport

HTTP transport behaviour of the MCP server that does not depend on any tool:

- Path handling: `/mcp` and `/mcp/` are the same endpoint, answered directly (no redirect).
- Trusted proxy headers: which peers may set the request scheme and client address.
- The public MCP endpoint address shown on the sign-in page.

Design decisions:
- A redirect is never used to normalise a path. A client follows it with the bearer token, and a redirect built behind
  a TLS-terminating proxy points at `http://` unless the proxy's headers were honoured, so the token would leave over a
  plain connection. Removing the trailing slash before routing removes the redirect itself.
- Forwarded headers are honoured from the peers in `FORWARDED_ALLOW_IPS` only (uvicorn's own setting, the same one the
  backend reads), never from any peer. The server listens dual-stack, so an IPv4 peer is reported as `::ffff:<address>`;
  that form is added for every IPv4 entry so one list covers both.

External dependencies: Starlette's ASGI types and uvicorn's proxy-header middleware (applied through its Config).
"""

from __future__ import annotations

import os
from ipaddress import IPv4Address, ip_address
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

# Uvicorn's own default, kept so an unset variable behaves exactly as before: only a proxy on the same host is trusted.
_DEFAULT_FORWARDED_ALLOW_IPS = "127.0.0.1"


class TrailingSlashMiddleware:
    """Serves `/path/` as `/path` for every route, instead of redirecting to it.

    Starlette answers a path that differs only by a trailing slash with a 307 whose `Location` is built from the request
    scheme. Behind a TLS proxy that does not forward its scheme, the `Location` is `http://`, and a client following it
    re-sends the access token in clear text.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wraps the application.

        Args:
            app: The ASGI application to serve the normalised path to.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Removes one trailing slash from an HTTP or WebSocket path (never from the root) and passes the call on.

        Args:
            scope: The ASGI connection scope; its `path` and `raw_path` are replaced when they end in a slash.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        if scope["type"] in ("http", "websocket"):
            path: str = scope["path"]
            if len(path) > 1 and path.endswith("/"):
                scope = dict(scope)
                scope["path"] = path.rstrip("/") or "/"
                raw_path = scope.get("raw_path")
                if raw_path and len(raw_path) > 1:
                    scope["raw_path"] = raw_path.rstrip(b"/") or b"/"
        await self.app(scope, receive, send)


def forwarded_allow_ips(raw: str | None = None) -> str:
    """The peers allowed to set the forwarded scheme and client address, with the IPv4-mapped form of each IPv4 entry.

    Args:
        raw: Comma-separated addresses or networks; defaults to the `FORWARDED_ALLOW_IPS` environment variable, then to
            the loopback address. `*` trusts every peer and is passed through unchanged.

    Returns:
        A comma-separated list for uvicorn.
    """
    value = os.environ.get("FORWARDED_ALLOW_IPS", _DEFAULT_FORWARDED_ALLOW_IPS) if raw is None else raw
    entries = [entry.strip() for entry in value.split(",") if entry.strip()]
    if "*" in entries:
        return "*"
    expanded = list(entries)
    for entry in entries:
        mapped = _ipv4_mapped(entry)
        if mapped and mapped not in expanded:
            expanded.append(mapped)
    return ",".join(expanded)


def _ipv4_mapped(entry: str) -> str | None:
    """The `::ffff:` spelling of an IPv4 address, or None for a network, an IPv6 address or text that is not an address.

    Args:
        entry: One trimmed list entry.
    """
    try:
        address = ip_address(entry)
    except ValueError:
        return None
    return f"::ffff:{address}" if isinstance(address, IPv4Address) else None


def uvicorn_options() -> dict[str, Any]:
    """Uvicorn settings for the transport: proxy headers on, trusted from the configured peers only.

    Returns:
        Keyword arguments for `uvicorn.Config`.
    """
    return {"proxy_headers": True, "forwarded_allow_ips": forwarded_allow_ips()}


def validated_public_url(raw: str | None) -> str | None:
    """Checks the `MCP_SERVER_PUBLIC_URL` setting so a typo fails at start-up, not on a person's sign-in page.

    Args:
        raw: The environment value, if any.

    Returns:
        The address without a trailing slash, or None when unset or blank.

    Raises:
        ValueError: If the value is not an `http://` or `https://` address, or carries a query or fragment.
    """
    value = (raw or "").strip()
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        raise ValueError("MCP_SERVER_PUBLIC_URL must be an http:// or https:// address with no query or fragment")
    return value.rstrip("/")


def public_mcp_url(configured: str | None, request_base_url: str) -> str:
    """The MCP endpoint address the sign-in page tells a person to configure.

    Args:
        configured: The `MCP_SERVER_PUBLIC_URL` setting (the browser-reachable address of this server), if any.
        request_base_url: The base URL of the request being answered, used when nothing is configured.

    Returns:
        The address with `/mcp` appended.
    """
    base = (configured or "").strip() or request_base_url
    return f"{base.rstrip('/')}/mcp"
