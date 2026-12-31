#!/usr/bin/env python3
"""
Module: check_route_specs

Fails when a screen a module registers is not visited by any browser specification.

Why: a module adds screens to the application through its registration (`TierAModuleDefinition` in
`frontend/src/modules/<key>/module.ts`), so a screen can be added, moved or changed with no end-to-end test noticing. The
count of specifications per module differs widely and nothing listed a screen that no specification opens.

Responsibilities:
- Read every screen a module registers: project and global `routes`, and the administration and organisation resource
  sections (`orgAdminSections`, `projectAdminSections`, `orgResourceSections`), each turned into the address the page
  mounts it at.
- Read the addresses the Playwright specifications and their helpers open: the argument of `goto`, `waitForURL` and
  `toHaveURL` (string, template and regular-expression literals, with constants of the same file resolved), and a
  `route-spec: <address>` comment for a screen reached by a click that no address reveals.
- Report each registered screen with no visit, and each `route-spec:` comment naming an address that is not a registered
  screen (so a comment cannot go stale).

Design decisions:
- The check is static, so it runs in the CI `docs` job and `.githooks/pre-commit` without the stack. A visit is an address
  that matches the screen segment by segment: a static segment must be equal and a screen parameter accepts any
  interpolated segment, so `.../risks/${id}` visits the detail screen and never the list.
- A literal that starts with an unresolved interpolation (`${base}/compare`, `base` held in an object) matches the tail of
  a route, and only for a specification inside the same module's own spec directory, so it cannot visit another module's
  screen by sharing a final segment.
- The baseline is empty: a new screen ships with its visit.

External dependencies: standard library only; run from the repository root (`python3 scripts/check_route_specs.py`).
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ROOT / "frontend" / "src" / "modules"
SPECS = ROOT / "tests" / "playwright" / "tests"
MODULE_SPECS = SPECS / "modules"

#: Stands for an interpolation (`${...}`) or a pattern fragment that matches any one segment.
WILD = "\x00"
ANNOTATION = re.compile(r"route-spec:\s*(/\S+)")
NAVIGATION = re.compile(r"\b(?:goto|waitForURL|toHaveURL|expectScreenOpens)\(")
PATH_ROOTS = frozenset({"projects", "orgs", "standards", "org-resources"})
SECTION_ARRAYS = (
    ("orgAdminSections", "/orgs/:orgId/admin"),
    ("projectAdminSections", "/projects/:projectId/admin"),
    ("orgResourceSections", "/orgs/:orgId/resources"),
)


@dataclass(frozen=True)
class Screen:
    """One screen a module registers.

    Attributes:
        module: The module key (its directory under `frontend/src/modules`).
        address: The address pattern, with `:name` for a parameter and a trailing `?` for an optional one.
        origin: Where it is registered (`module.ts:<line>` or the section array).
    """

    module: str
    address: str
    origin: str


@dataclass
class Visit:
    """One address a specification opens.

    Attributes:
        segments: The address split into segments, an interpolation being `WILD`.
        module: The module whose spec directory holds the file, or None for a shared specification.
        file: The specification file, relative to the repository root.
    """

    segments: list[str]
    module: str | None
    file: str


@dataclass
class Scan:
    """What the specifications open.

    Attributes:
        visits: Every address opened by a navigation call.
        annotations: `(file, address)` for every `route-spec:` comment.
    """

    visits: list[Visit] = field(default_factory=list)
    annotations: list[tuple[str, str]] = field(default_factory=list)


def balanced(text: str, start: int, opener: str, closer: str) -> int:
    """Index just past the `closer` matching the `opener` at `text[start]`.

    Args:
        text: The source text.
        start: Index of the opening character.
        opener: The opening character.
        closer: The closing character.

    Returns:
        The index after the matching closer, or `len(text)` when it is never closed.
    """
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


def registered_array(source: str, name: str) -> str:
    """The text of the array assigned to the property `name`, or an empty string."""
    match = re.search(rf"\b{name}\??:\s*(?:[\w<>\[\]]+\s*=\s*)?\[", source)
    if not match:
        return ""
    start = match.end() - 1
    return source[start : balanced(source, start, "[", "]")]


def object_literals(array: str) -> list[str]:
    """The top-level `{...}` literals of an array's text."""
    found: list[str] = []
    index = 1
    while index < len(array):
        if array[index] == "{":
            end = balanced(array, index, "{", "}")
            found.append(array[index:end])
            index = end
        else:
            index += 1
    return found


def module_constants(directory: Path) -> dict[str, str]:
    """`{name: text}` for string constants and `{ key: "..." }` group constants declared in a module's sources.

    Args:
        directory: The module's directory under `frontend/src/modules`.
    """
    found: dict[str, str] = {}
    for path in sorted([*directory.rglob("*.ts"), *directory.rglob("*.tsx")]):
        if ".stories." in path.name or ".test." in path.name:
            continue
        source = path.read_text(encoding="utf-8")
        found.update(
            re.findall(r"const\s+(\w+)\s*(?::[^=\n]+)?=\s*\"([^\"\n]*)\"\s*;", source)
        )
        found.update(
            re.findall(
                r"const\s+(\w+)\s*(?::[^=]+)?=\s*\{\s*key:\s*\"([^\"]+)\"", source
            )
        )
    return found


