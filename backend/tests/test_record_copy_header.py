"""
Pins scripts/check_record_copy.py: every record detail page's `RecordHeader` passes `copy` (the Copy row of its
actions menu) or its file is named in the script's exemptions with a reason (docs/ux-style-guide.md, "Pattern: copy
a record").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_record_copy.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_record_copy", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_every_record_header_offers_copy_or_states_why_not():
    """The baseline is empty: no detail page lacks `copy` without a stated reason."""
    assert checker.violations() == []


def test_the_checker_flags_a_header_with_no_copy():
    """A header without `copy` is reported by its line; one that passes it, in any prop position, is not."""
    missing = '<RecordHeader recordLabel="Risk" title="x" />'
    nested = '<RecordHeader recordLabel="Risk" actions={[{ label: "x", onSelect: () => copy() }]} />'
    good = '<RecordHeader recordLabel="Risk" copy={{ artefactType: "risk", code: r.unique_code, projectId }} />'
    assert checker.headers_without_copy(missing) == [1]
    assert checker.headers_without_copy(nested) == [1]
    assert checker.headers_without_copy(good) == []
    assert checker.headers_without_copy("\n\n" + missing) == [3]
