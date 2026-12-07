"""
Guard: every identifier an MCP tool requires can be found with another tool.

A create or update tool that needs a `*_id` the caller cannot list is unusable: the AI either stops or invents a value.
Each required identifier parameter (other than the organisation and project the call is made in) must name, in its
description, a registered tool that lists it. A module declares the tool through `ModuleDefinition.mcp_id_sources`, or its
name follows `list_<records>`; a tool whose description names none fails here.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.modules.registry import MCP_SCOPE_ID_PARAMS, build_mcp_tool_manifest
from app.services.mcp_core_tools import build_core_mcp_tool_manifest

SERVER = Path(__file__).resolve().parents[2] / "mcp-server" / "server.py"
needs_mcp_server_sources = pytest.mark.skipif(not SERVER.exists(), reason="mcp-server sources are not available (backend-only image)")


def hand_written_tool_names() -> set[str]:
    """The names of the tools `mcp-server/server.py` defines with `@mcp.tool`."""
    tree = ast.parse(SERVER.read_text())
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if isinstance(target, ast.Attribute) and target.attr == "tool" and getattr(target.value, "id", "") == "mcp":
                    names.add(node.name)
    return names


@needs_mcp_server_sources
def test_every_required_identifier_names_a_tool_that_lists_it():
    core = build_core_mcp_tool_manifest()
    modules = build_mcp_tool_manifest()
    reads = {tool.name for tool in [*core, *modules] if not tool.mutates} | hand_written_tool_names()
    problems = []
    for tool in [*core, *modules]:
        for param in tool.params:
            name = param["name"]
            if not param["required"] or not name.endswith("_id") or name in MCP_SCOPE_ID_PARAMS:
                continue
            named = [other for other in reads if other != tool.name and f"`{other}`" in param["description"]]
            if not named:
                problems.append(f"{tool.name}.{name}: {param['description']!r}")
    assert not problems, "required identifiers with no tool that lists them:\n" + "\n".join(sorted(problems))


@needs_mcp_server_sources
def test_core_tool_names_do_not_collide():
    core = {tool.name for tool in build_core_mcp_tool_manifest()}
    assert core.isdisjoint(hand_written_tool_names())
    assert core.isdisjoint({tool.name for tool in build_mcp_tool_manifest()})
