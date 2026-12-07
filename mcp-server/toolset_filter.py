"""
Module: toolset_filter

Applies a connection's toolset selection to the MCP server: the tool list, and calls.

Responsibilities:
- `read_request_selection`: the connection's request, the `X-Reqtrack-Toolsets` header or the `?toolsets=` query option.
- `ToolsetMiddleware`: hides the tools outside the selection from the tool list, refuses a call to one, and omits the
  tools of a module that is off for the connection's default organisation or project.

Design decisions:
- The selection is read from each request and held in no shared state, so concurrent sessions cannot affect each other;
  the one shared cache holds module state per default scope and caller (`toolsets.ModuleStateCache`).
- Nothing is imported from `server.py`; it hands the middleware the lookups it needs. The rules (which tool is visible,
  what a name may be) are in `toolsets.py`.

External dependencies: `fastmcp` (middleware, request access) and the MCP SDK's error type and code.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Collection

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers, get_http_request
from fastmcp.server.middleware import Middleware
from mcp import MCPError
from mcp.types import INVALID_PARAMS

from toolsets import ModuleStateCache, UnknownToolsetError, is_visible, resolve_selection

TOOLSETS_HEADER = "x-reqtrack-toolsets"
TOOLSETS_QUERY_OPTION = "toolsets"
ModuleStateFetcher = Callable[[str, str], Awaitable["frozenset[str] | None"]]


def read_request_selection() -> str | None:
    """Reads the toolsets the current connection asked for.

    Returns:
        The raw comma-separated value of the `X-Reqtrack-Toolsets` header, or of the `toolsets` query option when the
        header is absent (the header wins when both are given); `None` when neither is present or the call is not over
        HTTP.
    """
    header = get_http_headers().get(TOOLSETS_HEADER)
    if header is not None:
        return header
    try:
        return get_http_request().query_params.get(TOOLSETS_QUERY_OPTION)
    except RuntimeError:
        return None


class ToolsetMiddleware(Middleware):
    """Applies the connection's toolset selection and its default scope's module state to the tool list and to calls.

    Args:
        toolset_of: Returns the toolset of a tool by name, or `None` when it has none.
        module_toolsets: Returns the module toolsets the server has published, or `None` before the first load.
        fetch_enabled_modules: Reads the module keys on for `("project" | "organization", id)` with the caller's own
            credentials; returns `None` on any failure, which hides nothing.
    """

    def __init__(
        self,
        toolset_of: Callable[[str], str | None],
        module_toolsets: Callable[[], Collection[str] | None],
        fetch_enabled_modules: ModuleStateFetcher,
    ) -> None:
        self._toolset_of = toolset_of
        self._module_toolsets = module_toolsets
        self._fetch_enabled_modules = fetch_enabled_modules
        self._cache = ModuleStateCache()

    def _selection(self) -> frozenset[str] | None:
        """The current request's validated selection. Raises `UnknownToolsetError` for a bad name."""
        return resolve_selection(read_request_selection(), self._module_toolsets())

    async def _enabled_modules(self) -> frozenset[str] | None:
        """The modules on for the connection's default project (else default organisation), `None` when none is set or
        the read failed."""
        headers = get_http_headers()
        project = headers.get("x-default-project-id")
        organization = headers.get("x-default-organization-id")
        if project:
            scope = ("project", project)
        elif organization:
            scope = ("organization", organization)
        else:
            return None
        credentials = get_http_headers(include_all=True).get("authorization", "")
        key = (*scope, hashlib.sha256(credentials.encode()).hexdigest())
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        fetched = await self._fetch_enabled_modules(*scope)
        if fetched is not None:
            self._cache.put(key, fetched)
        return fetched

    async def on_list_tools(self, context, call_next):
        """Lists only the visible tools.

        Raises:
            MCPError: The request named an unknown toolset.
        """
        tools = await call_next(context)
        try:
            selection = self._selection()
        except UnknownToolsetError as exc:
            raise MCPError(INVALID_PARAMS, str(exc)) from exc
        enabled = await self._enabled_modules()
        return [tool for tool in tools if is_visible(self._toolset_of(tool.name), selection, enabled)]

    async def on_call_tool(self, context, call_next):
        """Refuses a call to a tool outside the selection, then runs the call.

        Raises:
            ToolError: The request named an unknown toolset, or the tool is not in the selected toolsets.
        """
        try:
            selection = self._selection()
        except UnknownToolsetError as exc:
            raise ToolError(str(exc)) from exc
        name = context.message.name
        if selection is not None and not is_visible(self._toolset_of(name), selection, None):
            chosen = ", ".join(sorted(selection))
            raise ToolError(
                f"Tool {name!r} is not available on this connection, which was set up with the toolsets: {chosen}. "
                "It is outside them; ask the person to add its toolset to the connection."
            )
        return await call_next(context)
