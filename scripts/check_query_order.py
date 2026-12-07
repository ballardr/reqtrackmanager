#!/usr/bin/env python3
"""
Module: check_query_order

Fails when a query that can return more than one row has no `ORDER BY` (CLAUDE.md "Testing Requirements"):
Postgres returns rows in no defined order without one, so a list or an assertion on a sequence passes on one
run, machine or table size and fails on another.

Scans every Python file under `backend/` (application, modules, migrations, scripts and tests) with `ast`.
An executed query is flagged when all of these hold:
- it is a SQLAlchemy `select(...)` (also reached through a local variable such as `stmt = select(...)` followed
  by `stmt = stmt.where(...)`) or a `db.query(...)` chain, or a `text("SELECT ...")` string;
- none of its assignments or chain calls carry `.order_by(...)` (or `ORDER BY` in the text);
- the result is read as a sequence: `.all()`, `.fetchall()`, iteration, `list(...)`, an index, a return or an
  argument, or `.first()` (a first row of an undefined order).

Not flagged, because the order cannot be observed or there is one row:
- aggregates (`select(func.count(...))` with no `group_by`), `scalar_one`, `scalar_one_or_none`, `one`,
  `one_or_none`, `scalar`, `.limit(1)`, a statement used as a subquery, `exists()` or `in_(select(...))`;
- a result passed through an order-insensitive reader (`set`, `sorted`, `len`, `sum`, `any`, `all`, `min`, `max`,
  `dict`, `frozenset`, `Counter`, a set or dict comprehension, a truth test), including through one local
  variable whose every use is such a reader.

A deliberate exception carries `query-order-ok: <reason>` on a line of the statement or the line above it.

Known limits: a statement built in one function and executed in another, a query run by a helper that takes
the statement as a parameter, and a lazy relationship load are not seen; relationships declare their own order.

Usage: python scripts/check_query_order.py             (exit 1 and a list on failure)
       python scripts/check_query_order.py --summary   (counts per directory and per shape)
       python scripts/check_query_order.py --staged    (only the staged files)
Dependencies: standard library and `git` only. Also run by backend/tests/test_query_order.py when the
repository is available.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"

EXEMPT_MARKER = "query-order-ok:"

SKIP_PARTS = {".venv", "__pycache__", "test-results", "node_modules", "data"}

# Methods that execute a statement.
EXECUTORS = {"scalars", "execute", "scalar"}
# Result methods that read exactly one row (or none), so there is no order to observe.
SINGLE_ROW = {"scalar_one", "scalar_one_or_none", "one", "one_or_none", "scalar", "rowcount", "fetchone", "close"}
# Result methods that pass the result on unchanged for the purpose of ordering.
PASS_THROUGH = {"unique", "mappings", "scalars", "yield_per", "partitions", "tuples"}
# Methods of a collection that absorb a whole result without keeping its order (`set.update`, `dict.update`).
ORDER_INSENSITIVE_METHODS = {"update", "difference_update", "intersection_update", "union", "isdisjoint", "issubset", "issuperset"}
# Readers of a whole result that give the same answer in any order.
ORDER_INSENSITIVE_CALLS = {
    "set",
    "sorted",
    "frozenset",
    "len",
    "sum",
    "any",
    "all",
    "min",
    "max",
    "dict",
    "Counter",
    "bool",
}
# A call that keeps the order it was given.
SEQUENCE_CALLS = {"list", "tuple"}
# Words in raw SQL that make a statement single-row or order-free.
RAW_SQL_SINGLE = re.compile(
    r"\b(count|sum|min|max|avg|bool_or|bool_and|exists|pg_advisory\w*|pg_try_advisory\w*|nextval|now)\s*\(|for update|limit\s+1\b|"
    r"\bselect\s+1\b|current_setting|pg_|information_schema|version\(\)",
    re.I,
)


@dataclass(frozen=True)
class Finding:
    """One unordered multi-row query: its file, line and the way the result is read."""

    path: str
    line: int
    shape: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.shape}: add `.order_by(...)` or `# {EXEMPT_MARKER} <reason>`"


def _chain(expr: ast.AST) -> tuple[ast.AST, list[str], list[ast.Call]]:
    """Unwinds `root.a(...).b(...)` into (root, method names in call order, the method calls)."""
    methods: list[str] = []
    calls: list[ast.Call] = []
    while isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute):
        methods.append(expr.func.attr)
        calls.append(expr)
        expr = expr.func.value
    methods.reverse()
    calls.reverse()
    return expr, methods, calls


def _is_select_call(node: ast.AST) -> bool:
    """True for `select(...)` and `x.select(...)` used as a statement root (not a method of a chain)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Name) and func.id == "select") or (
        isinstance(func, ast.Attribute) and func.attr == "select" and isinstance(func.value, ast.Name) and func.value.id in {"sa", "sql"}
    )


