"""
Module: services.combined_reads

Answers in one request the reads a page always makes together, so a page load costs a few round trips instead of one per
component.

Responsibilities:
- Declare the reads of the application shell (`SHELL_READS` and `ORGANIZATION_SHELL_READS` once per page load,
  `PROJECT_SHELL_READS` each time a project is opened) and of a record's detail page (`RECORD_PAGE_READS`); modules add
  theirs through `ModuleDefinition.shell_reads` and `record_page_reads`.
- Run each declared route in process and collect the answers (`run`).

Design decisions:
- The list of routes is fixed by the server. A client cannot name a route, so this is not a general batch endpoint.
- Each part runs through its own route, dependencies included, with the caller's own credential. The access checks are the
  ones a separate request meets and cannot drift from them.
- A part that does not answer 200 is left out, whatever the cause. The client then makes that request itself and handles the
  refusal or failure as it always does, so an answer here never carries an error of its own.
- The parts run one after another on one session, inside the request's lookup reuse, so the person, the project, the roles
  and the module state are read once rather than once per part.

Dependencies: Starlette routing, `database.share_session`, `modules.registry`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import Message, Scope

from app.database import share_session
from app.modules.registry import memoize_module_state
from app.modules.seams import PageRead
from app.services.rbac import memoize_user_lookups

logger = logging.getLogger(__name__)

_PROJECT = "/api/v1/projects/{project_id}"
_RECORD = f"{_PROJECT}/artefacts/{{artefact_type}}/{{record_id}}"
_ARTEFACT = f"{_PROJECT}/artefacts/{{artefact_type}}/{{artefact_id}}"

#: What the application shell asks for on every page.
SHELL_READS: tuple[PageRead, ...] = (
    PageRead("/api/v1/system/branding"),
    PageRead("/api/v1/system/version"),
    PageRead("/api/v1/system/client-config"),
    PageRead("/api/v1/system/access"),
    PageRead("/api/v1/policies/mine/pending"),
    PageRead("/api/v1/announcements/active", live=True),
    PageRead("/api/v1/notifications", live=True),
    PageRead("/api/v1/report-runs", query="active=true", live=True),
    PageRead("/api/v1/me/reviews/due", query="limit=1", live=True),
    PageRead("/api/v1/orgs", query="mine=true"),
    PageRead("/api/v1/projects", query="archived=false&include_templates=true"),
)

#: What it asks for once per organisation of the person.
ORGANIZATION_SHELL_READS: tuple[PageRead, ...] = (PageRead("/api/v1/orgs/{organization_id}/managed-groups"),)

#: The most organisations `ORGANIZATION_SHELL_READS` is answered for; the client asks for any beyond them itself.
MAX_SHELL_ORGANIZATIONS = 10

#: What it asks for each time a project is opened.
PROJECT_SHELL_READS: tuple[PageRead, ...] = (
    PageRead(_PROJECT),
    PageRead(f"{_PROJECT}/enabled-modules"),
    PageRead(f"{_PROJECT}/nav-labels"),
    PageRead(f"{_PROJECT}/ancestors"),
    PageRead(f"{_PROJECT}/member-role-visibility"),
    PageRead(f"{_PROJECT}/stage-usage"),
    PageRead("/api/v1/orgs/{organization_id}"),
    PageRead("/api/v1/announcements/active", query="organization_id={organization_id}", live=True),
)

#: What a record's detail page asks for whatever the record's type: its header, its panels and their choices.
RECORD_PAGE_READS: tuple[PageRead, ...] = (
    PageRead(f"{_ARTEFACT}/tags"),
    PageRead(f"{_ARTEFACT}/placements"),
    PageRead(f"{_ARTEFACT}/external-references"),
    PageRead(f"{_RECORD}/end-state"),
    PageRead(f"{_RECORD}/subscription"),
    PageRead(f"{_RECORD}/watchers"),
    PageRead(f"{_RECORD}/review"),
    PageRead(f"{_PROJECT}/review-types"),
    PageRead(f"{_PROJECT}/records/{{record_type}}/columns"),
    PageRead(f"{_PROJECT}/records/{{record_type}}/extensions", query="record_id={record_id}"),
    PageRead(f"{_PROJECT}/components"),
    PageRead(f"{_PROJECT}/categories"),
    PageRead(f"{_ARTEFACT}/link-graph", query="depth=1&direction=both"),
    PageRead(f"{_ARTEFACT}/link-types"),
)


@dataclass
class _Answer:
    """What one part's route sent.

    Attributes:
        status: The HTTP status.
        headers: Its `X-` headers (list totals), which the client reads.
        body: The body as sent.
    """

    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


def find_route(request: Request, path: str) -> APIRoute | None:
    """The application's GET route registered with exactly `path`, or `None`."""
    index: dict[str, APIRoute] | None = getattr(request.app.state, "get_routes_by_path", None)
    if index is None:
        index = {}
        for route in request.app.routes:
            if isinstance(route, APIRoute) and "GET" in route.methods:
                index.setdefault(route.path, route)
        request.app.state.get_routes_by_path = index
    return index.get(path)


async def _call(request: Request, route: APIRoute, path: str, query: str, params: Mapping[str, str]) -> _Answer:
    """Runs one route as a request of the same caller.

    Args:
        request: The request being answered; the part has its headers and credential.
        route: The part's route.
        path: The part's address.
        query: Its query string.
        params: The values of the route's path parameters.

    Returns:
        What the route sent.
    """
    answer = _Answer()

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        if message["type"] == "http.response.start":
            answer.status = message["status"]
            answer.headers = {
                name.decode("latin-1").lower(): value.decode("latin-1")
                for name, value in message.get("headers", []) if name.lower().startswith(b"x-")
            }
        elif message["type"] == "http.response.body":
            answer.body += message.get("body", b"")

    scope: Scope = {
        **request.scope,
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "path_params": dict(params),
        "route": route, "endpoint": route.endpoint, "state": dict(request.scope.get("state", {})),
    }
    await route.handle(scope, receive, send)
    return answer


async def run(request: Request, db: Session, reads: Iterable[tuple[PageRead, Mapping[str, str]]]) -> bytes:
    """Answers `reads` one after another and returns the response body.

    Args:
        request: The request being answered.
        db: The session every part uses.
        reads: The parts, in the order they run, each with what its placeholders stand for. A part with a placeholder that
            is not named is left out.

    Returns:
        JSON: `{"parts": [{"path", "live", "headers", "body"}, ...]}`, `path` being the address (with its query) the client
        would have asked for and `body` that route's own answer.
    """
    parts: list[bytes] = []
    with share_session(db), memoize_module_state(), memoize_user_lookups():
        for read, values in reads:
            route = find_route(request, read.path)
            if route is None:
                logger.error("Combined read names a route that does not exist: %s", read.path)
                continue
            try:
                path, query = read.path.format_map(values), read.query.format_map(values)
            except KeyError:
                continue
            params = {name: values[name] for name in route.param_convertors}
            try:
                answer = await _call(request, route, path, query, params)
            except Exception:
                # The client asks again on its own and meets the failure there; the session must be usable by the next part.
                logger.exception("A part of a combined read failed: %s", read.path)
                await run_in_threadpool(db.rollback)
                continue
            if answer.status != 200:
                continue
            head = json.dumps({"path": f"{path}?{query}" if query else path, "live": read.live, "headers": answer.headers})
            parts.append(head[:-1].encode() + b', "body": ' + answer.body + b"}")
    return b'{"parts": [' + b", ".join(parts) + b"]}"
