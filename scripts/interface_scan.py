"""
Module: interface_scan

Static reading of the frontend source for `interface_coverage.py`:
- the import graph from `src/main.tsx` (static imports, dynamic `import()` and the module loader's
  `import.meta.glob`), so a file is *reachable* only when the application can load it;
- every API call (`api.get(...)`, `api.post(...)` and the like), with its path resolved as far as the source
  allows, and the exported function that wraps it;
- the identifiers each reachable component file mentions, for settings-field coverage.

Responsibilities:
- Resolve a request path built from a template literal, a local `base` constant or a helper function into a
  segment pattern (`*` for an unknown prefix, `{}` for one unknown segment).
- Match a pattern to a backend route and report how exact the match is (`exact`, `suffix`, `dynamic`).

Design decisions:
- Pure text analysis, no Node or TypeScript dependency, so the docs job can run it. The resolver is a heuristic
  that never claims more than it can show: an unresolved prefix makes a match `suffix`, an unresolved tail
  `dynamic`; the report states the tier per item.
- A call counts as reachable only when its file is reachable AND, for a call inside an exported function, that
  function's name is used by another reachable file (a client function nobody calls is not availability).

Dependencies: standard library only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "frontend" / "src"

SKIP_PARTS = (
    ".stories.",
    ".test.",
    ".spec.",
    "/testing/",
    "/__fixtures__/",
    "node_modules",
    "vitest-report",
)
CALL_METHODS = {
    "get": "GET",
    "getPage": "GET",
    "getForBlob": "GET",
    "post": "POST",
    "postPage": "POST",
    "postFile": "POST",
    "postForBlob": "POST",
    "postForFile": "POST",
    "uploadFile": "POST",
    "put": "PUT",
    "patch": "PATCH",
    "delete": "DELETE",
}
_CALL = re.compile(
    r"\b(?:api|client)\s*\.\s*("
    + "|".join(CALL_METHODS)
    + r")(?:<(?:[^<>()]|<[^<>]*>|\([^()]*\))*>)?\(\s*"
)
_IMPORT = re.compile(
    r"""(?:import|export)\s+(?:type\s+)?(?:[^'"`;]*?\s+from\s+)?["']([^"']+)["']"""
)
_DYNAMIC_IMPORT = re.compile(r"""import\(\s*["']([^"']+)["']\s*\)""")
_GLOB = re.compile(r"""import\.meta\.glob(?:<[^>]*>)?\(\s*["']([^"']+)["']""")
_NAMED_IMPORT = re.compile(
    r"""import\s+(?:type\s+)?(?:\w+\s*,\s*)?\{([^}]*)\}\s*from\s*["']([^"']+)["']"""
)
_EXPORT_DECL = re.compile(
    r"^export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|const|let|class)\s+(\w+)",
    re.M,
)
_DEF = re.compile(
    r"(?:^|\n)\s*(?:export\s+)?(?:(?:const|let)\s+(\w+)\s*(?::[^=\n]+)?=|(?:async\s+)?function\s+(\w+)\s*(?:<[^(]*>)?\()"
)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class Call:
    """One API call site: where it is, the verb, the candidate path patterns and the wrapping export."""

    file: str
    method: str
    patterns: tuple[str, ...]
    wrapper: str | None
    literal_only: bool = False


@dataclass
class Frontend:
    """The scanned frontend: file texts, the reachable set, call sites and identifier usage."""

    files: dict[str, str] = field(default_factory=dict)
    imports: dict[str, set[str]] = field(default_factory=dict)
    reachable: set[str] = field(default_factory=set)
    calls: list[Call] = field(default_factory=list)
    used_names: dict[str, set[str]] = field(default_factory=dict)
    importers: dict[str, set[str]] = field(default_factory=dict)


def _rel(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def _skip(rel: str) -> bool:
    return any(part in "/" + rel for part in SKIP_PARTS)


def _resolve_import(files: dict[str, str], origin: str, spec: str) -> str | None:
    """The scanned file a relative import specifier names, or None for a package or an unscanned file."""
    if not spec.startswith("."):
        return None
    base = (Path(origin).parent / spec).as_posix()
    parts: list[str] = []
    for part in base.split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part not in (".", ""):
            parts.append(part)
    joined = "/".join(parts)
    for candidate in (
        joined,
        f"{joined}.ts",
        f"{joined}.tsx",
        f"{joined}/index.ts",
        f"{joined}/index.tsx",
    ):
        if candidate in files:
            return candidate
    return None


def _expand_glob(files: dict[str, str], origin: str, spec: str) -> set[str]:
    """Files an `import.meta.glob("./*/module.ts")` pattern names."""
    base = Path(origin).parent.as_posix()
    pattern = re.escape(spec.removeprefix("./")).replace(r"\*", "[^/]*")
    prefix = f"{base}/" if base != "." else ""
    return {name for name in files if re.fullmatch(prefix + pattern, name)}


def _matching_brace(
    text: str, start: int, open_ch: str = "{", close_ch: str = "}"
) -> int:
    """Index of the bracket closing the one at `start`, or the text length when unbalanced."""
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == open_ch:
            depth += 1
        elif char == close_ch:
            depth -= 1
            if depth == 0:
                return index
    return len(text)


def _template_end(text: str, start: int) -> int:
    """Index of the closing backtick of the template literal opening at `start`."""
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            return index
        if char == "$" and text.startswith("${", index):
            index = _matching_brace(text, index + 1) + 1
            continue
        index += 1
    return len(text)


def _literals_in(region: str) -> list[str]:
    """Path-like string and template literal bodies in a region (start with `/` or `${`, no whitespace)."""
    found: list[str] = []
    index = 0
    while index < len(region):
        char = region[index]
        if char == "`":
            end = _template_end(region, index)
            body = region[index + 1 : end]
            if (body.startswith("/") or body.startswith("${")) and not re.search(
                r"\s",
                "".join(
                    text for kind, text in _split_expressions(body) if kind == "lit"
                ),
            ):
                found.append(body)
            index = end + 1
        elif char in "\"'":
            end = region.find(char, index + 1)
            line_end = region.find("\n", index)
            if end == -1 or -1 < line_end < end:
                index += 1  # an apostrophe in displayed text: a quoted string ends on its own line
                continue
            body = region[index + 1 : end]
            if body.startswith("/") and " " not in body:
                found.append(body)
            index = end + 1
        else:
            index += 1
    return found


def _definitions(text: str) -> dict[str, list[tuple[int, list[str]]]]:
    """Names defined in a file that hold path-like templates, each with its source position and literals."""
    defs: dict[str, list[tuple[int, list[str]]]] = {}
    for match in _DEF.finditer(text):
        name = match.group(1) or match.group(2)
        start = match.end()
        if match.group(2):
            brace = text.find("{", start)
            if brace == -1:
                continue
            region = text[brace : _matching_brace(text, brace) + 1]
        else:
            end = text.find(";", start)
            region = text[start : end if end != -1 else start + 600]
            if (
                region.lstrip().startswith(("(", "async"))
                and "{" in region[:200]
                and "=>" in region[:200]
            ):
                arrow = text.find("=>", start)
                after = text[arrow + 2 :].lstrip()
                if after.startswith("{"):
                    open_at = text.find("{", arrow)
                    region = text[open_at : _matching_brace(text, open_at) + 1]
        lits = _literals_in(region)
        if lits and len(region) < 4000:
            defs.setdefault(name, []).append((match.start(), lits))
        else:
            alias = re.match(r"\s*(?:await\s+)?([A-Za-z_]\w*)\(", region)
            if alias and not match.group(2):
                defs.setdefault(name, []).append(
                    (match.start(), ["${" + alias.group(1) + "()}"])
                )
    return defs


_FUNC_SPAN = re.compile(
    r"(?:function\s+(\w+)\s*(?:<[^(]*>)?\(([^)]*)\)|(?:const|let)\s+(\w+)\s*(?::[^=\n]+)?=\s*(?:async\s*)?\(([^)]*)\)\s*(?::[^=\n{]+)?=>)"
)


def _function_spans(text: str) -> list[tuple[str, list[str], int, int]]:
    """(name, parameter names, start, end) of each named function or arrow function in a file."""
    spans: list[tuple[str, list[str], int, int]] = []
    for match in _FUNC_SPAN.finditer(text):
        name = match.group(1) or match.group(3)
        params_text = match.group(2) if match.group(1) else match.group(4)
        params = [
            p.split(":")[0].split("=")[0].strip().lstrip(".")
            for p in _top_level_split(params_text)
        ]
        after = match.end()
        brace = text.find("{", after) if match.group(1) else None
        if match.group(1):
            end = (
                _matching_brace(text, brace)
                if brace is not None and brace != -1
                else after
            )
        else:
            rest = text[after:].lstrip()
            if rest.startswith("{"):
                open_at = text.find("{", after)
                end = _matching_brace(text, open_at)
            else:
                semi = text.find(";", after)
                end = semi if semi != -1 else after + 1500
        spans.append((name, params, match.start(), end))
    return spans


def _top_level_split(text: str) -> list[str]:
    """Split on commas that are not inside brackets, braces, parentheses or template literals."""
    parts: list[str] = []
    depth = 0
    current = ""
    previous = ""
    for char in text:
        arrow = char == ">" and previous == "="
        previous = char
        if char in "([{<":
            depth += 1
        elif char in ")]}>" and not arrow:
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current)
    return parts


def _ternary_arms(expr: str) -> tuple[str, str] | None:
    """The two arms of a top-level `cond ? a : b` whose arms are both quoted or template literals."""
    depth = 0
    question = None
    index = 0
    while index < len(expr):
        char = expr[index]
        if char == "`":
            index = _template_end(expr, index) + 1
            continue
        if char in "\"'":
            end = expr.find(char, index + 1)
            index = (end if end != -1 else len(expr)) + 1
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif (
            char == "?"
            and depth == 0
            and question is None
            and not expr.startswith("?.", index)
        ):
            question = index
        elif char == ":" and depth == 0 and question is not None:
            first, second = (
                expr[question + 1 : index].strip(),
                expr[index + 1 :].strip(),
            )
            if first[:1] in ("`", '"', "'") and second[:1] in ("`", '"', "'"):
                return first, second
            return None
        index += 1
    return None


def _split_expressions(body: str) -> list[tuple[str, str]]:
    """A template body as a list of ('lit', text) and ('expr', source) parts."""
    parts: list[tuple[str, str]] = []
    index = 0
    buffer = ""
    while index < len(body):
        if body.startswith("${", index):
            if buffer:
                parts.append(("lit", buffer))
                buffer = ""
            end = _matching_brace(body, index + 1)
            parts.append(("expr", body[index + 2 : end]))
            index = end + 1
        else:
            buffer += body[index]
            index += 1
    if buffer:
        parts.append(("lit", buffer))
    return parts


class Resolver:
    """Resolves a path template to segment patterns using definitions in the file and the files it imports."""

    def __init__(self, fe: Frontend) -> None:
        self.fe = fe
        self.defs = {name: _definitions(text) for name, text in fe.files.items()}
        self.spans = {name: _function_spans(text) for name, text in fe.files.items()}
        self._invocations: dict[str, list[tuple[str, int, list[str]]]] = {}
        self._bound_cache: dict[tuple[str, str, int, int], list[str]] = {}
        self.exports: dict[str, dict[str, list[tuple[int, list[str]]]]] = {}
        for name, text in fe.files.items():
            exported = set(_EXPORT_DECL.findall(text))
            self.exports[name] = {
                key: value for key, value in self.defs[name].items() if key in exported
            }
        self.named_imports: dict[str, dict[str, tuple[str, str]]] = {}
        for name, text in fe.files.items():
            table: dict[str, tuple[str, str]] = {}
            for match in _NAMED_IMPORT.finditer(text):
                target = _resolve_import(fe.files, name, match.group(2))
                if target is None:
                    continue
                for item in match.group(1).split(","):
                    item = item.strip()
                    if not item:
                        continue
                    original, _, alias = item.partition(" as ")
                    table[(alias or original).strip()] = (
                        target,
                        original.strip().removeprefix("type "),
                    )
            self.named_imports[name] = table

    def _lookup(
        self, origin: str, name: str, position: int | None = None
    ) -> list[str] | None:
        """Literals of the nearest preceding definition of `name` in the file, else of its imported export."""
        local = self.defs[origin].get(name)
        if local:
            if position is not None:
                before = [entry for entry in local if entry[0] < position]
                if before:
                    return before[-1][1]
            return local[-1][1] if position is None or len(local) == 1 else local[0][1]
        imported = self.named_imports[origin].get(name)
        if imported:
            target, original = imported
            exported = self.exports.get(target, {}).get(original)
            return exported[-1][1] if exported else None
        return None

    def candidates(
        self, origin: str, body: str, depth: int = 0, position: int | None = None
    ) -> list[str]:
        """Concrete-ish path strings (with `{}` for unknown pieces) a template body can produce."""
        results = [""]
        for kind, text in _split_expressions(body):
            if kind == "lit":
                results = [r + text for r in results]
                continue
            expansions = self._expression(origin, text.strip(), depth, position)
            results = [r + e for r in results for e in expansions][:200]
        return results

    def _expression(
        self, origin: str, expr: str, depth: int, position: int | None
    ) -> list[str]:
        arms = _ternary_arms(expr)
        if arms is not None:
            out_arms: list[str] = []
            for arm in arms:
                body = _first_argument(arm, 0) if arm[:1] in ("`", '"', "'") else None
                out_arms.extend(
                    self.candidates(origin, body, depth + 1, position)
                    if body is not None
                    else ["{}"]
                )
            return out_arms
        match = re.match(r"^([A-Za-z_]\w*)\b", expr)
        if match and depth < 6:
            name = match.group(1)
            shadowed = position is not None and self._is_parameter_here(
                origin, name, position
            )
            found = None if shadowed else self._lookup(origin, name, position)
            if found:
                out: list[str] = []
                for lit in found[:6]:
                    out.extend(self.candidates(origin, lit, depth + 1, position))
                return out[:80] or ["{}"]
            if position is not None and depth < 5:
                bound = self._bound_parameter(origin, name, position, depth)
                if bound:
                    return bound
        return ["{}"]

    def _is_parameter_here(self, origin: str, name: str, position: int) -> bool:
        """True when `name` is a parameter of a function holding `position` and no later definition shadows it."""
        for _func, params, start, end in self.spans[origin]:
            if start <= position <= end and name in params:
                nearest = [
                    entry[0]
                    for entry in self.defs[origin].get(name, ())
                    if entry[0] < position
                ]
                return not nearest or max(nearest) < start
        return False

    def _bound_parameter(
        self, origin: str, name: str, position: int, depth: int
    ) -> list[str]:
        """Candidates for a parameter of the enclosing function from the identifiers its callers pass in."""
        enclosing = None
        for span in self.spans[origin]:
            if span[2] <= position <= span[3] and name in span[1]:
                enclosing = span
        if enclosing is None:
            return []
        func, params, _, _ = enclosing
        index = params.index(name)
        key = (origin, func, index, depth)
        if key in self._bound_cache:
            return self._bound_cache[key]
        if func not in self._invocations:
            found_calls: list[tuple[str, int, list[str]]] = []
            for other, text in self.fe.files.items():
                if func not in text:
                    continue
                for match in re.finditer(
                    r"\b" + re.escape(func) + r"\s*(?:<(?:[^<>()]|<[^<>]*>)*>)?\s*\(",
                    text,
                ):
                    args = _top_level_split(
                        text[
                            match.end() : _matching_brace(
                                text, match.end() - 1, "(", ")"
                            )
                        ]
                    )
                    found_calls.append((other, match.start(), args))
            self._invocations[func] = found_calls
        out: list[str] = []
        for other, where, args in self._invocations[func]:
            if index >= len(args):
                continue
            arg = args[index].strip()
            if arg.startswith(("`", '"', "'")):
                body = _first_argument(arg, 0)
                if body is not None:
                    out.extend(self.candidates(other, body, depth + 1, where))
                continue
            if "?" in arg or "=>" in arg:
                for literal in _literals_in(arg):
                    out.extend(self.candidates(other, literal, depth + 1, where))
                continue
            out.extend(
                e for e in self._expression(other, arg, depth + 1, where) if e != "{}"
            )
        self._bound_cache[key] = list(dict.fromkeys(out))[:80]
        return self._bound_cache[key]


def _normalise(pattern: str) -> str:
    """Strip the API prefix, the query string and a trailing slash; keep `{}` placeholders."""
    pattern = pattern.split("?")[0]
    pattern = re.sub(r"^\{\}(?=/api/v1)", "", pattern)
    pattern = re.sub(r"^(?:\{\})?/api/v1", "", pattern)
    return pattern.rstrip("/")


def _first_argument(text: str, start: int) -> str | None:
    """The source of a call's first argument starting at `start`, when it is a template or string literal."""
    char = text[start]
    if char == "`":
        return text[start + 1 : _template_end(text, start)]
    if char in "\"'":
        end = text.find(char, start + 1)
        return text[start + 1 : end] if end != -1 else None
    return None


_TOP_LEVEL = re.compile(
    r"^(export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|const|let|class)\s+(\w+)",
    re.M,
)


def _enclosing_export(text: str, position: int) -> str | None:
    """The exported name of the top-level declaration holding `position`, or None for a non-exported one."""
    last: tuple[bool, str] | None = None
    for match in _TOP_LEVEL.finditer(text, 0, position):
        last = (match.group(1) is not None, match.group(2))
    return last[1] if last and last[0] else None


_BLOCK_COMMENT = re.compile(r"^[ \t]*/\*.*?\*/", re.S | re.M)
_LINE_COMMENT = re.compile(r"^[ \t]*//.*$", re.M)


def _strip_comments(text: str) -> str:
    """Source without block comments and whole-line comments, so a backtick in prose cannot pair with code."""
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", text))


def scan() -> Frontend:
    """Read the frontend source, build the import graph and the call list."""
    fe = Frontend()
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in (".ts", ".tsx") or not path.is_file():
            continue
        rel = _rel(path)
        if _skip(rel) or rel.endswith(".d.ts"):
            continue
        fe.files[rel] = _strip_comments(path.read_text(errors="ignore"))
    for name, text in fe.files.items():
        targets: set[str] = set()
        for pattern in (_IMPORT, _DYNAMIC_IMPORT):
            for match in pattern.finditer(text):
                target = _resolve_import(fe.files, name, match.group(1))
                if target:
                    targets.add(target)
        for match in _GLOB.finditer(text):
            targets |= _expand_glob(fe.files, name, match.group(1))
        fe.imports[name] = targets
        for target in targets:
            fe.importers.setdefault(target, set()).add(name)
    stack = ["main.tsx"]
    while stack:
        current = stack.pop()
        if current in fe.reachable or current not in fe.files:
            continue
        fe.reachable.add(current)
        stack.extend(fe.imports.get(current, ()))
    for name, text in fe.files.items():
        fe.used_names[name] = set(_IDENT.findall(text))
    resolver = Resolver(fe)
    for name, text in fe.files.items():
        for match in _CALL.finditer(text):
            body = _first_argument(text, match.end())
            if body is None:
                ident = _IDENT.match(text, match.end())
                if ident is None:
                    continue
                body = "${" + ident.group(0) + "}"
            patterns = tuple(
                dict.fromkeys(
                    _normalise(c)
                    for c in resolver.candidates(name, body, 0, match.start())
                )
            )
            wrapper = _enclosing_export(text, match.start())
            fe.calls.append(Call(name, CALL_METHODS[match.group(1)], patterns, wrapper))
    for name, text in fe.files.items():
        methods = {call.method for call in fe.calls if call.file == name}
        if not methods:
            continue
        seen = {
            pattern
            for call in fe.calls
            if call.file == name
            for pattern in call.patterns
        }
        extra: list[str] = []
        for literal in _literals_in(text):
            for candidate in resolver.candidates(name, literal):
                normal = _normalise(candidate)
                if (
                    normal.startswith("/")
                    and normal not in seen
                    and normal.count("/") >= 2
                ):
                    extra.append(normal)
        if extra:
            for method in sorted(methods):
                fe.calls.append(
                    Call(name, method, tuple(dict.fromkeys(extra)), None, True)
                )
    return fe


def call_is_live(fe: Frontend, call: Call) -> bool:
    """True when the call's file is reachable and, for a call inside an export, another reachable file uses it."""
    if call.file not in fe.reachable:
        return False
    if call.wrapper is None:
        return True
    for other in fe.reachable:
        if other != call.file and call.wrapper in fe.used_names.get(other, ()):
            return True
    # An export used only inside its own file (a helper component) counts when the file is a routed screen or
    # imported by one: the file-level reachability above already holds.
    own = len(re.findall(r"\b" + re.escape(call.wrapper) + r"\b", fe.files[call.file]))
    return own > 1 and bool(fe.importers.get(call.file))


def match_tier(pattern: str, backend_path: str) -> str | None:
    """How a frontend pattern matches a backend path template: `exact`, `dynamic`, `suffix` or None.

    A backend `{param}` segment matches any frontend segment. A frontend `{}` segment (an unknown value)
    against a backend literal segment is `dynamic`; a pattern with an unknown prefix matches the tail of the
    backend path and is `suffix`. A pattern that leaves a literal segment of the route unknown and also names a word
    where the route takes a value (`/{}/comments/{}/reaction` against `/options/{id}`) calls another route: no match.
    """
    front = [s for s in pattern.strip("/").split("/") if s != ""]
    back = [
        s for s in backend_path.removeprefix("/api/v1").strip("/").split("/") if s != ""
    ]
    if not pattern.startswith("/") and pattern.startswith("{}"):
        unknown_prefix = True
        front = front[1:]
        if not front:
            return None
    else:
        unknown_prefix = False
    if unknown_prefix:
        if len(front) > len(back):
            return None
        aligned = back[len(back) - len(front) :]
    else:
        if len(front) != len(back):
            return None
        aligned = back
    tier = "suffix" if unknown_prefix else "exact"
    word_for_value = any(b.startswith("{") and "{}" not in f for f, b in zip(front, aligned))
    for f_seg, b_seg in zip(front, aligned):
        if b_seg.startswith("{"):
            continue
        if f_seg == "{}":
            if word_for_value:
                return None
            tier = "dynamic" if tier == "exact" else tier
            continue
        if "{}" in f_seg:
            rx = "[^/]*".join(re.escape(part) for part in f_seg.split("{}"))
            if not re.fullmatch(rx, b_seg):
                return None
            tier = "dynamic" if tier == "exact" else tier
            continue
        if f_seg != b_seg:
            return None
    if unknown_prefix and len(front) < 2 and all(s.startswith("{") for s in aligned):
        return None
    return tier
