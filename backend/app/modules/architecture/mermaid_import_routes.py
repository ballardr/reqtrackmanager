"""
Module: modules.architecture.mermaid_import_routes

The endpoints that turn pasted Mermaid text into diagram text, added to the module's project router by
`add_mermaid_import_routes`: `POST .../text/mermaid/parse` for a block diagram (a flowchart) and for a state machine diagram
(a state diagram).

Responsibilities:
- Check the person may change the diagram, resolve the chosen element and connection types, run the reader and return the
  text to preview: the current text with the imported lines added, the line they start on, counts and the findings.
- Write nothing: the preview and apply routes of `diagram_text_routes` are the only writers.

RBAC: the same as a text preview, the diagram manage atom, because the result is only useful to someone who can apply it. Every
lookup is scoped to the project in the URL.

Design decisions:
- The Mermaid text and the diagram text are never logged or audited (they can hold any record text); the apply that follows
  records its own counts.
- A source that cannot be read at all answers 422 with a sentence; a source that is read answers 200 with its findings, so a
  statement that is not imported is shown and never a reason to lose the rest.

Dependencies: `mermaid_import`, `diagram_text_routes` (the targets), `diagram_text_common` (`TypeIndex`), `service`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.user import User
from app.modules.architecture._shared import require_architect
from app.modules.architecture.diagram_text_common import TypeIndex
from app.modules.architecture.diagram_text_routes import BLOCK_TARGET, STATE_TARGET, _Target
from app.modules.architecture.diagram_text_syntax import BLOCK
from app.modules.architecture.mermaid_import import convert_mermaid, merge_text
from app.modules.architecture.mermaid_import_common import MAX_SOURCE_CHARS, MermaidError
from app.modules.architecture.record_routes import as_http
from app.modules.architecture.service import (
    ARCHITECTURE_MODULE_KEY,
    CONNECTION_TYPES,
    DIAGRAM_SUBCOMPONENT_KEY,
    ELEMENT_TYPES,
    STATE_MACHINE_SUBCOMPONENT_KEY,
)
from app.services.lookups import project_or_404
from app.services.rbac import require_project_subcomponent_enabled


class MermaidImportIn(BaseModel):
    """Mermaid text to turn into diagram text.

    Attributes:
        mermaid: The pasted Mermaid text.
        text: The diagram text being edited, which the imported lines are added to.
        element_type: The type every new element takes (block diagrams).
        connection_type: The type a new connection takes unless its label names another (block diagrams).
    """

    mermaid: str = Field(max_length=MAX_SOURCE_CHARS)
    text: str = Field(default="", max_length=500_000)
    element_type: str | None = Field(default=None, max_length=200)
    connection_type: str | None = Field(default=None, max_length=200)


class MermaidFindingOut(BaseModel):
    """A statement or part of one that is not imported (`unsupported`), or a change made to what was written (`adjusted`)."""

    line: int
    kind: str
    statement: str
    message: str


class MermaidImportOut(BaseModel):
    """The diagram text with the imported lines added, ready to preview."""

    kind: str
    text: str
    first_line: int
    counts: dict[str, int]
    findings: list[MermaidFindingOut]


def parse_mermaid(db: Session, project: Project, user: User, target: _Target, diagram_id: uuid.UUID, payload: MermaidImportIn) -> MermaidImportOut:
    """Turns Mermaid text into diagram text for a diagram. Nothing is written.

    Raises:
        HTTPException: 404 for a diagram the person cannot see, 403 without the diagram manage right, 422 for a source that
            cannot be read or a type that is not one this project may use.
    """
    require_architect(db, user, project, target.permission)
    as_http(lambda: target.load(db, project, user, diagram_id, False))
    element_type, connection_type, connection_names = payload.element_type, payload.connection_type, []
    if target.kind == BLOCK:
        org_id = project.organization_id
        elements = TypeIndex(ELEMENT_TYPES.resolve_effective(db, project.id, org_id).rows, {})
        connections = TypeIndex(CONNECTION_TYPES.resolve_effective(db, project.id, org_id).rows, {})
        connection_names = connections.label_names
        element_type = _chosen(elements, element_type)
        connection_type = _chosen(connections, connection_type)
    try:
        converted = convert_mermaid(payload.mermaid, target.kind, payload.text, element_type, connection_type, connection_names)
        text, first_line = merge_text(payload.text, converted)
    except MermaidError as error:
        raise HTTPException(422, str(error)) from error
    return MermaidImportOut(
        kind=converted.kind, text=text, first_line=first_line, counts=converted.counts,
        findings=[MermaidFindingOut(line=f.line, kind=f.kind, statement=f.statement, message=f.message) for f in converted.findings],
    )


def _chosen(index: TypeIndex, name: str | None) -> str | None:
    """The stored spelling of a chosen type name, `None` when none was chosen.

    Raises:
        HTTPException: 422 when the name is not a type the project may use.
    """
    if not name:
        return None
    row, problem = index.find(name)
    if row is None:
        raise HTTPException(422, problem)
    return str(row.name)


def add_mermaid_import_routes(router: APIRouter) -> None:
    """Adds the Mermaid import route of both diagram kinds to `router` (the project router)."""
    view_block = require_project_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, DIAGRAM_SUBCOMPONENT_KEY)
    view_state = require_project_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, STATE_MACHINE_SUBCOMPONENT_KEY)

    def register(base: str, target: _Target, view: Callable[..., User]) -> None:
        @router.post(f"{base}/{{diagram_id}}/text/mermaid/parse", response_model=MermaidImportOut)
        def parse(
            project_id: uuid.UUID, diagram_id: uuid.UUID, payload: MermaidImportIn,
            current_user: User = Depends(view), db: Session = Depends(get_db),
        ):
            """Turns pasted Mermaid text (a flowchart for a block diagram, a state diagram for a state machine diagram) into
            diagram text: the current text with the imported lines added. Every statement that is not imported is listed in
            `findings`. Nothing is written; preview and apply the returned text as usual."""
            return parse_mermaid(db, project_or_404(db, project_id), current_user, target, diagram_id, payload)

    register("/diagrams", BLOCK_TARGET, view_block)
    register("/state-machine-diagrams", STATE_TARGET, view_state)
