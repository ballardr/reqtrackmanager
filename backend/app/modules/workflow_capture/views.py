"""
Module: modules.workflow_capture.views

What a reader is shown of a workflow: its state and content, and its kept versions.

Responsibilities:
- `workflow_detail`: the live content, or the version still served while an active workflow is being revised.
- `step_view`: one step, from the same content.
- `content_in_view`: the content a reader is shown, without what depends on the reader.
- `flow_check`: the problems of the same content.
- `version_rows` and `version_detail`: the kept copies.

Design decisions:
- While a revision is pending, whoever may author or approve the owner's workflows is shown the draft, and everyone
  else the version still served; a member of the owning project or organisation may ask for either. A project reading
  its organisation's workflow is shown only the version still served.
- The record's state, code, owner and tags are always the live ones: only content differs between the two views.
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
    adopt,
    approval,
    calls,
    publish,
    shapes,
    transitions,
    validation,
    versions,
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

View = Literal["draft", "active"]


def _owns(owner: RecordOwner, record: Workflow) -> bool:
    """Whether the record belongs to the project or organisation being asked."""
    if owner.project is not None:
        return record.project_id == owner.project.id
    return record.organization_id == owner.organization_id


def _served(db: Session, workflow: Workflow) -> WorkflowVersion | None:
    """The version still served while a revision is pending, or `None`."""
    return db.get(WorkflowVersion, workflow.active_version_id) if workflow.active_version_id else None


def _showing(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, served: WorkflowVersion, view: View | None,
) -> View:
    """Which content a reader is shown while `served` is still served."""
    if not _owns(owner, workflow):
        return "active"
    if view is not None:
        return view
    involved = may_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION) or approval.may_approve(db, user, owner)
    return "draft" if involved else "active"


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
    if served is not None and _showing(db, user, owner, workflow, served, view) != "active":
        served = None
    return (shapes.content_out(db, workflow) if served is None else versions.shape(workflow, served)), served


def workflow_detail(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> WorkflowDetailOut:
    """A workflow with everything it holds, as `user` sees it from `owner`.

    Args:
        view: Which content to show while a revision is pending; omitted, it follows what the user may do. Ignored for a
            record of another owner.
    """
    base = shapes.workflow_outs(db, user, [workflow])[0]
    own = _owns(owner, workflow)
    served = _served(db, workflow)
    approval_required = False
    return_needs_comment = False
    moves: list[str] = []
    guarded = changed = False
    if own:
        resolved = approval.resolve(db, owner)
        approval_required = resolved.required
        moves = transitions.permitted_moves(db, user, owner, workflow, resolved)
        if workflow.status == "in_review":
            return_needs_comment = transitions.submitter_of(db, workflow) != user.id
            guarded = transitions.review_guarded(db, owner)
            changed = guarded and bool(workflow.review_editor_ids)
    revision: RevisionOut | None = None
    shown: ContentOut | None = None
    changes: dict[str, object] = {}
    if served is not None:
        showing: View = "active"
        if own:
            showing = _showing(db, user, owner, workflow, served, view)
            revision = RevisionOut(active_version_no=served.version_no, showing=showing)
        if showing == "active":
            content = served.content
            shown = versions.shape(workflow, served)
            changes = {
                key: content[key] for key in (
                    "title", "purpose", "description", "perspective", "default_failure_description",
                    "default_failure_step_id",
                )
            }
            changes["lane_label"] = content.get("lane_label", LaneLabel.NAME.value)
            changes["line_names"] = content.get("line_names", LineNames.HEADER.value)
            changes["connection_routing"] = content.get("connection_routing", ConnectionRouting.MERGE.value)
            changes["boundary_symbol"] = content.get("boundary_symbol", BoundarySymbol.CROSS.value)
            changes["boundary_position"] = content.get("boundary_position", BoundaryPosition.ON_EDGE.value)
            changes["derived_from"] = _source_of(db, user, content["derived_from_workflow_id"])
            changes["hidden_views"] = content.get("hidden_views", [])
            changes["step_count"] = len(shown.steps)
        if not own:
            changes["status"] = "active"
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
    return WorkflowDetailOut(
        proposals=shapes.proposals_of(db, user, workflow),
        can_adopt=own and adopt.may_adopt(db, user, owner, workflow, approval.resolve(db, owner)),
        published_from=shapes.workflow_refs(db, user, [published_from]).get(published_from) if published_from else None,
        published_copies=copies,
        **{**base.model_dump(), **changes},
        content=for_reader(db, user, owner, shapes.content_out(db, workflow) if shown is None else shown),
        approval_required=approval_required, allowed_next_statuses=moves, return_needs_comment=return_needs_comment,
        revision=revision, review_guarded=guarded, changed_since_submission=changed,
    )


def flow_check(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> FlowCheckOut:
    """The flow check of the content `workflow_detail` shows the same reader, with the content rule of the workflow's own
    owner."""
    served = _served(db, workflow)
    if served is not None and _showing(db, user, owner, workflow, served, view) == "active":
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


def _source_of(db: Session, user: User, source_id: str | None) -> WorkflowRef | None:
    """The reference to the source a kept copy names, or `None`."""
    source = db.get(Workflow, uuid.UUID(source_id)) if source_id else None
    if source is None:
        return None
    return shapes.source_refs(db, user, [Workflow(derived_from_workflow_id=source.id)]).get(source.id)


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
            is_active=v.id == workflow.active_version_id,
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
        description=content["description"], perspective=content["perspective"],
        default_failure_description=content["default_failure_description"],
        default_failure_step_id=content["default_failure_step_id"], content=shown,
    )
