"""
Pins scripts/check_status_wording.py: text a person reads calls a stage workflow position a "status", never a
"phase" (docs/website/docs/reference/glossary.md, "Status (workflow)"). API fields, addresses and stored keys keep
`phase` and are not judged.

Skipped when the repository root is not visible (the backend container mounts only backend/); the script can be
run directly from the repository root.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_status_wording.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_status_wording", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository root not available")


def test_no_text_a_person_reads_says_phase():
    """The baseline is empty: screens, errors, API descriptions and documentation say "status"."""
    assert checker.violations() == []


def test_frontend_literals_and_jsx_text_are_judged_but_identifiers_and_comments_are_not():
    flagged = 'const a = "Current phase"; const b = `Phases of ${name}`; const c = <span>Add phase</span>;'
    assert len(checker.frontend_findings(flagged)) == 3
    exempt = (
        'const id = "phase-review"; const path = "/projects/1/phase-plans"; const key = "phase";\n'
        '// a comment about the phase\n const t = `${phase} (turned off)`; const u = "see `phase_id`";\n'
    )
    assert checker.frontend_findings(exempt) == []


def test_the_marker_exempts_another_sense_of_the_word():
    source = '// phase-wording-ok: a project name\nconst name = "Apollo phase 2";\nconst other = "Apollo phase 3";\n'
    assert [line for line, _ in checker.frontend_findings(source)] == [3]


def test_backend_text_and_route_docstrings_are_judged_but_internal_docstrings_are_not():
    source = '''
"""Module note about a phase."""
@router.get("/x")
def route():
    """Moves a stage to another phase."""
    raise ValueError("The phase is not part of the workflow.")
    raise ValueError("phase_id")

def helper():
    """Internal note about a phase."""
    return f"Moved to phase {1}"
'''
    assert [line for line, _ in checker.python_findings(source, "/backend/app/routers/x.py")] == [5, 6, 11]


def test_markdown_ignores_code_link_targets_and_numbered_plan_phases():
    source = "A phase of the workflow.\n`phase_id` and [Setting up](setting-up-stages-and-phases.md) and " + "Phase " + "7.\n```\nphase\n```\n"
    assert [line for line, _ in checker.markdown_findings(source)] == [1]


# Assembled, so this file does not itself name a documentation path that the link checker would look for.
PAGE = "do" + "cs/website/do" + "cs/c.md"


def test_the_tree_scan_finds_the_word_in_any_case_in_each_kind_of_file(tmp_path):
    """Skipping files that do not mention the word never skips one that does."""
    files = {
        "frontend/src/a.tsx": 'const a = "CURRENT PHASE";\n',
        "backend/app/b.py": 'MESSAGE = "Unknown Phase."\n',
        PAGE: "The phases of a workflow.\n",
        "frontend/src/d.ts": 'const d = "Current status";\n',
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert [item.split(":")[0] for item in checker.violations(tmp_path)] == [
        "frontend/src/a.tsx", "backend/app/b.py", PAGE,
    ]