def _is_query_call(node: ast.AST) -> bool:
    """True for a legacy `session.query(...)` root."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "query"
        and isinstance(node.func.value, ast.Name)
    )


def _args_are_aggregates(call: ast.Call) -> bool:
    """True when every column of `select(...)` is a `func.x(...)` call (a single row without `group_by`)."""
    if not call.args:
        return False
    for arg in call.args:
        inner = arg
        if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute) and inner.func.attr == "label":
            inner = inner.func.value
        if not (
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Attribute)
            and isinstance(inner.func.value, ast.Name)
            and inner.func.value.id == "func"
        ):
            return False
    return True


@dataclass
class StatementInfo:
    """What a statement expression is: a query at all, ordered, single-row by construction."""

    is_query: bool = False
    ordered: bool = False
    single_row: bool = False


class _Scope:
    """Statement variables of one function (or the module body) and their uses."""

    def __init__(self, node: ast.AST) -> None:
        self.node = node
        self.variables: dict[str, StatementInfo] = {}
        self.assignments: dict[str, list[ast.AST]] = {}


class Checker:
    """Scans one parsed file; collects findings in `self.findings`."""

    def __init__(self, rel: str, source: str) -> None:
        self.rel = rel
        self.lines = source.splitlines()
        self.tree = ast.parse(source)
        self.parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(self.tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent
        self.scopes: dict[ast.AST, _Scope] = {}
        self.findings: list[Finding] = []

    # ---- scopes and variables -------------------------------------------------------------------

    def scope_of(self, node: ast.AST) -> ast.AST:
        """The nearest enclosing function, or the module."""
        cur = node
        while cur in self.parents:
            cur = self.parents[cur]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                return cur
        return self.tree

    def statement_info(self, expr: ast.AST, scope: _Scope | None) -> StatementInfo:
        """Classifies a statement expression: its chain's root, order_by, aggregates and limit(1)."""
        root, methods, calls = _chain(expr)
        info = StatementInfo()
        if _is_select_call(root) or _is_query_call(root):
            info.is_query = True
            select_call = root if isinstance(root, ast.Call) else None
        elif _is_select_call(expr) and not methods:
            info.is_query = True
            select_call = expr if isinstance(expr, ast.Call) else None
        elif isinstance(root, ast.Name) and scope is not None and root.id in scope.variables:
            base = scope.variables[root.id]
            info.is_query = base.is_query
            info.ordered = base.ordered
            info.single_row = base.single_row
            select_call = None
        else:
            return info
        if _is_select_call(expr) and not methods:
            select_call = expr if isinstance(expr, ast.Call) else None
        if "order_by" in methods:
            info.ordered = True
        if select_call is not None and _args_are_aggregates(select_call) and "group_by" not in methods:
            info.single_row = True
        for name, call in zip(methods, calls, strict=True):
            if name == "limit" and call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == 1:
                info.single_row = True
        if "with_for_update" in methods or "exists" in methods or "subquery" in methods or "scalar_subquery" in methods or "cte" in methods:
            info.single_row = True
        return info

    def build_scope(self, node: ast.AST) -> _Scope:
        """Records every statement variable assigned directly in the scope (not in nested functions)."""
        scope = _Scope(node)
        assigns: list[tuple[str, ast.AST]] = []
        stack = list(ast.iter_child_nodes(node))
        while stack:
            cur = stack.pop()
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            if isinstance(cur, ast.Assign):
                for target in cur.targets:
                    if isinstance(target, ast.Name):
                        assigns.append((target.id, cur.value))
            elif isinstance(cur, ast.AnnAssign) and isinstance(cur.target, ast.Name) and cur.value is not None:
                assigns.append((cur.target.id, cur.value))
            stack.extend(ast.iter_child_nodes(cur))
        assigns.sort(key=lambda item: (getattr(item[1], "lineno", 0), getattr(item[1], "col_offset", 0)))
        for name, value in assigns:
            info = self.statement_info(value, scope)
            if not info.is_query:
                continue
            prior = scope.variables.get(name)
            if prior is not None:
                info.ordered = info.ordered or prior.ordered
                info.single_row = info.single_row or prior.single_row
            scope.variables[name] = info
            scope.assignments.setdefault(name, []).append(value)
        return scope

    # ---- consumption ----------------------------------------------------------------------------

    def _exempt(self, node: ast.AST) -> bool:
        """True when the marker is on a line of the node or the line above it."""
        start = getattr(node, "lineno", 1)
        end = getattr(node, "end_lineno", start)
        for number in range(max(1, start - 1), end + 1):
            if number <= len(self.lines) and EXEMPT_MARKER in self.lines[number - 1]:
                return True
        return False

    def _insensitive_use(self, name: ast.Name) -> bool:
        """True when this load of a result variable reads it in a way that ignores order."""
        parent = self.parents.get(name)
        if isinstance(parent, ast.Call) and name in parent.args:
            func = parent.func
            if isinstance(func, ast.Attribute) and func.attr in ORDER_INSENSITIVE_METHODS:
                return True
            return isinstance(func, ast.Name) and func.id in ORDER_INSENSITIVE_CALLS
        if isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not):
            return True
        if isinstance(parent, (ast.If, ast.While, ast.IfExp)) and getattr(parent, "test", None) is name:
            return True
        if isinstance(parent, ast.BoolOp):
            return True
        if isinstance(parent, ast.comprehension) and parent.iter is name:
            comp = self.parents.get(parent)
            if isinstance(comp, (ast.SetComp, ast.DictComp)):
                return True
            if isinstance(comp, (ast.ListComp, ast.GeneratorExp)):
                return self._wrapped_insensitive(comp)
            return False
        if isinstance(parent, ast.Compare):
            others = [parent.left, *parent.comparators]
            return all(
                o is name or (isinstance(o, (ast.List, ast.Tuple, ast.Set)) and len(o.elts) <= 1) or isinstance(o, ast.Constant)
                for o in others
            )
        return False

    def _wrapped_insensitive(self, node: ast.AST) -> bool:
        """True when a comprehension or call result is read by an order-insensitive function."""
        parent = self.parents.get(node)
        if isinstance(parent, ast.Call) and node in parent.args:
            func = parent.func
            return isinstance(func, ast.Name) and func.id in ORDER_INSENSITIVE_CALLS
        if isinstance(parent, ast.Compare):
            others = [parent.left, *parent.comparators]
            return all(o is node or isinstance(o, (ast.Set, ast.SetComp, ast.Constant)) for o in others)
        return False

    def _variable_is_insensitive(self, var: str, assign: ast.Assign, scope_node: ast.AST) -> bool:
        """True when every use of the variable after its assignment ignores order."""
        uses = [
            n
            for n in ast.walk(scope_node)
            if isinstance(n, ast.Name) and n.id == var and isinstance(n.ctx, ast.Load) and getattr(n, "lineno", 0) >= assign.lineno
        ]
        return all(self._insensitive_use(u) for u in uses)

    def consumption(self, call: ast.Call) -> str | None:
        """Names how an executed result is read (`all`, `first`, `iterate`, `value`) or None when order is irrelevant."""
        cur: ast.AST = call
        shape = "value"
        while True:
            parent = self.parents.get(cur)
            if isinstance(parent, ast.Attribute) and parent.value is cur:
                outer = self.parents.get(parent)
                if not (isinstance(outer, ast.Call) and outer.func is parent):
                    return None
                attr = parent.attr
                if attr in SINGLE_ROW:
                    return None
                if attr == "first":
                    return "first"
                if attr in PASS_THROUGH:
                    cur = outer
                    continue
                if attr in {"all", "fetchall"}:
                    cur = outer
                    shape = "all"
                    break
                return None
            if isinstance(parent, ast.For) and parent.iter is cur:
                return "iterate"
            if isinstance(parent, ast.comprehension) and parent.iter is cur:
                comp = self.parents.get(parent)
                if isinstance(comp, (ast.SetComp, ast.DictComp)):
                    return None
                if isinstance(comp, (ast.ListComp, ast.GeneratorExp)) and self._wrapped_insensitive(comp):
                    return None
                return "iterate"
            if isinstance(parent, ast.IfExp) and cur is not parent.test:
                cur = parent
                continue
            if isinstance(parent, ast.Call) and cur in parent.args:
                if isinstance(parent.func, ast.Attribute) and parent.func.attr in ORDER_INSENSITIVE_METHODS:
                    return None
                if isinstance(parent.func, ast.Name):
                    if parent.func.id in ORDER_INSENSITIVE_CALLS:
                        return None
                    if parent.func.id in SEQUENCE_CALLS:
                        cur = parent
                        shape = "all"
                        break
            shape = "value"
            break
        return self._read_shape(cur, shape)

    def _read_shape(self, node: ast.AST, shape: str) -> str | None:
        """Decides from where a materialised result goes (assigned, indexed, compared, returned, passed on)."""
        parent = self.parents.get(node)
        while isinstance(parent, ast.IfExp) and node is not parent.test:
            node, parent = parent, self.parents.get(parent)
        if isinstance(parent, ast.Call) and node in parent.args:
            if isinstance(parent.func, ast.Name) and parent.func.id in ORDER_INSENSITIVE_CALLS:
                return None
            if isinstance(parent.func, ast.Attribute) and parent.func.attr in ORDER_INSENSITIVE_METHODS:
                return None
        if isinstance(parent, ast.Compare):
            others = [parent.left, *parent.comparators]
            if all(o is node or isinstance(o, (ast.Set, ast.SetComp, ast.Constant)) for o in others):
                return None
            if all(o is node or (isinstance(o, (ast.List, ast.Tuple)) and len(o.elts) <= 1) for o in others):
                return None
        if isinstance(parent, ast.Subscript):
            return "index"
        if isinstance(parent, ast.Assign) and len(parent.targets) == 1 and isinstance(parent.targets[0], ast.Name):
            scope_node = self.scope_of(parent)
            if self._variable_is_insensitive(parent.targets[0].id, parent, scope_node):
                return None
            return shape
        if isinstance(parent, ast.comprehension) and parent.iter is node:
            comp = self.parents.get(parent)
            if isinstance(comp, (ast.SetComp, ast.DictComp)):
                return None
            if isinstance(comp, (ast.ListComp, ast.GeneratorExp)) and self._wrapped_insensitive(comp):
                return None
        if isinstance(parent, ast.For) and parent.iter is node:
            return "iterate"
        return shape

    # ---- scan -----------------------------------------------------------------------------------

    def scan(self) -> list[Finding]:
        """Finds every executed, unordered, multi-row query in the file."""
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.Module)):
                self.scopes[node] = self.build_scope(node)
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            attr = node.func.attr
            if attr in EXECUTORS and node.args:
                self._check_executed(node, node.args[0])
            elif attr == "all" and not node.args:
                inner = node.func.value
                root, methods, _ = _chain(inner)
                if _is_query_call(root) and "order_by" not in methods:
                    shape = self.consumption(node)  # legacy chain ends in .all()
                    info = self.statement_info(inner, None)
                    if info.is_query and not info.ordered and not info.single_row and shape is not None:
                        self._add(node, "all")
        return self.findings

    def _check_executed(self, call: ast.Call, arg: ast.AST) -> None:
        """Checks one `X.scalars(arg)`, `X.execute(arg)` or `X.scalar(arg)` call."""
        if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == "text":
            self._check_raw(call, arg)
            return
        scope = self.scopes.get(self.scope_of(call))
        info = self.statement_info(arg, scope)
        if not info.is_query or info.ordered or info.single_row:
            return
        if call.func.attr == "scalar":  # type: ignore[union-attr]
            return
        shape = self.consumption(call)
        if shape is None:
            return
        self._add(call, shape)

    def _check_raw(self, call: ast.Call, text_call: ast.Call) -> None:
        """Checks an executed `text("SELECT ...")`."""
        if not (text_call.args and isinstance(text_call.args[0], ast.Constant) and isinstance(text_call.args[0].value, str)):
            return
        sql = text_call.args[0].value
        if not re.match(r"\s*(with|select)\b", sql, re.I):
            return
        if re.search(r"\border\s+by\b", sql, re.I) or RAW_SQL_SINGLE.search(sql):
            return
        shape = self.consumption(call)
        if shape is not None:
            self._add(call, f"raw SQL, {shape}")

    def _add(self, node: ast.AST, shape: str) -> None:
        """Records a finding unless the statement carries the exemption marker."""
        if self._exempt(node):
            return
        self.findings.append(Finding(self.rel, getattr(node, "lineno", 0), shape))


