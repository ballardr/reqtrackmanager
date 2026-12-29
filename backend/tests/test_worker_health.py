"""
Tests of how the container entrypoint runs the API's worker processes: how long a worker may take to answer its
parent's health check before it is replaced, that a crash of one is written to the log, and that a full disk crashes none.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest
from uvicorn.main import main as uvicorn_command

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker-entrypoint.sh"


def _run_entrypoint(tmp_path: Path, **settings: str) -> str:
    """Runs the entrypoint against a stand-in `uvicorn` that prints its arguments, the fault handler setting and where
    the metrics are kept."""
    fake = tmp_path / "bin"
    fake.mkdir()
    command = fake / "uvicorn"
    command.write_text('#!/bin/sh\necho "$@"\necho "faulthandler=$PYTHONFAULTHANDLER"\necho "metrics=$PROMETHEUS_MULTIPROC_DIR"\n')
    command.chmod(command.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "BACKEND_WORKERS": "2",
           "PROMETHEUS_MULTIPROC_DIR": str(tmp_path / "prom"), **settings}
    result = subprocess.run(["sh", str(ENTRYPOINT)], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize(("setting", "seconds"), [({}, "30"), ({"BACKEND_WORKER_HEALTH_TIMEOUT": ""}, "30"),
                                                  ({"BACKEND_WORKER_HEALTH_TIMEOUT": "8"}, "8")])
def test_the_worker_health_check_allows_the_configured_time(tmp_path, setting, seconds):
    assert f"--timeout-worker-healthcheck {seconds}" in _run_entrypoint(tmp_path, **setting)


def test_a_crash_of_a_worker_is_written_to_the_log(tmp_path):
    assert "faulthandler=1" in _run_entrypoint(tmp_path)


def test_the_metrics_files_are_kept_in_memory_so_a_full_disk_crashes_no_worker(tmp_path):
    """A worker that writes a memory-mapped metrics file on a full disk is killed, so the disk is only the fallback."""
    in_memory = os.access("/dev/shm", os.W_OK)
    expected = "/dev/shm/prometheus-multiproc" if in_memory else "/tmp/prometheus-multiproc"
    assert f"metrics={expected}\n" in _run_entrypoint(tmp_path, PROMETHEUS_MULTIPROC_DIR="")


def test_a_configured_metrics_directory_is_used(tmp_path):
    assert f"metrics={tmp_path / 'chosen'}\n" in _run_entrypoint(tmp_path, PROMETHEUS_MULTIPROC_DIR=str(tmp_path / "chosen"))


def test_the_installed_server_takes_the_health_check_option():
    assert "timeout_worker_healthcheck" in {parameter.name for parameter in uvicorn_command.params}
