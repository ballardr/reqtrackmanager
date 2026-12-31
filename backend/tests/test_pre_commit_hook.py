"""
Module: tests.test_pre_commit_hook

Pins which checks `.githooks/pre-commit` runs for which staged files. The hook is run for real in a throwaway git
repository whose check scripts are stubs that record being called, so a narrowed trigger pattern cannot silently stop a
check from running on the files it guards, and an unrelated file does not pay for a check it cannot break.

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".githooks" / "pre-commit"
pytestmark = pytest.mark.skipif(
    not HOOK.is_file() or shutil.which("git") is None or shutil.which("bash") is None,
    reason="repository checkout not available",
)

# Each stub script the hook calls, by the name the log records.
STUBS = {
    "scripts/check-playwright-image-sync.py": "playwright-sync",
    "scripts/check_doc_links.py": "doc-links",
    "scripts/check_comment_style.py": "comment-style",
    "scripts/check_module_ownership.py": "module-ownership",
    "scripts/check_query_order.py": "query-order",
    "scripts/check_status_wording.py": "status-wording",
    "scripts/check_label_case.py": "label-case",
    "scripts/check_settings_save.py": "settings-save",
    "scripts/check_list_page_layout.py": "list-page-layout",
    "scripts/check_long_explanations.py": "long-explanations",
    "scripts/check_unavailable_reason.py": "unavailable-reason",
    "scripts/check_route_specs.py": "route-specs",
    "scripts/check_row_order.py": "row-order",
    "scripts/check_formal_wording.py": "formal-wording",
    "perf/scrub_check.py": "perf-scrub",
    "scripts/check_licences.py": "licences",
    "scripts/check_cla.py": "cla",
    "scripts/check_health_probes.py": "health-probes",
    "backend/scripts/check_governed_records.py": "governed",
}


def _run_hook(tmp_path: Path, staged: list[str], content: str = "x\n") -> list[str]:
    """Stages `staged` in a new repository holding the hook and stub checks; returns the checks the hook ran."""
    repo = tmp_path / "repo"
    (repo / ".githooks").mkdir(parents=True)
    shutil.copy(HOOK, repo / ".githooks" / "pre-commit")
    log = tmp_path / "calls.log"
    for script, name in STUBS.items():
        target = repo / script
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"import sys\nopen({str(log)!r}, 'a').write('{name} ' + ' '.join(sys.argv[1:]) + '\\n')\n")
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True)
    for path in staged:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        subprocess.run([*git, "add", path], check=True)
    hook = subprocess.run(["bash", str(repo / ".githooks" / "pre-commit")], cwd=repo, check=False, capture_output=True, text=True)
    assert hook.returncode == 0, hook.stderr
    return sorted(line.strip() for line in log.read_text().splitlines()) if log.exists() else []


# Assembled, so this file does not itself name a documentation path that the link checker would look for.
DOCS = "do" + "cs/"


@pytest.mark.parametrize(
    ("staged", "expected"),
    [
        (["notes.txt.bin"], []),
        (["image.png"], []),
        (
            ["backend/app/x.py"],
            ["comment-style --staged", "doc-links --staged", "module-ownership", "query-order --staged", "formal-wording", "status-wording"],
        ),
        ([DOCS + "guide.md"], ["doc-links --staged"]),
        (
            ["frontend/src/modules/demo/module.ts"],
            [
                "comment-style --staged", "doc-links --staged", "formal-wording", "label-case", "module-ownership", "route-specs", "row-order",
                "status-wording",
            ],
        ),
        (
            ["frontend/src/a.tsx"],
            [
                "comment-style --staged", "doc-links --staged", "formal-wording", "list-page-layout", "long-explanations", "module-ownership",
                "row-order", "settings-save", "status-wording", "unavailable-reason",
            ],
        ),
        (["README.md"], ["doc-links --staged", "formal-wording", "status-wording"]),
        ([".github/workflows/ci.yml"], ["comment-style --staged", "doc-links --staged", "module-ownership", "playwright-sync"]),
        (["perf/results/run.json"], ["perf-scrub --tracked"]),
        (["backend/requirements.txt"], ["doc-links --staged", "licences"]),
        (["backend/Dockerfile"], ["comment-style --staged", "health-probes", "licences"]),
        (["deployments/full/docker-compose.yml"], ["comment-style --staged", "doc-links --staged", "health-probes", "module-ownership"]),
        ([".github/cla-signatories.json"], ["cla"]),
        (["CLA.md"], ["cla", "doc-links --staged"]),
        (["scripts/licence_policy.json"], ["licences"]),
        (["frontend/public/licences/third-party-notices.json"], ["licences"]),
    ],
)
def test_each_check_runs_for_the_files_it_guards_and_no_others(tmp_path, staged, expected):
    """The set of checks the hook runs for a commit is exactly the set whose guarded files it stages."""
    assert _run_hook(tmp_path, staged) == sorted(expected)


# Larger than a pipe buffer, so a reader that stops at the first match would end the writer early.
FILLER = "x = 1\n" * 50_000


@pytest.mark.parametrize(
    ("content", "runs"),
    [("lifecycles = ()\n" + FILLER, True), (FILLER + "no_lifecycle = {}\n", True), (FILLER, False)],
    ids=["term-first", "term-last", "no-term"],
)
def test_the_governed_records_check_runs_for_a_registration_change_of_any_size(tmp_path, content, runs):
    """A module change runs the check when a changed line names a registration term, wherever it sits in a large diff."""
    assert ("governed --staged" in _run_hook(tmp_path, ["backend/app/modules/demo/module.py"], content)) is runs
