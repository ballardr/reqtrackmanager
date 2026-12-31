"""
Module: tests.seed_routing

Runs the seed scripts' HTTP calls against the application under test.

Responsibilities: put `scripts/` on the import path and point the one shared seed client (`app.seeding.http.web`, used by
the scripts and every module's seed steps) at the test client, so a seed function exercises the real routes and database
without a running server.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.seeding.http import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

ORIGIN = "http://localhost:8000"


def route_seed_httpx(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Routes every seed step's `web` calls to the test client.

    Args:
        client: The application's test client.
        monkeypatch: Restores the shared client's target after the test.
    """

    def route(method: str):
        def call(url: str, **kwargs):
            kwargs.pop("timeout", None)  # the test client has no network to time out on, and warns when given one
            return getattr(client, method)(url.removeprefix(ORIGIN), **kwargs)

        return call

    shim = SimpleNamespace(**{method: route(method) for method in ("get", "post", "put", "patch", "delete")})
    monkeypatch.setattr(web, "target", shim)
