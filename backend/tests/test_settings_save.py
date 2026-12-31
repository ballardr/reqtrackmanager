"""
Pins scripts/check_settings_save.py: related settings of a screen share one Save, and a control that stores its value at
once says why (docs/ux-style-guide.md, "Pattern: settings group save").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_settings_save.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_settings_save", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")

TWO_STORING = """async function store(next: string) {
  await api.put(url, { value: next });
}
return <>
  <TextField label="A" onChange={(next) => void store(next)} />
  <CheckboxField label="B" onChange={(next) => api.patch(url, { b: next })} />
</>;
"""


def test_every_settings_screen_shares_one_save():
    """The baseline is empty."""
    assert checker.violations() == []


def test_two_controls_that_store_are_caught():
    """Both a direct write and one through a function of the file count."""
    assert checker.element_violations(TWO_STORING) == [5, 6]


def test_a_write_through_two_functions_is_caught():
    """A handler that reaches the write through another function stores too."""
    source = TWO_STORING.replace("void store(next)", "change(next)") + "function change(next: string) {\n  void store(next);\n}\n"
    assert checker.element_violations(source) == [5, 6]


@pytest.mark.parametrize("source", [
    TWO_STORING.replace("  <TextField", "  {/* acts-at-once: the reason */}\n  <TextField"),
    "<TextField onChange={(next) => api.put(url, next)} />",
    "<TextField onChange={setName} />\n<CheckboxField onChange={(next) => setDraft({ ...draft, next })} />",
])
def test_a_lone_an_explained_or_a_held_control_passes(source):
    """One storing control may act at once, a stated reason exempts a control, and a held value stores nothing."""
    assert checker.element_violations(source) == []


def test_an_exemption_without_a_reason_does_not_pass():
    """The marker needs a reason after it."""
    source = TWO_STORING.replace("  <TextField", "  {/* acts-at-once: */}\n  <TextField")
    assert checker.element_violations(source) == [6, 7]


def test_a_component_is_not_a_storing_function():
    """A component's body holds its controls' own writes, so opening it is not itself a write."""
    source = "function Panel(props: Props) {\n  return <TextField onChange={(next) => api.put(url, next)} />;\n}\n"
    assert checker.storing_functions(source) == set()
