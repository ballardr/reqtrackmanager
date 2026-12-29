#!/usr/bin/env python3
"""
Module: check_long_explanations

Fails when a page or panel keeps a long explanation on screen: a muted paragraph of 200 characters or more
(docs/ux-style-guide.md, "Pattern: field help"). A control or a heading is explained by its `(?)`, one or two sentences
beside the thing it explains.

Checks every muted element (`text-muted`) in `frontend/src/**/*.tsx`, stories and dialogs excluded, and reads its text from
the source or from the text catalogue (`strings.<group>.<key>`, also through a constant that names a group).

Design notes:
- A message about a state (`role="status"`, `role="alert"`) is not an explanation and is not checked.
- A text that has to stay is marked `long-text-ok: <reason>` in a comment on the element's line or one of the two above it.
- A text put together at run time counts by its fixed parts.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
CATALOGUE = SRC / "i18n" / "strings.ts"
LIMIT = 200

KEY = re.compile(r"^( +)([A-Za-z_]\w*):\s*(.*)$")
LITERAL = re.compile(r'"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`')
MUTED = re.compile(r"<(p|span|div|small)\b([^<>]*\btext-muted\b[^<>]*)>(.*?)</\1>", re.S)
ALIAS = re.compile(r"const (\w+) = (?:strings|useStrings\(\)|t\(\))((?:\.\w+)+);")
REFERENCE = re.compile(r"(?<![\w.])(\w+)((?:\.\w+)+)")
MARKER = re.compile(r"long-text-ok: \w")
DIALOG = re.compile(r"(Dialog|Modal)\.tsx$")


def catalogue_lengths(text: str) -> dict[str, int]:
    """
    Returns the length of each text of the catalogue by its path (`orgAdmin.linkTypesHint`).

    Args:
        text: The source of the catalogue, one key per line, nested by indentation.
    """
    lengths: dict[str, int] = {}
    stack: list[tuple[int, str]] = []
    for line in text.splitlines():
        match = KEY.match(line)
        if match and (not stack or len(match.group(1)) <= stack[-1][0] or lengths.get(_path(stack)) == 0):
            indent = len(match.group(1))
            while stack and stack[-1][0] >= indent:
                stack.pop()
            stack.append((indent, match.group(2)))
            lengths[_path(stack)] = 0
            line = match.group(3)
        if stack:
            lengths[_path(stack)] += sum(len(a or _fixed(b)) for a, b in LITERAL.findall(line))
    return lengths


def _path(stack: list[tuple[int, str]]) -> str:
    """Returns the dotted path of the innermost key."""
    return ".".join(name for _, name in stack)


def _fixed(template: str) -> str:
    """Returns a template literal without its `${...}` parts."""
    return re.sub(r"\$\{[^{}]*\}", "", template)


def shown_length(body: str, lengths: dict[str, int], aliases: dict[str, str]) -> int:
    """
    Returns how many characters an element's content shows.

    Args:
        body: The source between the element's tags.
        lengths: The catalogue's texts by path.
        aliases: The constants of the file that name a group of the catalogue.
    """
    total = 0
    for expression in re.findall(r"\{([^{}]*)\}", body):
        best = max((len(a or _fixed(b)) for a, b in LITERAL.findall(expression)), default=0)
        for root, rest in REFERENCE.findall(expression):
            path = rest[1:] if root == "strings" else f"{aliases[root]}{rest}" if root in aliases else ""
            best = max(best, lengths.get(path, 0))
        total += best
    while re.search(r"\{[^{}]*\}", body):
        body = re.sub(r"\{[^{}]*\}", "", body)
    return total + len(" ".join(re.sub(r"<[^>]*>", "", body).split()))


def scan(text: str, lengths: dict[str, int]) -> list[tuple[int, int]]:
    """Returns the line and length of each long explanation in a source."""
    aliases = {name: path[1:] for name, path in ALIAS.findall(text)}
    lines = text.splitlines()
    found = []
    for match in MUTED.finditer(text):
        if re.search(r'role="(status|alert)"', match.group(2)):
            continue
        length = shown_length(match.group(3), lengths, aliases)
        line = text.count("\n", 0, match.start()) + 1
        if length >= LIMIT and not any(MARKER.search(near) for near in lines[max(0, line - 3):line]):
            found.append((line, length))
    return found


def violations() -> list[str]:
    """Returns one message for each long explanation on a page or panel."""
    lengths = catalogue_lengths(CATALOGUE.read_text(encoding="utf-8"))
    return [
        f"{path.relative_to(ROOT).as_posix()}:{line}: a permanent explanation of {length} characters; put one or two sentences "
        "in the help of the heading or control it explains, or mark it `long-text-ok: <reason>`."
        for path in sorted(SRC.rglob("*.tsx"))
        if not path.name.endswith(".stories.tsx") and not DIALOG.search(path.name)
        for line, length in scan(path.read_text(encoding="utf-8"), lengths)
    ]


def main() -> int:
    """Prints each problem and returns 1 when there is any."""
    problems = violations()
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
