"""
Module: modules.architecture.diagram_text_routes

The endpoints for the text view of a block diagram and of a state machine diagram, added to the module's project router by
`add_diagram_text_routes`: read a diagram as text, preview what a text would change, and apply it.

Responsibilities:
- Read a diagram as text (`GET .../text`), with its `version`.
- Check a text against the diagram without writing (`POST .../text/preview`): every problem by line and column, or every
  change in order, with the deletions flagged.
- Apply a text in one transaction (`POST .../text/apply`): the diagram's `version` is the optimistic lock, deletions need
  `confirm_removals`, and any refusal by a record's own rules rolls the whole text back.
- Write one audit event per apply holding counts and the diagram's code, never the text.

RBAC: reading needs project membership and the diagram sub-component to be enabled; a preview and an apply need the diagram
manage atom, and an apply that creates or updates elements or connections needs their manage atoms too (the Architect role
holds all of them). Every lookup is scoped to the project in the URL, and the text names only what the person may read.

Design decisions:
- A preview and an apply run the same planner (`diagram_text_block`, `diagram_text_state`), so what was previewed is what is
  applied; the apply re-reads the diagram under a lock and refuses a stale `version`.
- A problem in the text answers 422 with the list of issues; a refusal by a rule answers its own status with the line.
- The text is never logged or audited (it can hold any record text); a format read is audited as an export.

Dependencies: `diagram_text_parser`, `diagram_text_syntax`, `diagram_text_block`, `diagram_text_state`, `diagram_text_common`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.user import User
from app.modules.architecture import diagrams, state_machines
from app.modules.architecture._shared import DIAGRAM_MANAGE_PERMISSION, STATE_MACHINE_MANAGE_PERMISSION, require_architect
from app.modules.architecture.diagram_text_block import BlockState, block_document, plan_block
from app.modules.architecture.diagram_text_common import (
    Plan,
    TextApplyError,
    TextApplyIn,
    TextApplyOut,
    TextFormatOut,
    TextPreviewIn,
    TextPreviewOut,
    can_manage,
    counts_of,
    issues_out,
    run_step,
)
from app.modules.architecture.diagram_text_parser import Issue, ParseResult, parse_text
from app.modules.architecture.diagram_text_state import StateTextState, plan_state, state_document
from app.modules.architecture.diagram_text_syntax import BLOCK, STATE, Document, write_document
from app.modules.architecture.export_audit import audit_export
from app.modules.architecture.record_routes import as_http
from app.modules.architecture.records import _check_version
from app.modules.architecture.service import (
    ARCHITECTURE_MODULE_KEY,
    DIAGRAM_ARTEFACT_TYPE,
    DIAGRAM_SUBCOMPONENT_KEY,
    STATE_MACHINE_ARTEFACT_TYPE,
    STATE_MACHINE_SUBCOMPONENT_KEY,
)
from app.modules.architecture.visibility import Viewer
from app.services.lookups import project_or_404
from app.services.rbac import require_project_subcomponent_enabled


class _Target:
    """What differs between the two diagram kinds: how a diagram is found, read, planned and its text written."""

    def __init__(
        self, kind: str, permission: str, load: Callable[..., Any], read: Callable[..., Document], plan: Callable[..., tuple[Plan, Any]],
        record_type: str,
    ) -> None:
        self.kind, self.permission, self.load, self.read, self.plan = kind, permission, load, read, plan
        self.record_type = record_type


def _load_block(db: Session, project: Project, user: User, diagram_id: uuid.UUID, lock: bool) -> Any:
    return diagrams.get_diagram(db, project.id, diagram_id, lock=lock)


def _load_state(db: Session, project: Project, user: User, diagram_id: uuid.UUID, lock: bool) -> Any:
    return state_machines.get_state_machine(db, Viewer.of_user(user, project), project.id, diagram_id, lock=lock)


def _read_block(db: Session, project: Project, user: User, diagram: Any) -> Document:
    return block_document(BlockState(db, project, user, diagram))


def _read_state(db: Session, project: Project, user: User, diagram: Any) -> Document:
    return state_document(StateTextState(db, project, user, diagram))


def _audit_applied(db: Session, target: _Target, diagram: Any, user: User, project: Project, counts: dict[str, int]) -> None:
    """Writes the diagram's audit event for an applied text: the counts of what changed, never the text."""
    if target.kind == BLOCK:
        diagrams._audit(db, diagram.id, "text_applied", user, project.id, counts=counts)
    else:
        state_machines._audit_machine(db, diagram.id, "text_applied", user, project.id, counts=counts)


BLOCK_TARGET = _Target(BLOCK, DIAGRAM_MANAGE_PERMISSION, _load_block, _read_block, plan_block, DIAGRAM_ARTEFACT_TYPE)
STATE_TARGET = _Target(STATE, STATE_MACHINE_MANAGE_PERMISSION, _load_state, _read_state, plan_state, STATE_MACHINE_ARTEFACT_TYPE)


def _parse(target: _Target, text: str) -> ParseResult:
    """Reads the text and adds the problem that it describes the other kind of diagram."""
    result = parse_text(text)
    if result.ok and result.document.kind != target.kind:
        article = "a block diagram" if target.kind == BLOCK else "a state machine diagram"
        result.issues.append(Issue(1, 1, f"This is {article}; the text starts with @diagram {target.kind}."))
    return result


def _refuse(issues: list[Issue]) -> HTTPException:
    """The 422 that lists a text's problems."""
    return HTTPException(422, detail={"message": "The text has problems.", "issues": [i.model_dump() for i in issues_out(issues)]})


