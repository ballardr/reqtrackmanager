"""The core tools declared through the manifest (`services.mcp_core_tools`): each resolves against a real route, the
manifest endpoint serves them beside the module tools, a declaration that names no route or an approval action is left
out, and the identifier-source rules (`mcp_id_sources`, the `list_<records>` naming, local tool names written in full).
"""

from __future__ import annotations

from dataclasses import replace

from app.modules import registry
from app.modules.registry import McpToolDefinition, ModuleDefinition, ResolvedMcpTool, build_mcp_tool_manifest
from app.services import mcp_core_tools
from app.services.mcp_core_tools import CORE_MCP_TOOLS, build_core_mcp_tool_manifest
from tests.conftest import auth_headers


def test_every_declared_core_tool_resolves_against_a_route():
    resolved = {tool.name: tool for tool in build_core_mcp_tool_manifest()}
    assert set(resolved) == {tool.name for tool in CORE_MCP_TOOLS}
    assert all(not tool.mutates for tool in resolved.values())
    assert resolved["find_assignees"].path_template == "/api/v1/projects/{project_id}/people/assignees"
    required = {p["name"] for p in resolved["find_assignees"].params if p["required"]}
    assert required == {"project_id"}


def test_a_declaration_with_no_route_is_left_out(monkeypatch):
    missing = McpToolDefinition(name="no_such", description="x", method="GET", path_template="/api/v1/no/such/route", params=[])
    monkeypatch.setattr(mcp_core_tools, "CORE_MCP_TOOLS", (*CORE_MCP_TOOLS, missing))
    names = {tool.name for tool in build_core_mcp_tool_manifest()}
    assert "no_such" not in names and "find_assignees" in names


def test_a_declaration_resolving_to_an_approval_action_is_left_out(monkeypatch):
    approve = McpToolDefinition(
        name="approve_cr", description="x", method="POST",
        path_template="/api/v1/projects/{project_id}/modules/traceability/exceptions/{exception_id}/approve", params=[],
    )
    monkeypatch.setattr(mcp_core_tools, "CORE_MCP_TOOLS", (approve,))
    assert build_core_mcp_tool_manifest() == []


def test_the_manifest_endpoint_serves_core_tools_before_module_tools(client, admin_token):
    resp = client.get("/api/v1/system/modules/mcp-tools", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    names = [entry["name"] for entry in resp.json()]
    assert {"get_current_user", "find_assignees", "list_project_members"} <= set(names)
    assert names.index("find_assignees") < names.index("decisions_list_decisions")


def test_core_tool_names_are_never_prefixed_by_a_module_key():
    for tool in build_core_mcp_tool_manifest():
        assert not any(tool.name.startswith(f"{key}_") for key in registry.get_module_registry())


def _definition(**fields) -> ModuleDefinition:
    return replace(next(iter(registry.get_module_registry().values())), key="fx", **fields)


def _tool(name: str, params: list[dict]) -> ResolvedMcpTool:
    return ResolvedMcpTool(name=f"fx_{name}", description="d", method="GET", path_template="/x", mutates=False, params=params)


def _id(name: str, description: str, required: bool = True) -> dict:
    return {"name": name, "type": "uuid", "required": required, "in": "path", "description": description}


def test_an_identifier_names_the_tool_that_lists_it():
    tools = [
        _tool("list_widgets", [_id("project_id", "The project.")]),
        _tool("get_widget", [_id("widget_id", "The widget."), _id("old_widget_id", "The old widget."), _id("gadget_id", "The gadget.")]),
    ]
    registry._apply_id_sources(_definition(mcp_id_sources={"gadget_id": "list_widgets"}), tools)
    described = {p["name"]: p["description"] for p in tools[1].params}
    assert described["widget_id"] == "The widget. Find it with `fx_list_widgets`."
    assert described["old_widget_id"] == "The old widget. Find it with `fx_list_widgets`."
    assert described["gadget_id"] == "The gadget. Find it with `fx_list_widgets`."
    assert tools[0].params[0]["description"] == "The project."


def test_a_per_tool_source_overrides_the_parameter_source_and_a_tool_does_not_name_itself():
    tools = [_tool("list_a", [_id("link_id", "The link.")]), _tool("list_b", []), _tool("get_c", [_id("link_id", "The link.")])]
    registry._apply_id_sources(_definition(mcp_id_sources={"link_id": "list_a", "get_c.link_id": "list_b"}), tools)
    assert tools[0].params[0]["description"] == "The link."
    assert tools[2].params[0]["description"] == "The link. Find it with `fx_list_b`."


def test_a_local_tool_name_in_a_description_is_written_in_full():
    tools = [_tool("list_widgets", []), _tool("get_widget", [_id("widget_id", "The widget (from list_widgets, not `list_widgets` twice).")])]
    registry._apply_id_sources(_definition(), tools)
    assert tools[1].params[0]["description"].count("`fx_list_widgets`") == 2


def test_the_module_manifest_is_unchanged_by_the_core_tools():
    assert not {tool.name for tool in build_mcp_tool_manifest()} & {tool.name for tool in CORE_MCP_TOOLS}
