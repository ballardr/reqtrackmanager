"""
Module: modules.workflow_capture.views

What a reader is shown of a workflow: its state and content, and its kept versions.

Responsibilities:
- `workflow_detail`: the live content, or the version still served while an approved workflow is being revised.
- `step_view`: one step, from the same content.
- `content_in_view`: the content a reader is shown, without what depends on the reader.
- `flow_check`: the problems of the same content.
- `version_rows` and `version_detail`: the kept copies.

Design decisions:
- While a revision is pending, whoever may author or approve the owner's workflows is shown the draft, and everyone
  else the version still served; a member of the owning project or organisation may ask for either. A project reading
  its organisation's workflow is shown only the version still served.
- A reader who owns the workflow may instead ask for any kept version (`version_id`); the answer names it (`shown_version`)
  so the screen can say it is read-only. Another owner's reader is never shown a kept version.
- The record's state, code, owner and tags are always the live ones: only content differs between the views.
- Lists, search and link labels read the live rows.

Dependencies: `actors`, `calls`, `publish`, `records`, `versions`, `transitions`, `approval`, `validation`; core `services.principals`.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.principal import PrincipalType
from app.models.user import User
from app.modules.workflow_capture import (
    actors,
    approval,
    calls,
    publish,
    settings,
    shapes,
    supersession,
    transitions,
    validation,
    versions,
    workflow_types,
)
from app.modules.workflow_capture._shared import (
    RecordOwner,
    may_author,
    organization_owner,
    organization_workflows_enabled,
)
from app.modules.workflow_capture.constants import WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import BoundaryPosition, BoundarySymbol, ConnectionRouting, LaneLabel, LineNames
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow, WorkflowStep, WorkflowVersion
from app.modules.workflow_capture.schemas import (
    CallRef,
    ContentOut,
    FlowCheckOut,
    FlowProblemOut,
    RevisionOut,
    StepOut,
    VersionDetailOut,
    VersionOut,
    WorkflowDetailOut,
    WorkflowRef,
)
from app.services.principals import principal_labels

View = Literal["draft", "approved"]


def _owns(owner: RecordOwner, record: Workflow) -> bool:
    """Whether the record belongs to the project or organisation being asked."""
    if owner.project is not None:
        return record.project_id == owner.project.id
    return record.organization_id == owner.organization_id


def _served(db: Session, workflow: Workflow) -> WorkflowVersion | None:
    """The version still served while a revision is pending, or `None`."""
    return db.get(WorkflowVersion, workflow.approved_version_id) if workflow.approved_version_id else None


def _showing(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, served: WorkflowVersion, view: View | None,
) -> View:
    """Which content a reader is shown while `served` is still served."""
    if not _owns(owner, workflow):
        return "approved"
    if view is not None:
        return view
    involved = may_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION) or approval.may_approve(db, user, owner, workflow)
    return "draft" if involved else "approved"


def for_reader(db: Session, user: User, owner: RecordOwner, content: ContentOut) -> ContentOut:
    """Fills in, for `user`, what each step calls, what calls the workflow and the actor of each lane, in place."""
    actors.fill(db, user, owner, [content])
    fill_calls(db, user, owner, content.steps)
    callers = calls.used_by(db, [content.workflow_id])
    if callers:
        content.used_by = calls.caller_outs(db, user, owner, callers)
    return content


def fill_calls(db: Session, user: User, owner: RecordOwner, steps: list[StepOut]) -> list[StepOut]:
    """Fills in, for `user`, what each step calls, in place."""
    found = calls.refs(db, user, owner, [s.call_target_id for s in steps if s.call_target_id])
    for step in steps:
        if step.call_target_id is not None:
            # A workflow that no longer exists, named by a kept version, reads like one that cannot be opened.
            step.call = found.get(step.call_target_id, CallRef(locked=True))
    return steps


def content_in_view(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> tuple[ContentOut, WorkflowVersion | None]:
    """The content `workflow_detail` shows the same reader, without what depends on the reader (actors, calls), and the
    version it came from (`None` for the live content)."""
    served = _served(db, workflow)
    if served is not None and _showing(db, user, owner, workflow, served, view) != "approved":
        served = None
    return (shapes.content_out(db, workflow) if served is None else versions.shape(workflow, served)), served


def _kept_version(db: Session, owner: RecordOwner, workflow: Workflow, version_id: uuid.UUID) -> WorkflowVersion:
    """One kept version of a workflow the owner owns.

    Raises:
        RuleError: 404 for a version the workflow does not have, or a workflow of another owner (only the owner reads its
            versions; another owner's reader is shown the served version).
    """
    version = db.scalar(select(WorkflowVersion).where(
        WorkflowVersion.id == version_id, WorkflowVersion.workflow_id == workflow.id,
    ))
    if version is None or not _owns(owner, workflow):
        raise RuleError("Version not found.", 404)
    return version


def content_of_version(db: Session, owner: RecordOwner, workflow: Workflow, version_id: uuid.UUID) -> ContentOut:
    """The content of one kept version, without what depends on the reader (actors, calls).

    Raises:
        RuleError: 404 as `_kept_version`.
    """
    return versions.shape(workflow, _kept_version(db, owner, workflow, version_id))


def workflow_detail(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
    version_id: uuid.UUID | None = None,
) -> WorkflowDetailOut:
    """A workflow with everything it holds, as `user` sees it from `owner`.

    Args:
        view: Which content to show while a revision is pending; omitted, it follows what the user may do. Ignored for a
            record of another owner.
        version_id: A kept version to show instead; it wins over `view`.

    Raises:
        RuleError: 404 for a version the workflow does not have, or one of another owner's workflow.
    """
    base = shapes.workflow_outs(db, user, [workflow])[0]
    base.workflow_type_definition = workflow_types.definition_of(db, workflow)
    own = _owns(owner, workflow)
    served = _served(db, workflow)
    chosen = _kept_version(db, owner, workflow, version_id) if version_id is not None else None
    return_needs_comment = False
    review_step = True
    moves: list[str] = []
    guarded = changed = False
    if own:
        moves, review_step = transitions.offered_path(db, user, owner, workflow)
        if workflow.status == "under_review":
            return_needs_comment = transitions.submitter_of(db, workflow) != user.id
            guarded = transitions.review_guarded(db, owner)
            changed = guarded and bool(workflow.review_editor_ids)
    revision: RevisionOut | None = None
    shown: ContentOut | None = None
    shown_version: WorkflowVersion | None = None
    changes: dict[str, object] = {}
    if served is not None and own:
        revision = RevisionOut(approved_version_no=served.version_no)
    if chosen is not None:
        shown_version = chosen
    elif served is not None and (not own or _showing(db, user, owner, workflow, served, view) == "approved"):
        shown_version = served
    if shown_version is not None:
        content = shown_version.content
        shown = versions.shape(workflow, shown_version)
        changes = {
            key: content[key] for key in (
                "title", "purpose", "description", "default_failure_description", "default_failure_step_id",
            )
        }
        changes["lane_label"] = content.get("lane_label", LaneLabel.NAME.value)
        changes["line_names"] = content.get("line_names", LineNames.HEADER.value)
        changes["connection_routing"] = content.get("connection_routing", ConnectionRouting.MERGE.value)
        changes["boundary_symbol"] = content.get("boundary_symbol", BoundarySymbol.CROSS.value)
        changes["boundary_position"] = content.get("boundary_position", BoundaryPosition.ON_EDGE.value)
        changes["hidden_views"] = content.get("hidden_views", [])
        changes["step_count"] = len(shown.steps)
        shown_type, shown_definition = workflow_types.value_of_content(db, content)
        changes["workflow_type_id"], changes["workflow_type_name"], changes["workflow_type_definition"] = (
            shown_type.id, shown_type.name, shown_definition,
        )
    if not own and served is not None:
        changes["status"] = "approved"
        changes["has_pending_revision"] = False
    published_from = workflow.published_from_workflow_id
    copies: list[WorkflowRef] = []
    if own and owner.project is not None:
        found = publish.copies_of(db, workflow)
        # The organisation's switch is read only for a workflow that has a copy.
        if found and organization_workflows_enabled(db, owner.organization_id):
            copies = [
                WorkflowRef(id=c.id, unique_code=c.unique_code, title=c.title, organization_id=c.organization_id)
                for c in found
            ]
    replaces = replaced_by = []
    if own and owner.project is not None:
        replaces = supersession.replaces_of(db, user, owner, workflow)
        replaced_by = supersession.replaced_by_of(db, user, owner, workflow)
    return WorkflowDetailOut(
        published_from=shapes.workflow_refs(db, user, [published_from]).get(published_from) if published_from else None,
        published_copies=copies, replaces=replaces, replaced_by=replaced_by,
        **{**base.model_dump(), **changes},
        content=for_reader(db, user, owner, shapes.content_out(db, workflow) if shown is None else shown),
        review_step=review_step, allowed_next_statuses=moves, return_needs_comment=return_needs_comment,
        common_step_types=settings.common_step_types(db, owner), revision=revision, review_guarded=guarded,
        changed_since_submission=changed,
        shown_version=_rows(db, user, workflow, [shown_version])[0] if shown_version is not None and own else None,
    )


def flow_check(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
    version_id: uuid.UUID | None = None,
) -> FlowCheckOut:
    """The flow check of the content `workflow_detail` shows the same reader, with the content rule of the workflow's own
    owner.

    Raises:
        RuleError: 404 for a version the workflow does not have, or one of another owner's workflow.
    """
    served = _served(db, workflow)
    if version_id is not None:
        content = _kept_version(db, owner, workflow, version_id).content
    elif served is not None and _showing(db, user, owner, workflow, served, view) == "approved":
        content = served.content
    else:
        content = versions.content_of(db, workflow)
    holder = owner
    if not _owns(owner, workflow):
        assert owner.project is not None
        holder = organization_owner(db, owner.organization_id)
    problems = validation.problems_of(db, holder, workflow.id, content)
    errors = sum(1 for p in problems if p.severity == "error")
    return FlowCheckOut(
        error_count=errors, warning_count=len(problems) - errors,
        problems=[FlowProblemOut(**asdict(p)) for p in problems],
    )


def step_view(db: Session, user: User, owner: RecordOwner, step: WorkflowStep) -> StepOut:
    """One step as seen from `owner`: from the version still served when another owner's workflow is being revised.

    Raises:
        RuleError: 404 for a step another owner's served version does not hold.
    """
    workflow = db.get(Workflow, step.workflow_id)
    assert workflow is not None
    served = None if _owns(owner, workflow) else _served(db, workflow)
    if served is None:
        return fill_calls(db, user, owner, shapes.step_outs(db, [step]))[0]
    for found in versions.shape(workflow, served).steps:
        if found.id == step.id:
            return fill_calls(db, user, owner, [found])[0]
    raise RuleError("Step not found.", 404)


def _rows(db: Session, user: User, workflow: Workflow, kept: list[WorkflowVersion]) -> list[VersionOut]:
    sources = shapes.workflow_refs(db, user, [v.source_workflow_id for v in kept if v.source_workflow_id])
    people = principal_labels(db, [(PrincipalType.USER.value, v.created_by) for v in kept])
    return [
        VersionOut(
            id=v.id, version_no=v.version_no, event=v.event, comment=v.comment,
            created_by=people[(PrincipalType.USER.value, v.created_by)], created_at=v.created_at,
            is_served=v.id == workflow.approved_version_id,
            source=sources.get(v.source_workflow_id) if v.source_workflow_id else None,
            source_version_no=v.source_version_no,
        )
        for v in kept
    ]


def version_rows(db: Session, user: User, workflow: Workflow) -> list[VersionOut]:
    """A workflow's kept copies, newest first, in a fixed number of statements."""
    return _rows(db, user, workflow, versions.list_of(db, workflow.id))


def version_detail(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, version_id: uuid.UUID,
) -> VersionDetailOut:
    """One kept copy with its content.

    Raises:
        RuleError: 404 if the workflow has no such version.
    """
    version = db.scalar(select(WorkflowVersion).where(
        WorkflowVersion.id == version_id, WorkflowVersion.workflow_id == workflow.id,
    ))
    if version is None:
        raise RuleError("Version not found.", 404)
    content = version.content
    shown = versions.shape(workflow, version)
    actors.fill(db, user, owner, [shown])
    fill_calls(db, user, owner, shown.steps)
    return VersionDetailOut(
        **_rows(db, user, workflow, [version])[0].model_dump(), title=content["title"], purpose=content["purpose"],
        description=content["description"],
        default_failure_description=content["default_failure_description"],
        default_failure_step_id=content["default_failure_step_id"], content=shown,
    )
