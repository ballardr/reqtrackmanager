"""
Pins scripts/check_unsaved_warning.py: only `hooks/useUnsavedWarning.ts` listens for `beforeunload`, so every editor,
dialog and grid asks the browser before a tab closes through one hook (docs/ux-style-guide.md, "Pattern: editor saving").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can be run directly
from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_unsaved_warning.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_unsaved_warning", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def _scan(tmp_path, name: str, source: str) -> list[str]:
    """Runs the checker over one temporary source file and returns its findings."""
    (tmp_path / name).write_text(source, encoding="utf-8")
    original = checker.SRC
    checker.SRC = tmp_path
    try:
        return checker.violations()
    finally:
        checker.SRC = original


def test_only_the_shared_hook_listens_for_beforeunload():
    """The baseline is empty: every editor, dialog and grid warns through `useUnsavedWarning`."""
    assert checker.violations() == []


@pytest.mark.parametrize(
    "source",
    [
        'window.addEventListener("beforeunload", warn);',
        "window.removeEventListener('beforeunload', warn);",
        "window.onbeforeunload = () => 'x';",
    ],
)
def test_a_hand_written_listener_fails(tmp_path, source):
    """A listener added, removed or assigned outside the hook is reported."""
    assert len(_scan(tmp_path, "Editor.tsx", f"export const f = () => {{ {source} }};\n")) == 1


def test_stories_and_other_events_pass(tmp_path):
    """A story may dispatch the event, and another window event is not this rule's business."""
    assert _scan(tmp_path, "Editor.stories.tsx", 'window.addEventListener("beforeunload", f);\n') == []
    assert _scan(tmp_path, "Resize.ts", 'window.addEventListener("resize", f);\n') == []
