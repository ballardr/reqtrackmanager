"""
Tests of how the container entrypoint runs the API's worker processes: how long a worker may take to answer its
parent's health check before it is replaced, and that a crash of one is written to the log.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest
from uvicorn.main import main as uvicorn_command

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker-entrypoint.sh"


def _run_entrypoint(tmp_path: Path, **settings: str) -> str:
    """Runs the entrypoint against a stand-in `uvicorn` that prints its arguments and the fault handler setting."""
    fake = tmp_path / "bin"
    fake.mkdir()
    command = fake / "uvicorn"
    command.write_text('#!/bin/sh\necho "$@"\necho "faulthandler=$PYTHONFAULTHANDLER"\n')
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


def test_the_installed_server_takes_the_health_check_option():
    assert "timeout_worker_healthcheck" in {parameter.name for parameter in uvicorn_command.params}
