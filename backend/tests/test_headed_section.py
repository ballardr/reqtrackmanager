"""
Pins scripts/check_headed_section.py: a group of settings is drawn with `HeadedSection`, never a hand-written
`<h3 style={{ margin: 0 }}>` heading (docs/ux-style-guide.md, "Pattern: headed settings group").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_headed_section.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_headed_section", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_no_hand_written_group_heading():
    """The baseline is empty: every group of settings goes through HeadedSection."""
    assert checker.violations() == []


def test_a_hand_written_group_heading_is_caught():
    """The heading shape the shared component replaces is a violation."""
    assert checker.GROUP_HEADING.search('<h3 style={{ margin: 0 }}>Title</h3>')


def test_the_shared_component_is_not_flagged():
    """HeadedSection itself and a heading with other styling are not matched."""
    assert not checker.GROUP_HEADING.search("<HeadedSection title=\"Title\">")
    assert not checker.GROUP_HEADING.search('<h3 className="x">')


def test_every_exemption_names_a_file_that_exists():
    """A stale exemption (a renamed or removed file) is removed rather than kept."""
    missing = [name for name in checker.EXEMPT if not (checker.SRC / name).is_file()]
    assert missing == []