def without_nested(literal: str) -> str:
    """A `{...}` literal with the content of every nested `{...}` removed, so only its own properties remain."""
    out: list[str] = []
    depth = 0
    for char in literal:
        if char == "{":
            depth += 1
            if depth == 1:
                out.append(char)
        elif char == "}":
            depth -= 1
            if depth == 0:
                out.append(char)
        elif depth == 1:
            out.append(char)
    return "".join(out)


def section_address(base: str, literal: str, names: dict[str, str]) -> str | None:
    """The address a section object literal is mounted at, or None when it names no key.

    Args:
        base: The page address the sections hang from.
        literal: The section's `{...}` source text.
        names: Constants of the module by name (a key or a group held in a constant).
    """
    key = re.search(r"\bkey:\s*([\w.]+|\"[^\"]+\")", without_nested(literal))
    if not key:
        return None
    key_text = key.group(1)
    key_text = (
        key_text.strip('"')
        if key_text.startswith('"')
        else names.get(key_text, key_text)
    )
    group = re.search(r"group:\s*(?:\{\s*key:\s*\"([^\"]+)\"|(\w+))", literal)
    group_key = None
    if group:
        group_key = group.group(1) or names.get(group.group(2))
    return f"{base}/{group_key}/{key_text}" if group_key else f"{base}/{key_text}"


def registered_screens() -> list[Screen]:
    """Every screen the modules register, from each `module.ts`."""
    screens: list[Screen] = []
    for path in sorted(MODULES.glob("*/module.ts")):
        module = path.parent.name
        source = path.read_text(encoding="utf-8")
        for array_name in ("routes", "globalRoutes"):
            for literal in object_literals(registered_array(source, array_name)):
                match = re.search(r"path:\s*\"(/[^\"]*)\"", literal)
                if match:
                    line = source[: source.index(literal)].count("\n") + 1
                    screens.append(
                        Screen(
                            module, match.group(1), f"{path.relative_to(ROOT)}:{line}"
                        )
                    )
        names = module_constants(path.parent)
        for array_name, base in SECTION_ARRAYS:
            for literal in object_literals(registered_array(source, array_name)):
                address = section_address(base, literal, names)
                if address:
                    line = source[: source.index(literal)].count("\n") + 1
                    screens.append(
                        Screen(module, address, f"{path.relative_to(ROOT)}:{line}")
                    )
    return screens


def constants(source: str) -> dict[str, str]:
    """`{name: literal text}` for single-line `const|let name = "..." | `...`` declarations of one file."""
    return {
        name: value
        for name, _quote, value in re.findall(
            r"(?:const|let)\s+(\w+)\s*(?::[^=\n]+)?=\s*([`\"'])((?:(?!\2).)*)\2\s*;?\s*$",
            source,
            re.MULTILINE,
        )
    }


def expand(text: str, known: dict[str, str]) -> str:
    """Replaces `${name}` for each constant of `known` (repeatedly, for constants built from constants)."""
    for _ in range(4):
        replaced = re.sub(
            r"\$\{\s*(\w+)\s*\}", lambda m: known.get(m.group(1), m.group(0)), text
        )
        if replaced == text:
            break
        text = replaced
    return text


def wild_out(text: str) -> str:
    """Replaces every `${...}` interpolation (nesting allowed) with `WILD`."""
    out: list[str] = []
    index = 0
    while index < len(text):
        if text.startswith("${", index):
            index = balanced(text, index + 1, "{", "}")
            out.append(WILD)
        else:
            out.append(text[index])
            index += 1
    return "".join(out)


def pattern_text(text: str) -> str:
    """Reduces a regular-expression source to the address it reads: classes, groups and wildcards become `WILD`."""
    text = text.replace("\\/", "/")
    text = re.sub(r"\[[^\]]*\](?:\{[^}]*\}|[+*?])?", WILD, text)
    text = re.sub(r"\\[dws]\+?|\.[+*]", WILD, text)
    return text


def literal_segments(literal: str, known: dict[str, str]) -> list[str] | None:
    """The segments of the address a literal opens, or None when it is not an application address.

    Args:
        literal: The text of a string, template or regular-expression literal.
        known: The constants of the file, expanded into the literal first.
    """
    text = pattern_text(wild_out(expand(literal, known)))
    text = re.split(r"[?#(^$]|\\", text, maxsplit=1)[0]
    text = re.sub(r"^https?://[^/]+", "", text)
    if "/api/" in text or not text.startswith(("/", WILD)):
        return None
    segments = [segment for segment in text.split("/") if segment]
    if (
        len(segments) > 1
        and segments[0].strip(WILD) == ""
        and segments[1] in PATH_ROOTS
    ):
        segments = segments[1:]
    return segments or None


