"""
Module: modules.architecture.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the architecture module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "architecture_element": McpRecordType(
        label="Architecture element",
        summary="A component, actor or other element of an architecture.",
        list_tool="list_elements", get_tool="get_element",
        create_tool="create_element",
        update_tool="update_element",
        moves={"change_status": "change_element_status", "archive": "archive_element", "unarchive": "unarchive_element"},
        retire_typed_tools=True,
    ),
    "architecture_connection": McpRecordType(
        label="Architecture connection",
        summary="A connection between architecture elements.",
        list_tool="list_connections", get_tool="get_connection",
        create_tool="create_connection",
        update_tool="update_connection",
        moves={"change_status": "change_connection_status", "archive": "archive_connection", "unarchive": "unarchive_connection"},
        retire_typed_tools=True,
    ),
    "architecture_diagram": McpRecordType(
        label="Architecture diagram",
        summary="A diagram that shows architecture elements and their connections.",
        list_tool="list_diagrams", get_tool="get_diagram",
        create_tool="create_diagram",
        retire_typed_tools=True,
    ),
    "architecture_state_machine_diagram": McpRecordType(
        label="State machine diagram",
        summary="A diagram of the states and transitions of a subject.",
        list_tool="list_state_machine_diagrams", get_tool="get_state_machine_diagram",
        create_tool="create_state_machine_diagram",
        update_tool="update_state_machine_diagram",
        moves={
            "change_status": "change_state_machine_status",
            "archive": "archive_state_machine_diagram",
            "unarchive": "unarchive_state_machine_diagram",
        },
        retire_typed_tools=True,
    ),
    "architecture_state": McpRecordType(
        label="Architecture state",
        summary="A state in a state machine diagram.",
        list_tool="list_states", get_tool="get_state",
        update_tool="update_state",
        retire_typed_tools=True,
    ),
}
