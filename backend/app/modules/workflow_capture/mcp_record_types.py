"""
Module: modules.workflow_capture.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the workflow_capture module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "workflow": McpRecordType(
        label="Workflow",
        summary="A captured workflow with lanes, stages and steps.",
        list_tool="list_workflows", get_tool="get_workflow",
        create_tool="create_workflow",
        update_tool="update_workflow",
        moves={
            "transition": "transition_workflow",
            "start_revision": "start_revision",
            "publish": "publish_workflow",
            "supersede": "supersede_workflow",
            "archive": "archive_workflow",
            "unarchive": "unarchive_workflow",
        },
        retire_typed_tools=True,
    ),
    "workflow_step": McpRecordType(
        label="Workflow step",
        summary="A step of a workflow.",
        list_tool="list_steps", get_tool="get_step",
        update_tool="update_step",
        moves={"move": "move_step"},
        retire_typed_tools=True,
    ),
}
