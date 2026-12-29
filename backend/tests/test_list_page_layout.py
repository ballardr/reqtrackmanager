"""
Pins scripts/check_list_page_layout.py: a page with its own title lays a side-filtered list out with
`ListPageLayout`, never a hand-written `side-grid`, so the filter panel stays level with the title and page
settings cannot push it down; a page never caps its own width; a list page offers tiles or states why not; and
its table stands on the page, not in a card
(docs/ux-style-guide.md, "Pattern: filter panel placement", "Pattern: page width", "Pattern: tile view of a record list",
"Pattern: table ground").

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
    for rel, reason in {**checker.EXEMPT, **checker.WIDTH_EXEMPT, **checker.TABLE_ONLY, **checker.CARD_EXEMPT}.items():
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


def test_no_list_page_draws_a_card_around_its_table():
    """A list page's table stands on the page, and no exemption outlives its need."""
    assert checker.rule_violations(checker.cards_table, checker.CARD_EXEMPT, checker.is_list_page) == ([], [])


@pytest.mark.parametrize(("source", "carded"), [
    ('<div className="card">\n  <table className="table">', True),
    ('<div className="card stack"><DirectoryTable rows={rows} />', True),
    ('<section className="card" aria-label={label}>\n<div className="stack">\n<RecordList view={view} />', True),
    ('<div className="card">\n{rows.length > 0 && (\n<FilesTable files={files} />', True),
    ('<div className={framed ? "card" : undefined}>\n<DirectoryTable />', True),
    ('<section className="card stack" aria-label="Matrices">\n<FilteredRows rows={rows} />', True),
    ('<div className="stack">\n<DirectoryTable rows={rows} />', False),
    ('<div className="card-grid"><DirectoryTable rows={rows} />', False),
    ('<div className="card"><h2>{title}</h2><DirectoryTable rows={rows} />', False),
])
def test_a_card_directly_around_a_table_is_reported(source, carded):
    """A card that also has a heading is a section of the page, and another class name with the word is not a card."""
    assert checker.cards_table(source) is carded


def test_the_card_rule_covers_pages_and_shared_lists_only():
    """A page is known by its title or its layout; a settings shell and a section's own panel are not list pages."""
    assert checker.is_list_page("pages/MyReviewsDuePage.tsx", "<h1>{title}</h1>")
    assert checker.is_list_page("pages/ProjectActionsPage.tsx", "<ListPageLayout title={title}>")
    assert checker.is_list_page("components/FilesTable.tsx", "<RecordList />")
    assert checker.is_list_page("modules/traceability/CoverageTab.tsx", "<FilteredRows />")
    assert not checker.is_list_page("pages/OrgAdminPage.tsx", "<h1>{title}</h1><ResourceMenu />")
    assert not checker.is_list_page("components/RoleTable.tsx", "<DirectoryTable />")


def test_no_list_chooses_its_views_with_tabs():
    """Every view of a list is one button of the one toggle."""
    assert [rel for rel, text in checker._pages() if checker.mixes_tabs_and_views(text)] == []


def test_the_tabs_a_rule_names_exist():
    """A renamed tab does not leave the rule silently."""
    for rel in checker.TAB_LISTS:
        assert (checker.SRC / rel).is_file(), rel


@pytest.mark.parametrize(("source", "mixed"), [
    ("<Tabs tabs={tabs} />\n<RecordList view={view} />", True),
    ("<Tabs tabs={tabs} />\n<ViewToggle mode={mode} />", True),
    ("<Tabs tabs={tabs} />\n<DirectoryTable rows={rows} />", False),
    ("<RecordList view={view} tree={tree} />", False),
])
def test_tabs_beside_view_buttons_are_reported(source, mixed):
    """Tabs over different content are allowed; a second way to choose a view is not."""
    assert checker.mixes_tabs_and_views(source) is mixed
