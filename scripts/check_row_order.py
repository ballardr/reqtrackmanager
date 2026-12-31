#!/usr/bin/env python3
"""
Module: check_row_order

Fails when a screen changes the order of rows with a control of its own instead of the shared drag handle
(docs/ux-style-guide.md, "Pattern: row reorder"). Two signs are read in `frontend/src/**/*.ts(x)`, comments excluded:

- a label that is a one-step move ("Move up", `Move ${name} down`), in a literal or in JSX text;
- a move by direction (the type `"up" | "down"`), which only such a control needs: a drop sends a position.

Design notes:
- `components/RowReorder.tsx` draws the handle's own menu of moves, and is the one place that may name them. Stories and
  `testing/` press those menu rows, so they are not read.
- "Move up one level" (a change of parent) is not a move among rows and does not match.
- A control that is not a list's order carries `row-order-ok: <reason>` on its line or the line above.

Run from the repository root. Exits 1 and prints `path:line: text` for each finding.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_status_wording import _blank_comments  # noqa: E402 - the scripts directory is not a package

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
OWNER = "components/RowReorder.tsx"
MARKER = re.compile(r"row-order-ok: \w")
LABEL = re.compile(r"""(["'`])Move (?:[^"'`\n]* )?(?:up|down)\1|>\s*Move (?:[^<>\n]* )?(?:up|down)\s*<""")
DIRECTION = re.compile(r"""(?<!\| )["']up["'] \| ["']down["'](?! \|)|(?<!\| )["']down["'] \| ["']up["'](?! \|)""")


def scan(source: str) -> list[tuple[int, str]]:
    """Returns `(line, text)` for each control of a source that moves a row by one step.

    Args:
        source: The content of one `.ts` or `.tsx` file.
    """
    lines = source.splitlines()
    code = _blank_comments(source)
    found = []
    for pattern in (LABEL, DIRECTION):
        for match in pattern.finditer(code):
            line = code.count("\n", 0, match.start()) + 1
            if not any(MARKER.search(near) for near in lines[max(0, line - 2):line]):
                found.append((line, match.group(0).strip()))
    return sorted(found)


def violations(src: Path = SRC) -> list[str]:
    """Returns one message for each control that moves a row without the drag handle.

    Args:
        src: The frontend source directory.
    """
    found = []
    for path in sorted(src.rglob("*.ts*")):
        name = path.relative_to(src).as_posix()
        if path.suffix not in {".ts", ".tsx"} or name == OWNER or ".stories." in name or name.startswith("testing/"):
            continue
        found += [f"frontend/src/{name}:{line}: {text}" for line, text in scan(path.read_text(encoding="utf-8"))]
    return found


def main() -> int:
    """Prints each problem and returns 1 when there is any."""
    problems = violations()
    for problem in problems:
        print(problem)
    if problems:
        print(
            f"\n{len(problems)} control(s) move a row without the drag handle; use `RowReorder` with a `ReorderGrip`, or mark a control "
            "that does not order a list `row-order-ok: <reason>`.",
            file=sys.stderr,
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
