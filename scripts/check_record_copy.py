#!/usr/bin/env python3
"""
Module: check_record_copy

Fails when a record detail page renders `RecordHeader` (frontend/src/components/RecordHeader.tsx) without a `copy`
prop, unless the file is named in `EXEMPT` with the reason the page's record cannot be copied (docs/ux-style-guide.md,
"Pattern: copy a record"). `copy` makes the header offer the Copy row, which the server leaves out for a type or a
person that cannot copy, so a page never decides that itself.

Checks `frontend/src/**/*.tsx`, stories and `RecordHeader.tsx` excluded. The baseline is empty: every exemption carries
its reason, and an exemption for a file that has since gained `copy` also fails so the list stays current.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

# File (relative to frontend/src) -> why its header's record is not copied.
EXEMPT = {
    "modules/workflow_capture/WorkflowDetailPage.tsx": "its own Copy workflow row opens a dialog with the choices a workflow copy has (the content to copy, Replaces this workflow); the generic route and the `copy_record` tool use the same copier",
    "components/ReportLayoutDesigner.tsx": "a report layout is a designer document saved by its own Publish step, not a registered record type",
    "components/ReportPackEditor.tsx": "a report pack is a designer document, not a registered record type",
    "modules/traceability/ProfilePage.tsx": "a governance profile is configuration copied by the policy export and import",
    "modules/compliance/StandardWorkspacePage.tsx": "a standard is imported from a file, not a registered record type",
    "modules/compliance/ProjectComplianceDetail.tsx": "a project requirement is derived from a standard (`not_copyable`)",
    "modules/architecture/BaselineDetailPage.tsx": "a baseline is a frozen snapshot of the architecture, not a registered record type",
    "modules/decisions/comparisons/ComparisonVersionPage.tsx": "a version is a frozen conclusion; the comparison itself is copied from its own page",
    "pages/OrgAdminPage.tsx": "an administration shell, not a record",
    "pages/ProjectAdminPage.tsx": "an administration shell, not a record",
    "pages/ManagedGroupsPage.tsx": "a group is not a registered record type",
}

_OPEN = re.compile(r"<RecordHeader\b")
_COPY = re.compile(r"\bcopy=")


def _elements(text: str) -> list[tuple[int, str]]:
    """Returns `(start offset, source)` of every `<RecordHeader ... />` element in the text.

    Args:
        text: The source of one `.tsx` file.
    """
    found = []
    for match in _OPEN.finditer(text):
        depth = 0
        i = match.end()
        while i < len(text):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif depth == 0 and (text.startswith("/>", i) or ch == ">"):
                found.append((match.start(), text[match.start() : i + 1]))
                break
            i += 1
    return found


def headers_without_copy(text: str) -> list[int]:
    """Returns the line of each `RecordHeader` in the text that passes no `copy`.

    Args:
        text: The source of one `.tsx` file.
    """
    return [text.count("\n", 0, start) + 1 for start, source in _elements(text) if not _COPY.search(source)]


def violations() -> list[str]:
    """Returns `path:line: problem` for each header with no `copy` and no exemption, and each stale exemption."""
    found = []
    seen = set()
    for path in sorted(SRC.rglob("*.tsx")):
        if path.name.endswith(".stories.tsx") or path.name == "RecordHeader.tsx":
            continue
        rel = path.relative_to(SRC).as_posix()
        text = path.read_text(encoding="utf-8")
        if not _elements(text):
            continue
        seen.add(rel)
        lines = headers_without_copy(text)
        if rel in EXEMPT and not lines:
            found.append(f"{rel}: exempt in scripts/check_record_copy.py but passes `copy`; remove the exemption")
        elif rel not in EXEMPT:
            found.extend(f"{rel}:{line}: RecordHeader has no `copy` (pass it, or name the file in EXEMPT with its reason)" for line in lines)
    for rel in sorted(set(EXEMPT) - seen):
        found.append(f"{rel}: exempt in scripts/check_record_copy.py but renders no RecordHeader; remove the exemption")
    return found


def main() -> int:
    """Prints each offending header and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
