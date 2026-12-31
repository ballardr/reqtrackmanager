"""
Module: services.record_create

Creates a record of any type together with its links: both are stored, or neither is.

Responsibilities:
- `create_route_path`: the address of the route that creates records of a type in a project.
- `create_with_links`: runs that route and makes the links in the same transaction.

Design decisions:
- The record is created by its type's own create route, run in process with the caller's credential, so its permission,
  validation, defaults, code and audit event are the ones a create without links has. A new type needs no code here.
- The create route is the one the type declares for the generic record tools (`McpRecordType.create_tool`). The
  requirement declares none, because its tools are written for it, and is named here.
- The route's commits are held (`database.hold_commits`) until every link is made. A refused link rolls the record back, and
  work that waits for the commit (notifications) is dropped with it.
- Each link goes through `link_authoring.create_link_for_artefact`, the path of a link made on its own, and records its own
  audit event. The record is the page artefact, so the caller needs the right to link that type.
- A record at the other end that the caller cannot open is reported as an invalid link (422), so the answer is not read as
  the project or the record type being missing.

Dependencies: `services.route_call`, `services.link_authoring`, `services.mcp_core_tools`, `modules.registry`.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.database import hold_commits, share_session
from app.models.project import Project
from app.modules.registry import build_mcp_record_type_manifest, build_mcp_tool_manifest
from app.schemas.artefact_links import ArtefactLinkCreate, LinkOrientation
from app.services.link_authoring import CreatedLink, create_link_for_artefact
from app.services.mcp_core_tools import build_core_mcp_record_type_manifest, build_core_mcp_tool_manifest
from app.services.refusal_detail import prefixed
from app.services.route_call import Answer, call_route, find_route

_REQUIREMENT_PATH = "/api/v1/projects/{project_id}/requirements"


@dataclass(frozen=True)
class CreatedRecord:
    """What `create_with_links` stored.

    Attributes:
        record: The new record, as its type's create route returned it.
        links: The links made, in the order asked.
    """

    record: dict[str, Any]
    links: list[CreatedLink]


class RouteRefusal(Exception):
    """The type's create route refused the record; `answer` is what it sent."""

    def __init__(self, answer: Answer) -> None:
        """Keeps the route's answer for the caller to pass on."""
        super().__init__(answer.status)
        self.answer = answer


def create_routes() -> dict[str, str]:
    """`{record type: path}` of the route that creates records of each type in a project.

    A type whose create needs more than the project (a record inside another, or one of an organisation) has none.
    """
    paths = {"requirement": _REQUIREMENT_PATH}
    tools = {t.name: t for t in (*build_core_mcp_tool_manifest(), *build_mcp_tool_manifest())}
    for item in (*build_core_mcp_record_type_manifest(), *build_mcp_record_type_manifest()):
        tool = tools.get(item.operations.get("create", ""))
        if tool is not None and tool.method == "POST" and [p["name"] for p in tool.params if p["in"] == "path"] == ["project_id"]:
            paths[item.record_type] = tool.path_template
    return paths


def create_route_path(request: Request, artefact_type: str) -> str | None:
    """The path of the route that creates records of `artefact_type`, or `None` when there is none. The table is built once
    per process: it depends only on the installed modules."""
    paths: dict[str, str] | None = getattr(request.app.state, "record_create_paths", None)
    if paths is None:
        paths = request.app.state.record_create_paths = create_routes()
    return paths.get(artefact_type)


def _make_links(
    db: Session, project_id: uuid.UUID, user_id: uuid.UUID, artefact_type: str, record_id: uuid.UUID,
    links: Sequence[ArtefactLinkCreate],
) -> list[CreatedLink]:
    """Makes each link from the new record, naming the first one that is refused.

    Raises:
        HTTPException: As `create_link_for_artefact`, with the link's position; 422 when the other record is not found.
    """
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    made: list[CreatedLink] = []
    for index, link in enumerate(links, start=1):
        try:
            made.append(create_link_for_artefact(
                db, project=project, user_id=user_id, artefact_type=artefact_type, artefact_id=record_id,
                link_type_id=link.link_type_id, outgoing=link.direction is LinkOrientation.OUTGOING,
                other_type=link.other_type, other_id=link.other_id, other_project_id=link.other_project_id,
            ))
        except HTTPException as exc:
            refusal = prefixed(exc, f"Nothing was created. Link {index} of {len(links)}: ")
            if refusal.status_code == status.HTTP_404_NOT_FOUND:
                refusal.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
            raise refusal from exc
    return made


async def create_with_links(
    request: Request, db: Session, *, project_id: uuid.UUID, user_id: uuid.UUID, artefact_type: str, fields: dict[str, Any],
    links: Sequence[ArtefactLinkCreate],
) -> CreatedRecord:
    """Creates a record through its type's own route and links it, in one transaction.

    Args:
        request: The request being answered; the create route has its headers and credential.
        db: The session; committed on success, rolled back on any refusal.
        project_id: The project.
        user_id: The caller.
        artefact_type: The record type.
        fields: The body of the type's create route.
        links: The links to make from the new record.

    Returns:
        The record and its links.

    Raises:
        HTTPException: 404 a type with no create route; the refusal of a link, naming which one.
        RouteRefusal: The create route refused the record.
    """
    path = create_route_path(request, artefact_type)
    route = None if path is None else find_route(request, path, "POST")
    if path is None or route is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Records of this type are not created this way.")
    try:
        with share_session(db), hold_commits(db):
            answer = await call_route(
                request, route, path.format(project_id=project_id), {"project_id": str(project_id)}, method="POST",
                body=json.dumps(fields).encode(),
            )
            if not 200 <= answer.status < 300:
                raise RouteRefusal(answer)
            record = json.loads(answer.body)
            made = await run_in_threadpool(
                _make_links, db, project_id, user_id, artefact_type, uuid.UUID(record["id"]), links,
            )
        await run_in_threadpool(db.commit)
    except BaseException:
        await run_in_threadpool(db.rollback)
        raise
    return CreatedRecord(record, made)
