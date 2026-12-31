"""
Module: toolset_filter

Applies a connection's toolset selection to the MCP server: the tool list, and calls.

Responsibilities:
- `read_request_selection`, `read_request_preset`, `read_request_cap`: the connection's request: the `X-Reqtrack-Toolsets`
  header or the `?toolsets=` query option, the `X-Reqtrack-Preset` header or `?preset=` option, and the optional
  `X-Reqtrack-Tool-Cap` header or `?tool_cap=` option (the most tools the client accepts).
- `ToolsetMiddleware`: hides the tools outside the selection from the tool list, refuses a call to one, and omits the
  tools of a module that is off for the connection's default organisation or project, and refuses a tool list longer
  than the cap the client declared, naming the cap.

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

from toolsets import ModuleStateCache, UnknownToolsetError, check_cap, is_visible, resolve_selection

TOOLSETS_HEADER = "x-reqtrack-toolsets"
TOOLSETS_QUERY_OPTION = "toolsets"
PRESET_HEADER = "x-reqtrack-preset"
PRESET_QUERY_OPTION = "preset"
CAP_HEADER = "x-reqtrack-tool-cap"
CAP_QUERY_OPTION = "tool_cap"
ModuleStateFetcher = Callable[[str, str], Awaitable["frozenset[str] | None"]]


def _read_request_value(header_name: str, option_name: str) -> str | None:
    """Reads one setting of the current connection from its header, else from the address's query option.

    Returns:
        The header's value, else the option's; `None` when neither is present or the call is not over HTTP.
    """
    header = get_http_headers().get(header_name)
    if header is not None:
        return header
    try:
        return get_http_request().query_params.get(option_name)
    except RuntimeError:
        return None


def read_request_selection() -> str | None:
    """Reads the toolsets the current connection asked for.

    Returns:
        The raw comma-separated value of the `X-Reqtrack-Toolsets` header, or of the `toolsets` query option when the
        header is absent (the header wins when both are given); `None` when neither is present or the call is not over
        HTTP.
    """
    return _read_request_value(TOOLSETS_HEADER, TOOLSETS_QUERY_OPTION)


def read_request_preset() -> str | None:
    """Reads the preset the current connection asked for: the `X-Reqtrack-Preset` header, else the `preset` option."""
    return _read_request_value(PRESET_HEADER, PRESET_QUERY_OPTION)


def read_request_cap() -> int | None:
    """Reads the most tools the client declared it accepts: the `X-Reqtrack-Tool-Cap` header, else the `tool_cap` option.

    Returns:
        The cap, or `None` when none was declared. A value that is not a positive whole number is ignored, since a cap
        is a convenience and a malformed one must not hide every tool.
    """
    raw = _read_request_value(CAP_HEADER, CAP_QUERY_OPTION)
    if raw is None or not raw.strip().isdigit() or int(raw) < 1:
        return None
    return int(raw)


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
        return resolve_selection(read_request_selection(), self._module_toolsets(), read_request_preset())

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
            MCPError: The request named an unknown toolset or preset, or the list is longer than the declared cap.
        """
        tools = await call_next(context)
        try:
            selection = self._selection()
        except UnknownToolsetError as exc:
            raise MCPError(INVALID_PARAMS, str(exc)) from exc
        enabled = await self._enabled_modules()
        visible = [tool for tool in tools if is_visible(self._toolset_of(tool.name), selection, enabled)]
        too_many = check_cap(len(visible), read_request_cap())
        if too_many is not None:
            raise MCPError(INVALID_PARAMS, too_many)
        return visible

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
