"""
Tests that both ways of starting the API keep an idle connection longer than a client or reverse proxy does, so a
request is never sent on a connection the server is closing.
"""

import os
import stat
import subprocess
from pathlib import Path

import uvicorn

from app import serve

ENTRYPOINT = Path(__file__).resolve().parents[1] / "docker-entrypoint.sh"


def test_the_entrypoint_passes_the_keep_alive_to_uvicorn(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    command = fake / "uvicorn"
    command.write_text('#!/bin/sh\necho "$@"\n')
    command.chmod(command.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "BACKEND_WORKERS": "2",
           "PROMETHEUS_MULTIPROC_DIR": str(tmp_path / "prom")}

    result = subprocess.run(["sh", str(ENTRYPOINT)], env=env, capture_output=True, text=True, timeout=30)

    assert f"--timeout-keep-alive {serve.KEEP_ALIVE_SECONDS}" in result.stdout, result.stderr


def test_the_single_process_server_uses_the_same_keep_alive(monkeypatch):
    configs: list[uvicorn.Config] = []
    monkeypatch.setattr(serve, "bind_dual_stack", lambda: None)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: configs.append(self.config))

    serve.main()

    assert [config.timeout_keep_alive for config in configs] == [serve.KEEP_ALIVE_SECONDS]
