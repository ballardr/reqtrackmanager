"""
Module: services.mcp_core_declare

Builders for the parameter dictionaries of a declared core MCP tool, shared by every `mcp_core_*_tools` module so each
declaration states a parameter once and in one shape.

Responsibilities:
- `param`, `path_param`, `body_param`: the `{name, type, required, in, description, nullable}` entries that
  `app.modules.registry.McpToolDefinition.params` takes.

Dependencies: none.
"""

from __future__ import annotations


def param(name: str, kind: str, where: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    """One tool parameter.

    Args:
        name: The argument name.
        kind: One of `app.modules.registry.MCP_PARAM_TYPES`.
        where: `"path"`, `"query"` or `"body"`.
        description: What it is and where its value is found, shown to the calling AI.
        required: Whether the caller must send it.
        nullable: Whether an explicit `null` is meaningful (a body parameter that clears a value).

    Returns:
        The parameter dictionary.
    """
    return {"name": name, "type": kind, "required": required, "in": where, "description": description, "nullable": nullable}


def path_param(name: str, description: str) -> dict:
    """A required identifier in the path (a `uuid`)."""
    return param(name, "uuid", "path", description, required=True)


def body_param(name: str, kind: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    """A parameter of the request body."""
    return param(name, kind, "body", description, required=required, nullable=nullable)
