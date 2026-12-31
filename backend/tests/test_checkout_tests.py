"""
Module: tests.test_checkout_tests

Pins `scripts/checkout_tests.py`: it turns the skipped tests of a JUnit report into pytest selectors, and fails for a
test that still skips for want of the repository; and pins the CI step that uses it.

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "checkout_tests.py"
pytestmark = pytest.mark.skipif(not SCRIPT.is_file(), reason="repository checkout not available")


@pytest.fixture
def checkout_tests():
    """The script, imported as a module."""
    spec = importlib.util.spec_from_file_location("checkout_tests", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(tmp_path: Path, *cases: tuple[str, str, str | None]) -> str:
    """Writes a JUnit report of (classname, name, skip reason or None) and returns its path."""
    body = "".join(
        f'<testcase classname="{classname}" name="{name}">'
        + (f'<skipped type="pytest.skip" message="{reason}"/>' if reason is not None else "") + "</testcase>"
        for classname, name, reason in cases
    )
    path = tmp_path / "report.xml"
    path.write_text(f'<testsuites><testsuite name="pytest">{body}</testsuite></testsuites>', encoding="utf-8")
    return str(path)


def test_select_names_each_skipped_test_once_without_its_parameters(checkout_tests, tmp_path, capsys):
    report = _report(
        tmp_path,
        ("tests.test_ci_gates", "test_a[one]", "repository root not available"),
        ("tests.test_ci_gates", "test_a[two]", "repository root not available"),
        ("tests.test_ci_gates.TestGroup", "test_b", "docker not available"),
        ("tests.test_ci_gates", "test_passed", None),
        ("", "tests.test_perf_compare", "perf/ is not visible from here"),
        ("app.modules.architecture.tests.test_architecture_diagram_mermaid", "test_c", "x"),
    )
    assert checkout_tests.main(["select", report]) == 0
    assert capsys.readouterr().out.split() == [
        "app/modules/architecture/tests/test_architecture_diagram_mermaid.py::test_c",
        "tests/test_ci_gates.py::TestGroup::test_b",
        "tests/test_ci_gates.py::test_a",
        "tests/test_perf_compare.py",
    ]


def test_select_fails_for_an_unknown_file_and_for_a_report_with_no_skip(checkout_tests, tmp_path):
    with pytest.raises(ValueError, match="test_missing"):
        checkout_tests.main(["select", _report(tmp_path, ("tests.test_missing", "test_a", "x"))])
    assert checkout_tests.main(["select", _report(tmp_path, ("tests.test_ci_gates", "test_a", None))]) == 1


@pytest.mark.parametrize(("reason", "status"), [
    ("frontend sources not available", 1),
    ("repository root not visible", 1),
    ("the repository's frontend files are not visible (backend image)", 1),
    ("git is not available to list the tracked result files", 1),
    ("restic is not installed", 0),
    ("docker not available", 0),
    ("the Caddy image is not available here", 0),
])
def test_verify_fails_only_for_a_missing_repository(checkout_tests, tmp_path, reason, status):
    assert checkout_tests.main(["verify", _report(tmp_path, ("tests.test_ci_gates", "test_a", reason))]) == status


def test_the_pipeline_runs_and_verifies_them():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/checkout_tests.py select" in workflow
    assert "scripts/checkout_tests.py verify" in workflow
