#!/usr/bin/env python3
"""
Module: check_module_ownership

Fails when a file outside a module's own directories has exactly one module as its subject, and writes the inventory of
every such file.

Why: the modular feature system exists so a module's code, tests, stories, specs and seed data can be moved or removed
with its directory. A module test left in `backend/tests/`, a Playwright spec of one module in the shared workflow
folder or module data inside a core script hides the module's behaviour from its own run and couples core to it.

Responsibilities:
- Find each tracked source file outside the module-owned locations (`backend/app/modules/<key>/`,
  `frontend/src/modules/<key>/`, `tests/playwright/tests/modules/<key>/`) and read which modules it refers to: an import
  of a module package, a `modules/<key>` address (API or screen) in code, or a module key in its file name.
- Treat a file whose references are dominated by one module as that module's file: it must move into the module, or carry
  a `module-ownership-ok: <reason>` line saying why it is a core file that uses the module as one fixture.
- Fail on a marker in a file that does not have one module as its subject, so a reason cannot go stale.
- `--inventory` prints the generated `docs/module-file-ownership.md`; `--write-inventory` writes it.

Design decisions:
- A file's subject is the module with at least `DOMINANCE` times the references of any other module (and at least
  `MIN_SCORE` of them); a file that refers to several modules evenly tests a core mechanism across modules and stays
  where it is, and a file that refers to none is core.
- The reason for a core file that uses one module as a fixture is written in the file, not in a list here, so it is read
  with the code and a moved or deleted file takes it along.
- The scan reads code only (imports, string literals, file names), never comments or docstrings, so prose that mentions
  a module does not make it the subject.
- Released database migrations (`backend/alembic/versions/`), documentation and generated output are never scanned.
- The module registry's own files and the composition roots are the generic loading infrastructure and are allowed to
  name every module.

External dependencies: standard library only; run from the repository root (`python3 scripts/check_module_ownership.py`).
"""

from __future__ import annotations

import argparse
import ast
import functools
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "docs" / "module-file-ownership.md"

BACKEND_MODULES = "backend/app/modules"
FRONTEND_MODULES = "frontend/src/modules"
PLAYWRIGHT_MODULES = "tests/playwright/tests/modules"

SCANNED_SUFFIXES = {".py", ".ts", ".tsx", ".mjs", ".js", ".sh", ".yaml", ".yml"}

#: Locations never scanned: released migrations are immutable, and the rest is not source.
SKIPPED_PREFIXES = (
    "backend/alembic/versions/",
    "docs/",
    "graphify-out/",
    "tests/playwright/graphify-out/",
    "frontend/storybook-static/",
    "test-results/",
    "tests/playwright/test-results/",
)

#: The generic loading infrastructure that may name every module (the composition roots and the registries).
INFRASTRUCTURE = frozenset({
    "backend/app/modules/__init__.py",
    "backend/app/modules/registry.py",
    "backend/app/modules/seams.py",
    "backend/app/modules/mcp_param_schema.py",
})

#: Extra file-name tokens that identify a module beyond its key (`workflow-step-types.spec.ts` belongs to Workflow Capture).
NAME_TOKENS: dict[str, tuple[str, ...]] = {
    "workflow_capture": ("workflow_step", "workflow_types", "workflow_settings", "workflow_drawing"),
}

#: A module is a file's subject when its score is at least this many times every other module's, and at least `MIN_SCORE`.
DOMINANCE = 5
MIN_SCORE = 3
#: A file name containing a module key counts as this many references.
NAME_WEIGHT = 10

#: The line a core file carries to say it uses one module as a fixture: `module-ownership-ok: <reason>`.
MARKER = re.compile(r"module-ownership-ok:\s*(\S.*?)\s*(?:\*/|-->)?\s*$", re.M)


@dataclass(frozen=True)
class Finding:
    """One scanned file, how strongly it refers to each module, and the reason it states for staying core.

    Attributes:
        path: Repository-relative path.
        scores: Module key to the number of references (imports, module addresses, name weight), for each module referred to.
        reason: The text after `module-ownership-ok:` in the file, or None.
    """

    path: str
    scores: dict[str, int]
    reason: str | None

    @property
    def modules(self) -> tuple[str, ...]:
        """The module keys the file refers to, sorted."""
        return tuple(sorted(self.scores))

    @property
    def subject(self) -> str | None:
        """The module the file is about: the one whose score dominates every other, else None."""
        ranked = sorted(self.scores.items(), key=lambda item: (-item[1], item[0]))
        if not ranked or ranked[0][1] < MIN_SCORE:
            return None
        if len(ranked) > 1 and ranked[0][1] < DOMINANCE * ranked[1][1]:
            return None
        return ranked[0][0]


def module_keys() -> list[str]:
    """Lists the module keys: each directory of `backend/app/modules/` with a `module.py`.

    Returns:
        The keys, sorted.
    """
    return sorted(p.parent.name for p in (ROOT / BACKEND_MODULES).glob("*/module.py"))


def tracked_files() -> list[str]:
    """Lists the files git tracks, relative to the repository root.

    Returns:
        The paths, in git's order.
    """
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return [line for line in out.split("\n") if line]


def is_module_owned(path: str, keys: Iterable[str]) -> bool:
    """Tells whether a path is inside a module's own directories.

    Args:
        path: Repository-relative path.
        keys: The module keys.

    Returns:
        True when the path is under `<modules root>/<key>/` for one of the three module roots.
    """
    return any(path.startswith(f"{root}/{key}/") for key in keys for root in (BACKEND_MODULES, FRONTEND_MODULES, PLAYWRIGHT_MODULES))