def check_text(rel: str, source: str) -> list[Finding]:
    """Returns the findings for one file's source; a file that does not parse has none."""
    try:
        return Checker(rel, source).scan()
    except SyntaxError:
        return []


def _files(staged: bool) -> list[Path]:
    """Python files under backend/ (or only the staged ones)."""
    if staged:
        out = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        candidates = [ROOT / p for p in out if p.startswith("backend/") and p.endswith(".py")]
    else:
        candidates = sorted(BACKEND.rglob("*.py"))
    return [p for p in candidates if not (SKIP_PARTS & set(p.relative_to(ROOT).parts)) and p.is_file()]


def find_problems(staged: bool = False) -> list[Finding]:
    """Scans the repository and returns every finding, ordered by path and line."""
    found: list[Finding] = []
    for path in _files(staged):
        found.extend(check_text(path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8")))
    return sorted(found, key=lambda f: (f.path, f.line))


def _directory(path: str) -> str:
    """Groups a path into a reporting bucket."""
    parts = path.split("/")
    if "tests" in parts:
        return "tests (backend/tests and module tests)"
    if "migrations" in parts or "alembic" in parts:
        return "migrations"
    if parts[:3] == ["backend", "app", "modules"]:
        return f"app/modules/{parts[3]}"
    if parts[:3] == ["backend", "app", "routers"] or parts[:3] == ["backend", "app", "services"]:
        return "/".join(parts[1:3])
    return "/".join(parts[1:3]) if len(parts) > 2 else path


def main(argv: list[str]) -> int:
    """Command-line entry point; returns the process exit code."""
    problems = find_problems(staged="--staged" in argv)
    if "--summary" in argv:
        by_dir = Counter(_directory(f.path) for f in problems)
        by_shape = Counter(f.shape for f in problems)
        for name, count in sorted(by_dir.items()):
            print(f"{count:5d}  {name}")
        print()
        for name, count in sorted(by_shape.items()):
            print(f"{count:5d}  {name}")
        print(f"\n{len(problems)} finding(s)")
        return 1 if problems else 0
    for finding in problems:
        print(finding)
    if problems:
        print(f"\n{len(problems)} unordered multi-row query/queries; every query returning more than one row needs an ORDER BY.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
