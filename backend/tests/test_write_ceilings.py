"""
Module: tests.test_write_ceilings

Holds every probed artefact type's write requests (create, tags and the moves along its state path) to the SQL
statement ceilings the type declares (`modules.registry.WriteCeilings`, on its `ScalingProbe`).

Responsibilities:
- Fail for a probed type with no ceilings, and for a type with a state path that lists no move.
- Run each type's write requests through the real endpoints and fail one that runs more statements than its ceiling, or
  so many fewer that the ceiling no longer guards it.

Design decisions:
- Statements are counted, not time: a count is exact and the same on every host. Time is measured by the `write_steps`
  performance scenario.
- Only statements of the write request itself are counted (those run while its lookup cache is active), so a background
  job on the same engine adds nothing, and email delivery is disabled so that no delivery runs on the request's thread.
- A first record is taken through the same requests before the measured one, so one-off work (a first tag, a first
  counter row) is not counted.
- The check is generic: a new type declares its ceilings beside its probe, with no edit here.

Dependencies: the test client, `lookup_cache`, the module registry.
"""

from __future__ import annotations

import pytest
from sqlalchemy import event

from app import lookup_cache
from app.config import get_settings
from app.database import engine
from app.modules.registry import ScalingProbe, get_lifecycles, get_scaling_probes
from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _Api, _enable_every_module

#: How far below its ceiling a request may fall before the ceiling is reported as loose.
SLACK = 3


class _RequestStatements:
    """Counts the statements run by write requests while active."""

    def __init__(self) -> None:
        self.count = 0

    def __call__(self, *_args, **_kwargs) -> None:
        if lookup_cache.active_cache() is not None:
            self.count += 1

    def __enter__(self):
        event.listen(engine, "before_cursor_execute", self)
        return self

    def __exit__(self, *_exc) -> None:
        event.remove(engine, "before_cursor_execute", self)


class _CreatingApi(_Api):
    """A probe API that records the statements of each `post` it makes."""

    def __init__(self, client, token: str) -> None:
        super().__init__(client, token)
        self.posts: list[tuple[str, int]] = []

    def post(self, path, body=None):
        with _RequestStatements() as statements:
            result = super().post(path, body)
        self.posts.append((path, statements.count))
        return result


def _write_statements(artefact_type: str, probe: ScalingProbe, client, admin_token: str) -> dict[str, tuple[int, int]]:
    """`{request: (statements run, ceiling)}` for the create, the tags and every declared step of a new record."""
    writes = probe.writes
    assert writes is not None, f"{artefact_type} declares no write ceilings"
    org, token = create_org_admin_in(client, admin_token, f"Writes {artefact_type} Co"[:60])
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Writes Project")["id"]
    api = _Api(client, token)
    base = f"/projects/{project_id}/{probe.list_path}"

    def send(method: str, path: str, body) -> int:
        with _RequestStatements() as statements:
            response = client.request(method, f"/api/v1{path}", json=body, headers=auth_headers(token))
        assert response.status_code < 300, f"{method} {path}: {response.status_code} {response.text}"
        return statements.count

    measured: dict[str, tuple[int, int]] = {}
    for number in (0, 1):
        creating = _CreatingApi(client, token)
        record_id = probe.create(creating, project_id, number, 1)[0]
        own = [count for path, count in creating.posts if path == base]
        measured["create"] = ((own or [creating.posts[-1][1]])[-1], writes.create)
        tags = send("PUT", f"/projects/{project_id}/artefacts/{artefact_type}/{record_id}/tags", {"tags": ["Guard"]})
        measured["tags"] = (tags, writes.tags)
        record = f"{base}/{record_id}"
        for position, step in enumerate(writes.steps, start=1):
            body = step.body(api, record) if callable(step.body) else step.body
            path = f"{record}/{step.action}" if step.action else record
            measured[f"step {position} ({step.action or step.method})"] = (send(step.method, path, body), step.ceiling)
    return measured


def test_every_probed_type_declares_write_ceilings():
    missing = sorted(t for t, probe in get_scaling_probes().items() if probe.writes is None)
    assert not missing, f"declare `writes=WriteCeilings(...)` on the scaling probe of {missing} (docs/modules.md 4l16b)"


def test_every_type_with_a_state_path_lists_its_moves():
    probes = get_scaling_probes()
    missing = sorted(
        t for t in get_lifecycles() if t in probes and probes[t].writes is not None and not probes[t].writes.steps
    )
    assert not missing, f"list the moves along the state path in the write ceilings of {missing}"


@pytest.mark.parametrize("artefact_type", sorted(get_scaling_probes()))
def test_write_requests_stay_within_their_ceilings(artefact_type, client, admin_token, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_delivery", "disabled")
    measured = _write_statements(artefact_type, get_scaling_probes()[artefact_type], client, admin_token)
    over = {name: f"{count} statements, ceiling {ceiling}" for name, (count, ceiling) in measured.items() if count > ceiling}
    assert not over, (
        f"{artefact_type}: {over}. Read each lookup once (docs/modules.md 4l16b); raise a ceiling only for a statement "
        "the request needs"
    )
    loose = {name: f"{count} statements, ceiling {ceiling}" for name, (count, ceiling) in measured.items() if count < ceiling - SLACK}
    assert not loose, f"{artefact_type}: lower these ceilings to the statements the requests run: {loose}"
