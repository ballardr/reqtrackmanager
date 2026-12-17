"""
Pins scripts/check_module_ownership.py: a file outside a module's directories whose subject is one module fails
unless it states why it is a core file, a stale reason fails, and the repository passes with a current inventory.

Skipped when the repository root is not visible (the backend container mounts only backend/); CI's `docs` job and the
pre-commit hook run the script directly.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_module_ownership.py"


def _load_checker():
    """Imports the checker script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    try:
        subprocess.run(["git", "rev-parse"], cwd=SCRIPT.parent, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    spec = importlib.util.spec_from_file_location("check_module_ownership", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
pytestmark = pytest.mark.skipif(checker is None, reason="repository checkout not available")

KEYS = ["compliance", "decisions", "risk_management"]
MARKER_WORD = "module-ownership" + "-ok"


def _finding(path: str, text: str):
    """Builds the finding the checker would record for one file's text."""
    scores = checker.reference_scores(path, text, KEYS)
    marker = checker.MARKER.search(text)
    return checker.Finding(path, scores, marker.group(1) if marker else None)


def test_the_module_keys_are_the_directories_with_a_module_file():
    keys = checker.module_keys()
    assert "compliance" in keys and "workflow_capture" in keys


def test_a_path_inside_a_module_directory_is_module_owned():
    assert checker.is_module_owned("backend/app/modules/decisions/tests/test_x.py", KEYS)
    assert checker.is_module_owned("tests/playwright/tests/modules/risk_management/a.spec.ts", KEYS)
    assert checker.is_module_owned("frontend/src/modules/compliance/Page.tsx", KEYS)
    assert not checker.is_module_owned("backend/tests/test_x.py", KEYS)


def test_infrastructure_migrations_and_documents_are_not_scanned():
    assert not checker.is_scanned("backend/app/modules/registry.py", KEYS)
    assert not checker.is_scanned("backend/alembic/versions/0001_x.py", KEYS)
    assert not checker.is_scanned("docs/decisions.md", KEYS)
    assert checker.is_scanned("backend/tests/test_x.py", KEYS)


def test_a_test_that_imports_one_module_three_times_is_about_that_module():
    text = (
        "from app.modules.decisions.models import A\n"
        "from app.modules.decisions.services import B\n"
        "from app.modules.decisions import C\n"
    )
    finding = _finding("backend/tests/test_x.py", text)
    assert finding.subject == "decisions"
    assert checker.problems([finding]) and "decisions" in checker.problems([finding])[0]


def test_a_stated_reason_clears_the_failure_and_a_stale_reason_fails():
    imports = "from app.modules.decisions.models import A\nfrom app.modules.decisions.services import B\nfrom app.modules.decisions import C\n"
    marked = _finding("backend/tests/test_x.py", f"# {MARKER_WORD}: uses decisions as the one fixture\n" + imports)
    assert marked.reason == "uses decisions as the one fixture" and checker.problems([marked]) == []
    stale = _finding("backend/tests/test_y.py", f"# {MARKER_WORD}: no longer true\nx = 1\n")
    assert checker.problems([checker.Finding("backend/tests/test_y.py", {}, stale.reason)])


def test_a_file_that_refers_to_several_modules_evenly_stays_where_it_is():
    text = (
        "from app.modules.decisions.models import A\nfrom app.modules.decisions import B\nfrom app.modules.decisions import C\n"
        "from app.modules.compliance.models import D\nfrom app.modules.compliance import E\nfrom app.modules.compliance import F\n"
    )
    finding = _finding("backend/tests/test_both.py", text)
    assert finding.subject is None and checker.problems([finding]) == []


def test_one_stray_reference_does_not_make_a_module_the_subject():
    finding = _finding("backend/tests/test_x.py", "from app.modules.decisions.models import A\n")
    assert finding.subject is None


def test_a_module_key_in_the_file_name_counts_and_prose_does_not():
    named = checker.reference_scores("backend/tests/test_risk_management_thing.py", "x = 1\n", KEYS)
    assert named == {"risk_management": checker.NAME_WEIGHT}
    prose = '"""Mentions app.modules.compliance.models a lot: modules/compliance modules/compliance."""\nx = 1\n'
    assert checker.reference_scores("backend/tests/test_z.py", prose, KEYS) == {}


def test_a_typescript_comment_is_not_code():
    text = "// modules/compliance modules/compliance modules/compliance\nconst a = '/compliance/x';\n"
    assert checker.reference_scores("tests/playwright/tests/a.spec.ts", text, KEYS) == {"compliance": 1}


def test_the_repository_passes_and_its_inventory_is_current():
    findings = checker.scan()
    assert checker.problems(findings) == []
    assert checker.INVENTORY.read_text(encoding="utf-8") == checker.inventory(findings)
