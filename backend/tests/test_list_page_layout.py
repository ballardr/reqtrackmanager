"""
Pins scripts/check_list_page_layout.py: a page with its own title lays a side-filtered list out with
`ListPageLayout`, never a hand-written `side-grid`, so the filter panel stays level with the title and page
settings cannot push it down; a page never caps its own width; and a list page offers tiles or states why not
(docs/ux-style-guide.md, "Pattern: filter panel placement", "Pattern: page width", "Pattern: tile view of a record list").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_list_page_layout.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_list_page_layout", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_no_titled_page_hand_writes_a_side_grid():
    """The baseline is empty: every titled list page uses ListPageLayout (admin shells are exempt, with a reason)."""
    assert checker.violations() == []


def test_every_exemption_names_a_real_file_and_a_reason():
    """An exemption that no longer matches a file, or has no reason, is dead weight that hides a regression."""
    for rel, reason in {**checker.EXEMPT, **checker.WIDTH_EXEMPT, **checker.TABLE_ONLY}.items():
        assert (checker.SRC / rel).is_file(), rel
        assert len(reason) > 20, rel


def test_no_page_caps_its_own_width():
    """The content-width setting decides a page's width, and no exemption outlives its need."""
    assert checker.rule_violations(checker.caps_width, checker.WIDTH_EXEMPT) == ([], [])


def test_every_list_page_offers_tiles_or_states_why_not():
    """A list page draws its rows with a tile view or has a reason, and no reason outlives its need."""
    assert checker.rule_violations(checker.lacks_tiles, checker.TABLE_ONLY) == ([], [])


@pytest.mark.parametrize(("source", "caps"), [
    ('<div className="container stack">', True),
    ('<div className={on ? "container stack" : "stack"}>', True),
    ('<p className="container">', True),
    ('<div className="stack container-query">', False),
    ("a narrow container stacks each row", False),
])
def test_the_width_rule_reads_the_class_name_only(source, caps):
    """Prose and other class names that hold the word are not the class."""
    assert checker.caps_width(source) is caps


def test_a_list_page_without_tiles_is_reported():
    """`ListPageLayout` over a plain table breaks the rule; the shared list does not."""
    assert checker.lacks_tiles("<ListPageLayout>\n<DirectoryTable />")
    assert not checker.lacks_tiles("<ListPageLayout>\n<RecordList\n view={view} />")
    assert not checker.lacks_tiles("<DirectoryTable />")
