"""
Pins scripts/check_admin_sections.py: a settings section has a heading, a table's controls stand in it, and a Governance
table that can grow has a search (docs/ux-style-guide.md, "Pattern: navigation controls" and "Pattern: headed settings
group").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""
# module-ownership-ok: the arrangement check covers every settings screen; a Governance table is the sample of its search rule

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_admin_sections.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_admin_sections", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")

ROW = '<div className="row" style={{ justifyContent: "flex-end" }}>'


def test_every_settings_screen_keeps_the_arrangement():
    """The baseline is empty."""
    assert checker.violations() == []


@pytest.mark.parametrize(("path", "source", "marker"), [
    ("modules/risks/module.ts", 'createElement("div", { className: "card" })', "card-heading-ok"),
    ("modules/risks/OrgRisksPanel.tsx", '<div className="card stack">\n  <Table />', "card-heading-ok"),
    ("components/PoliciesPanel.tsx", ROW, "toolbar-row-ok"),
    ("modules/traceability/RulesTable.tsx", "<DirectoryTable rows={rows} />", "filter-not-needed"),
    ("modules/traceability/RulesTable.tsx", "<FilterPanel />\n<DirectoryTable rows={rows} />", "filter-not-needed"),
    ("modules/risks/RisksTable.tsx", "<DirectoryTable rows={rows} />", "filter-not-needed"),
    ("pages/RisksPage.tsx", "<RecordList rows={rows} />", "filter-not-needed"),
    ("modules/traceability/RulesTable.tsx", "<FilteredRows>\n</FilteredRows>\n<DirectoryTable rows={rows} />", "filter-not-needed"),
])
def test_a_part_outside_the_arrangement_is_caught(path, source, marker):
    """Each rule reports its own marker."""
    assert [found for _, found in checker.file_violations(path, source)] == [marker]


@pytest.mark.parametrize(("path", "source"), [
    ("modules/risks/OrgRisksPanel.tsx", '<section className="card stack">\n  <h3>Risks</h3>'),
    ("modules/risks/RiskPage.tsx", '<div className="card">'),
    ("components/PoliciesPanel.tsx", "// toolbar-row-ok: the row's own actions\n" + ROW),
    ("modules/traceability/RulesTable.tsx", "<FilteredRows>\n  <DirectoryTable rows={rows} />\n</FilteredRows>"),
    ("modules/risks/RisksTable.tsx", "// filter-not-needed: a fixed set\n<DirectoryTable rows={rows} />"),
    ("modules/risks/OrgRisks.tsx", "<DirectoryTable rows={rows} />\n<FilterPanel />"),
    ("components/RecordList.tsx", "<DirectoryTable rows={rows} />"),
])
def test_an_arranged_or_explained_part_passes(path, source):
    """The shared arrangement, a stated reason and a file outside the rule all pass."""
    assert checker.file_violations(path, source) == []
