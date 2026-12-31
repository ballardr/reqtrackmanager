#!/usr/bin/env python3
"""
Module: checkout_tests

Selects the backend tests that skipped themselves because the backend image holds only `backend/`, so CI can run them
against the whole repository, and fails when one of them still finds no repository.

Why: many backend tests read other parts of the repository (the front end's sources, the check scripts, the workflow
files). In the image they skip, and a skip leaves the pipeline green, so without a second run nothing in CI runs them.

Responsibilities:
- `select REPORT`: print, one per line, a pytest selector for each test the report shows as skipped (parameters left
  out, since a parameter list read from the repository is empty without it; the whole file for a module-level skip).
- `verify REPORT`: exit 1 when a test of the second run skipped for want of the repository or of `git`.

Design decisions: the selection is read from the first run's JUnit report, so a new test that reads the repository is
included without being listed anywhere. A skip for a missing tool that another step provides (restic, Docker) is allowed.

Used by: the backend job in `.github/workflows/ci.yml`; `backend/tests/test_checkout_tests.py`. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"

#: A skip reason that says part of the repository, or the `git` that reads it, is missing.
_NO_CHECKOUT = re.compile(
    r"\b(repository|frontend|mcp-server|documentation|docs/|perf/|observability/|scripts/|tests/container|git\b)"
    r".*\bnot (available|visible|mounted)",
    re.IGNORECASE,
)


def read_skips(report: Path) -> list[tuple[str, str, str]]:
    """Reads the skipped tests of a pytest JUnit report.

    Args:
        report: The JUnit XML file.

    Returns:
        (classname, name, reason) of each skipped test, in the order of the report.

    Raises:
        ValueError: When the file declares a document type or an entity (a JUnit report never does).
    """
    text = report.read_text(encoding="utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(f"{report}: a JUnit report has no document type declaration or entity.")
    # No DOCTYPE or ENTITY means no external entity and no entity expansion, which is what the rule guards.
    root = ET.fromstring(text)  # nosemgrep: python.lang.security.use-defused-xml-fromstring.use-defused-xml-fromstring
    skips = []
    for case in root.iter("testcase"):
        skipped = case.find("skipped")
        if skipped is not None:
            reason = f"{skipped.get('message', '')} {skipped.text or ''}"
            skips.append((case.get("classname", ""), case.get("name", ""), reason))
    return skips


def selector(classname: str, name: str, backend: Path = BACKEND) -> str:
    """Builds the pytest selector of one test.

    Args:
        classname: The JUnit class name: the dotted module, followed by the test class if there is one. Empty for a
            module-level skip, whose `name` is the dotted module.
        name: The test's name, with its parameters.
        backend: The folder the selector is relative to.

    Returns:
        `path::[Class::]test`, or the path alone for a module-level skip.

    Raises:
        ValueError: When no file of the backend matches the name.
    """
    parts = (classname or name).split(".")
    for end in range(len(parts), 0, -1):
        path = Path(*parts[:end]).with_suffix(".py")
        if (backend / path).is_file():
            if not classname:
                return path.as_posix()
            return "::".join([path.as_posix(), *parts[end:], name.split("[", 1)[0]])
    raise ValueError(f"No test file of the backend matches {classname or name!r}.")


def main(argv: list[str] | None = None) -> int:
    """Runs one of the two commands.

    Args:
        argv: The arguments, without the program name; the process's own when omitted.

    Returns:
        0, or 1 when `select` finds no skipped test or `verify` finds one skipped for want of the repository.
    """
    parser = argparse.ArgumentParser(description="Select or verify the backend tests that need the whole repository.")
    parser.add_argument("command", choices=("select", "verify"))
    parser.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    skips = read_skips(args.report)
    if args.command == "select":
        selected = sorted({selector(classname, name) for classname, name, _ in skips})
        print("\n".join(selected))
        return 0 if selected else 1
    missing = [f"{classname}::{name}: {reason.strip()[:200]}" for classname, name, reason in skips if _NO_CHECKOUT.search(reason)]
    for line in missing:
        print(line, file=sys.stderr)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
