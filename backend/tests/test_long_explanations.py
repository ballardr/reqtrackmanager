"""
Pins scripts/check_long_explanations.py: a page or panel explains itself in the help of its headings and controls, never in
a permanent paragraph of 200 characters or more (docs/ux-style-guide.md, "Pattern: field help").

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_long_explanations.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_long_explanations", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")

LONG = "word " * 45
CATALOGUE = f"""
const en = {{
  panel: {{
    short: "A short line.",
    long: "{LONG}",
    built: (name: string) => `{LONG}${{name}}`,
    split:
      "{LONG[:120]}" +
      "{LONG[:120]}",
    nested: {{
      deep: "{LONG}",
    }},
    after: "Short again.",
  }},
}};
"""


def test_no_page_keeps_a_long_explanation():
    """Every long explanation in the application is in a help text or has a stated reason."""
    assert checker.violations() == []


def test_the_catalogue_is_read_by_path():
    """A text's length is its own, whether on one line, split, built or nested."""
    lengths = checker.catalogue_lengths(CATALOGUE)
    assert lengths["panel.short"] == 13
    assert lengths["panel.long"] == lengths["panel.built"] == lengths["panel.nested.deep"] == len(LONG)
    assert lengths["panel.split"] == 240
    assert lengths["panel.after"] == 12


@pytest.mark.parametrize(("source", "found"), [
    ('<p className="text-muted">{strings.panel.long}</p>', True),
    ('const text = useStrings().panel;\n<p className="text-muted">{text.long}</p>', True),
    ('<p className="text-muted">{project ? strings.panel.short : strings.panel.built(name)}</p>', True),
    (f'<p className="text-muted">\n  {LONG}\n</p>', True),
    ('<p className="text-muted">{strings.panel.short}</p>', False),
    ('<p className="text-muted" role="status">{strings.panel.long}</p>', False),
    ('{/* long-text-ok: the terms a person accepts */}\n<p className="text-muted">{strings.panel.long}</p>', False),
    ('{/* long-text-ok: */}\n<p className="text-muted">{strings.panel.long}</p>', True),
    ("<TextField help={strings.panel.long} />", False),
])
def test_a_long_muted_paragraph_is_reported(source, found):
    """A help text, a message about a state and a marked text are not explanations that stay on screen."""
    assert bool(checker.scan(source, checker.catalogue_lengths(CATALOGUE))) is found
