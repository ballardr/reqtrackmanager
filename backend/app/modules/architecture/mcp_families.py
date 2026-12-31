"""
Module: modules.architecture.mcp_families

Declares which generic MCP tool families reach the architecture module's typed tools: the parts of an element and of a
state machine, the type vocabularies, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights, locks and approval gates apply
unchanged (`registry.McpPart`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "architecture_element": {
        "port": McpPart(
            label="Port", summary="A point on an element where a connection attaches.",
            create_tool="create_port", update_tool="update_port", delete_tool="delete_port",
            retire_typed_tools=True,
        ),
    },
    "architecture_state_machine_diagram": {
        "state": McpPart(
            label="State", summary="A state of the state machine (edit it with `update_record` of type `architecture_state`).",
            create_tool="add_state", delete_tool="delete_state",
            retire_typed_tools=True,
        ),
        "transition": McpPart(
            label="Transition", summary="A move from one state of the state machine to another.",
            create_tool="add_transition", update_tool="update_transition", delete_tool="delete_transition",
            retire_typed_tools=True,
        ),
    },
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "element_types": McpVocabulary(
        label="Element types", summary="The kinds of element a diagram offers.", list_tool="list_element_types",
        retire_typed_tools=True,
    ),
    "connection_types": McpVocabulary(
        label="Connection types", summary="The kinds of connection between elements.", list_tool="list_connection_types",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "Permanent removal of a whole record; it stays a named tool so a client's approval prompt names the action.": (
        "delete_element", "delete_connection", "delete_state_machine_diagram",
    ),
    "A diagram in text form, or a rendering of one, with positioned errors and a preview before it is applied.": (
        "get_diagram_text", "preview_diagram_text", "apply_diagram_text", "get_state_machine_text",
        "preview_state_machine_text", "apply_state_machine_text", "get_diagram_view", "get_state_machine_model",
        "get_state_machine_mermaid",
    ),
    "A query across the project's elements, or an assignment with its own validation.": (
        "list_shared_elements", "set_connection_realisations",
    ),
}
