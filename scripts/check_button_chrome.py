#!/usr/bin/env python3
"""
Module: check_button_chrome

Fails when a control's chrome (its outline and its chevron) departs from the one rule of docs/ux-style-guide.md,
"Pattern: button chrome". The baseline is empty.

Rules checked in `frontend/src`:
1. Outline in application chrome: a stylesheet rule whose selector reaches a button (`.btn`, `button`) inside the
   application header (`.app-header`) or the navigation rail (`.nav-rail`) must not draw a border or an outline
   (`border`, `border-color`, `outline`) other than `none`, `0`, `transparent` or `inherit`. Chrome controls take the shared
   `btn-quiet` (or `btn-floating`) variant instead of restyling `.btn` in a region.
2. Chrome controls carry the quiet variant: in the header components (`HeaderSearch`, `NotificationBell`,
   `ReportRunsIndicator`, and the `<header>` block of `Layout.tsx`) and the navigation components, an element with a `btn`
   class must also carry `btn-quiet` or `btn-floating`. A button inside a panel the control opens (the notification list) is
   page content, so it names `data-chrome-ok="<reason>"`.
3. Chevron on an icon-only trigger: an element with `btn-icon` (a kebab, an icon button) must not hold a `ChevronDown` or
   `ChevronUp` (a menu with a visible label shows a chevron; an icon-only one is a kebab or a named icon). A row move arrow
   is `ArrowUp` or `ArrowDown`. `ActionMenu icon={<Chevron...` is the same defect.
4. Chevron in chrome: in the header components and navigation components a chevron icon belongs to a disclosure (an element
   with `aria-expanded` within the lines above it), never to a link or a plain control.

An element is exempt when its opening lines carry `data-chrome-ok` or `data-chevron-ok` with a reason. Stories, tests and
`MenuButton.tsx`/`SplitButtonTrigger.tsx` (the labelled menu and split controls that own the chevron) are excluded.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

# Components that draw the application header or a navigation rail entry, whole file.
CHROME_FILES = {
    "components/HeaderSearch.tsx",
    "components/NotificationBell.tsx",
    "components/ReportRunsIndicator.tsx",
    "components/NavRailLink.tsx",
    "components/NavGroup.tsx",
    "components/ProjectNavSection.tsx",
    "modules/compliance/StandardNavSection.tsx",
}
# Components that draw chrome only in part: the `<header>` and `<nav>` blocks of the layout.
CHROME_BLOCKS = {"components/Layout.tsx": (("<header", "</header>"), ("<nav", "</nav>"))}
OWNERS = {"MenuButton.tsx", "SplitButtonTrigger.tsx"}

BTN_CLASS = re.compile(r"""className=(?:"|\{`?"?)[^"`]*\bbtn\b""")
QUIET_CLASS = re.compile(r"\bbtn-(?:quiet|floating)\b")
ICON_BTN = re.compile(r"""className=(?:"|\{`?"?)[^"`]*\bbtn-icon\b""")
CHEVRON_ELEMENT = re.compile(r"<Chevron(?:Down|Up)\b")
CHEVRON_ANY = re.compile(r"<Chevron(?:Down|Up|Right|Left)\b")
CHEVRON_ICON_PROP = re.compile(r"icon=\{<Chevron(?:Down|Up)\b")
# How many opening lines of an element are read for its props, and how many lines of its body for a chevron.
OPENING_LINES = 8
BODY_LINES = 12
EXEMPT = ("data-chrome-ok", "data-chevron-ok")

CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
CSS_OUTLINE = re.compile(r"(?:^|;)\s*(border(?:-top|-right|-bottom|-left)?(?:-color)?|outline(?:-color)?)\s*:\s*([^;]+)", re.M)
CSS_QUIET_VALUE = re.compile(r"^\s*(?:none|0|0px|transparent|inherit|unset|initial)\b")
CSS_BUTTON_IN_CHROME = re.compile(r"(?:\.app-header|\.nav-rail)\b[^,{]*?(?:\.btn\b|\bbutton\b)")


def _indent(line: str) -> int:
    """Returns the number of leading spaces of `line`."""
    return len(line) - len(line.lstrip(" "))


def _element_start(lines: list[str], index: int) -> int:
    """Returns the line where the JSX element whose props contain `lines[index]` opens (the nearest `<tag` above)."""
    for cursor in range(index, max(index - OPENING_LINES, -1), -1):
        if re.match(r"^\s*(?:\{[^}]*&&\s*)?<[A-Za-z]", lines[cursor]):
            return cursor
    return index


