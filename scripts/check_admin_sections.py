#!/usr/bin/env python3
"""
Module: check_admin_sections

Fails when a settings screen draws its parts outside the shared arrangement (docs/ux-style-guide.md, "Pattern: navigation
controls", "Pattern: headed settings group" and "Pattern: filter panel placement").

Checks `frontend/src/**/*.tsx|ts` (stories and tests excluded), each rule with a marker that states the reason on the line
or the line above it:
- A section reached from a settings menu has a heading: no bare `card` in a module's registration (`modules/*/module.ts`) or
  in an organisation or project panel (`Org*.tsx`, `Project*.tsx` ending in `Panel` or `Section`), unless the card opens
  with its own heading. Use `CollapsibleSection`,
  or `RecordSectionCard` where the section also shows an opened record. Marker: `card-heading-ok: <reason>`.
- A settings group stands in a card, never on the page background. From each section a module registers
  (`orgAdminSections`, `projectAdminSections`) and each page drawn with `ResourceMenu`, the components drawn outside a card
  are followed: a `HeadedSection` reached that way fails, and so does a registered section that reaches neither a card nor a
  list page. Marker, on the heading or on the section's component: `page-ground-ok: <reason>`.
- A table's controls are in its heading row: no right-aligned `row` in a settings panel or a Governance screen. Use
  `HeadingToolbar`. Marker: `toolbar-row-ok: <reason>`.
- A list that can grow has a search: each `<DirectoryTable` and `<RecordList` stands inside `FilteredRows`, `FilteredList` or
  `ListPageLayout`, or in a file that draws its own `FilterPanel` (a panel of the Resources page, a list view shared by several
  pages). In `modules/traceability` the `FilterPanel` alone is not enough. Marker: `filter-not-needed: <reason>`.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

PANEL = re.compile(r"(?:^|/)(?:Org|Project)\w*(?:Panel|Section)\.tsx$")
BARE_CARD = re.compile(r"className(?:=|:\s*)\"card(?: [\w-]+)*\"")
HEADING = re.compile(r"<h[1-6]\b")
TOOLBAR_ROW = re.compile(r"className=\"row\"[^>]*justifyContent: \"flex-end\"")
TOOLBAR_FILE = re.compile(r"(?:Panel|Tab|Section|Table)\.tsx$")
TABLE = re.compile(r"<(?:DirectoryTable|RecordList)\b")
# The shared list itself, whose callers are the ones checked.
LIST_COMPONENTS = {"components/RecordList.tsx"}
FILTERED = ("FilteredRows", "FilteredList", "ListPageLayout")
CARD = re.compile(r"<(?:CollapsibleSection|RecordSectionCard|DetailCard)\b|className=(?:\"|\{`)card\b")
LIST_PAGE = re.compile(r"<(?:ListPageLayout|FilteredList|FilteredRows)\b")
LAYER = re.compile(r"(?:Modal|Dialog|Popover)$")
JSX_NAME = re.compile(r"<([A-Z]\w*)")
FUNCTION = re.compile(r"^(?:export )?(?:default )?(?:async )?function (\w+)", re.M)
IMPORT = re.compile(r"^import (?:type )?\{([^}]*)\} from \"(\.[^\"]+)\"", re.M)
LAZY = re.compile(r"const (\w+) = lazyComponent\(\(\) => import\(\"(\.[^\"]+)\"\), \"(\w+)\"\)")
SECTIONS = re.compile(r"^  (?:org|project)AdminSections: \[$(.*?)^  \],$", re.M | re.S)
RULES = {
    "page-ground-ok": "a settings group stands in a card: use CollapsibleSection collapsible={false}",
    "card-heading-ok": "a settings section needs a heading: use CollapsibleSection or RecordSectionCard",
    "toolbar-row-ok": "a table's controls belong in its heading row: use HeadingToolbar",
    "filter-not-needed": "a list that can grow has a search: use FilteredRows",
}


def _excused(lines: list[str], index: int, marker: str) -> bool:
    """
    Tells whether a line carries a rule's marker with a reason.

    Args:
        lines: The lines of the file.
        index: The line in question, from 0.
        marker: The rule's marker.

    Returns:
        True when the marker and a reason are on the line or the line above it.
    """
    return any(re.search(rf"{marker}:\s*\S", line) for line in lines[max(index - 1, 0):index + 1])


def _inside_filter(lines: list[str], index: int) -> bool:
    """
    Tells whether a table stands inside one of the shared filtered arrangements.

    Args:
        lines: The lines of the file.
        index: The line of the table's opening tag, from 0.

    Returns:
        True when an arrangement opened above the table is not closed before it.
    """
    above = "\n".join(lines[:index])
    return any(len(re.findall(rf"<{name}\b", above)) > above.count(f"</{name}>") for name in FILTERED)


def file_violations(relative: str, source: str) -> list[tuple[int, str]]:
    """
    Finds the lines of one file that break a rule.

    Args:
        relative: The path below `frontend/src`, which decides the rules that apply.
        source: The text of the file.

    Returns:
        `(line number, marker of the rule)` for each offence, in line order.
    """
    lines = source.splitlines()
    governance = relative.startswith("modules/traceability/")
    registration = bool(re.fullmatch(r"modules/\w+/module\.tsx?", relative))
    lists = relative not in LIST_COMPONENTS and (governance or "<FilterPanel" not in source)
    found = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith(("//", "*", "/*")):
            continue
        broken = []
        if (registration or PANEL.search(relative)) and BARE_CARD.search(line) and not HEADING.search("\n".join(lines[index:index + 2])):
            broken.append("card-heading-ok")
        if TOOLBAR_FILE.search(relative) and TOOLBAR_ROW.search(line):
            broken.append("toolbar-row-ok")
        if lists and TABLE.search(line) and not _inside_filter(lines, index):
            broken.append("filter-not-needed")
        found += [(index + 1, marker) for marker in broken if not _excused(lines, index, marker)]
    return found


def _enclosing(lines: list[str], index: int) -> list[str]:
    """
    Lists the lines whose element encloses a line, read from the indentation the formatter keeps.

    Args:
        lines: The lines of the component.
        index: The line in question, from 0.

    Returns:
        The opening lines, innermost first; the opening line of a tag written over several lines is included.
    """
    found = []
    depth = len(lines[index]) - len(lines[index].lstrip())
    closing_of = None
    for line in reversed(lines[:index]):
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent < depth or indent == closing_of:
            found.append(line)
            closing_of = indent if line.strip() == ">" else None
            depth = min(depth, indent)
    return found


def _draws_card_around(path: Path, name: str) -> bool:
    """Returns whether a component of a file draws a card around its children (a module's own headed card)."""
    component = _component(path, name)
    body = "\n".join(component[1]) if component else ""
    return "{children}" in body and CARD.search(body) is not None


def _in_card(path: Path, imports: dict[str, tuple[Path, str]], lines: list[str], index: int, column: int) -> bool:
    """
    Tells whether a tag stands inside a card of the same component.

    Args:
        path: The file of the component.
        imports: The components the file imports.
        lines: The lines of the component.
        index: The line of the tag, from 0.
        column: Where the tag starts in its line.

    Returns:
        True when an enclosing element, or one opened earlier on the line, draws a card.
    """
    outer = [lines[index][:column], *_enclosing(lines, index)]
    if any(CARD.search(line) for line in outer):
        return True
    names = {name for line in outer for name in JSX_NAME.findall(line)}
    return any(_draws_card_around(*imports.get(name, (path, name))) for name in names)


def _component(path: Path, name: str) -> tuple[int, list[str]] | None:
    """
    Finds a component's source in a file.

    Args:
        path: The file.
        name: The component's function name.

    Returns:
        The number of lines before it and its lines (from the line above it, which may hold a marker), or None when the file
        has no such function.
    """
    source = path.read_text(encoding="utf-8")
    starts = [(match.group(1), match.start()) for match in FUNCTION.finditer(source)]
    for position, (found, start) in enumerate(starts):
        if found == name:
            end = starts[position + 1][1] if position + 1 < len(starts) else len(source)
            before = source[:start].count("\n")
            return before, source[start:end].splitlines()
    return None


def _resolve(path: Path, target: str) -> Path | None:
    """Returns the `.tsx` file a relative import of `path` names, or None for any other file."""
    file = (path.parent / f"{target}.tsx").resolve()
    return file if file.is_file() else None


def _imports(path: Path) -> dict[str, tuple[Path, str]]:
    """Returns each component a file imports, at once or lazily, as its file and its name there."""
    source = path.read_text(encoding="utf-8")
    found = {}
    for names, target in IMPORT.findall(source):
        file = _resolve(path, target)
        for name in re.findall(r"\b[A-Z]\w*", names) if file else ():
            found[name] = (file, name)
    for local, target, name in LAZY.findall(source):
        file = _resolve(path, target)
        if file:
            found[local] = (file, name)
    return found


def _on_the_page(path: Path, name: str, inside: str | None = None, seen: set | None = None) -> tuple[list[tuple[Path, int]], bool]:
    """
    Follows the components a component draws outside a card.

    Args:
        path: The file of the component.
        name: The component.
        inside: Only tags inside this element are followed (the content of a `ResourceMenu`).
        seen: The components already followed.

    Returns:
        Each `HeadedSection` drawn on the page background (file, line number), and whether a card or a list page is reached.
    """
    seen = set() if seen is None else seen
    component = _component(path, name)
    if component is None or (path, name) in seen:
        return [], False
    seen.add((path, name))
    before, lines = component
    source_lines = path.read_text(encoding="utf-8").splitlines()
    if _excused(source_lines, before, "page-ground-ok"):
        return [], True
    body = "\n".join(lines)
    offences, arranged = [], bool(CARD.search(body) or LIST_PAGE.search(body))
    imports = _imports(path)
    for index, line in enumerate(lines):
        if line.lstrip().startswith(("//", "*", "/*", "{/*")):
            continue
        for tag in JSX_NAME.finditer(line):
            if inside and not any(f"<{inside}" in outer for outer in _enclosing(lines, index)):
                continue
            if LAYER.search(tag.group(1)) or _in_card(path, imports, lines, index, tag.start()):
                continue
            if tag.group(1) == "HeadedSection":
                if not _excused(lines, index, "page-ground-ok"):
                    offences.append((path, before + index + 1))
                continue
            file, target = imports.get(tag.group(1), (path, tag.group(1)))
            deeper, reached = _on_the_page(file, target, None, seen)
            offences += deeper
            arranged = arranged or reached
    return offences, arranged


def ground_violations(src: Path = SRC) -> list[tuple[Path, int]]:
    """
    Finds the settings groups drawn on the page background.

    Args:
        src: The frontend source folder.

    Returns:
        The file and line number of each `HeadedSection` outside a card, and of each registered section that reaches neither
        a card nor a list page.
    """
    found = []
    for path in sorted(src.glob("modules/*/module.ts*")):
        source = path.read_text(encoding="utf-8")
        imports = _imports(path)
        for sections in SECTIONS.finditer(source):
            for entry in re.finditer(r"render: .*?(?=^    \},$)", sections.group(1), re.M | re.S):
                if "inCard(" in entry.group(0):
                    continue
                for call in re.finditer(r"createElement\((\w+)", entry.group(0)):
                    if call.group(1) not in imports:
                        continue
                    offences, arranged = _on_the_page(*imports[call.group(1)])
                    found += offences
                    if not arranged and not offences:
                        found.append((path, source[:sections.start(1) + entry.start() + call.start()].count("\n") + 1))
    for path in sorted(src.rglob("*.tsx")):
        source = path.read_text(encoding="utf-8")
        if path.name.endswith((".stories.tsx", ".test.tsx")) or "<ResourceMenu" not in source:
            continue
        for name in FUNCTION.findall(source):
            found += _on_the_page(path, name, "ResourceMenu")[0]
    return sorted(set(found))


def violations() -> list[str]:
    """Returns `path:line: message` for every offence in the frontend source."""
    found = []
    for path in sorted([*SRC.rglob("*.tsx"), *SRC.glob("modules/*/module.ts")]):
        if path.name.endswith((".stories.tsx", ".test.tsx")):
            continue
        relative = path.relative_to(SRC).as_posix()
        for number, marker in file_violations(relative, path.read_text(encoding="utf-8")):
            found.append(f"{relative}:{number}: {RULES[marker]}, or state `{marker}: <reason>`.")
    for path, number in ground_violations():
        found.append(f"{path.relative_to(SRC).as_posix()}:{number}: {RULES['page-ground-ok']}, or state `page-ground-ok: <reason>`.")
    return found


def main() -> int:
    """Prints each offending line and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
