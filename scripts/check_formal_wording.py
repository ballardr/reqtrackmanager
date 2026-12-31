#!/usr/bin/env python3
"""
Module: check_formal_wording

Fails when text a person reads uses an informal phrase for which the product has a formal term (CLAUDE.md, "Formal
Wording"; docs/ux-style-guide.md). The text read is that of `check_status_wording`: string literals and JSX text of the
frontend, the texts and API descriptions of the backend and the MCP server, and the documentation; comments, code and
text in backticks are not read.

Design notes:
- `PHRASES` pairs a pattern with the term to write. It holds only phrases that are informal wherever they appear, so a
  match is a finding and not a question. It cannot name every informal phrase; the style guide's checklist keeps a line
  for the reviewer. Add a phrase here when one is found on a screen.
- Demonstration records (`seed_demo.py`) and story sample text are the words of an imagined author, so they are not read.
- A phrase in a sense the pattern does not mean carries `formal-wording-ok: <reason>` on its line or the line above.

Run from the repository root. Exits 1 and prints `path:line: text (write "...")` for each finding.
"""

import re
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_status_wording as reader  # noqa: E402 - the scripts directory is not a package

ROOT = Path(__file__).resolve().parents[1]
MARKER = re.compile(r"formal-wording-ok: \w")
PHRASES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern, re.IGNORECASE), term)
    for pattern, term in (
        (r"\bby hand\b", "manually"),
        (r"\b(?:work(?:s|ed|ing)? (?:it )?out|figur(?:e|es|ed|ing) out)\b", "calculated or determined"),
        (r"\b(?:get|gets|got|getting) rid of\b", "remove"),
        (r"\bwho asked\b", "the requester"),
        (r"\bch(?:oose|oosing|ose|osen) (?:it |them )?away\b", "opt out"),
        (r"\bexcused?\b(?! me)", "exempt"),
        (r"\bnot a choice\b", "the state, with the reason it cannot be changed"),
        (r"\bgr[ae]yed[ -]out\b", "unavailable"),
        (r"\b(?:lots|loads|tons) of\b", "many"),
        (r"\bkick(?:s|ed|ing)? off\b", "start"),
        (r"\b(?:gonna|wanna|gotta|kinda|sorta)\b", "the full words"),
        (r"\bout of the box\b", "by default"),
        (r"\bunder the hood\b", "internally"),
        (r"§ ?\d+(?![\da-z])", "the rule itself: a reader has no document with that section"),
    )
]


def finding(text: str) -> str | None:
    """The formal term for the first informal phrase of a text, or `None` when it has none.

    Args:
        text: Text a person reads; parts in backticks and `${...}` are not judged.
    """
    prose = " ".join(re.split(r"`[^`]*`|\$\{[^}]*\}", text))
    return next((term for pattern, term in PHRASES if pattern.search(prose)), None)


def _marked(lines: list[str], line: int) -> bool:
    """Whether the 1-based line, or the one above it, carries the exemption marker with a reason."""
    return any(MARKER.search(near) for near in lines[max(0, line - 2):line])


def scan(source: str, texts: Callable[[str], list[tuple[int, str]]]) -> list[tuple[int, str, str]]:
    """Returns `(line, text, term)` for each informal phrase in a source.

    Args:
        source: The content of one file.
        texts: Reads the texts of that kind of file as `(line, text)`.
    """
    lines = source.splitlines()
    return [
        (line, " ".join(text.split())[:100], term)
        for line, text in texts(source)
        if (term := finding(text)) is not None and not _marked(lines, line)
    ]


def violations(root: Path = ROOT) -> list[str]:
    """Returns one message per informal phrase in text a person reads.

    Args:
        root: The repository root.
    """
    found: list[str] = []
    for path, texts in reader.text_files(root):
        name = path.relative_to(root).as_posix()
        if name.endswith((".stories.tsx", "/seed_demo.py")):
            continue
        source = path.read_text(encoding="utf-8")
        if finding(source.replace("`", " ")) is None:
            continue
        found += [f'{name}:{line}: {text} (write "{term}")' for line, text, term in scan(source, texts)]
    return found


def main() -> int:
    """Prints each finding and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    if found:
        print(f"\n{len(found)} informal phrase(s) in text a person reads (or add `formal-wording-ok: <reason>`).", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
