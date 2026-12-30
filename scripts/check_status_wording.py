#!/usr/bin/env python3
"""
Module: check_status_wording

Fails when text a person reads calls a stage workflow position a "phase". The word for it is "status"
(docs/website/docs/reference/glossary.md, "Status (workflow)"); API fields, addresses and stored keys keep
`phase`, so only text a person reads is judged:

- frontend: string literals and JSX text in `frontend/src/**/*.ts(x)` (stories and test helpers included, so
  their assertions match the product), comments excluded;
- backend and MCP server: string literals that are not docstrings, plus the docstrings of routes and of schema
  classes (which become the OpenAPI descriptions) in `backend/app` and `mcp-server`, tests excluded;
- documentation: the website pages, the user guide, the MCP server guide, the README and the agent skill,
  outside code fences and inline code.

A literal is judged only when it reads as text (it has a space or starts with a capital letter), is not an
address (contains `/`) and is not an identifier (`phase-review`). Text inside backticks is never judged.
`frontend_texts`, `python_texts`, `markdown_texts` and `text_files` read those texts for any wording check
(`check_formal_wording` uses them too); the `*_findings` functions judge them.

A use of the word in another sense (a stage called "Phase", a project named for a delivery phase) carries
`phase-wording-ok: <reason>` on its line or the line above. The baseline is empty.

Run from the repository root. Exits 1 and prints `path:line: text` for each finding.
"""

import ast
import io
import re
import sys
import tokenize
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = "phase-wording-ok"
WORD = re.compile(r"\bphases?\b", re.IGNORECASE)
# No finding is possible in a file without this, so such a file is not parsed.
MENTION = re.compile("phase", re.IGNORECASE)
_LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`', re.S)
_JSX_TEXT = re.compile(r">([^<>{}\n]*)<")
# A numbered phase of an implementation plan cited in documentation, not a workflow position.
_PLAN_PHASE = re.compile(r"\b[Pp]hases? \d+\w*")
_ROUTE_VERBS = {"get", "post", "put", "patch", "delete"}

DOC_FILES = ["README.md", "docs/user-guide.md", "docs/mcp-server.md", "mcp-server/skill/reqtrack-mcp/SKILL.md"]
DOC_TREES = ["docs/website/docs"]


def reads_as_text(body: str) -> bool:
    """Whether a literal is text a person reads rather than an identifier, an address or an import path.

    Args:
        body: The literal's content without its quotes.
    """
    stripped = body.strip()
    if "/" in stripped or stripped.startswith("phase-"):
        return False
    return bool(re.search(r"\s", body)) or stripped[:1].isupper()


def uses_the_word(body: str) -> bool:
    """Whether the text, outside backticks, contains the word "phase" or "phases".

    Args:
        body: Text to judge.
    """
    parts = re.split(r"(`[^`]*`|\$\{[^}]*\})", body)
    return any(WORD.search(p) for p in parts if not p.startswith(("`", "${")))


def _marked(lines: list[str], line: int) -> bool:
    """Whether the 1-based line, or the one above it, carries the exemption marker."""
    here = lines[line - 1] if 0 < line <= len(lines) else ""
    above = lines[line - 2] if line >= 2 else ""
    return MARKER in here or MARKER in above


