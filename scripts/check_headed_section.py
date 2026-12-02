#!/usr/bin/env python3
"""
Module: check_headed_section

Fails when a frontend settings or dialog screen draws its own group heading, so every headed group of settings has the same
heading size, help button, actions slot and separating rule (docs/ux-style-guide.md, "Pattern: headed settings group").
The baseline is empty; the exemptions below each carry their reason.

Checks `frontend/src/**/*.tsx` (stories and tests excluded) for a hand-written group heading, `<h3 style={{ margin: 0 }}>`,
outside the files whose headings belong to content rather than to a group of settings. Use `HeadedSection`
(`components/HeadedSection.tsx`) for the group, with `actions` for its Add button and `titleExtra` for a pill.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

# file (relative to frontend/src) -> why its headings are not settings groups
EXEMPT = {
    "components/HeadedSection.tsx": "implements the shared heading",
    "components/LicencesPanel.tsx": "the title of one licence card in a read-only inventory",
    "components/ReportViewer.tsx": "a section title inside rendered report output",
    "modules/context_strategy/OpenQuestionRegisterReportView.tsx": "a heading inside report output",
    "modules/context_strategy/PainPointPrioritisationReportView.tsx": "a heading inside report output",
    "modules/stakeholders/PowerInterestGridReportView.tsx": "a heading inside report output",
    "modules/compliance/OrgComplianceWidgets.tsx": "dashboard widget titles with their own card layout",
    "modules/compliance/OrgComplianceOutstandingPanel.tsx": "outstanding-work lists headed by a count",
    "modules/compliance/OutstandingPanel.tsx": "outstanding-work lists headed by a count",
    "modules/compliance/RequirementAssessmentPanel.tsx": "record assessment sections laid out as record content",
    "modules/compliance/VersionWorkspace.tsx": "a record workspace heading with its own toolbar",
}
GROUP_HEADING = re.compile(r"<h3 style=\{\{ margin: 0 \}\}")


def violations() -> list[str]:
    """Returns `path:line: message` for every hand-written group heading outside the exempt files."""
    found = []
    for path in sorted(SRC.rglob("*.tsx")):
        relative = path.relative_to(SRC).as_posix()
        if path.name.endswith((".stories.tsx", ".test.tsx")) or relative in EXEMPT:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if line.lstrip().startswith(("//", "*", "/*")):
                continue
            if GROUP_HEADING.search(line):
                found.append(f"{relative}:{number}: hand-written group heading; use HeadedSection.")
    return found


def main() -> int:
    """Prints each offending line and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
