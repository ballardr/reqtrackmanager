"""
Pins scripts/check_unavailable_reason.py: a switch that can be unavailable says why (docs/ux-style-guide.md, "Pattern:
unavailable control").

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_unavailable_reason.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_unavailable_reason", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_every_switch_that_can_be_unavailable_says_why():
    """No switch in the application takes `disabled` alone."""
    assert checker.violations() == []


@pytest.mark.parametrize(("source", "lines"), [
    ("<ToggleSwitch checked disabled={!canEdit} onChange={set} />", [1]),
    ("\n<ToggleField\n  label={label}\n  onChange={(next) => set(next)}\n  disabled\n/>", [2]),
    ("<ToggleSwitch checked disabled={saving} unavailableReason={reason} onChange={set} />", []),
    ("<ToggleSwitch checked unavailableReason={reason} onChange={set} />", []),
    ("<ToggleSwitch checked onChange={set} /><button disabled />", []),
    ("<ToggleSwitch checked disabled={saving} // switch-reason-ok: its own request runs\n/>", []),
    ("{/* switch-reason-ok: its own request runs */}\n<ToggleSwitch checked disabled={saving} />", []),
    ("<ToggleSwitch checked disabled={saving} // switch-reason-ok:\n/>", [1]),
    ("{/* switch-reason-ok: */}\n<ToggleSwitch checked disabled={saving} />", [2]),
])
def test_a_switch_without_a_reason_is_reported(source, lines):
    """The tag of the switch alone is read, and a marker needs a reason."""
    assert checker.scan(source) == lines
