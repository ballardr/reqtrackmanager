"""Tests for the generic record tools' registry side: `ModuleDefinition.mcp_record_types` and its verification
(`build_mcp_record_type_manifest`), the coverage rule (every artefact type has a declaration or a reason), the manifest
endpoint, and the tool count of every preset of `mcp-server/toolsets.py` against its cap."""

# module-ownership-ok: the record-type manifest is a core mechanism; every module's declarations are its subject

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from app.modules import registry
from app.modules.registry import (
    McpRecordType,
    ResolvedMcpTool,
    build_mcp_record_type_manifest,
    build_mcp_tool_manifest,
)
from app.services.mcp_core_tools import build_core_mcp_record_type_manifest, build_core_mcp_tool_manifest
from tests.conftest import auth_headers

TOOLSETS_FILE = Path(__file__).resolve().parents[2] / "mcp-server" / "toolsets.py"
needs_mcp_server_sources = pytest.mark.skipif(not TOOLSETS_FILE.exists(), reason="mcp-server sources are not available (backend-only image)")


def _toolsets_module():
    """The MCP server's `toolsets.py`, read from its file (a separate deployable, not an importable package)."""
    spec = importlib.util.spec_from_file_location("mcp_server_toolsets_for_record_types", TOOLSETS_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _tool(name: str, method: str, *identifiers: str) -> ResolvedMcpTool:
    params = [{"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": ""}]
    params += [{"name": i, "type": "uuid", "required": True, "in": "path", "description": ""} for i in identifiers]
    return ResolvedMcpTool(
        name=f"m_{name}", description="", method=method, path_template="/x", mutates=method != "GET", params=params,
        toolset="m",
    )


def _module(declared: McpRecordType, artefact_types: tuple[str, ...] = ("thing",)) -> registry.ModuleDefinition:
    return registry.ModuleDefinition(
        key="m", name="M", description="", version="1", default_enabled=True, implemented=True,
        get_router=lambda: None, artefact_types=artefact_types, mcp_record_types={"thing": declared},
    )


_TOOLS = {
    tool.name: tool
    for tool in (
        _tool("list_things", "GET"), _tool("get_thing", "GET", "thing_id"), _tool("create_thing", "POST"),
        _tool("update_thing", "PUT", "thing_id"), _tool("retire_thing", "POST", "thing_id"),
        _tool("get_part", "GET", "thing_id", "part_id"), _tool("other", "POST", "other_id"),
    )
}


def _problem(declared: McpRecordType, artefact_types: tuple[str, ...] = ("thing",)) -> str | None:
    return registry._record_type_problem(_module(declared, artefact_types), "thing", declared, _TOOLS)


def test_a_declaration_over_matching_tools_verifies():
    declared = McpRecordType(
        label="Thing", summary="A thing.", list_tool="list_things", get_tool="get_thing", create_tool="create_thing",
        update_tool="update_thing", moves={"retire": "retire_thing"},
    )
    assert _problem(declared) is None


@pytest.mark.parametrize(
    ("declared", "types", "expected"),
    [
        (McpRecordType(label="T", summary="", list_tool="list_things"), ("other",), "not one of the module's artefact_types"),
        (McpRecordType(label="T", summary=""), ("thing",), "names no tool"),
        (McpRecordType(label="T", summary="", list_tool="missing"), ("thing",), "not a resolved tool"),
        (McpRecordType(label="T", summary="", list_tool="create_thing"), ("thing",), "list uses POST"),
        (McpRecordType(label="T", summary="", create_tool="get_thing"), ("thing",), "create uses GET"),
        (McpRecordType(label="T", summary="", update_tool="create_thing"), ("thing",), "update uses POST"),
        (McpRecordType(label="T", summary="", get_tool="list_things"), ("thing",), "takes 0 record identifier"),
        (McpRecordType(label="T", summary="", list_tool="get_thing"), ("thing",), "takes 1 record identifier"),
        (McpRecordType(label="T", summary="", get_tool="get_part"), ("thing",), "takes 2 record identifier"),
        (McpRecordType(label="T", summary="", get_tool="get_thing", update_tool="update_thing", moves={"x": "other"}),
         ("thing",), "more than one record identifier"),
        (McpRecordType(label="T", summary="", get_tool="get_thing", moves={"again": "get_thing"}), ("thing",), "named twice"),
        (McpRecordType(label="T", summary="", moves={"read": "get_thing"}), ("thing",), "move 'read' uses GET"),
    ],
)
def test_a_declaration_that_does_not_fit_its_tools_is_refused_with_the_reason(declared, types, expected):
    assert expected in (_problem(declared, types) or "")


def test_every_declared_record_type_resolves_to_a_verified_entry():
    resolved = {item.record_type: item for item in build_mcp_record_type_manifest()}
    for key, definition in registry.get_module_registry().items():
        for record_type in definition.mcp_record_types:
            assert record_type in resolved, f"{key}: the record type {record_type!r} did not resolve (see the log)"
            assert resolved[record_type].module == key


def test_every_artefact_type_has_a_record_type_declaration_or_a_reason():
    for key, definition in registry.get_module_registry().items():
        for artefact_type in definition.artefact_types:
            declared = artefact_type in definition.mcp_record_types
            reasoned = artefact_type in definition.no_mcp_record_type
            assert declared != reasoned, f"{key}: {artefact_type!r} needs exactly one of mcp_record_types and no_mcp_record_type"
        stale = (set(definition.mcp_record_types) | set(definition.no_mcp_record_type)) - set(definition.artefact_types)
        assert not stale, f"{key}: {sorted(stale)} are not artefact types of the module"


def test_every_record_operation_names_a_published_tool_that_serves_it():
    tools = {tool.name: tool for tool in build_mcp_tool_manifest()}
    for item in build_mcp_record_type_manifest():
        for operation, name in item.operations.items():
            assert tools[name].record_type == item.record_type and tools[name].record_operation == operation
        for move, name in item.moves.items():
            assert tools[name].record_type == item.record_type and tools[name].record_operation == f"move:{move}"
        on_one_record = [name for operation, name in item.operations.items() if operation not in ("list", "create")]
        for name in (*on_one_record, *item.moves.values()):
            assert any(p["name"] == item.id_param and p["in"] == "path" for p in tools[name].params), name


def test_a_type_that_retires_its_typed_tools_unlists_them_and_the_others_stay_listed():
    definition = next(d for d in registry.get_module_registry().values() if d.mcp_record_types)
    record_type, declared = next(iter(definition.mcp_record_types.items()))
    assert not declared.retire_typed_tools or all(not t.listed for t in build_mcp_tool_manifest() if t.record_type == record_type)
    modules = registry.get_module_registry()
    for tool in build_mcp_tool_manifest():
        retiring = False
        if tool.record_type:
            retiring = modules[tool.toolset].mcp_record_types[tool.record_type].retire_typed_tools
        retired_by_family = tool.family in ("part", "setting", "vocabulary", "report") and not tool.listed
        assert tool.listed == (not retiring and not retired_by_family)


def test_the_record_type_endpoint_lists_the_resolved_types_and_needs_a_signed_in_caller(client, admin_token):
    assert client.get("/api/v1/system/modules/mcp-record-types").status_code == 401
    response = client.get("/api/v1/system/modules/mcp-record-types", headers=auth_headers(admin_token))
    assert response.status_code == 200
    by_type = {entry["record_type"]: entry for entry in response.json()}
    assert {item.record_type for item in (*build_core_mcp_record_type_manifest(), *build_mcp_record_type_manifest())} == set(by_type)
    risk = by_type["risk"]
    assert risk["module"] == "risk_management" and risk["id_param"] == "risk_id"
    assert risk["operations"]["list"] == "risk_management_list_risks" and risk["moves"] == {"transition": "risk_management_transition_risk"}


def test_the_tool_endpoint_carries_each_tools_record_type_and_whether_it_is_listed(client, admin_token):
    response = client.get("/api/v1/system/modules/mcp-tools", headers=auth_headers(admin_token))
    by_name = {entry["name"]: entry for entry in response.json()}
    entry = by_name["risk_management_get_risk"]
    retires = registry.get_module_registry()["risk_management"].mcp_record_types["risk"].retire_typed_tools
    assert entry["record_type"] == "risk" and entry["record_operation"] == "get" and entry["listed"] is (not retires)
    assert by_name["risk_management_list_risk_versions"]["record_type"] == ""


@needs_mcp_server_sources
def test_every_preset_names_known_toolsets_and_lists_no_more_tools_than_its_cap():
    module = _toolsets_module()
    modules = set(registry.get_module_registry())
    hand_written: dict[str, int] = {}
    for toolset in module.HAND_WRITTEN_TOOLSETS.values():
        hand_written[toolset] = hand_written.get(toolset, 0) + 1
    counts: dict[str, int] = dict(hand_written)
    for tool in [*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest()]:
        if tool.listed:
            counts[tool.toolset] = counts.get(tool.toolset, 0) + 1
    always = {key for key, toolset in module.CORE_TOOLSETS.items() if toolset.always}
    with_modules = {key for key, toolset in module.CORE_TOOLSETS.items() if toolset.with_modules}
    for preset in module.PRESETS.values():
        unknown = set(preset.toolsets) - set(module.CORE_TOOLSETS) - modules
        assert not unknown, f"preset {preset.key!r} names unknown toolsets {sorted(unknown)}"
        included = {*preset.toolsets, *always, *(with_modules if set(preset.toolsets) & modules else set())}
        total = sum(counts.get(name, 0) for name in included)
        assert total <= module.PRESET_TOOL_CAP, f"preset {preset.key!r} lists {total} tools; the cap is {module.PRESET_TOOL_CAP}"


@needs_mcp_server_sources
def test_a_preset_name_does_not_collide_with_a_module_key_unless_it_means_that_module():
    module = _toolsets_module()
    for preset in module.PRESETS.values():
        if preset.key in registry.get_module_registry():
            assert preset.key in preset.toolsets, f"preset {preset.key!r} shares a module's name without selecting it"
