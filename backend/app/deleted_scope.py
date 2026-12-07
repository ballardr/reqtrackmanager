"""
Module: deleted_scope

Answers a request that failed because its project or organisation was deleted while it ran.

Responsibilities:
- When a request raises before it has answered, and the project (or, with none in the path, the organisation) its path
  names no longer exists, answer 404 and log the failure.
- Leave every other failure as it is.

Design decisions:
- Reads see each statement's latest committed data, so a request can read a record and then find what it refers to
  already deleted with its organisation, and fail in whatever way that code happens to fail. One rule at the edge
  covers every route and module; it changes an answer only when the project or organisation is really gone.
- The log carries the exception's type and the frames it passed through, never its message, which can hold the values
  of a statement.
- Pure ASGI, inside the CORS and security-header layers so the answer carries their headers.

Dependencies: `database`, the `Project` and `Organization` models, Starlette.
"""

from __future__ import annotations

import logging
import traceback
import uuid
from collections.abc import Mapping

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.database import SessionLocal
from app.models.organization import Organization
from app.models.project import Project

logger = logging.getLogger(__name__)


def scope_is_gone(path_params: Mapping[str, object]) -> bool:
    """Whether the project, or with none named the organisation, of a request's path no longer exists.

    Args:
        path_params: The matched route's path parameters.

    Returns:
        True when the record named is gone; False when it exists, none is named, the identifier is not one, or the
        database cannot be asked.
    """
    for name, model in (("project_id", Project), ("organization_id", Organization)):
        value = path_params.get(name)
        if value is None:
            continue
        try:
            record_id = uuid.UUID(str(value))
            with SessionLocal() as db:
                return db.get(model, record_id) is None
        except (ValueError, SQLAlchemyError):
            return False
    return False


class DeletedScopeMiddleware:
    """Turns the failure of a request whose project or organisation has been deleted into a 404."""

    def __init__(self, app: ASGIApp) -> None:
        """
        Args:
            app: The application to run.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Runs the request.

        Args:
            scope: The ASGI connection scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.

        Raises:
            Exception: Whatever the application raised, when the response has started or the project or organisation
                still exists.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as exc:
            if started or not await run_in_threadpool(scope_is_gone, scope.get("path_params") or {}):
                raise
            route = getattr(scope.get("route"), "path", "unknown route")
            logger.warning(
                "Request failed in a deleted project or organisation: %s %s: %s\n%s",
                scope["method"], route, type(exc).__name__, "".join(traceback.format_tb(exc.__traceback__)),
            )
            await JSONResponse({"detail": "The record no longer exists."}, status_code=404)(scope, receive, send)
