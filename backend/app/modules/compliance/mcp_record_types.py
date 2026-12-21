"""
Module: modules.compliance.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the compliance module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "compliance_evidence": McpRecordType(
        label="Compliance evidence",
        summary="Evidence that a compliance requirement or required action is met.",
        list_tool="list_evidence",
        create_tool="create_evidence",
        update_tool="update_evidence",
        moves={"archive": "archive_evidence", "unarchive": "unarchive_evidence", "revalidate": "revalidate_evidence"},
        retire_typed_tools=True,
    ),
}

#: Types the generic record tools do not reach, with the reason.
NO_MCP_RECORD_TYPE: Mapping[str, str] = {
    "compliance_requirement": (
        "A requirement of a standard is created and edited inside one version of its standard, so each tool names the "
        "standard and the version as well as the requirement."
    ),
    "project_compliance_requirement": (
        "A project's assessment of a requirement is addressed by the project's standard assignment and the requirement, "
        "two identifiers in every route."
    ),
    "compliance_required_action_assessment": (
        "An assessment of a required action is addressed by the standard assignment, the requirement and the assessment, "
        "three identifiers in every route."
    ),
}