def _opening(lines: list[str], start: int) -> str:
    """Returns the opening lines of the element starting at `lines[start]`, up to the line that closes its tag."""
    text = []
    for line in lines[start:start + OPENING_LINES]:
        text.append(line.strip())
        if line.rstrip().endswith(">") and not line.rstrip().endswith("=>"):
            break
    return " ".join(text)


def _body(lines: list[str], start: int) -> str:
    """Returns the element's lines from its opening up to its closing tag at the same indentation (a bounded read)."""
    width = _indent(lines[start])
    text = [lines[start]]
    for line in lines[start + 1:start + BODY_LINES]:
        text.append(line)
        if line.strip() and _indent(line) <= width and re.match(r"\s*</", line):
            break
    return "\n".join(text)


def _block_lines(lines: list[str], opener: str, closer: str) -> set[int]:
    """Returns the line indexes between the first line containing `opener` and the next containing `closer`."""
    inside: set[int] = set()
    active = False
    for index, line in enumerate(lines):
        if not active and re.search(re.escape(opener) + r"\b", line):
            active = True
        if active:
            inside.add(index)
            if closer in line:
                active = False
    return inside


def _css_violations(path: Path) -> list[str]:
    """Returns the rules of a stylesheet that draw an outline on a button in the header or the navigation rail."""
    found = []
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), text, flags=re.S)
    for rule in CSS_RULE.finditer(text):
        selectors = [part.strip() for part in rule.group(1).split(",")]
        if not any(CSS_BUTTON_IN_CHROME.search(selector) for selector in selectors):
            continue
        for declaration in CSS_OUTLINE.finditer(rule.group(2)):
            if CSS_QUIET_VALUE.match(declaration.group(2)) or declaration.group(2).strip().startswith(("2px solid", "var(--focus")):
                continue
            line = text.count("\n", 0, rule.start(2)) + 1
            found.append(
                f"{path.relative_to(SRC).as_posix()}:{line}: `{declaration.group(1)}` on a button in application chrome; "
                "use the shared `btn-quiet` or `btn-floating` variant."
            )
    return found


def _tsx_violations(path: Path) -> list[str]:
    """Returns the chrome defects (rules 2 to 4) of one `.tsx` file."""
    rel = path.relative_to(SRC).as_posix()
    lines = path.read_text(encoding="utf-8").splitlines()
    chrome: set[int] = set()
    if rel in CHROME_FILES:
        chrome = set(range(len(lines)))
    for opener, closer in CHROME_BLOCKS.get(rel, ()):
        chrome |= _block_lines(lines, opener, closer)
    found = []
    reported: set[int] = set()
    for index, line in enumerate(lines):
        start = _element_start(lines, index)
        opening = _opening(lines, start)
        if start in reported or any(mark in opening for mark in EXEMPT):
            continue
        where = f"{rel}:{start + 1}"
        if index in chrome and BTN_CLASS.search(line) and not QUIET_CLASS.search(opening):
            found.append(f"{where}: a control in the header or navigation is a `btn` without `btn-quiet`; chrome has no outline.")
        elif ICON_BTN.search(line) and CHEVRON_ELEMENT.search(_body(lines, start)):
            found.append(f"{where}: a chevron inside an icon-only button; use `ArrowUp`/`ArrowDown` for a move, a kebab for a menu.")
        elif CHEVRON_ICON_PROP.search(line):
            found.append(f"{where}: an icon-only menu trigger drawn as a chevron; use the kebab or a named icon.")
        elif index in chrome and CHEVRON_ANY.search(line):
            above = "\n".join(lines[max(index - OPENING_LINES, 0):index + 1])
            if "aria-expanded" not in above:
                found.append(f"{where}: a chevron in the header or navigation that is not on a disclosure (`aria-expanded`).")
            else:
                continue
        else:
            continue
        reported.add(start)
    return found


def violations() -> list[str]:
    """Returns `path:line: message` for every control whose outline or chevron departs from the chrome rule."""
    found = []
    for path in sorted(SRC.rglob("*.css")):
        found.extend(_css_violations(path))
    for path in sorted(SRC.rglob("*.tsx")):
        if path.name.endswith((".stories.tsx", ".test.tsx")) or path.name in OWNERS:
            continue
        found.extend(_tsx_violations(path))
    return found


def main() -> int:
    """Prints each offending line and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
