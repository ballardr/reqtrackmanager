"""
Pins scripts/check_optional_columns.py: every list of five or more data columns offers the column chooser
(docs/ux-style-guide.md, "Pattern: column chooser").

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can
be run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_optional_columns.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_optional_columns", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None or not checker.SRC.is_dir(), reason="frontend sources not available")

FIVE = "const columns: DirectoryColumn<Row>[] = [\n" + "".join(f'  {{ key: "c{i}", label: "C{i}" }},\n' for i in range(5)) + "];"


def test_every_long_list_offers_a_chooser():
    """No file builds a column set of five or more data columns without the chooser."""
    assert checker.find_problems() == []


def test_a_named_exemption_gives_its_reason():
    """Each file exempt from the chooser states why, and still draws a column set."""
    for rel, reason in checker.NO_CHOOSER.items():
        assert reason.strip()
        assert "DirectoryColumn<" in (checker.SRC / rel).read_text(encoding="utf-8")


def test_five_data_columns_are_counted():
    """Five keyed columns count as five."""
    assert checker.data_column_counts(FIVE) == [5]


def test_actions_and_hidden_label_columns_are_not_data_columns():
    """An actions column and a column labelled with a visually hidden span are not counted."""
    text = (
        'const columns: DirectoryColumn<Row>[] = [\n'
        '  { key: "a", label: "A" }, { key: "b", label: "B" }, { key: "actions", label: "" },\n'
        '  { key: "use", label: <span className="sr-only">Use</span> },\n'
        "];"
    )
    assert checker.data_column_counts(text) == [2]


def test_a_key_inside_a_cell_is_not_a_column():
    """A `key:` in a menu item a cell draws is deeper than a column and is not counted."""
    text = (
        'const columns: DirectoryColumn<Row>[] = [\n'
        '  { key: "a", label: "A", render: (r) => <Menu items={[{ key: "x" }, { key: "y" }]} /> },\n'
        "];"
    )
    assert checker.data_column_counts(text) == [1]


def test_a_quote_in_a_comment_does_not_shift_the_count():
    """An apostrophe in a comment is not the start of a string literal."""
    text = FIVE.replace("[\n", "[\n  // the backend's rule\n", 1)
    assert checker.data_column_counts(text) == [5]


def test_only_a_sub_record_list_makes_its_code_optional():
    """A Code column marked optional is allowed only in a list named as a sub-record list."""
    assert [rel for rel in checker.files_with_optional_code() if rel not in checker.SUB_RECORD_LISTS] == []


def test_each_sub_record_list_makes_its_code_optional_and_names_its_parent():
    """A listed file still has an optional Code column, and says which record its rows belong to."""
    assert sorted(checker.files_with_optional_code()) == sorted(checker.SUB_RECORD_LISTS)
    assert all(parent.strip() for parent in checker.SUB_RECORD_LISTS.values())


def test_an_optional_code_column_is_found():
    """A `code` column with `optional` in its own source is found; one without it is not."""
    text = 'const c: DirectoryColumn<R>[] = [\n  { key: "code", label: "Code", optional: true },\n  { key: "name", label: "N" },\n];'
    segments = checker.column_segments(text, text.index("[\n") + 1)
    assert [key for key, _label, source in segments if key == "code" and checker.OPTIONAL.search(source)] == ["code"]
    plain = text.replace(", optional: true", "")
    segments = checker.column_segments(plain, plain.index("[\n") + 1)
    assert [key for key, _label, source in segments if key == "code" and checker.OPTIONAL.search(source)] == []
