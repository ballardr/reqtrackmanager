"""
Guard: every identifier a hand-written tool requires names a tool that lists it.

A tool that needs a `*_id` the caller cannot look up is unusable: the AI stops or invents a value. Each required identifier
parameter other than the organisation and project the call is made in names, in backticks, a registered tool. The
declared tools get the same guard in `backend/tests/test_mcp_id_discovery.py`.
"""

from __future__ import annotations

import pytest

import server as srv

SCOPE = {"organization_id", "project_id"}


@pytest.mark.asyncio
async def test_every_required_identifier_names_a_tool_that_lists_it():
    tools = await srv.mcp.list_tools()
    names = {tool.name for tool in tools}
    problems = []
    for tool in tools:
        required = set(tool.parameters.get("required", []))
        for name, schema in tool.parameters.get("properties", {}).items():
            if name in required and name.endswith("_id") and name not in SCOPE:
                description = schema.get("description", "")
                if not any(f"`{other}`" in description for other in names if other != tool.name):
                    problems.append(f"{tool.name}.{name}: {description!r}")
    assert not problems, "required identifiers with no tool that lists them:\n" + "\n".join(sorted(problems))
