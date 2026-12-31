"""
Pins scripts/check_notices.py: a standing notice is the shared `Notice`, never coloured text or a hand-drawn card
(docs/ux-style-guide.md, "Pattern: standing notice").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can be run
directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_notices.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_notices", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def _scan(tmp_path, tsx: str, name: str = "Example.tsx") -> list[str]:
    """Runs the checker over one temporary component placed under a stand-in `src` folder."""
    (tmp_path / name).write_text(tsx, encoding="utf-8")
    original = checker.SRC
    checker.SRC = tmp_path
    try:
        return checker.violations()
    finally:
        checker.SRC = original


def test_the_product_draws_no_notice_of_its_own():
    """No component of the product draws a standing notice by hand (the baseline is empty)."""
    assert checker.violations() == []


@pytest.mark.parametrize(
    "tsx",
    [
        '<p style={{ margin: 0, color: "var(--color-warning)" }}>Read-only.</p>\n',
        '<div style={{ borderLeft: "3px solid var(--color-warning)" }}>Read-only.</div>\n',
        '<div\n  className="card stack"\n  role="note"\n>\n  Managed.\n</div>\n',
        '<InlineMessage tone="warning">Unsaved.</InlineMessage>\n',
    ],
)
def test_a_hand_drawn_notice_fails(tmp_path, tsx):
    """Coloured text, a coloured edge, a card as a note and a warning InlineMessage are each reported."""
    assert len(_scan(tmp_path, tsx)) == 1


@pytest.mark.parametrize(
    "tsx",
    [
        '<Notice tone="warning">Unsaved.</Notice>\n',
        '<InlineMessage tone="error">Not saved.</InlineMessage>\n',
        '<p className="text-muted" role="note">Names only.</p>\n',
        '<div className="card stack">Content.</div>\n',
        '// notice-ok: a slice of a chart\n<path style={{ color: "var(--color-warning)" }} />\n',
    ],
)
def test_the_shared_notice_and_a_stated_reason_pass(tmp_path, tsx):
    """The shared component, an action's result, a muted note, a plain card and a stated reason are not reported."""
    assert _scan(tmp_path, tsx) == []


def test_a_story_may_show_the_defect(tmp_path):
    """A story file is not checked."""
    assert _scan(tmp_path, '<InlineMessage tone="warning">x</InlineMessage>\n', "Example.stories.tsx") == []
