#!/usr/bin/env python3
"""
Module: check_unavailable_reason

Fails when a switch can be unavailable without saying why (docs/ux-style-guide.md, "Pattern: unavailable control"): a
`ToggleSwitch` or `ToggleField` in `frontend/src/**/*.tsx`, stories excluded, that takes `disabled` and no
`unavailableReason`.

Design notes:
- A switch that is unavailable only while its own request runs has no reason to give. It is marked
  `switch-reason-ok: <reason>` in a comment inside its tag or on one of the two lines above it.
- The tag is read with the reader of `check_field_help`, so an arrow function in an attribute does not end it early.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_field_help import element_end  # noqa: E402 - the scripts directory is not a package

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

SWITCH = re.compile(r"<(ToggleSwitch|ToggleField)(?=[\s/>])")
DISABLED = re.compile(r"(?<![\w-])disabled(?![\w-])")
REASON = re.compile(r"(?<![\w-])unavailableReason=")
MARKER = re.compile(r"switch-reason-ok: \w")


def scan(text: str) -> list[int]:
    """Returns the line of each switch in a source that can be unavailable and gives no reason."""
    lines = text.splitlines()
    found = []
    for match in SWITCH.finditer(text):
        tag = text[match.start():element_end(text, match.end())]
        line = text.count("\n", 0, match.start()) + 1
        marked = MARKER.search(tag) or any(MARKER.search(near) for near in lines[max(0, line - 3):line])
        if DISABLED.search(tag) and not REASON.search(tag) and not marked:
            found.append(line)
    return found


def violations() -> list[str]:
    """Returns one message for each switch that can be unavailable without a reason."""
    return [
        f"{path.relative_to(ROOT).as_posix()}:{line}: a switch takes `disabled` and gives no reason; pass `unavailableReason`, or mark "
        "one that waits for its own request `switch-reason-ok: <reason>`."
        for path in sorted(SRC.rglob("*.tsx"))
        if not path.name.endswith(".stories.tsx")
        for line in scan(path.read_text(encoding="utf-8"))
    ]


def main() -> int:
    """Prints each problem and returns 1 when there is any."""
    problems = violations()
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
