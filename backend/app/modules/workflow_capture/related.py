"""
Module: modules.workflow_capture.related

The records linked to a workflow and its steps, for the related-records panel and the comparison, and the link a person
makes from the panel.

Responsibilities:
- `linked_records`: the records linked to a workflow or one of its live steps that the reader may open.
- `related_records`: those linked to a source workflow (by default the one the workflow replaces), each marked with where
  the workflow already addresses it.
- `addressed_by`: where a workflow already has an *Addresses* link to a record, for the panel and the comparison matrix.
- `link_addresses`: an *Addresses* link from a workflow or one of its steps to a Pain Point or Risk.

Design decisions:
- Reading only except `link_addresses`: nothing is linked or marked on a person's behalf. A link is made only on a click,
  through the same authoring service as any link (permission, visibility, link type rules, duplicate check, audit).
- A source the reader may not use is shown as a locked reference and lists nothing.
- A step that has been deleted has no row and counts as addressing nothing; deleting a step removes its links.
- A record the reader may not open is left out, with no count, so nothing is disclosed about it. Each record is resolved
  the way the link graph resolves it: in the project, or an ancestor or descendant project the person can open, with its
  module on and the view permission of its type held there.
- Links belong to a project, so the read exists for a project's workflows only.

Dependencies: `copying` (which sources may be used), `supersession` (the default source), `shapes`, core
`services.link_graph` (`ArtefactResolver`), `link_authoring`, `link_types`, `relationships`, `code_rules`.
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
from app.modules.workflow_capture import copying, shapes, supersession
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, SUPERSEDES_LINK_NAME, WORKFLOW_ARTEFACT_TYPE
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.modules.workflow_capture.schemas import (
    AddressedByOut,
    AddressesRequest,
    RelatedRecordOut,
    RelatedRecordsOut,
    RelatedStepRef,
    RelatedTypeOut,
    WorkflowRef,
)
from app.services.link_authoring import create_link_for_artefact
from app.services.link_graph import ArtefactResolver
from app.services.link_types import ensure_org_link_type, get_org_link_type
from app.services.relationships import LinkRow, link_rows_by_record

#: The forward name of the link type a workflow uses for what it addresses.
ADDRESSES = "Addresses"
#: The record types an *Addresses* link may point at.
ADDRESSABLE_TYPES = frozenset({"pain_point", "risk"})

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


def addressed_by(db: Session, owner: RecordOwner, workflow: Workflow) -> dict[Key, list[AddressedByOut]]:
    """Where the workflow has an Addresses link, by the record addressed: `(type, id)` to the workflow itself or the steps
    that carry the link (a deleted step carries none)."""
    addresses = get_org_link_type(db, owner.organization_id, ADDRESSES)
    if addresses is None:
        return {}
    ends = _ends(db, workflow)
    found: dict[Key, list[AddressedByOut]] = {}
    for record, row, step, is_source in ends.rows:
        if row.link_type_id != addresses.id or not is_source:
            continue
        by = (
            AddressedByOut(kind="workflow", id=workflow.id, unique_code=workflow.unique_code)
            if step is None else AddressedByOut(kind="step", id=step.id, unique_code=step.unique_code, name=step.name)
        )
        found.setdefault(record, []).append(by)
    return found


def _records(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, record_type: str | None,
    addressed: dict[Key, list[AddressedByOut]],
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
        link_type = link_types.get(row.link_type_id) if row.link_type_id is not None else None
        if record[0] == WORKFLOW_ARTEFACT_TYPE and link_type is not None and link_type.forward_name == SUPERSEDES_LINK_NAME:  # noqa: E501
            continue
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
        code = leading_code(summary.label) or ""
        title = summary.label[len(code):].strip() if code else summary.label
        rows.append(RelatedRecordOut(
            type=record[0], type_label=get_artefact_type_label(record[0]), id=summary.id, code=code, title=title,
            project_id=summary.project_id, organization_id=summary.organization_id if summary.project_id is None else None,
            from_project_code=resolver.project_code(summary.project_id) if summary.project_id != owner.project.id else None,
            link_label=("Related to" if link_type is None else link_type.reverse_name if is_source else link_type.forward_name),
            on_step=None if step is None else RelatedStepRef(id=step.id, unique_code=step.unique_code, name=step.name),
            addressed_by=addressed.get(record, []),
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
    types, rows = _records(db, user, owner, workflow, record_type, {})
    return RelatedRecordsOut(types=types, records=rows)


def related_records(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, source_id: uuid.UUID | None = None,
    record_type: str | None = None,
) -> RelatedRecordsOut:
    """The records linked to a source workflow and its steps that `user` may open, each marked with where `workflow`
    already addresses it.

    Args:
        workflow: The workflow the panel is for (the one that addresses).
        source_id: The workflow whose links are listed; omitted, the first workflow `workflow` replaces.
        record_type: Only this type of record; the type counts are of every type.

    Returns:
        The records; empty with no source when there is none to read. A source the reader may not use is returned as a
        locked reference with nothing listed.

    Raises:
        RuleError: 404 for a workflow of an organisation (links belong to projects).
    """
    if owner.project is None:
        raise RuleError("Workflow not found.", 404)
    if source_id is None:
        replaced = supersession.replaces_of(db, user, owner, workflow)
        source_id = replaced[0].id if replaced else None
    source = db.get(Workflow, source_id) if source_id is not None else None
    if source is None:
        return RelatedRecordsOut(source=None if source_id is None else WorkflowRef(id=source_id, locked=True))
    if not copying.may_copy_from(db, owner, user, source):
        return RelatedRecordsOut(source=WorkflowRef(id=source.id, locked=True))
    ref = shapes.workflow_refs(db, user, [source.id])[source.id]
    types, rows = _records(db, user, owner, source, record_type, addressed_by(db, owner, workflow))
    return RelatedRecordsOut(source=ref, types=types, records=rows)


def link_addresses(
    db: Session, owner: RecordOwner, user: User, workflow: Workflow, request: AddressesRequest,
) -> None:
    """Links the workflow, or one of its steps, to a Pain Point or Risk it addresses. The caller commits.

    Raises:
        RuleError: 400 for a record that is not a Pain Point or Risk, or a step that is not a live step of the workflow.
        HTTPException: 403, 404, 409 as the shared link authoring answers (permission, a record the person may not open, a
            link that exists).
    """
    if owner.project is None:
        raise RuleError("Workflow not found.", 404)
    if request.record_type not in ADDRESSABLE_TYPES:
        raise RuleError("A workflow addresses a Pain Point or a Risk.", 400)
    page: Key = (WORKFLOW_ARTEFACT_TYPE, workflow.id)
    if request.step_id is not None:
        if request.step_id not in _live_steps(db, workflow):
            raise RuleError("That step is not a step of this workflow.", 400)
        page = (STEP_ARTEFACT_TYPE, request.step_id)
    resolver = ArtefactResolver(db, owner.project, user.id, include_related=True)
    resolver.resolve({request.record_type: {request.record_id}})
    found = resolver.visible((request.record_type, request.record_id))
    if found is None:
        raise RuleError("Linked record not found.", 404)
    link_type = ensure_org_link_type(db, owner.organization_id, ADDRESSES)
    create_link_for_artefact(
        db, project=owner.project, user_id=user.id, artefact_type=page[0], artefact_id=page[1],
        link_type_id=link_type.id, outgoing=True, other_type=request.record_type, other_id=request.record_id,
        other_project_id=found.project_id if found.project_id not in (None, owner.project.id) else None,
    )
