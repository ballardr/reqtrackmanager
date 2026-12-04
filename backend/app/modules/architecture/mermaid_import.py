"""
Module: modules.architecture.mermaid_import

Turns pasted Mermaid text into lines of the diagram text format, for the person to preview and apply like any other text.

Responsibilities:
- Recognise the Mermaid diagram kind from its header (`flowchart` or `graph` gives a block diagram, `stateDiagram-v2` a state
  machine diagram) and refuse any other kind, or one that does not belong to the diagram being edited.
- Run the matching reader (`mermaid_import_flow`, `mermaid_import_state`) and write its lines in the text format.
- Join the lines to the text being edited, so the preview shows them as creates beside what the diagram already holds.

Design decisions:
- One way and nothing is stored: the result is text, and the normal preview and apply (`diagram_text_routes`) are the only
  writers, so each record goes through its own create rules, roles and audit event.
- The imported lines are appended to the current text, never replacing it, because a line missing from a text is a removal.
- Pure: no database and no framework. The types that exist are passed in by the caller.

Dependencies: `mermaid_import_common`, `mermaid_import_flow`, `mermaid_import_state`, `diagram_text_syntax`,
`diagram_text_parser` (the text limits).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.modules.architecture.diagram_text_parser import MAX_CHARS, MAX_LINES
from app.modules.architecture.diagram_text_syntax import BLOCK, STATE, write_line
from app.modules.architecture.mermaid_import_common import (
    SUPPORTED_KINDS,
    Converted,
    Handles,
    MermaidError,
    Report,
    handles_in,
    split_statements,
)
from app.modules.architecture.mermaid_import_flow import convert_flowchart
from app.modules.architecture.mermaid_import_state import convert_state_diagram

_FLOWCHART_HEADER = re.compile(r"(?:flowchart|graph)(?:-elk)?(?:\s+(?:TB|TD|BT|RL|LR))?", re.IGNORECASE)
_STATE_HEADER = re.compile(r"stateDiagram(?:-v2)?", re.IGNORECASE)
_MARK = "# Imported from Mermaid"


def convert_mermaid(
    source: str, target_kind: str, current_text: str, element_type: str | None, connection_type: str | None,
    connection_types: Sequence[str],
) -> Converted:
    """Reads a Mermaid source into text lines for a diagram of `target_kind`.

    Args:
        source: The pasted Mermaid text.
        target_kind: `block` or `state`, the kind of the diagram the text is for.
        current_text: The text being edited, whose handles the new ones must not reuse.
        element_type: The type name every new element takes (block diagrams).
        connection_type: The type name a new connection takes unless its label names another type (block diagrams).
        connection_types: The names of the connection types the project may use.

    Returns:
        The lines, the findings and the counts.

    Raises:
        MermaidError: When the source is empty or too large, is not a flowchart or state diagram, does not match
            `target_kind`, has nothing to import, or a type a block diagram needs was not chosen.
    """
    report = Report()
    statements = split_statements(source, report)
    header, body = statements[0].text, statements[1:]
    handles = Handles(handles_in(current_text))
    if _FLOWCHART_HEADER.fullmatch(header):
        if target_kind != BLOCK:
            raise MermaidError("This is a flowchart. A flowchart imports into a block diagram, not a state machine diagram.")
        if not element_type:
            raise MermaidError("Choose the element type the nodes become.")
        converted = convert_flowchart(body, report, handles, element_type, connection_type or "", connection_types)
        if converted.counts["connection"] and not connection_type:
            raise MermaidError("Choose the connection type the arrows become.")
        if not converted.counts["element"]:
            raise MermaidError("The flowchart has no nodes to import.")
    elif _STATE_HEADER.fullmatch(header):
        if target_kind != STATE:
            raise MermaidError("This is a state diagram. A state diagram imports into a state machine diagram, not a block diagram.")
        converted = convert_state_diagram(body, report, handles)
        if not converted.counts["state"]:
            raise MermaidError("The state diagram has no states to import.")
    else:
        raise MermaidError(f"The Mermaid text must start with a flowchart or state diagram header. Supported: {SUPPORTED_KINDS}.")
    converted.findings.sort(key=lambda finding: finding.line)
    return converted


def merge_text(current: str, converted: Converted) -> tuple[str, int]:
    """The text being edited with the converted lines added at its end.

    Args:
        current: The text being edited (it may be empty).
        converted: What `convert_mermaid` gave.

    Returns:
        The new text, and the 1-based line the added lines start on (their comment).

    Raises:
        MermaidError: When the result would pass the text limits.
    """
    base = current.rstrip("\n") + "\n" if current.strip() else f"@diagram {converted.kind}\n"
    added = [_MARK, *(write_line(line) for line in converted.lines)]
    text = base + "\n".join(added) + "\n"
    if len(text) > MAX_CHARS or text.count("\n") > MAX_LINES:
        raise MermaidError(f"The diagram text would pass its limit of {MAX_LINES:,} lines or {MAX_CHARS:,} characters.")
    return text, base.count("\n") + 1
