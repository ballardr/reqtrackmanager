"""
Pins scripts/generate_consistency_report.py: the generated matrices cover every registered module and record type,
are deterministic, and replace only the region between the report's markers.

Skipped when the documentation tree is not visible (the backend container mounts only backend/).
"""

import sys
from pathlib import Path

import pytest

from app.modules.registry import get_all_registered_artefact_types, get_module_registry

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "generate_consistency_report.py"
REPORT = Path(__file__).resolve().parents[2] / "docs" / "consistency-report.md"

pytestmark = pytest.mark.skipif(not (SCRIPT.is_file() and REPORT.is_file()), reason="documentation tree not available")


sys.path.insert(0, str(SCRIPT.parent))
generator = pytest.importorskip("generate_consistency_report")


def test_matrices_name_every_module_and_record_type():
    text = generator.render()
    for key in get_module_registry():
        assert f"| {key} |" in text, f"module {key} is missing from the matrices"
    for artefact_type in get_all_registered_artefact_types():
        assert f"| {artefact_type} |" in text, f"record type {artefact_type} is missing from the matrices"


def test_render_is_deterministic():
    assert generator.render() == generator.render()


def test_merge_replaces_only_the_generated_region():
    current = f"before\n{generator.BEGIN}\nold\n{generator.END}\nafter\n"
    generated = f"{generator.BEGIN}\nnew\n{generator.END}"
    assert generator.merged(current, generated) == f"before\n{generated}\nafter\n"


def test_merge_without_markers_is_an_error():
    with pytest.raises(RuntimeError):
        generator.merged("no markers here", generator.render())


def test_report_carries_the_markers():
    text = REPORT.read_text()
    assert generator.BEGIN in text and generator.END in text
