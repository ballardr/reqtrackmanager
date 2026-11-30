"""
Module: tests.seed_routing

Runs the seed scripts' HTTP calls against the application under test.

Responsibilities: put `scripts/` on the import path and replace a seed module's `httpx` with the test client, so a seed
function exercises the real routes and database without a running server.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

ORIGIN = "http://localhost:8000"


def route_seed_httpx(client: TestClient, monkeypatch: pytest.MonkeyPatch, *modules: ModuleType) -> None:
    """Routes each seed module's `httpx` calls to the test client.

    Args:
        client: The application's test client.
        monkeypatch: Restores each module's `httpx` after the test.
        modules: The seed script modules to route.
    """

    def route(method: str):
        def call(url: str, **kwargs):
            kwargs.pop("timeout", None)  # the test client has no network to time out on, and warns when given one
            return getattr(client, method)(url.removeprefix(ORIGIN), **kwargs)

        return call

    shim = SimpleNamespace(**{method: route(method) for method in ("get", "post", "put", "patch", "delete")})
    shim.HTTPStatusError = Exception
    for module in modules:
        monkeypatch.setattr(module, "httpx", shim)