def navigation_literals(source: str, known: dict[str, str]) -> list[str]:
    """The literal texts inside the arguments of every navigation call of one file."""
    found: list[str] = []
    for call in NAVIGATION.finditer(source):
        end = balanced(source, call.end() - 1, "(", ")")
        argument = source[call.end() : end - 1]
        quoted = r"([`\"'])((?:(?!\1)[^\\\n]|\\.)*)\1"
        found.extend(m[2] for m in re.finditer(quoted, argument))
        # A regular-expression literal is read only outside the strings, whose own slashes are not delimiters.
        found.extend(
            m.group(1)
            for m in re.finditer(
                r"(?<![\w)\]])/((?:[^/\\\n]|\\.)+)/[gimsuy]*",
                re.sub(quoted, '""', argument),
            )
        )
        for name in re.findall(r"\b([A-Za-z_]\w*)\b", argument):
            if name in known:
                found.append(known[name])
    return found


def scan_specs() -> Scan:
    """Reads every specification and helper under `tests/playwright/tests`."""
    scan = Scan()
    for path in sorted(SPECS.rglob("*.ts")):
        source = path.read_text(encoding="utf-8")
        relative = path.relative_to(ROOT).as_posix()
        owner = (
            path.relative_to(MODULE_SPECS).parts[0]
            if path.is_relative_to(MODULE_SPECS)
            else None
        )
        known = constants(source)
        scan.annotations.extend(
            (relative, address) for address in ANNOTATION.findall(source)
        )
        for literal in navigation_literals(source, known):
            segments = literal_segments(literal, known)
            if segments:
                scan.visits.append(Visit(segments, owner, relative))
    return scan


def segment_matches(screen_segment: str, visit_segment: str) -> bool:
    """Whether one visited segment opens one screen segment.

    A screen parameter accepts anything; a static screen segment accepts only the same text, so an interpolation never
    stands for a static segment of another screen.
    """
    if screen_segment.startswith(":"):
        return True
    return visit_segment == screen_segment


def address_matches(screen_segments: list[str], visit_segments: list[str]) -> bool:
    """Whether a visited address opens a screen, optional trailing parameters (`:name?`) being allowed to be absent."""
    required = [s for s in screen_segments if not s.endswith("?")]
    if not len(required) <= len(visit_segments) <= len(screen_segments):
        return False
    return all(
        segment_matches(s.rstrip("?"), v)
        for s, v in zip(screen_segments, visit_segments, strict=False)
    )


def tail_matches(screen_segments: list[str], visit_segments: list[str]) -> bool:
    """Whether a visit that begins with an unresolved prefix opens the screen by its remaining segments."""
    rest = visit_segments[1:]
    if not rest or len(rest) >= len(screen_segments):
        return False
    return all(
        segment_matches(s, v)
        for s, v in zip(screen_segments[-len(rest) :], rest, strict=True)
    )


def visited_by(screen: Screen, scan: Scan) -> list[str]:
    """The specification files that open `screen` (by address, tail or `route-spec:` comment)."""
    segments = [s for s in screen.address.split("/") if s]
    files = {file for file, address in scan.annotations if address == screen.address}
    for visit in scan.visits:
        if visit.segments[0].strip(WILD) == "" and visit.segments[0] != "":
            if visit.module == screen.module and tail_matches(segments, visit.segments):
                files.add(visit.file)
        elif address_matches(segments, visit.segments):
            files.add(visit.file)
    return sorted(files)


def findings(
    screens: list[Screen] | None = None, scan: Scan | None = None
) -> list[str]:
    """One line for each screen no specification opens and each `route-spec:` comment naming no screen.

    Args:
        screens: The registered screens (read from the modules when omitted).
        scan: What the specifications open (read from the specifications when omitted).
    """
    screens = registered_screens() if screens is None else screens
    scan = scan_specs() if scan is None else scan
    problems = [
        f"{s.origin}: {s.address} is opened by no specification"
        for s in screens
        if not visited_by(s, scan)
    ]
    known = {s.address for s in screens}
    problems.extend(
        f"{file}: route-spec comment names {address}, which no module registers"
        for file, address in scan.annotations
        if address not in known
    )
    return problems


def main(argv: list[str] | None = None) -> int:
    """Prints each finding (or, with `--list`, every screen with its specifications); returns 1 on any finding."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--list",
        action="store_true",
        help="print every screen with the specifications that open it",
    )
    args = parser.parse_args(argv)
    screens = registered_screens()
    scan = scan_specs()
    if args.list:
        for screen in screens:
            files = visited_by(screen, scan)
            print(
                f"{screen.module}\t{screen.address}\t{len(files)}\t{', '.join(Path(f).name for f in files[:3])}"
            )
        return 0
    problems = findings(screens, scan)
    for problem in problems:
        print(problem)
    if problems:
        print(
            f"\n{len(problems)} finding(s): add a specification that opens the screen, or a `route-spec: <address>` "
            "comment where a click reaches it."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
