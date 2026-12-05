"""
Module: scripts.seed_http

The HTTP client the seed scripts share. A seed makes thousands of calls, and a new client per call builds a TLS context
and opens a connection each time, which costs more than many of the requests themselves.

Responsibilities:
- `web`: one `httpx.Client` that reuses its connections.

Design decisions:
- It keeps no cookies, so one persona's call never carries another's.

External dependencies: `httpx`.
"""

from __future__ import annotations

import httpx

web = httpx.Client(timeout=30, event_hooks={"response": [lambda _response: web.cookies.clear()]})
