"""
Module: seeding.http

The HTTP client every seed step shares.

Responsibilities:
- `web`: one client that reuses its connections, because a seed makes thousands of calls and a new client per call builds a
  TLS context and opens a connection each time, which costs more than many of the requests themselves.
- `route_to`: points `web` at another client, so a test can run a seed through the application's test client.

Design decisions:
- `web` forwards every call to a replaceable target, so a step that imported it once still reaches the test client.
- The default target keeps no cookies, so one persona's call never carries another's.

External dependencies: `httpx`.
"""

from __future__ import annotations

from typing import Any

import httpx


class _Web:
    """Forwards `get`, `post`, `put`, `patch` and `delete` to the current target client."""

    def __init__(self) -> None:
        """Creates the default connection-reusing client."""
        self._default = httpx.Client(timeout=30, event_hooks={"response": [lambda _response: self._default.cookies.clear()]})
        self.target: Any = self._default

    def __getattr__(self, name: str) -> Any:
        """Returns the target's attribute of that name (`get`, `post`, ...)."""
        return getattr(self.target, name)

    def route_to(self, target: Any | None) -> None:
        """Sends later calls to `target`, or back to the default client when it is None.

        Args:
            target: An object with `get`, `post`, `put`, `patch` and `delete`, or None.
        """
        self.target = self._default if target is None else target


web = _Web()
