"""
Module: modules.workflow_capture.mcp_families

Declares which generic MCP tool families reach the workflow_capture module's typed tools: the parts of a workflow, its
type vocabulary, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights, locks and approval gates apply
unchanged (`registry.McpPart`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "workflow": {
        "lane": McpPart(
            label="Lane", summary="A row of the diagram that groups the steps one actor performs.",
            create_tool="add_lane", update_tool="update_lane", delete_tool="delete_lane",
            retire_typed_tools=True,
        ),
        "area": McpPart(
            label="Area", summary="A named region of the diagram that groups steps across lanes.",
            create_tool="add_area", update_tool="update_area", delete_tool="delete_area",
            retire_typed_tools=True,
        ),
        "stage": McpPart(
            label="Stage", summary="A column of the diagram that groups the steps in time order.",
            create_tool="add_stage", update_tool="update_stage", delete_tool="delete_stage",
            retire_typed_tools=True,
        ),
        "flow": McpPart(
            label="Flow", summary="A directed connection from one step to the next.",
            create_tool="add_flow", update_tool="update_flow", delete_tool="delete_flow",
            retire_typed_tools=True,
        ),
        "step": McpPart(
            label="Step", summary="One step of the workflow (edit it with `update_record` of type `workflow_step`).",
            create_tool="add_step", delete_tool="delete_step",
            retire_typed_tools=True,
        ),
        "version": McpPart(
            label="Version", summary="A saved version of the workflow's content.",
            list_tool="list_versions", create_tool="save_version",
            retire_typed_tools=True,
        ),
    },
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "workflow_types": McpVocabulary(
        label="Workflow types", summary="The kinds of workflow a project offers.", list_tool="list_workflow_types",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "Permanent removal of a whole record; it stays a named tool so a client's approval prompt names the action.": (
        "delete_workflow",
    ),
    "A check, preview or read model of one workflow with a result shape of its own.": (
        "check_workflow", "preview_publish", "get_linked_records", "get_related_records", "get_actor_options",
        "list_call_targets",
    ),
    "An operation on a whole workflow with its own options or validation (document import, standard areas, views, copy "
    "options, addresses, a lane's actor).": (
        "add_standard_areas", "set_views", "import_bpmn", "preview_bpmn_import", "copy_workflow", "link_addresses",
        "set_lane_actor",
    ),
}