def _blank_comments(source: str) -> str:
    """Replaces comments of a TypeScript source with spaces, keeping line numbers and offsets."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))  # noqa: E731
    source = re.sub(r"/\*.*?\*/", blank, source, flags=re.S)
    return re.sub(r"(?m)(^|[^:\"'`])//.*$", lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), source)


def frontend_texts(source: str) -> list[tuple[int, str]]:
    """Returns `(line, text)` for each text literal and JSX text of a TypeScript source, comments excluded.

    Args:
        source: The content of one `.ts` or `.tsx` file.
    """
    code = _blank_comments(source)
    found = []
    for match in _LITERAL.finditer(code):
        body = match.group(0)[1:-1]
        if reads_as_text(body):
            found.append((code.count("\n", 0, match.start()) + 1, body))
    for match in _JSX_TEXT.finditer(code):
        body = match.group(1)
        if body.strip() and "=>" not in body and not re.search(r"[(){};=]", body):
            found.append((code.count("\n", 0, match.start()) + 1, body))
    return found


def frontend_findings(source: str) -> list[tuple[int, str]]:
    """Returns `(line, text)` for each text literal or JSX text of a TypeScript source that says "phase".

    Args:
        source: The content of one `.ts` or `.tsx` file.
    """
    lines = source.splitlines()
    return [(line, body.strip()[:100]) for line, body in frontend_texts(source) if uses_the_word(body) and not _marked(lines, line)]


def python_texts(source: str, path: str = "") -> list[tuple[int, str]]:
    """Returns `(line, text)` for each text literal, route docstring and schema docstring of a Python source.

    Args:
        source: The content of one `.py` file.
        path: The file's repository-relative path; a class docstring under `schemas/` or `routers/` is read.
    """
    tree = ast.parse(source)
    plain_docs: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            continue
        first = node.body[0] if node.body else None
        if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)):
            continue
        is_route = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
            isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in _ROUTE_VERBS for d in node.decorator_list
        )
        is_schema = isinstance(node, ast.ClassDef) and ("/schemas/" in path or "/routers/" in path)
        if not (is_route or is_schema):
            plain_docs.update(range(first.value.lineno, first.value.end_lineno + 1))
    found = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        row = token.start[0]
        if row in plain_docs:
            continue
        if token.type == tokenize.STRING:
            match = re.match(r"^([rRbBuU]*)('''|\"\"\"|'|\")(.*)(\2)$", token.string, re.S)
            if not match or "f" in match.group(1).lower():
                continue
            body = match.group(3)
        elif token.type == tokenize.FSTRING_MIDDLE:
            body = token.string
        else:
            continue
        if reads_as_text(body):
            found.append((row, body))
    return found


def python_findings(source: str, path: str = "") -> list[tuple[int, str]]:
    """Returns `(line, text)` for each text literal, route docstring or schema docstring that says "phase".

    Args:
        source: The content of one `.py` file.
        path: The file's repository-relative path, as for `python_texts`.
    """
    lines = source.splitlines()
    return [
        (line, " ".join(body.split())[:100])
        for line, body in python_texts(source, path)
        if uses_the_word(body) and not _marked(lines, line)
    ]


def markdown_texts(source: str) -> list[tuple[int, str]]:
    """Returns `(line, text)` for each line of a Markdown file outside code fences, without tags and link targets.

    Args:
        source: The content of one `.md` or `.mdx` file.
    """
    found = []
    fenced = False
    for number, line in enumerate(source.splitlines(), start=1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            found.append((number, re.sub(r"\]\([^)]*\)", "]", re.sub(r"<[^>]+>", " ", line))))
    return found


def markdown_findings(source: str) -> list[tuple[int, str]]:
    """Returns `(line, text)` for each line of a Markdown file that says "phase" outside code.

    Args:
        source: The content of one `.md` or `.mdx` file.
    """
    lines = source.splitlines()
    return [
        (number, lines[number - 1].strip()[:100])
        for number, text in markdown_texts(source)
        if uses_the_word(_PLAN_PHASE.sub(" ", text)) and not _marked(lines, number)
    ]


def text_files(root: Path = ROOT) -> Iterator[tuple[Path, Callable[[str], list[tuple[int, str]]]]]:
    """Yields each file whose text a person reads, with the reader of its texts.

    Args:
        root: The repository root.
    """
    for path in sorted((root / "frontend" / "src").rglob("*.ts*")):
        if path.suffix in {".ts", ".tsx"}:
            yield path, frontend_texts
    for base in ("backend/app", "mcp-server"):
        for path in sorted((root / base).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            if "/tests/" in rel or "/.venv/" in rel or "/alembic/" in rel or path.name.startswith("test_"):
                continue
            yield path, partial(python_texts, path="/" + rel)
    docs = [root / name for name in DOC_FILES]
    for tree in DOC_TREES:
        docs += sorted((root / tree).rglob("*.md")) + sorted((root / tree).rglob("*.mdx"))
    for path in docs:
        if path.is_file() and "node_modules" not in path.parts:
            yield path, markdown_texts


def violations(root: Path = ROOT) -> list[str]:
    """Returns `path:line: text` for every use of the workflow sense of "phase" in text a person reads.

    Args:
        root: The repository root.
    """
    found: list[str] = []
    for path, _texts in text_files(root):
        source = path.read_text(encoding="utf-8")
        if not MENTION.search(source):
            continue
        rel = path.relative_to(root).as_posix()
        if path.suffix == ".py":
            findings = python_findings(source, "/" + rel)
        else:
            findings = markdown_findings(source) if path.suffix in {".md", ".mdx"} else frontend_findings(source)
        found += [f"{rel}:{line}: {text}" for line, text in findings]
    return found


def main() -> int:
    """Prints each finding and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    if found:
        print(f"\n{len(found)} use(s) of the workflow sense of 'phase'; write 'status' (or add `{MARKER}: <reason>`).", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
