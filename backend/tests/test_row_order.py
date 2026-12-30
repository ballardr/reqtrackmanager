"""
Pins scripts/check_row_order.py: the order of rows is changed with the shared drag handle, never a list's own Move up and
Move down controls (docs/ux-style-guide.md, "Pattern: row reorder").

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_row_order.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_row_order", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_every_ordered_list_uses_the_drag_handle():
    """No screen of the application draws a one-step move of its own."""
    assert checker.violations() == []


@pytest.mark.parametrize(("source", "lines"), [
    ('<button aria-label="Move up"><ArrowUp /></button>', [1]),
    ("const s = {\n  down: (name: string) => `Move ${name} down`,\n};", [2]),
    ("<button>Move down</button>", [1]),
    ('move(id: string, direction: "up" | "down"): Promise<void>;', [1]),
    ('type Direction = "up" | "down" | "left" | "right";', []),
    ('type SlotKey = "left" | "up" | "down";', []),
    ('{ value: "move_up", label: "Move up one level" }', []),
    ('// A list has no "Move up" of its own.\nconst a = 1;', []),
    ('{/* row-order-ok: moves a shape on a drawing, not a row */}\n<button title="Move up" />', []),
    ('{/* row-order-ok: */}\n<button title="Move up" />', [2]),
])
def test_a_one_step_move_control_is_reported(source, lines):
    """Labels and direction types are read outside comments, and a marker needs a reason."""
    assert [line for line, _ in checker.scan(source)] == lines


def test_only_the_shared_control_and_test_code_may_name_the_moves(tmp_path):
    """The handle's own menu, stories and test helpers are not read; every other source is."""
    names = ["components/RowReorder.tsx", "components/A.stories.tsx", "testing/drag.ts", "components/A.tsx"]
    for name in names:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text('const label = "Move up";\n')
    assert checker.violations(tmp_path) == ['frontend/src/components/A.tsx:1: "Move up"']
