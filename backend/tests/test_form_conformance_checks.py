"""
Pins the two source checks of the forms conformance harness, `scripts/check_create_forms.py` (a create form carries
what the registry says) and `scripts/check_form_stories.py` (every form has a story the runtime harness reads), so a
new form without a story, or a create form that drifts from `scripts/create_form_registry.json`, fails the backend suite
as well as the scripts.

Skipped when the repository root is not visible (the backend container mounts only backend/); the scripts can be run
directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    """Imports a checker script as a module; returns None if unavailable."""
    path = SCRIPTS / f"{name}.py"
    if not path.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPTS, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


create_forms = _load("check_create_forms")
form_stories = _load("check_form_stories")
pytestmark = pytest.mark.skipif(
    create_forms is None or form_stories is None or not create_forms.SRC.is_dir(), reason="frontend sources not available"
)


def test_every_create_form_matches_the_registry():
    """The files the registry names render exactly the controls it says."""
    assert create_forms.find_problems() == []


def test_every_form_has_a_story():
    """No form renders FormActions without a story that reaches it, and every registered create form has its own."""
    assert form_stories.find_problems() == []


def test_a_flag_that_disagrees_with_the_source_is_reported():
    """True needs the control in the file; a reason needs its absence; an empty reason is refused."""
    entry = {
        "create": "components/RequirementCreateModal.tsx", "edit": {"shared_fields": "RequirementFields", "file": "pages/RequirementDetailPage.tsx"},
        "quick_link": "no links here", "tags": True, "save_and_activate": True,
    }
    problems = create_forms.check_entry("requirement", entry)
    assert any("renders it" in p and "QuickLinkField" in p for p in problems)
    assert any("Save and activate" in p for p in problems)


def test_an_edit_form_that_is_not_the_create_form_must_share_a_field_group():
    """`same` needs the create form to take an `initial` record; a shared group must be rendered by both files."""
    base = {"create": "components/ActionFormModal.tsx", "quick_link": True, "tags": True, "save_and_activate": False}
    assert create_forms.check_entry("requirement_action", {**base, "edit": "same"})
    wrong = {**base, "edit": {"shared_fields": "RequirementFields", "file": "pages/ActionDetailPage.tsx"}}
    assert create_forms.check_entry("requirement_action", wrong)


def test_a_missing_create_form_needs_a_reason():
    """A type with no create form says why."""
    assert create_forms.check_entry("x", {"create": None})
    assert not create_forms.check_entry("x", {"create": None, "no_create_reason": "made when the standard is assigned"})
