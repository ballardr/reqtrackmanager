"""
Pins scripts/check_button_chrome.py: application chrome (the header and the navigation rail) draws its controls with
the shared quiet variant and no outline, and a chevron appears only on a labelled menu, a picker, a split button or a
disclosure, never on an icon-only trigger (docs/ux-style-guide.md, "Pattern: button chrome").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can be run
directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_button_chrome.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_button_chrome", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def _scan(tmp_path, name: str, source: str) -> list[str]:
    """Runs the checker over one temporary source file placed at `name` under a stand-in `src` folder."""
    target = tmp_path / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")
    original = checker.SRC
    checker.SRC = tmp_path
    try:
        return checker.violations()
    finally:
        checker.SRC = original


def test_product_chrome_follows_the_rule():
    """The product has no outlined chrome control and no chevron on an icon-only trigger (the baseline is empty)."""
    assert checker.violations() == []


def test_an_outline_on_a_header_button_fails(tmp_path):
    """A rule that gives `.btn` in the header a visible border is the override the variant replaces."""
    css = ".app-header .btn {\n  border-color: rgba(255, 255, 255, 0.25);\n}\n"
    assert len(_scan(tmp_path, "styles/theme.css", css)) == 1


def test_a_transparent_or_absent_border_is_allowed(tmp_path):
    """A border reset to nothing is not an outline, and a panel border outside a button rule is not chrome."""
    css = ".app-header .btn { border-color: transparent; }\n.app-header .search-dropdown { border: 1px solid red; }\n"
    assert _scan(tmp_path, "styles/theme.css", css) == []


def test_a_rail_button_outline_fails(tmp_path):
    """The navigation rail is chrome too."""
    css = ".nav-rail button {\n  border: 1px solid grey;\n}\n"
    assert len(_scan(tmp_path, "styles/theme.css", css)) == 1


def test_a_header_control_without_the_quiet_variant_fails(tmp_path):
    """A header control that is a plain `btn` is outlined."""
    source = 'export const A = () => (\n  <button type="button" className="btn" aria-label="Go">\n    Go\n  </button>\n);\n'
    assert len(_scan(tmp_path, "components/HeaderSearch.tsx", source)) == 1


def test_a_quiet_header_control_passes(tmp_path):
    """`btn btn-quiet` is the header's control."""
    source = 'export const A = () => <button type="button" className="btn btn-quiet" aria-label="Go">Go</button>;\n'
    assert _scan(tmp_path, "components/HeaderSearch.tsx", source) == []


def test_a_panel_button_may_state_why_it_is_outlined(tmp_path):
    """A button inside the panel a header control opens is page content and names its reason."""
    source = (
        "export const A = () => (\n"
        '  <button className="btn" data-chrome-ok="in the panel" onClick={go}>\n'
        "    Go\n"
        "  </button>\n"
        ");\n"
    )
    assert _scan(tmp_path, "components/NotificationBell.tsx", source) == []


def test_only_the_header_and_nav_blocks_of_the_layout_are_chrome(tmp_path):
    """A `btn` in the layout's main area is not checked, one in its `<header>` block is."""
    source = (
        "export const A = () => (\n"
        "  <div>\n"
        "    <header className=\"app-header\">\n"
        '      <button className="btn">Out</button>\n'
        "    </header>\n"
        '    <main><button className="btn">Fine</button></main>\n'
        "  </div>\n"
        ");\n"
    )
    assert len(_scan(tmp_path, "components/Layout.tsx", source)) == 1


def test_a_chevron_in_an_icon_only_button_fails(tmp_path):
    """An icon-only button holding a chevron is neither a labelled menu nor a picker."""
    source = (
        "export const A = () => (\n"
        '  <button type="button" className="btn btn-sm btn-icon" aria-label="Move up">\n'
        "    <ChevronUp />\n"
        "  </button>\n"
        ");\n"
    )
    assert len(_scan(tmp_path, "components/Sample.tsx", source)) == 1


def test_a_chevron_as_a_menu_icon_fails(tmp_path):
    """A menu whose trigger picture is a chevron is a kebab drawn wrongly."""
    source = 'export const A = () => <ActionMenu triggerLabel="More" icon={<ChevronDown />} items={[]} />;\n'
    assert len(_scan(tmp_path, "components/Sample.tsx", source)) == 1


def test_a_labelled_button_with_a_chevron_passes(tmp_path):
    """A labelled picker or menu button keeps its chevron."""
    source = (
        "export const A = () => (\n"
        '  <button type="button" className="btn" aria-haspopup="dialog">\n'
        "    Choose\n"
        "    <ChevronDown />\n"
        "  </button>\n"
        ");\n"
    )
    assert _scan(tmp_path, "components/Sample.tsx", source) == []


def test_a_chevron_in_navigation_needs_a_disclosure(tmp_path):
    """In the navigation rail a chevron is the open or closed state of a disclosure."""
    plain = 'export const A = () => <a href="/x" className="nav-link">X <ChevronRight /></a>;\n'
    disclosure = (
        "export const A = () => (\n"
        '  <button type="button" className="nav-link" aria-expanded={open}>\n'
        "    X <ChevronRight />\n"
        "  </button>\n"
        ");\n"
    )
    assert len(_scan(tmp_path, "components/NavRailLink.tsx", plain)) == 1
    assert _scan(tmp_path, "components/NavRailLink.tsx", disclosure) == []
