"""
Module: modules.workflow_capture.related

The records linked to a workflow and its steps that a reader may open.

Responsibilities:
- `linked_records`: the records linked to a workflow or one of its live steps that the reader may open, with a count for
  each type.

Design decisions:
- Reading only: nothing is linked or marked on a person's behalf.
- A record the reader may not open is left out, with no count, so nothing is disclosed about it. Each record is resolved
  the way the link graph resolves it: in the project, or an ancestor or descendant project the person can open, with its
  module on and the view permission of its type held there.
- Links belong to a project, so the read exists for a project's workflows only.

Dependencies: core `services.link_graph` (`ArtefactResolver`), `relationships`, `code_rules`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.registry import get_artefact_type_label
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.modules.workflow_capture.schemas import (
    RelatedRecordOut,
    RelatedRecordsOut,
    RelatedStepRef,
    RelatedTypeOut,
)
from app.services.link_graph import ArtefactResolver
from app.services.relationships import LinkRow, link_rows_by_record

Key = tuple[str, uuid.UUID]


@dataclass(frozen=True)
class _Ends:
    """A workflow's live steps and the links of the workflow and each step: `(record at the other end, link row, the step
    or `None` for the workflow, whether the workflow or step is the link's source)`."""

    steps: dict[uuid.UUID, WorkflowStep]
    rows: list[tuple[Key, LinkRow, WorkflowStep | None, bool]]


def _live_steps(db: Session, workflow: Workflow) -> dict[uuid.UUID, WorkflowStep]:
    return {
        s.id: s for s in db.scalars(
            select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id, WorkflowStep.removed_at.is_(None))
            .order_by(WorkflowStep.unique_code, WorkflowStep.id)
        )
    }


def _ends(db: Session, workflow: Workflow) -> _Ends:
    """The links of the workflow and of its live steps, each with the record at the other end."""
    steps = _live_steps(db, workflow)
    found: list[tuple[Key, LinkRow, WorkflowStep | None, bool]] = []
    whole = link_rows_by_record(db, WORKFLOW_ARTEFACT_TYPE, [workflow.id])[workflow.id]
    per_step = link_rows_by_record(db, STEP_ARTEFACT_TYPE, list(steps)) if steps else {}
    for own_type, own_id, entries, step in (
        [(WORKFLOW_ARTEFACT_TYPE, workflow.id, whole, None)]
        + [(STEP_ARTEFACT_TYPE, step_id, per_step[step_id], step) for step_id, step in steps.items()]
    ):
        for is_source, row in entries:
            other = (row.target_type, row.target_id) if is_source else (row.source_type, row.source_id)
            if other == (own_type, own_id) or (other[0] == STEP_ARTEFACT_TYPE and other[1] in steps) or (
                other == (WORKFLOW_ARTEFACT_TYPE, workflow.id)
            ):
                continue
            found.append((other, row, step, is_source))
    return _Ends(steps, found)


def _link_types(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, RequirementLinkTypeDefinition]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {
        t.id: t for t in db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.id.in_(wanted))
            .order_by(RequirementLinkTypeDefinition.id)
        )
    }


def _records(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, record_type: str | None,
) -> tuple[list[RelatedTypeOut], list[RelatedRecordOut]]:
    """The readable records linked to `workflow`, filtered to `record_type`, and how many of each type there are before the
    filter."""
    assert owner.project is not None
    ends = _ends(db, workflow)
    if not ends.rows:
        return [], []
    wanted: dict[str, set[uuid.UUID]] = {}
    homes: dict[Key, uuid.UUID] = {}
    for record, row, _, is_source in ends.rows:
        wanted.setdefault(record[0], set()).add(record[1])
        home = row.target_project_id if is_source else row.source_project_id
        if home is not None:
            homes[record] = home
    resolver = ArtefactResolver(db, owner.project, user.id, include_related=True)
    resolver.resolve(wanted, homes)
    link_types = _link_types(db, (row.link_type_id for _, row, _, _ in ends.rows))
    seen: set[tuple[Key, uuid.UUID | None, uuid.UUID | None]] = set()
    rows: list[RelatedRecordOut] = []
    counts: dict[str, int] = {}
    for record, row, step, is_source in ends.rows:
        summary = resolver.visible(record)
        if summary is None:
            continue
        key = (record, row.link_type_id, step.id if step is not None else None)
        if key in seen:
            continue
        seen.add(key)
        counts[record[0]] = counts.get(record[0], 0) + 1
        if record_type is not None and record[0] != record_type:
            continue
        link_type = link_types.get(row.link_type_id) if row.link_type_id is not None else None
        code = leading_code(summary.label) or ""
        title = summary.label[len(code):].strip() if code else summary.label
        rows.append(RelatedRecordOut(
            type=record[0], type_label=get_artefact_type_label(record[0]), id=summary.id, code=code, title=title,
            project_id=summary.project_id, organization_id=summary.organization_id if summary.project_id is None else None,
            from_project_code=resolver.project_code(summary.project_id) if summary.project_id != owner.project.id else None,
            link_label=("Related to" if link_type is None else link_type.reverse_name if is_source else link_type.forward_name),
            on_step=None if step is None else RelatedStepRef(id=step.id, unique_code=step.unique_code, name=step.name),
        ))
    rows.sort(key=lambda r: (r.code, r.title, r.type, str(r.id), r.on_step.unique_code if r.on_step else ""))
    types = sorted(
        (RelatedTypeOut(type=t, label=get_artefact_type_label(t), count=c) for t, c in counts.items()),
        key=lambda t: (t.label, t.type),
    )
    return types, rows


def linked_records(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, record_type: str | None = None,
) -> RelatedRecordsOut:
    """The records linked to `workflow` or its steps that `user` may open, with a count for each type.

    Raises:
        RuleError: 404 for a workflow of an organisation (links belong to projects).
    """
    if owner.project is None:
        raise RuleError("Workflow not found.", 404)
    types, rows = _records(db, user, owner, workflow, record_type)
    return RelatedRecordsOut(types=types, records=rows)
