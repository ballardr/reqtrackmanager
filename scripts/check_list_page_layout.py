#!/usr/bin/env python3
"""
Module: check_list_page_layout

Keeps every list page on the shared layout (docs/ux-style-guide.md, "Pattern: filter panel placement", "Pattern: page
width", "Pattern: tile view of a record list" and "Pattern: table ground"). Fails when:

- a page that has its own `<h1>` lays out a list beside a side filter panel with a hand-written `side-grid` instead of
  `ListPageLayout`, which keeps the filter panel's top edge level with the title;
- a page names the `container` class, which caps its width at 1200px whatever the person's content-width setting says;
- a page drawn with `ListPageLayout` offers no tile view of its rows and states no reason;
- a list page, a tab that is one list, or a table component that list pages share, draws a card directly around its table;
- a page chooses between views of one list with tabs as well as with view buttons (`ViewToggle`).

Checks `frontend/src/**/*.tsx`, stories excluded. A file that may break a rule is listed with the reason in `EXEMPT`,
`WIDTH_EXEMPT`, `TABLE_ONLY` or `CARD_EXEMPT`; an entry for a file that does not need it fails too.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

# File (relative to frontend/src) -> why a title and a `side-grid` may share it.
EXEMPT = {
    "pages/OrgAdminPage.tsx": "An admin shell: the title belongs to the whole admin page and each `side-grid` is a section inside one of its tabs, not a page list.",
    "pages/ProjectAdminPage.tsx": "An admin shell: the title belongs to the whole admin page and each `side-grid` is a section inside one of its tabs, not a page list.",
}


# File -> why it may cap its own width. Every page inside the signed-in shell follows the content-width setting.
WIDTH_EXEMPT = {
    "App.tsx": "The loading and failure notices shown before the signed-in shell exists.",
    "components/SignedOutPage.tsx": "The frame of the pages for a person who is not signed in, which have no content-width setting.",
    "components/DetailLayout.tsx": "The one frame of a record's page: prose beside an aside, capped at a readable line length.",
    "pages/PoliciesPage.tsx": "The policies page for a person who is not signed in, outside the signed-in shell.",
    "pages/OidcCompletePage.tsx": "A sign-in card outside the signed-in shell.",
    "pages/OrgLoginPage.tsx": "A sign-in card outside the signed-in shell.",
}

# File -> why its rows are read as a table only.
TABLE_ONLY = {
    "modules/architecture/ProjectConnectionsPage.tsx": "A row is a pair of elements to compare with the others, not a thing recognised by itself.",
    "modules/architecture/ProjectBaselinesPage.tsx": "A row is a name with dates and counts to compare; a card adds height without information.",
    "modules/architecture/ProjectStatesList.tsx": "A row is a short state with its machine and counts, read by comparing rows.",
    "modules/traceability/ExceptionsTab.tsx": "A row is an exception to act on, compared by rule, record and expiry.",
    "modules/compliance/OutstandingPanel.tsx": "Rows are outstanding work in groups, read in order and acted on.",
    "modules/compliance/OrgComplianceOutstandingPanel.tsx": "Rows are outstanding work in groups, read in order and acted on.",
    "pages/ProjectHistoryPage.tsx": "Rows are events in time order.",
    "pages/NotificationsPage.tsx": "Rows are messages in time order.",
    "pages/SearchPage.tsx": "Results are ranked, and a grid of cards hides the order.",
    "pages/ProjectReviewsDuePage.tsx": "Rows are reviews in date order, acted on from the row.",
    "pages/ManagedGroupsPage.tsx": "A row is a group's name and counts, with one action.",
    "pages/ServerOrganisationsPage.tsx": "Rows are organisations compared by use and limits.",
    "pages/OrgListPage.tsx": "A chooser with one column, the organisation's name.",
}

# File -> why the card around its table belongs there.
CARD_EXEMPT: dict[str, str] = {}

# The table components several list pages draw, which have no title of their own.
SHARED_LISTS = ("components/RecordList.tsx", "components/FilesTable.tsx", "components/OrgResourcesTable.tsx")

# The tabs of a page that are one list each: the page holds the title, the tab the list.
TAB_LISTS = (
    "modules/traceability/CoverageTab.tsx", "modules/traceability/MatricesTab.tsx", "modules/traceability/RulesTab.tsx",
)

TABS = re.compile(r"<Tabs\b")
VIEW_BUTTONS = re.compile(r"<(?:RecordList|ViewToggle|ViewSwitch)\b")
CONTAINER = re.compile(r"""["'`]container[\s"'`]""")
TILES = re.compile(r"<(RecordList|RecordTileView|TileGrid|RecordListView|SymbolLibraryTiles|FilesTable)\b")
# A card's opening tag, then at most plain wrappers and one condition, then a table.
CARD_AROUND_TABLE = re.compile(
    r"""<(?:div|section)\b[^<>]*className=(?:"[^"]*(?<![\w-])card(?![\w-])[^"]*"|\{[^{}]*(?<![\w-])card(?![\w-])[^{}]*\})[^<>]*>"""
    r"""(?:\s|<(?:div|section)\b[^<>]*>|\{[^{}]*(?:&&|\?)(?:\s*\()?)*"""
    r"""<(?:table|DirectoryTable|RecordList|RecordListView|FilesTable|OrgResourcesTable|FilteredRows)\b"""
)


def _pages() -> list[tuple[str, str]]:
    """Returns each frontend page or component as its path under `frontend/src` and its text, stories excluded."""
    return [
        (path.relative_to(SRC).as_posix(), path.read_text(encoding="utf-8"))
        for path in sorted(SRC.rglob("*.tsx"))
        if not path.name.endswith(".stories.tsx")
    ]


def caps_width(text: str) -> bool:
    """Returns whether a source names the `container` class."""
    return CONTAINER.search(text) is not None


def lacks_tiles(text: str) -> bool:
    """Returns whether a source draws `ListPageLayout` and no tile view."""
    return "<ListPageLayout" in text and TILES.search(text) is None


def cards_table(text: str) -> bool:
    """Returns whether a source draws a card with nothing but a table directly inside it."""
    return CARD_AROUND_TABLE.search(text) is not None


def mixes_tabs_and_views(text: str) -> bool:
    """Returns whether a source draws tabs beside the view buttons of a list."""
    return TABS.search(text) is not None and VIEW_BUTTONS.search(text) is not None


def is_list_page(rel: str, text: str) -> bool:
    """
    Returns whether a file draws a list page's table: a page with its own title, a tab that is one list, or a
    shared list component.

    A settings shell (`ResourceMenu`) is not one: its tables belong to the card of a settings section.
    """
    return rel in SHARED_LISTS or rel in TAB_LISTS or (("<h1" in text or "<ListPageLayout" in text) and "<ResourceMenu" not in text)


def rule_violations(breaks, exempt: dict[str, str], applies=lambda rel, text: True) -> tuple[list[str], list[str]]:
    """
    Applies one rule to every page.

    Args:
        breaks: The rule: whether a page's text breaks it.
        exempt: The files that may break it, with the reason.
        applies: Whether the rule covers a file, from its path and text.

    Returns:
        The files that break the rule without being exempt, and the exemptions no file needs.
    """
    broken = [rel for rel, text in _pages() if applies(rel, text) and breaks(text)]
    return [rel for rel in broken if rel not in exempt], [rel for rel in exempt if rel not in broken]


def violations() -> list[str]:
    """Returns the files that have a page title and a hand-written `side-grid` without being exempt."""
    found = []
    for path in sorted(SRC.rglob("*.tsx")):
        if path.name.endswith(".stories.tsx"):
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(SRC).as_posix()
        if "<h1" in text and 'className="side-grid"' in text and rel not in EXEMPT:
            found.append(rel)
    return found


def main() -> int:
    """Prints each problem and returns 1 when there is any."""
    problems = [
        f"{rel}: has a page title and a hand-written `side-grid`; use ListPageLayout (components/ListPageLayout.tsx)."
        for rel in violations()
    ]
    for breaks, exempt, table, message in (
        (caps_width, WIDTH_EXEMPT, "WIDTH_EXEMPT", "names the `container` class; the content-width setting decides a page's width, so use `stack`."),
        (lacks_tiles, TABLE_ONLY, "TABLE_ONLY", "offers no tile view; draw the list with RecordList (components/RecordList.tsx) or state the reason in TABLE_ONLY."),
    ):
        found, unused = rule_violations(breaks, exempt)
        problems += [f"{rel}: {message}" for rel in found]
        problems += [f"{rel}: its {table} entry is not needed; remove it." for rel in unused]
    found, unused = rule_violations(cards_table, CARD_EXEMPT, is_list_page)
    problems += [f"{rel}: draws a card around its table; a list page's table stands on the page." for rel in found]
    problems += [f"{rel}: its CARD_EXEMPT entry is not needed; remove it." for rel in unused]
    problems += [
        f"{rel}: chooses views with tabs and with view buttons; every view of a list is one button of its ViewToggle."
        for rel, text in _pages() if mixes_tabs_and_views(text)
    ]
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