def is_scanned(path: str, keys: Iterable[str]) -> bool:
    """Tells whether a tracked path is a core source file to scan.

    Args:
        path: Repository-relative path.
        keys: The module keys.

    Returns:
        True for a source file outside the module directories, the skipped locations and the loading infrastructure.
    """
    if Path(path).suffix not in SCANNED_SUFFIXES or path.startswith(SKIPPED_PREFIXES) or path in INFRASTRUCTURE:
        return False
    if is_module_owned(path, keys):
        return False
    # The frontend files beside the module folders (`registry.ts`, `types.ts`, their stories) are loading infrastructure.
    return not path.startswith(f"{FRONTEND_MODULES}/")


_TS_COMMENT = re.compile(r"/\*.*?\*/|(?<![:\"'`])//[^\n]*", re.S)


def code_strings(path: str, text: str) -> list[str]:
    """Reads the parts of a file that are code: imports and string literals for Python, text without comments for others.

    Args:
        path: Repository-relative path (its suffix selects the reader).
        text: The file's contents.

    Returns:
        Pieces of code text to search for module addresses and imports; empty for an unparseable Python file.
    """
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        docstrings = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        pieces: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                pieces.append(node.module)
                pieces.extend(f"{node.module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Import):
                pieces.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                pieces.append(node.value)
        return pieces
    return [_TS_COMMENT.sub("", text)]


@functools.cache
def _address(key: str) -> re.Pattern[str]:
    """Builds the pattern that finds a module's address (import path, `modules/<key>` path or `/<key>/` route) in text."""
    return re.compile(rf"(?:\bapp\.modules\.{key}\b|modules/{key}\b|/{key}/)")


def reference_scores(path: str, text: str, keys: list[str]) -> dict[str, int]:
    """Counts how often a core file's code or name refers to each module.

    Args:
        path: Repository-relative path.
        text: The file's contents.
        keys: The module keys.

    Returns:
        Module key to reference count, only for modules referred to at least once.
    """
    scores: dict[str, int] = {}
    stem = re.sub(r"[-.]", "_", Path(path).name.lower())
    named = [k for k in keys if k in stem or any(token in stem for token in NAME_TOKENS.get(k, ()))]
    if not named and not any(f"modules.{key}" in text or f"modules/{key}" in text or f"/{key}/" in text for key in keys):
        return scores
    pieces = code_strings(path, text)
    for key in keys:
        score = NAME_WEIGHT if key in stem or any(token in stem for token in NAME_TOKENS.get(key, ())) else 0
        address = _address(key)
        score += sum(len(address.findall(piece)) for piece in pieces)
        if score:
            scores[key] = score
    return scores


def scan() -> list[Finding]:
    """Reads every core source file and records the modules it refers to.

    Returns:
        A finding for each scanned file that refers to at least one module, in path order.
    """
    keys = module_keys()
    findings: list[Finding] = []
    for path in sorted(tracked_files()):
        if not is_scanned(path, keys):
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        scores = reference_scores(path, text, keys)
        if scores:
            marker = MARKER.search(text)
            findings.append(Finding(path, scores, marker.group(1) if marker else None))
    return findings


def problems(findings: list[Finding]) -> list[str]:
    """Lists what fails the check.

    Args:
        findings: The scan result.

    Returns:
        One message per core file that is about one module and gives no reason, and per reason on a file that is not.
    """
    messages = []
    for f in findings:
        if f.subject and f.reason is None:
            messages.append(
                f"{f.path}: is about module {f.subject!r}; move it into the module, or add a "
                "`module-ownership-ok: <reason>` line saying why it is a core file"
            )
        elif f.reason is not None and f.subject is None:
            messages.append(f"{f.path}: carries a module-ownership-ok reason but is not about one module; remove the line")
    return messages


def inventory(findings: list[Finding]) -> str:
    """Renders the inventory document.

    Args:
        findings: The scan result.

    Returns:
        Markdown: the core files that stay with their reasons, and the core files that use several modules.
    """
    lines = [
        "# Module file ownership",
        "",
        "Generated by `python3 scripts/check_module_ownership.py --write-inventory`; do not edit by hand. A file about one module",
        "lives in that module's directories. The files below are outside them: the first table is about one module and states",
        "why it stays core; the second refers to several modules, so it tests a core mechanism.",
        "",
        "## Core files that use one module as a fixture",
        "",
        "| File | Module | Why it stays core |",
        "| --- | --- | --- |",
    ]
    for f in findings:
        if f.subject and f.reason is not None:
            lines.append(f"| `{f.path}` | {f.subject} | {f.reason} |")
    lines += ["", "## Core files that use several modules", "", "| File | Modules |", "| --- | --- |"]
    for f in findings:
        if not f.subject and len(f.modules) > 1:
            lines.append(f"| `{f.path}` | {', '.join(f.modules)} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Runs the check.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        The exit status: 1 when a file is misplaced or an exemption is stale (or the inventory is out of date), else 0.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--inventory", action="store_true", help="print the inventory document")
    parser.add_argument("--write-inventory", action="store_true", help=f"write {INVENTORY.relative_to(ROOT)}")
    parser.add_argument("--list", action="store_true", help="print every file with its modules")
    args = parser.parse_args(argv)
    findings = scan()
    if args.list:
        for f in findings:
            print(f.path, f.subject or "-", dict(sorted(f.scores.items())))
        return 0
    if args.inventory:
        print(inventory(findings), end="")
        return 0
    if args.write_inventory:
        INVENTORY.write_text(inventory(findings), encoding="utf-8")
        return 0
    messages = problems(findings)
    if not INVENTORY.exists() or INVENTORY.read_text(encoding="utf-8") != inventory(findings):
        messages.append(f"{INVENTORY.relative_to(ROOT)} is out of date; run `python3 scripts/check_module_ownership.py --write-inventory`")
    for message in messages:
        print(message, file=sys.stderr)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main())
