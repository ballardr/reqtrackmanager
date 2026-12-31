#!/usr/bin/env python3
"""
Module: check_unsaved_warning

Fails when frontend source other than `hooks/useUnsavedWarning.ts` listens for `beforeunload`, so every editor, dialog
and grid asks the browser before a tab closes through one hook (docs/ux-style-guide.md, "Pattern: editor saving"). The
baseline is empty.

A hand-written listener drifts from the shared rule (an editor with a browser draft asks only when the draft could not be
kept), so the one hook owns the event. Stories and tests are not checked.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
OWNER = "hooks/useUnsavedWarning.ts"

LISTENER = re.compile(r"""(?:add|remove)EventListener\(\s*["']beforeunload["']|\bonbeforeunload\b""")


def violations() -> list[str]:
    """Returns `path:line: message` for every use of `beforeunload` outside the shared hook."""
    found = []
    for path in sorted([*SRC.rglob("*.ts"), *SRC.rglob("*.tsx")]):
        relative = path.relative_to(SRC).as_posix()
        if relative == OWNER or path.name.endswith((".stories.tsx", ".stories.ts", ".test.tsx", ".test.ts")):
            continue
        text = path.read_text(encoding="utf-8")
        for match in LISTENER.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.append(f"{relative}:{line}: listens for beforeunload; use useUnsavedWarning.")
    return found


def main() -> int:
    """Prints each offending listener and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
