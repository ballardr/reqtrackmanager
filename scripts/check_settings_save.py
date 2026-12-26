#!/usr/bin/env python3
"""
Module: check_settings_save

Fails when a settings screen has two or more controls that store their value from their change handler. Related settings
share one Save (`SettingsForm`, docs/ux-style-guide.md, "Pattern: settings group save"), so a person can change several and
store them together, and can leave without storing any. A control meant to act at once says why in a comment on the line
above it: `acts-at-once: <reason>`.

Checks the settings screens of `frontend/src` (a component named `*Panel`, `*Section`, `*Tab`, `*Settings`, `*Groups` or
`*Models`, and the administration, server management and preferences pages; stories and tests excluded). A handler stores
when it calls a writing API method, or a function of the same file that does, directly or through others. A file with one
such control passes: a lone control may act at once.

It reads the source as text, so a handler passed in from another file is judged there and not where it is used.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

SETTINGS_SCREEN = re.compile(
    r"(?:Panel|Section|Tab|Settings|Groups|Models)\.tsx$|^pages/(?:OrgAdmin|ProjectAdmin|ServerManagement|Preferences)Page\.tsx$"
)
CONTROL = re.compile(
    r"<(CheckboxField|ToggleField|ToggleSwitch|LabeledSelect|InlineSelect|TextField|TextAreaField|DateField|ColorField|PrincipalFormField"
    r"|PrincipalPicker|MultiSelectDropdown|SectionOrderEditor)\b"
)
EXEMPT = re.compile(r"acts-at-once:\s*\w")
# A writing call: an HTTP method of the API client, or a method of an API object whose name says it writes.
WRITE = re.compile(
    r"\bapi\.(?:put|patch|post|postFile|delete)\s*[<(]"
    r"|\b(?:\w*[aA]pi|\w*[cC]alls|client)(?:\.\w+)?\.(?:set|update|save|put|patch|create|add|remove|delete|clear|toggle|enable|disable)\w*\s*\("
    r"|\bsetUiPreference\s*\("
)
UI_PREFERENCE = re.compile(r"const \[\w*,\s*(\w+)\]\s*=\s*useUiPreference\b")
FUNCTION = re.compile(r"(?:\bfunction\s+(\w+)\s*(?:<[^>]*>)?\(|\bconst\s+(\w+)\s*=\s*(?:useCallback\(\s*)?(?:async\s*)?(?:<[^>]*>\s*)?\()")


def balanced(source: str, start: int, opening: str, closing: str) -> int:
    """
    Finds the end of a bracketed stretch of source.

    Args:
        source: The text.
        start: The index of the opening bracket.
        opening: The opening bracket character.
        closing: The closing bracket character.

    Returns:
        The index after the matching closing bracket, or the length of the text when there is none.
    """
    depth = 0
    for index in range(start, len(source)):
        if source[index] == opening:
            depth += 1
        elif source[index] == closing:
            depth -= 1
            if depth == 0:
                return index + 1
    return len(source)


def storing_functions(source: str) -> set[str]:
    """
    Lists the functions of a file that store something, directly or through another function of the file.

    A component is not one: its body holds the handlers of its controls, which are judged on their own.

    Args:
        source: The text of one TSX file.

    Returns:
        The function names.
    """
    bodies: dict[str, str] = {}
    for match in FUNCTION.finditer(source):
        name = match.group(1) or match.group(2)
        if name[0].isupper():
            continue
        end = balanced(source, match.end() - 1, "(", ")")
        rest = source[end:]
        head = re.match(r"[^{;\n]*?(=>\s*)?\{", rest) if match.group(1) else re.match(r"[^=;]*=>\s*(\{)?", rest)
        if not head:
            continue
        if head.group(0).endswith("{"):
            brace = end + head.end() - 1
            bodies[name] = source[brace:balanced(source, brace, "{", "}")]
        else:
            stop = re.search(r";\n", rest)
            bodies[name] = rest[: stop.start() if stop else len(rest)]
    storing = set(UI_PREFERENCE.findall(source)) | {name for name, body in bodies.items() if WRITE.search(body)}
    while True:
        more = {name for name, body in bodies.items() if name not in storing and calls_any(body, storing)}
        if not more:
            return storing
        storing |= more


def calls_any(text: str, names: set[str]) -> bool:
    """
    Args:
        text: A stretch of source.
        names: Function names.

    Returns:
        Whether the text calls one of the functions.
    """
    return any(re.search(rf"(?<![\w.]){re.escape(name)}\s*\(", text) for name in names)


def element_violations(source: str) -> list[int]:
    """
    Finds the controls that store from their change handler, when a file has two or more with no stated reason.

    Args:
        source: The text of one TSX file.

    Returns:
        The line number of each such control; empty when there are fewer than two.
    """
    storing = storing_functions(source)
    lines = source.splitlines()
    found = []
    for match in CONTROL.finditer(source):
        number = source.count("\n", 0, match.start()) + 1
        if lines[number - 1].lstrip().startswith(("*", "//", "/*")):
            continue
        if any(EXEMPT.search(line) for line in lines[max(0, number - 3):number]):
            continue
        handler = re.compile(r"\bonChange=\{").search(source, match.end())
        following = CONTROL.search(source, match.end())
        if not handler or (following and following.start() < handler.start()):
            continue
        text = source[handler.end() - 1:balanced(source, handler.end() - 1, "{", "}")]
        if WRITE.search(text) or calls_any(text, storing) or text[1:-1].strip() in storing:
            found.append(number)
    return found if len(found) > 1 else []


def violations() -> list[str]:
    """Returns `path:line: message` for every control of a settings screen that stores apart from the others."""
    found = []
    for path in sorted(SRC.rglob("*.tsx")):
        relative = path.relative_to(SRC).as_posix()
        if path.name.endswith((".stories.tsx", ".test.tsx")) or not SETTINGS_SCREEN.search(relative):
            continue
        for number in element_violations(path.read_text(encoding="utf-8")):
            found.append(f"{relative}:{number}: hold the value and store it with the group's Save (SettingsForm), or state `acts-at-once: <reason>`.")
    return found


def main() -> int:
    """Prints each offending control and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
