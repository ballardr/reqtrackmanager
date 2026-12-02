"""Tests for the parameter declarations of every module's MCP tools.

A tool a client cannot call correctly is the defect these guard:
- a parameter whose description says it takes `null` (clear a field, follow an ancestor) is declared `nullable`, so the
  MCP server sends the explicit `null` instead of dropping it and leaving the backend to answer "Field required";
- every parameter carries a type the server can turn into a valid JSON Schema (`uuid`, `date` and `datetime` are
  aliases it maps to formatted strings); an unknown name would leave the property unconstrained.
"""

import re

from app.modules.registry import build_mcp_tool_manifest

_ALIASES = {"uuid", "date", "datetime"}
_JSON_SCHEMA_TYPES = {"string", "number", "integer", "boolean", "array", "object", "null"}


def test_params_that_accept_null_are_declared_nullable() -> None:
    """A scalar parameter described as taking `null` is `nullable`; an object or array may mention `null` inside its
    own shape (`"min": 1, "max": null`) without accepting it as a whole."""
    missing = [
        f"{tool.name}.{param['name']}"
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["type"] not in {"object", "array"}
        and re.search(r"\bnull\b", param.get("description", ""))
        and not param["nullable"]
    ]
    assert missing == []


def test_nullable_applies_to_body_params_only() -> None:
    """The server sends `null` only in a request body, so a path or query parameter is never declared nullable."""
    wrong = [
        f"{tool.name}.{param['name']}"
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["nullable"] and param["in"] != "body"
    ]
    assert wrong == []


def test_param_types_are_known() -> None:
    unknown = {
        param["type"]
        for tool in build_mcp_tool_manifest()
        for param in tool.params
        if param["type"] not in _JSON_SCHEMA_TYPES | _ALIASES
    }
    assert unknown == set()
