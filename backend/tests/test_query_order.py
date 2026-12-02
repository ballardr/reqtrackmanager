"""
Pins scripts/check_query_order.py: no backend query that can return several rows lacks an `ORDER BY`, and the
checker still flags each shape it claims to and skips each shape it claims not to.

Skipped when the repository root is not visible (the backend container mounts only backend/); CI's `docs` job and
the pre-commit hook run the script directly.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_query_order.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_query_order", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository checkout not available")


def _shapes(body: str) -> list[str]:
    """Returns the shapes the checker reports for the statements in one function body."""
    source = "def f(db):\n" + "".join(f"    {line}\n" for line in body.strip().splitlines())
    return [f.shape for f in checker.check_text("backend/tests/sample.py", source)]


def test_repository_queries_are_ordered():
    """Every Python file under backend/ is free of an unordered multi-row query."""
    assert [str(f) for f in checker.find_problems()] == []


@pytest.mark.parametrize(
    ("body", "shape"),
    [
        ("return db.scalars(select(User)).all()", "all"),
        ("return list(db.scalars(select(User)))", "all"),
        ("for u in db.scalars(select(User)):\n    print(u)", "iterate"),
        ("return [u.id for u in db.scalars(select(User))]", "iterate"),
        ("return db.scalars(select(User)).first()", "first"),
        ("return db.execute(select(User.id, User.name)).all()", "all"),
        ("stmt = select(User)\nstmt = stmt.where(User.id > 1)\nreturn db.scalars(stmt).all()", "all"),
        ("return db.scalars(select(User)).all()[0]", "index"),
        ("rows = db.scalars(select(User)).all()\nreturn rows[0]", "all"),
        ("rows = db.scalars(select(User)).all()\nreturn [r.id for r in rows]", "all"),
        ("return db.scalars(select(User)).unique().all()", "all"),
        ("return db.execute(text('SELECT id FROM users')).all()", "raw SQL, all"),
        ("return db.scalars(select(User)).all() if x else []", "all"),
    ],
)
def test_unordered_multi_row_queries_are_flagged(body, shape):
    """Each unordered way of reading several rows reports the way the result is read."""
    assert _shapes(body) == [shape]


@pytest.mark.parametrize(
    "body",
    [
        "return db.scalars(select(User).order_by(User.id)).all()",
        "stmt = select(User)\nstmt = stmt.order_by(User.name)\nreturn db.scalars(stmt).all()",
        "stmt = select(User).order_by(User.id)\nstmt = stmt.where(User.id > 1)\nreturn db.scalars(stmt).all()",
        "return db.execute(text('SELECT id FROM users ORDER BY id')).all()",
        "return db.scalar(select(func.count()).select_from(User))",
        "return db.scalars(select(func.max(User.age))).one()",
        "return db.execute(select(func.count(User.id), func.max(User.age))).one()",
        "return db.scalars(select(User)).one_or_none()",
        "return db.scalars(select(User)).scalar_one()",
        "return db.scalars(select(User).limit(1)).first()",
        "return set(db.scalars(select(User.id)))",
        "return sorted(db.scalars(select(User.name)))",
        "return len(db.scalars(select(User)).all())",
        "return {u.id: u for u in db.scalars(select(User))}",
        "return {u.id for u in db.scalars(select(User))}",
        "ids = db.scalars(select(User.id)).all()\nreturn set(ids)",
        "ids = db.scalars(select(User.id)).all()\nreturn bool(ids)",
        "s = set()\ns.update(db.scalars(select(User.id)))",
        "db.execute(select(User.id).where(User.id == 1).with_for_update())",
        "for u in db.scalars(select(User)):  # query-order-ok: fills a set\n    print(u)",
        "# query-order-ok: the caller sorts\nreturn db.scalars(select(User)).all()",
        "return db.scalars(select(User.id, func.count()).group_by(User.id).order_by(User.id)).all()",
    ],
)
def test_ordered_single_row_and_order_insensitive_reads_are_not_flagged(body):
    """An ordered query, a single-row read, an aggregate and an order-insensitive reader pass."""
    assert _shapes(body) == []


def test_an_aggregate_with_group_by_is_still_checked():
    """`group_by` returns a row per group, so the aggregate shortcut does not apply."""
    assert _shapes("return db.execute(select(User.team, func.count()).group_by(User.team)).all()") == ["all"]
    assert _shapes("return db.execute(select(func.count()).group_by(User.team)).all()") == ["all"]


def test_unparseable_file_has_no_findings():
    """A file that does not parse is left to the compiler."""
    assert checker.check_text("backend/tests/bad.py", "def (:\n") == []