def _missing_rights(db: Session, user: User, project: Project, plan: Plan) -> list[Issue]:
    """An error for each permission the plan needs and the person lacks."""
    words = {"architecture_element": "elements", "architecture_connection": "connections"}
    out = []
    for atom in sorted(plan.needs):
        if not can_manage(db, user, project, atom):
            what = next((w for k, w in words.items() if atom.startswith(k)), "records")
            out.append(Issue(0, 0, f"You do not have permission to create or change {what}."))
    return out


def preview_text(db: Session, project: Project, user: User, target: _Target, diagram_id: uuid.UUID, text: str) -> TextPreviewOut:
    """Checks a text against a diagram and lists what applying it would do. Nothing is written.

    Raises:
        HTTPException: 404 for a diagram the person cannot see, 403 without the diagram manage right.
    """
    require_architect(db, user, project, target.permission)
    diagram = as_http(lambda: target.load(db, project, user, diagram_id, False))
    parsed = _parse(target, text)
    issues = list(parsed.issues)
    changes = []
    plan = None
    if parsed.ok:
        plan, _state = as_http(lambda: target.plan(db, project, user, diagram, parsed.document))
        issues += plan.issues
        if plan.ok:
            issues += _missing_rights(db, user, project, plan)
            changes = plan.changes
    ok = not any(i.severity == "error" for i in issues)
    return TextPreviewOut(
        version=diagram.version, kind=target.kind, ok=ok, issues=issues_out(sorted(issues, key=lambda i: (i.line, i.column))),
        changes=changes if ok else [], counts=counts_of(changes) if ok else {},
        requires_confirmation=bool(plan and plan.ok and plan.requires_confirmation), text=write_document(parsed.document) if parsed.ok else text,
    )


def apply_text(db: Session, project: Project, user: User, target: _Target, diagram_id: uuid.UUID, payload: TextApplyIn) -> TextApplyOut:
    """Applies a text to a diagram in one transaction (the caller commits).

    Raises:
        HTTPException: 404 if the diagram is absent, 403 without the rights the changes need, 409 on a stale version or
            deletions that were not confirmed, 422 for a text with problems, or the status a record's own rule gives.
    """
    require_architect(db, user, project, target.permission)
    diagram = as_http(lambda: target.load(db, project, user, diagram_id, True))
    as_http(lambda: _check_version(diagram, payload.version))
    parsed = _parse(target, payload.text)
    if not parsed.ok:
        raise _refuse(parsed.issues)
    plan, _state = as_http(lambda: target.plan(db, project, user, diagram, parsed.document))
    if not plan.ok:
        raise _refuse(plan.issues)
    missing = _missing_rights(db, user, project, plan)
    if missing:
        raise HTTPException(403, missing[0].message)
    if plan.requires_confirmation and not payload.confirm_removals:
        raise HTTPException(409, "The text deletes records. Review the removals and confirm them to apply it.")
    changes = plan.changes
    try:
        for step in plan.ordered:
            run_step(step)
    except TextApplyError as error:
        db.rollback()
        where = f"Line {error.line}: " if error.line else ""
        raise HTTPException(error.status_code, detail=f"{where}{error}") from error
    counts = counts_of(changes)
    _audit_applied(db, target, diagram, user, project, counts)
    db.flush()
    db.refresh(diagram)
    return TextApplyOut(
        version=diagram.version, kind=target.kind, changes=changes, counts=counts,
        text=write_document(target.read(db, project, user, diagram)),
    )


def add_diagram_text_routes(router: APIRouter) -> None:
    """Adds the text routes of both diagram kinds to `router` (the project router)."""
    view_block = require_project_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, DIAGRAM_SUBCOMPONENT_KEY)
    view_state = require_project_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, STATE_MACHINE_SUBCOMPONENT_KEY)

    def register(base: str, target: _Target, view: Callable[..., User]) -> None:
        @router.get(f"{base}/{{diagram_id}}/text", response_model=TextFormatOut)
        def get_text(project_id: uuid.UUID, diagram_id: uuid.UUID, current_user: User = Depends(view), db: Session = Depends(get_db)):
            """The diagram as text in the diagram text format, with the `version` it was read at. A read is audited as an
            export."""
            project = project_or_404(db, project_id)
            diagram = as_http(lambda: target.load(db, project, current_user, diagram_id, False))
            text = write_document(target.read(db, project, current_user, diagram))
            audit_export(db, current_user, project, record_type=target.record_type, fmt="text", rows=1)
            return TextFormatOut(version=diagram.version, kind=target.kind, text=text)

        @router.post(f"{base}/{{diagram_id}}/text/preview", response_model=TextPreviewOut)
        def preview(
            project_id: uuid.UUID, diagram_id: uuid.UUID, payload: TextPreviewIn,
            current_user: User = Depends(view), db: Session = Depends(get_db),
        ):
            """Checks a text against the diagram and lists the problems found (by line and column) or every change it would
            make, deletions flagged. Nothing is written."""
            return preview_text(db, project_or_404(db, project_id), current_user, target, diagram_id, payload.text)

        @router.post(f"{base}/{{diagram_id}}/text/apply", response_model=TextApplyOut)
        def apply(
            project_id: uuid.UUID, diagram_id: uuid.UUID, payload: TextApplyIn,
            current_user: User = Depends(view), db: Session = Depends(get_db),
        ):
            """Applies a text in one transaction. The body quotes the diagram's `version` (409 if stale) and confirms any
            deletions. Every change goes through the record's own create, update or delete rules."""
            result = apply_text(db, project_or_404(db, project_id), current_user, target, diagram_id, payload)
            db.commit()
            return result

    register("/diagrams", BLOCK_TARGET, view_block)
    register("/state-machine-diagrams", STATE_TARGET, view_state)
