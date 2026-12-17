#!/usr/bin/env python3
"""
Module: image_scan_gate

Fails when a container image has a HIGH or CRITICAL vulnerability whose fix the image can actually install.

Responsibilities:
- Runs Trivy (from its pinned image) against each named image and reads its JSON report.
- Keeps a finding only when it has a released fix, as `--ignore-unfixed` does, and, for an Alpine package, only
  when the repository the image builds from offers a version at or above that fix for the image's architecture.
- Prints every finding that is kept (it fails the run) and every finding that is set aside (a warning, with the
  reason), so a set-aside finding is visible on each run and counts again as soon as the package is published.

Design notes:
- Alpine builds each architecture's packages separately, so a fix can exist for x86_64 while aarch64 still serves
  the older version (a fix nothing in this repository can install). A finding is set aside only when the check
  positively shows that no available version reaches the fix; any other outcome (the check fails, the package is
  not found, a different package manager) keeps the finding. There is no ignore list: nothing is suppressed by name.
- Availability is read inside the scanned image, as root, with its own `apk`, so the image's architecture,
  repositories and version comparison are the ones a build would use. The scan therefore runs where the image runs.

Usage: python3 scripts/image_scan_gate.py --trivy-image TRIVY_REFERENCE IMAGE [IMAGE ...]
Environment: TRIVY_DB_REPOSITORY and TRIVY_JAVA_DB_REPOSITORY are passed through to Trivy when set.
Dependencies: standard library, the `docker` CLI and network access to the Trivy database and Alpine mirrors.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SEVERITIES = "HIGH,CRITICAL"

# Lists every version of `$1` the image's repositories offer and prints "yes" when one is at or above `$2` (apk's own
# ordering), "no" when none is, and nothing when the package is not listed.
_AVAILABILITY_SCRIPT = r"""
apk update -q >/dev/null 2>&1 || exit 3
found=0
for candidate in $(apk list -a "$1" 2>/dev/null | sed -n "s/^$1-\([0-9][^ ]*\) .*/\1/p"); do
  found=1
  if [ "$(apk version -t "$candidate" "$2")" != "<" ]; then echo yes; exit 0; fi
done
[ "$found" = 1 ] && echo no
exit 0
"""


@dataclass(frozen=True)
class Finding:
    """One vulnerability Trivy reported against an image.

    Attributes:
        package: The affected package name.
        vulnerability: The advisory identifier.
        severity: HIGH or CRITICAL.
        installed: The installed version.
        fixed: The first version that fixes it.
        ecosystem: Trivy's result type (for example `alpine`, `debian`, `python-pkg`).
    """

    package: str
    vulnerability: str
    severity: str
    installed: str
    fixed: str
    ecosystem: str


def fixable_findings(report: dict) -> list[Finding]:
    """Lists the findings of a Trivy JSON report that have a released fix.

    Args:
        report: The parsed `trivy image --format json` output.

    Returns:
        Findings with a non-empty fixed version, in report order.
    """
    findings: list[Finding] = []
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            fixed = vuln.get("FixedVersion") or ""
            if not fixed:
                continue
            findings.append(
                Finding(
                    package=vuln.get("PkgName", ""),
                    vulnerability=vuln.get("VulnerabilityID", ""),
                    severity=vuln.get("Severity", ""),
                    installed=vuln.get("InstalledVersion", ""),
                    fixed=fixed,
                    ecosystem=result.get("Type", ""),
                )
            )
    return findings


def split_findings(
    findings: list[Finding], installable: Callable[[Finding], bool | None]
) -> tuple[list[Finding], list[Finding]]:
    """Separates the findings that fail the run from those whose fix cannot be installed yet.

    Args:
        findings: Findings that have a released fix.
        installable: Answers whether the fix can be installed in the image: True or None (unknown) keep the finding,
            False sets it aside.

    Returns:
        A pair: findings that fail the run, findings set aside.
    """
    blocking: list[Finding] = []
    pending: list[Finding] = []
    for finding in findings:
        (pending if installable(finding) is False else blocking).append(finding)
    return blocking, pending


def installable_in_image(image: str, finding: Finding) -> bool | None:
    """Asks the image's own `apk` whether its repositories offer a version that reaches the fixed version.

    Args:
        image: The image reference to run.
        finding: The finding to check; only Alpine packages are checked.

    Returns:
        False when the repositories offer no version at or above the fix, True when one exists, and None when the
        answer is unknown (another package manager, no network, an unlisted package, a failed run).
    """
    if finding.ecosystem != "alpine":
        return None
    try:
        completed = subprocess.run(
            ["docker", "run", "--rm", "--user", "root", "--entrypoint", "sh", image, "-c", _AVAILABILITY_SCRIPT,
             "availability", finding.package, finding.fixed],
            capture_output=True, text=True, timeout=300, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    answer = completed.stdout.strip()
    return {"yes": True, "no": False}.get(answer)


def scan(trivy_image: str, image: str) -> dict:
    """Runs Trivy against an image and returns its parsed JSON report.

    Args:
        trivy_image: The pinned Trivy image to run.
        image: The local image reference to scan.

    Returns:
        The report, covering HIGH and CRITICAL findings.

    Raises:
        subprocess.CalledProcessError: Trivy failed to run (not "findings found", which exits 0 here).
    """
    with tempfile.TemporaryDirectory() as directory:
        Path(directory).chmod(0o777)
        command = ["docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", f"{directory}:/out"]
        for name in ("TRIVY_DB_REPOSITORY", "TRIVY_JAVA_DB_REPOSITORY"):
            if os.environ.get(name):
                command += ["-e", name]
        command += [
            trivy_image, "image", "--severity", SEVERITIES, "--scanners", "vuln", "--no-progress",
            "--format", "json", "--output", "/out/report.json", image,
        ]
        subprocess.run(command, check=True)
        return json.loads((Path(directory) / "report.json").read_text())


def describe(finding: Finding) -> str:
    """Formats a finding as one line."""
    return f"{finding.package} {finding.installed} -> {finding.fixed} ({finding.vulnerability}, {finding.severity})"


def main(trivy_image: str, images: list[str]) -> int:
    """Scans each image and reports.

    Args:
        trivy_image: The pinned Trivy image to run.
        images: Image references to scan.

    Returns:
        0 when no image has a finding whose fix is installable, else 1.
    """
    status = 0
    for image in images:
        print(f"::group::Trivy {image}")
        blocking, pending = split_findings(
            fixable_findings(scan(trivy_image, image)), lambda finding, image=image: installable_in_image(image, finding)
        )
        for finding in pending:
            print(f"::warning::{image}: fix not yet installable for this architecture: {describe(finding)}")
        for finding in blocking:
            print(f"::error::{image}: {describe(finding)}")
        if blocking:
            status = 1
        else:
            print(f"{image}: no HIGH or CRITICAL finding with an installable fix")
        print("::endgroup::")
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fail on HIGH or CRITICAL image findings whose fix can be installed.")
    parser.add_argument("--trivy-image", required=True, help="the pinned Trivy image reference to run")
    parser.add_argument("images", nargs="+", help="local image references to scan")
    arguments = parser.parse_args()
    sys.exit(main(arguments.trivy_image, arguments.images))
