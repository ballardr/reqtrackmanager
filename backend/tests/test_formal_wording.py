"""
Pins scripts/check_formal_wording.py: text a person reads uses the product's formal terms (docs/ux-style-guide.md).

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_formal_wording.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_formal_wording", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository root not available")


def test_no_text_a_person_reads_uses_an_informal_phrase():
    """Screens, API and tool descriptions and the documentation carry no listed phrase."""
    assert checker.violations() == []


@pytest.mark.parametrize("text", [
    "Chosen by hand", "A total worked out from its parts", "Get rid of a column", "Who asked for the request", "It cannot be chosen away",
    "The project is excused from the profile.", "Not a choice", "The option is greyed out", "Lots of rows", "Kicks off a run",
    "Works out of the box", "Under the hood it is a link", "Manages the types (§6.2)",
])
def test_an_informal_phrase_has_a_formal_term(text):
    assert checker.finding(text)


@pytest.mark.parametrize("text", [
    "Selected manually", "Not set: the project has recorded no choice.", "The requesters of a request", "See `by hand` in the source",
    "The project is exempt from an Enforced profile.", "Handled by handover", "A stage works outside its workflow", "See `docs/modules.md` §4l24.",
])
def test_formal_text_is_not_reported(text):
    assert checker.finding(text) is None


# Assembled, so this file does not itself name a documentation path that the link checker would look for.
PAGE = "do" + "cs/website/do" + "cs/c.md"


def test_each_kind_of_text_is_read_and_a_marker_needs_a_reason(tmp_path):
    """Screens, API descriptions and pages are read; comments, stories and demonstration records are not."""
    files = {
        "frontend/src/a.tsx": '// set by hand\nconst a = "Set by hand";\n// formal-wording-ok: a quotation\nconst b = "Set by hand";\n',
        "frontend/src/a.stories.tsx": 'const a = "Copied by hand";\n',
        "frontend/src/b.ts": '// formal-wording-ok:\nconst b = "Set by hand";\n',
        "backend/app/routers/r.py": '@router.get("/x")\ndef read():\n    """Reads a value set by hand."""\n\ndef helper():\n    """Set by hand."""\n',
        "backend/app/modules/m/seed_demo.py": 'TEXT = "Copied by hand"\n',
        PAGE: "Set by hand.\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert [item.rsplit(": ", 1)[0].split(": ")[0] for item in checker.violations(tmp_path)] == [
        "frontend/src/a.tsx:2", "frontend/src/b.ts:2", "backend/app/routers/r.py:3", PAGE + ":1",
    ]
