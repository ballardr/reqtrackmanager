#!/usr/bin/env python3
"""
Module: check_label_case

Fails when a label a module registers on the frontend is not in sentence case.

Responsibilities:
- Read every `label: "..."` string literal in `frontend/src/modules/*/module.ts`: administration sections,
  settings groups, organisation resource sections, tabs and navigation entries. Each is judged by one rule: only the
  first word is capitalised, apart from acronyms and product names (`PROPER`).
- Skip the create-menu entries (`render: (props) => createElement(Create...)`), which name one record type and keep the
  record type's capitals, and a label equal to a module's own name (`name="..."` in `backend/app/modules/*/module.py`),
  which is a proper name wherever the module stands for itself.
- A label that must keep its capitals carries `label-case-ok: <reason>` on its line or the line above.

Design decisions:
- The backend registry (navigation entries, sub-components, configuration sections, roles, state labels) is judged by
  `backend/tests/test_module_names.py`, which reads the live registry; this script covers the frontend source the
  registry cannot see. The baseline is empty.

External dependencies: none (standard library).

Run from the repository root. Exits 1 and prints `path:line: label` for each finding.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "frontend" / "src" / "modules"
BACKEND_MODULES = ROOT / "backend" / "app" / "modules"
MARKER = "label-case-ok"
PROPER = frozenset({"Structurizr", "Mermaid", "Jira", "ServiceNow", "Gitea", "OpenID", "Markdown"})
LABEL = re.compile(r'\blabel:\s*"([^"\\]*)"')
CREATE_ENTRY = re.compile(r"createElement\(Create")
MODULE_NAME = re.compile(r'^    name="([^"]+)",$', re.MULTILINE)


def module_names() -> frozenset[str]:
    """The registered module names (`name=` of each `ModuleDefinition`), proper names that keep their capitals."""
    names: set[str] = set()
    for path in BACKEND_MODULES.glob("*/module.py"):
        names.update(MODULE_NAME.findall(path.read_text(encoding="utf-8")))
    return frozenset(names)


def is_sentence_case(label: str, allowed: frozenset[str]) -> bool:
    """Whether `label` capitalises only its first word, apart from acronyms, `PROPER` words and `allowed` labels.

    Args:
        label: The text a person reads.
        allowed: Whole labels exempt from the rule (module names).

    Returns:
        True when every later word is lower case, an acronym, a number or a proper name.
    """
    if label in allowed:
        return True
    for word in re.split(r"[ /]", label)[1:]:
        core = word.strip("(),:;")
        if not core or core == "&" or core in PROPER:
            continue
        if core[0].isupper() and not (core.isupper() and len(core) > 1):
            return False
    return True


def source_findings(lines: list[str], allowed: frozenset[str]) -> list[tuple[int, str]]:
    """`(line number, label)` for each label in `lines` that is not in sentence case.

    Args:
        lines: The source lines of one `module.ts`.
        allowed: Whole labels exempt from the rule (module names).
    """
    found: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        if CREATE_ENTRY.search(line) or MARKER in line or (number > 1 and MARKER in lines[number - 2]):
            continue
        found.extend((number, label) for label in LABEL.findall(line) if not is_sentence_case(label, allowed))
    return found


def findings() -> list[str]:
    """`path:line: label` for each registered label in the repository that is not in sentence case."""
    allowed = module_names()
    found: list[str] = []
    for path in sorted(MODULES.glob("*/module.ts")):
        lines = path.read_text(encoding="utf-8").splitlines()
        found.extend(f"{path.relative_to(ROOT)}:{number}: {label}" for number, label in source_findings(lines, allowed))
    return found


def main() -> int:
    """Prints each finding; returns 1 when there is any."""
    problems = findings()
    for problem in problems:
        print(problem)
    if problems:
        print(f"\n{len(problems)} label(s) not in sentence case (docs/ux-style-guide.md, 'Pattern: names and labels').")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
