"""
Pins scripts/check_label_case.py: a label a module registers on the frontend (an administration section, a settings
group, an organisation resource section, a navigation entry) is in sentence case.

The repository check runs against the real `module.ts` files; the rule itself runs on small sources so each exemption is
pinned: acronyms, a module's own name, a create-menu entry naming one record type, and the `label-case-ok` marker.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_label_case.py"


def _load_checker():
    """Imports the checker script as a module; returns None if the repository root is unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_label_case", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository root not available")


def test_every_registered_label_is_in_sentence_case():
    """The baseline is empty."""
    assert checker.findings() == []


def test_title_case_is_flagged_and_sentence_case_is_not():
    source = ['  label: "Pain Point Types",', '  label: "Pain point types",', '  label: "Export OIDC settings",']
    assert checker.source_findings(source, frozenset()) == [(1, "Pain Point Types")]


def test_a_module_name_a_create_entry_and_the_marker_are_exempt():
    names = frozenset({"Risk Management"})
    source = [
        '  { key: "g", label: "Risk Management" },',
        '  risk: { label: "Pain Point", render: (props) => createElement(CreatePainPointDialog, props) },',
        "  // label-case-ok: a product name",
        '  label: "Open Source Notices",',
        '  label: "Open Source Notices",',
    ]
    assert checker.source_findings(source, names) == [(5, "Open Source Notices")]


def test_the_module_names_come_from_the_backend_registrations():
    assert {"Risk Management", "Context & Strategy"} <= checker.module_names()
