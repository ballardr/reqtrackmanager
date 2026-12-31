"""
Module: services.mcp_core_record_guidance

The guidance for the generic record tools written in `mcp-server/server.py` (the `records` toolset), shown first in the
generated reference of the agent skill.

Responsibilities:
- `RECORD_MCP_GUIDANCE`: how to find, read, create, edit, move and comment on records of any type.

Design decisions:
- The tools are in `server.py`, not declared here, because each resolves a record type's own tool from the module manifest
  at call time (`ModuleDefinition.mcp_record_types`); nothing here widens access, since every call runs the route the
  typed tool runs.

Dependencies: none.
"""

from __future__ import annotations

RECORD_MCP_GUIDANCE = (
    "Records of any module: `list_record_types` names the record types the project's modules offer, with what each can "
    "do, and `describe_record_type` gives one type's fields (as JSON Schema) and its moves. Then `list_records`, "
    "`get_record`, `create_record`, `update_record` (an omitted field keeps its value) and `transition_record` (a move "
    "the type offers, for example `propose` or `retire`) work for the type, each taking `record_type`. Read the type's "
    "description first, so a field value is one the type accepts; the route refuses anything else with its reason. A move "
    "into an approved state follows the record type's approval rules and, for an AI client, the project's AI-approval "
    "opt-in. `list_record_comments` and `add_record_comment` read and write a record's comments; `get_record_by_code` "
    "finds a record from its code (`RSK-003`), `copy_record` copies one, and `withdraw_record`, `archive_record`, "
    "`reinstate_record`, `restart_record` and `reopen_record` end or resume it. Requirements, change requests and "
    "actions keep their own tools.\n\n"
    "What a project expects of a record: its rules can ask for links (a requirement derived from another, a decision that "
    "resolves a question) and for fields. `get_record_expectations` says what for a record type, before you create one, and "
    "for one record what it still lacks. Find the records the new one relates to while you have the context, and pass them as "
    "`links` to `create_record` or `create_requirement`, which store the record and its links together or not at all. A "
    "create, a copy and a new link return `outstanding` when something is still expected. Link only to a record that truly "
    "relates to this one, and confirm it with the person or say which links you made. When a search finds none, leave the gap "
    "and report it: a link made only to "
    "satisfy a rule makes coverage read as complete when it is not."
)
