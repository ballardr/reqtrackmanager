"""
Module: measure_toolsets

Measures the MCP server's tool list per toolset and per preset: how many tools, and how large their definitions are in
tokens. The figures in `docs/mcp-server.md` ("Measured tool counts") come from this script.

Responsibilities:
- Register the tools of this server and the backend's module manifest in-process, exactly as a connection sees them.
- Count the tools of each toolset and preset, and estimate the size of their definitions.
- Print a Markdown table for the documentation.

Design decisions:
- The size is an estimate: the characters of each tool's name, description and input schema divided by four, the
  common approximation for English text and JSON. It compares toolsets with each other and a list with a client's budget;
  it is not any one model's tokenizer count.
- Counts are taken with write mode on (the largest list), whatever `MCP_WRITES_ENABLED` says in this process, by running
  with it set before `server` is imported.
- The manifest is read from a running backend with a token the caller supplies; nothing is stored.

Usage (from `mcp-server/`, with the server's dependencies, for example inside the mcp-server container):
`REQTRACK_API_URL=http://backend:8000 REQTRACK_TOKEN=<access token> python scripts/measure_toolsets.py`

External dependencies: `server` (this package) and a running backend.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

os.environ["MCP_WRITES_ENABLED"] = "true"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
import toolsets  # noqa: E402

CHARACTERS_PER_TOKEN = 4


def _size(tool) -> int:
    """The estimated tokens of one tool definition: its name, description and input schema."""
    text = json.dumps({"name": tool.name, "description": tool.description or "", "inputSchema": tool.parameters or {}})
    return -(-len(text) // CHARACTERS_PER_TOKEN)


async def _measure() -> tuple[dict[str, list[int]], dict[str, list[int]], dict[str, list[int]]]:
    """Registers the manifest and measures the listed tools and the tools a record type's generic tools make unnecessary.

    Returns:
        `(listed, covered, remaining)`: for each toolset the sizes of the listed tools, the sizes of the typed tools that
        a generic family covers, and the sizes of the tools that remain when every covered tool is retired.
    """
    token = os.environ["REQTRACK_TOKEN"]
    headers = {"Authorization": f"Bearer {token}"}
    fetched = await server._fetch_module_tool_manifest(headers)
    if fetched is None:
        raise SystemExit("The backend's tool manifest could not be read: check REQTRACK_API_URL and REQTRACK_TOKEN.")
    specs, record_types, families = fetched
    server._apply_module_tool_manifest(specs)
    server._record_types.update({item.record_type: item for item in record_types})
    server._apply_family_manifest(families)
    covered_names = {spec.name for spec in specs if spec.family and spec.family != "kept_typed"}
    listed: dict[str, list[int]] = defaultdict(list)
    covered: dict[str, list[int]] = defaultdict(list)
    remaining: dict[str, list[int]] = defaultdict(list)
    for tool in await server.mcp.list_tools():
        toolset = server._toolset_of(tool.name) or "(none)"
        listed[toolset].append(_size(tool))
        if tool.name in covered_names:
            covered[toolset].append(_size(tool))
        else:
            remaining[toolset].append(_size(tool))
    return listed, covered, remaining


def _row(label: str, sizes: list[int], saved: list[int]) -> str:
    return f"| {label} | {len(sizes)} | {sum(sizes):,} | {len(saved)} | {sum(saved):,} |"


def main() -> None:
    """Prints the per-toolset and per-preset tables."""
    listed, covered, remaining = asyncio.run(_measure())
    always = [key for key, toolset in toolsets.CORE_TOOLSETS.items() if toolset.always]
    with_modules = [key for key, toolset in toolsets.CORE_TOOLSETS.items() if toolset.with_modules]
    print("| Toolset | Tools | Tokens (estimate) | Tools a family covers | Tokens of those |")
    print("| --- | --- | --- | --- | --- |")
    for name in sorted(listed):
        print(_row(f"`{name}`", listed[name], covered.get(name, [])))
    every = [size for sizes in listed.values() for size in sizes]
    print(_row("**All toolsets**", every, [size for sizes in covered.values() for size in sizes]))
    print(f"\nWith every covered typed tool retired: {sum(len(v) for v in remaining.values())} tools, "
          f"{sum(sum(v) for v in remaining.values()):,} tokens.")
    print()
    print(
        "| Preset | Tools | Tokens (estimate) | Within the cap of " + str(toolsets.PRESET_TOOL_CAP)
        + " | Tools with every family retired | Tokens with every family retired |"
    )
    print("| --- | --- | --- | --- | --- | --- |")
    for preset in toolsets.PRESETS.values():
        has_module = any(name not in toolsets.CORE_TOOLSETS for name in preset.toolsets)
        names = {*preset.toolsets, *always, *(with_modules if has_module else [])}
        sizes = [size for name in names for size in listed.get(name, [])]
        kept = [size for name in names for size in remaining.get(name, [])]
        print(
            f"| `{preset.key}` | {len(sizes)} | {sum(sizes):,} | {'yes' if len(sizes) <= toolsets.PRESET_TOOL_CAP else 'NO'} "
            f"| {len(kept)} | {sum(kept):,} |"
        )


if __name__ == "__main__":
    main()
