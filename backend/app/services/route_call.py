"""
Module: services.route_call

Runs one of the application's own routes in process, as a request of the same caller.

Responsibilities:
- `find_route`: the route registered with exactly a path and method.
- `call_route`: runs it with the caller's headers and credential and returns what it sent.

Design decisions:
- The route runs with its dependencies, so its access checks, validation and audit are the ones a separate request meets.
- The path is always the server's choice. A caller of this module never passes on a path a client named.
- The session is the route's own unless the caller surrounds the call with `database.share_session`.

Dependencies: Starlette routing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.routing import APIRoute
from starlette.types import Message, Scope


@dataclass
class Answer:
    """What a route sent.

    Attributes:
        status: The HTTP status.
        headers: Its `X-` headers (list totals), which the client reads.
        body: The body as sent.
    """

    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


def find_route(request: Request, path: str, method: str = "GET") -> APIRoute | None:
    """The application's route registered with exactly `path` for `method`, or `None`."""
    index: dict[tuple[str, str], APIRoute] | None = getattr(request.app.state, "routes_by_method_and_path", None)
    if index is None:
        index = {}
        for route in request.app.routes:
            if isinstance(route, APIRoute):
                for served in sorted(route.methods):
                    index.setdefault((served, route.path), route)
        request.app.state.routes_by_method_and_path = index
    return index.get((method, path))


async def call_route(
    request: Request, route: APIRoute, path: str, params: Mapping[str, str], *, query: str = "", method: str = "GET",
    body: bytes | None = None,
) -> Answer:
    """Runs one route as a request of the same caller.

    Args:
        request: The request being answered; the route is given its headers and credential.
        route: The route.
        path: The address it is called at.
        params: The values of the route's path parameters.
        query: Its query string.
        method: The HTTP method.
        body: A JSON body, or `None` for none.

    Returns:
        What the route sent.
    """
    answer = Answer()

    async def receive() -> Message:
        return {"type": "http.request", "body": body or b"", "more_body": False}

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
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "path_params": dict(params), "method": method,
        "route": route, "endpoint": route.endpoint, "state": dict(request.scope.get("state", {})),
    }
    if body is not None:
        scope["headers"] = [
            *((name, value) for name, value in request.scope["headers"] if name.lower() not in (b"content-length", b"content-type")),
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
        ]
    await route.handle(scope, receive, send)
    return answer
