"""
Pins scripts/image_scan_gate.py: the container image scan fails on a HIGH or CRITICAL finding whose fix the image can
install, and sets aside (with a warning, never silently) a fix that the image's architecture cannot install yet.

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "image_scan_gate.py"


def _load_gate():
    """Imports the gate script as a module; returns None if unavailable."""
    if not SCRIPT.is_file():
        return None
    spec = importlib.util.spec_from_file_location("image_scan_gate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its annotations through the module registry
    spec.loader.exec_module(module)
    return module


gate = _load_gate()
pytestmark = pytest.mark.skipif(gate is None, reason="repository checkout not available")


def _report(*vulns, kind="alpine"):
    """A Trivy JSON report with one result holding the given vulnerabilities."""
    return {"Results": [{"Type": kind, "Vulnerabilities": list(vulns)}]}


def _vuln(package="busybox", fixed="1.37.0-r33", vulnerability="CVE-X", severity="HIGH"):
    return {
        "PkgName": package, "VulnerabilityID": vulnerability, "Severity": severity,
        "InstalledVersion": "1.37.0-r32", "FixedVersion": fixed,
    }


def test_findings_without_a_released_fix_are_not_listed():
    """`--ignore-unfixed` behaviour: only a finding with a fixed version is considered."""
    report = _report(_vuln(fixed=""), _vuln(package="ssl_client"))
    assert [f.package for f in gate.fixable_findings(report)] == ["ssl_client"]


def test_an_empty_report_has_no_findings():
    """A clean image produces a report with no `Results` or no `Vulnerabilities`."""
    assert gate.fixable_findings({}) == []
    assert gate.fixable_findings({"Results": [{"Type": "alpine"}]}) == []


def test_a_fix_the_image_cannot_install_is_set_aside_not_blocking():
    """False means no repository version reaches the fix: reported as pending, the run does not fail."""
    findings = gate.fixable_findings(_report(_vuln()))
    blocking, pending = gate.split_findings(findings, lambda finding: False)
    assert blocking == [] and [f.package for f in pending] == ["busybox"]


@pytest.mark.parametrize("answer", [True, None])
def test_an_installable_or_unknown_fix_blocks(answer):
    """True (installable) and None (unknown) both fail the run: nothing is set aside without proof."""
    findings = gate.fixable_findings(_report(_vuln()))
    blocking, pending = gate.split_findings(findings, lambda finding: answer)
    assert [f.package for f in blocking] == ["busybox"] and pending == []


def test_only_alpine_packages_are_checked(monkeypatch):
    """Another ecosystem is never set aside: no container is run and the answer is unknown."""
    calls = []
    monkeypatch.setattr(gate.subprocess, "run", lambda *a, **k: calls.append(a))
    finding = gate.fixable_findings(_report(_vuln(), kind="debian"))[0]
    assert gate.installable_in_image("image:ci", finding) is None
    assert calls == []


def _fake_run(stdout="", returncode=0):
    return lambda *a, **k: subprocess.CompletedProcess(a, returncode, stdout=stdout, stderr="")


@pytest.mark.parametrize(
    ("stdout", "returncode", "expected"),
    [("yes\n", 0, True), ("no\n", 0, False), ("", 0, None), ("no\n", 3, None), ("maybe\n", 0, None)],
)
def test_the_availability_answer_is_read_from_the_image(monkeypatch, stdout, returncode, expected):
    """`no` alone sets a finding aside; an empty listing, a failed run or any other output leaves it unknown."""
    monkeypatch.setattr(gate.subprocess, "run", _fake_run(stdout, returncode))
    finding = gate.fixable_findings(_report(_vuln()))[0]
    assert gate.installable_in_image("image:ci", finding) is expected


def test_a_failure_to_start_the_check_is_unknown(monkeypatch):
    """A missing docker CLI keeps the finding blocking."""
    def boom(*a, **k):
        raise OSError("no docker")

    monkeypatch.setattr(gate.subprocess, "run", boom)
    finding = gate.fixable_findings(_report(_vuln()))[0]
    assert gate.installable_in_image("image:ci", finding) is None


def test_main_fails_only_for_an_image_with_a_blocking_finding(monkeypatch, capsys):
    """The exit status follows the blocking findings; a set-aside finding is printed as a warning."""
    reports = {"pending:ci": _report(_vuln()), "blocked:ci": _report(_vuln(package="openssl"))}
    monkeypatch.setattr(gate, "scan", lambda trivy_image, image: reports[image])
    monkeypatch.setattr(gate, "installable_in_image", lambda image, finding: finding.package == "openssl")
    assert gate.main("trivy:pinned", ["pending:ci"]) == 0
    assert "::warning::pending:ci" in capsys.readouterr().out
    assert gate.main("trivy:pinned", ["pending:ci", "blocked:ci"]) == 1
    assert "::error::blocked:ci: openssl" in capsys.readouterr().out
