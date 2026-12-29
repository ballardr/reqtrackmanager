"""
Pins scripts/check_admin_sections.py: a settings section has a heading and stands in a card, a table's controls stand in it, and a Governance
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


MODULE = """const Panel = lazyComponent(() => import("./Panel"), "Panel");

export const moduleDefinition = {
  orgAdminSections: [
    {
      key: "a",
      render: ({ orgId }) => createElement(Panel, { orgId }),
    },
  ],
};
"""
HEADED = """export function Panel() {
  return (
    <div className="stack">
      <HeadedSection title="A" />
    </div>
  );
}
"""
CARDED = """import { Card } from "./Card";

export function Panel() {
  return (
    <Card>
      <HeadedSection title="A" />
    </Card>
  );
}
"""
CARD = """export function Card({ children }) {
  return <CollapsibleSection title="Card">{children}</CollapsibleSection>;
}
"""
PAGE = """export function Page() {
  return (
    <ResourceMenu groups={groups}>
      <HeadedSection title="A" />
    </ResourceMenu>
  );
}
"""


@pytest.mark.parametrize(("files", "expected"), [
    ({"module.ts": MODULE, "Panel.tsx": HEADED}, [("Panel.tsx", 4)]),
    ({"module.ts": MODULE, "Panel.tsx": "export function Panel() {\n  return <TextField />;\n}\n"}, [("module.ts", 7)]),
    ({"module.ts": MODULE, "Panel.tsx": "export function Panel() {\n  return <AddDialog><FilteredList /></AddDialog>;\n}\n"
      "function AddDialog() {\n  return <CollapsibleSection />;\n}\n"}, []),
    ({"module.ts": MODULE, "Panel.tsx": CARDED, "Card.tsx": CARD}, []),
    ({"module.ts": MODULE, "Panel.tsx": "// page-ground-ok: a list with its own arrangement\n" + HEADED}, []),
    ({"module.ts": MODULE, "Panel.tsx": "export function Panel() {\n  return <ListPageLayout />;\n}\n"}, []),
    ({"Page.tsx": PAGE}, [("Page.tsx", 4)]),
    ({"Page.tsx": PAGE.replace("ResourceMenu", "Modal")}, []),
])
def test_a_settings_group_on_the_page_background_is_caught(tmp_path, files, expected):
    """A group is followed from the registration or the settings page to where it is drawn."""
    folder = tmp_path / "modules" / "sample"
    folder.mkdir(parents=True)
    for name, source in files.items():
        (folder / name).write_text(source, encoding="utf-8")
    assert [(path.name, line) for path, line in checker.ground_violations(tmp_path)] == expected
