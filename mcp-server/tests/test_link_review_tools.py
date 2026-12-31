"""
Module: tests.test_link_review_tools

Unit tests for the three tools that resolve a link marked for review: `confirm_artefact_link`,
`replace_artefact_link` and `request_artefact_link_change`. Each is a thin call to the existing endpoint, so what is pinned
here is the request (method, path, body), the local validation before one and the answer returned. A fake `_call_backend`
stands in for the backend. The write tools exist only in write mode, so they are called in a subprocess that starts the
server with `MCP_WRITES_ENABLED` set.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("fastmcp")

SERVER_DIR = Path(__file__).resolve().parent.parent
PROJECT = "11111111-1111-1111-1111-111111111111"
RECORD = "22222222-2222-2222-2222-222222222222"
LINK = "33333333-3333-3333-3333-333333333333"
OTHER = "44444444-4444-4444-4444-444444444444"

_SCRIPT = textwrap.dedent(
    """
    import asyncio, json
    import httpx
    import server

    calls = []

    async def fake(method, path, **kwargs):
        calls.append({"method": method, "path": path, "json": kwargs.get("json")})
        return httpx.Response(200, json={"id": "new-link"})

    server._call_backend = fake

    async def main():
        names = ["confirm_artefact_link", "replace_artefact_link", "request_artefact_link_change"]
        t = {n: (await server.mcp.get_tool(n)).fn for n in names}
        P, R, L, O = %(p)r, %(r)r, %(l)r, %(o)r
        answers = [
            await t["confirm_artefact_link"](P, artefact_type="decision", artefact_id=R, link_id=L),
            await t["replace_artefact_link"](P, artefact_type="requirement", artefact_id=R, link_id=L, other_type="decision", other_id=O),
            await t["request_artefact_link_change"](
                P, artefact_type="requirement", artefact_id=R, link_id=L, action="confirm", reason=" Still needed "),
        ]
        errors = []
        for label, call in (
            ("bad link", t["confirm_artefact_link"](P, artefact_type="decision", artefact_id=R, link_id="nope")),
            ("bad other", t["replace_artefact_link"](
                P, artefact_type="requirement", artefact_id=R, link_id=L, other_type="decision", other_id="nope")),
            ("bad action", t["request_artefact_link_change"](P, artefact_type="requirement", artefact_id=R, link_id=L, action="drop", reason="x")),
            ("no reason", t["request_artefact_link_change"](P, artefact_type="requirement", artefact_id=R, link_id=L, action="remove", reason="  ")),
        ):
            try:
                await call
            except ValueError:
                errors.append(label)
        print(json.dumps({"calls": calls, "answers": answers, "errors": errors}))

    asyncio.run(main())
    """
) % {"p": PROJECT, "r": RECORD, "l": LINK, "o": OTHER}


def test_the_link_review_tools_send_the_endpoints_requests_and_validate_first():
    done = subprocess.run(
        [sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SERVER_DIR)!r})\n{_SCRIPT}"],
        capture_output=True, text=True, env={**os.environ, "MCP_WRITES_ENABLED": "true"}, check=False, cwd=SERVER_DIR,
    )
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    base = f"/api/v1/projects/{PROJECT}/artefacts"
    assert [(c["method"], c["path"], c["json"]) for c in result["calls"]] == [
        ("POST", f"{base}/decision/{RECORD}/links/{LINK}/confirm", None),
        ("POST", f"{base}/requirement/{RECORD}/links/{LINK}/replace", {"other_type": "decision", "other_id": OTHER}),
        ("POST", f"{base}/requirement/{RECORD}/links/{LINK}/request", {"action": "confirm", "reason": "Still needed"}),
    ]
    assert result["answers"] == [
        {"confirmed": True, "link_id": LINK}, {"id": "new-link"}, {"requested": True, "link_id": LINK, "action": "confirm"},
    ]
    assert result["errors"] == ["bad link", "bad other", "bad action", "no reason"]
