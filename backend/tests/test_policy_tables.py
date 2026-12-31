"""
Pins scripts/check_policy_tables.py: a per-type policy table shows its general row and the types with a rule of their
own, never every registered type (docs/ux-style-guide.md, "Pattern: policy table").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_policy_tables.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_policy_tables", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")


def test_every_policy_table_filters_its_rows():
    """The baseline is empty."""
    assert checker.violations() == []


def test_a_table_listing_every_type_is_caught():
    """A table with no `given` is a violation, whatever its other attributes hold."""
    assert checker.element_violations("<PolicyTable\n  rows={data.types}\n  onAdd={(row) => open(row)}\n/>") == [1]


@pytest.mark.parametrize("source", [
    "<PolicyTable\n  given={(row) => row.specific}\n/>",
    "{/* policy-table-exempt: the rows are the stored thresholds */}\n<PolicyTable rows={rows} />",
])
def test_a_filtered_or_explained_table_passes(source):
    """`given` or a stated reason satisfies the check."""
    assert checker.element_violations(source) == []


def test_a_screen_adding_types_without_the_shared_behaviour_is_caught():
    """`AddRecordType` beside no `useAddedTypes` is a violation; with it the screen passes."""
    assert checker.add_type_violations("<div>\n  <AddRecordType options={o} onAdd={add} />\n</div>") == [2]
    assert checker.add_type_violations("const types = useAddedTypes(ruled);\n<AddRecordType options={o} onAdd={types.add} />") == []
    assert checker.add_type_violations("{/* policy-table-exempt: saved with the form */}\n<AddRecordType options={o} onAdd={add} />") == []


def test_a_kind_table_without_its_general_row_or_add_is_caught():
    """A table by kind of policy that lists every kind, or cannot add one, is a violation; another file is not checked."""
    [path] = checker.KIND_TABLES
    assert checker.kind_table_violations(path, "const rows = settings;") == list(checker.KIND_TABLES[path])
    assert checker.kind_table_violations("pages/Other.tsx", "const rows = settings;") == []
