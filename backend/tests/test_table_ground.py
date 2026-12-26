"""
Pins scripts/check_table_ground.py: a table, row or cell never paints the card surface (white), because a table placed on
the page instead of a card would then show a white column, header or row (docs/ux-style-guide.md, "Pattern: table ground").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can be run
directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_table_ground.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_table_ground", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def _scan(tmp_path, css: str) -> list[str]:
    """Runs the checker over one temporary stylesheet placed under a stand-in `src` folder."""
    target = tmp_path / "styles" / "theme.css"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(css, encoding="utf-8")
    original = checker.SRC
    checker.SRC = tmp_path
    try:
        return checker.violations()
    finally:
        checker.SRC = original


def test_the_product_tables_sit_on_their_ground():
    """No stylesheet rule of the product paints the card surface on a table part (the baseline is empty)."""
    assert checker.violations() == []


@pytest.mark.parametrize(
    "css",
    [
        "td.directory-table-floor {\n  background: var(--color-surface);\n}\n",
        "th, td {\n  background-color: #ffffff;\n}\n",
        ".activity-table tr {\n  background: white;\n}\n",
        ".folder-tree-row {\n  --ftl-row-bg: var(--color-surface);\n}\n",
        "[role=\"row\"] {\n  background: #fff;\n}\n",
    ],
)
def test_a_table_part_painting_the_surface_fails(tmp_path, css):
    """A table, a row, a cell or a folder-tree row filled with the surface colour is reported."""
    assert len(_scan(tmp_path, css)) == 1


@pytest.mark.parametrize(
    "css",
    [
        "td.directory-table-floor {\n  background: var(--ground);\n}\n",
        ".folder-tree-row {\n  --ftl-row-bg: color-mix(in srgb, var(--color-primary) 10%, var(--ground));\n}\n",
        ".card {\n  background: var(--color-surface);\n}\n",
        ".btn {\n  background: var(--color-surface);\n}\n",
        "th {\n  background: var(--color-surface); /* table-ground-ok: a header on a card only */\n}\n",
    ],
)
def test_the_ground_a_card_and_a_stated_reason_pass(tmp_path, css):
    """The ground variable, a tint of it, a card, a non-table control and a rule with a stated reason are not reported."""
    assert _scan(tmp_path, css) == []
