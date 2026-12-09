"""
Module: modules.workflow_capture.views

What a reader is shown of a workflow: its state and content, and its kept versions.

Responsibilities:
- `workflow_detail`: the live content, or the version still served while an active workflow is being revised.
- `step_view`: one step, from the same content.
- `drawing_view`: one BPMN diagram with its document, from the same content.
- `blueprint_view`: one service blueprint, from the same content.
- `diagram_view`: one diagram of any kind, from the same content; `diagrams_in_view`: all of them.
- `flow_check`: the problems of the same content.
- `version_rows` and `version_detail`: the kept copies.

Design decisions:
- While a revision is pending, whoever may author or approve the owner's workflows is shown the draft, and everyone
  else the version still served; a member of the owning project or organisation may ask for either. A project reading
  its organisation's workflow is shown only the version still served.
- The record's state, code, owner and tags are always the live ones: only content differs between the two views.
- Lists, search and link labels read the live rows.

Dependencies: `actors`, `calls`, `publish`, `records`, `versions`, `transitions`, `approval`, `validation`, `bpmn_write`; core `services.principals`.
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
    bpmn_write,
    calls,
    publish,
    records,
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
from app.modules.workflow_capture.enums import DiagramKind, LaneLabel
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowStep, WorkflowVersion
from app.modules.workflow_capture.schemas import (
    CallRef,
    DiagramOut,
    DrawingOut,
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


def for_reader(db: Session, user: User, owner: RecordOwner, diagrams: list[DiagramOut]) -> list[DiagramOut]:
    """Fills in, for `user`, what each step calls, what calls each diagram and the actor of each lane, in place."""
    actors.fill(db, user, owner, diagrams)
    steps = [step for diagram in diagrams for step in diagram.steps]
    fill_calls(db, user, owner, steps)
    callers = calls.used_by(db, [diagram.id for diagram in diagrams])
    for diagram in diagrams:
        own = [c for c in callers if c.target_diagram_id == diagram.id]
        if own:
            diagram.used_by = calls.caller_outs(db, user, owner, own)
    return diagrams


def fill_calls(db: Session, user: User, owner: RecordOwner, steps: list[StepOut]) -> list[StepOut]:
    """Fills in, for `user`, what each step calls, in place."""
    found = calls.refs(db, user, owner, [s.call_target_id for s in steps if s.call_target_id])
    for step in steps:
        if step.call_target_id is not None:
            # A diagram that no longer exists, named by a kept version, reads like one that cannot be opened.
            step.call = found.get(step.call_target_id, CallRef(locked=True))
    return steps


def diagrams_in_view(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> tuple[list[DiagramOut], WorkflowVersion | None]:
    """The diagrams of the content `workflow_detail` shows the same reader, without what depends on the reader (actors,
    calls), and the version they came from (`None` for the live content)."""
    served = _served(db, workflow)
    if served is not None and _showing(db, user, owner, workflow, served, view) != "active":
        served = None
    return (records.diagram_outs(db, workflow) if served is None else versions.shape(workflow, served)), served


def diagram_view(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, diagram_id: uuid.UUID, view: View | None = None,
) -> tuple[DiagramOut, WorkflowVersion | None]:
    """One diagram from the content `workflow_detail` shows the same reader, and the version it came from (`None` for
    the live content).

    Raises:
        RuleError: 404 for a diagram that content does not hold.
    """
    diagrams, served = diagrams_in_view(db, user, owner, workflow, view)
    found = next((d for d in diagrams if d.id == diagram_id), None)
    if found is None:
        raise RuleError("Diagram not found.", 404)
    for_reader(db, user, owner, [found])
    return found, served


def blueprint_view(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, diagram_id: uuid.UUID, view: View | None = None,
) -> DiagramOut:
    """One service blueprint, as `diagram_view` gives it.

    Raises:
        RuleError: 404 for a diagram that content does not hold; 400 for a diagram of another kind.
    """
    found, _ = diagram_view(db, user, owner, workflow, diagram_id, view)
    if found.kind != DiagramKind.SERVICE_BLUEPRINT.value:
        raise RuleError("Only a service blueprint has a grid.", 400)
    return found


def drawing_view(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, diagram_id: uuid.UUID, view: View | None = None,
) -> DrawingOut:
    """One BPMN diagram with its document, from the content `workflow_detail` shows the same reader.

    Raises:
        RuleError: 404 for a diagram that content does not hold; 400 for a diagram of another kind.
    """
    shaped, served = diagram_view(db, user, owner, workflow, diagram_id, view)
    if shaped.kind != DiagramKind.BPMN.value:
        raise RuleError("Only a BPMN diagram has a drawing.", 400)
    if served is not None:
        document = next(
            (d["diagram_xml"] for d in served.content["diagrams"] if d["id"] == str(diagram_id)), None,
        )
    else:
        document = db.scalar(
            select(WorkflowDiagram.diagram_xml)
            .where(WorkflowDiagram.id == diagram_id, WorkflowDiagram.workflow_id == workflow.id)
        )
    return DrawingOut(diagram=shaped, xml=document or bpmn_write.empty_document())


def workflow_detail(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> WorkflowDetailOut:
    """A workflow with everything it holds, as `user` sees it from `owner`.

    Args:
        view: Which content to show while a revision is pending; omitted, it follows what the user may do. Ignored for a
            record of another owner.
    """
    base = records.workflow_outs(db, user, [workflow])[0]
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
    diagrams: list[DiagramOut] | None = None
    changes: dict[str, object] = {}
    if served is not None:
        showing: View = "active"
        if own:
            showing = _showing(db, user, owner, workflow, served, view)
            revision = RevisionOut(active_version_no=served.version_no, showing=showing)
        if showing == "active":
            content = served.content
            diagrams = versions.shape(workflow, served)
            changes = {
                key: content[key] for key in (
                    "title", "purpose", "description", "perspective", "default_failure_description",
                    "default_failure_step_id",
                )
            }
            changes["lane_label"] = content.get("lane_label", LaneLabel.NAME.value)
            changes["derived_from"] = _source_of(db, user, content["derived_from_workflow_id"])
            changes["diagram_count"] = len(diagrams)
            changes["step_count"] = sum(len(d.steps) for d in diagrams)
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
        proposals=records.proposals_of(db, user, workflow),
        can_adopt=own and adopt.may_adopt(db, user, owner, workflow, approval.resolve(db, owner)),
        published_from=records.workflow_refs(db, user, [published_from]).get(published_from) if published_from else None,
        published_copies=copies,
        **{**base.model_dump(), **changes},
        diagrams=for_reader(db, user, owner, records.diagram_outs(db, workflow) if diagrams is None else diagrams),
        approval_required=approval_required, allowed_next_statuses=moves, return_needs_comment=return_needs_comment,
        revision=revision, review_guarded=guarded, changed_since_submission=changed,
    )


def flow_check(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: View | None = None,
) -> FlowCheckOut:
    """The flow check of the content `workflow_detail` shows the same reader, with the diagram rule of the workflow's own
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
    return records.source_refs(db, user, [Workflow(derived_from_workflow_id=source.id)]).get(source.id)


def step_view(db: Session, user: User, owner: RecordOwner, step: WorkflowStep) -> StepOut:
    """One step as seen from `owner`: from the version still served when another owner's workflow is being revised.

    Raises:
        RuleError: 404 for a step another owner's served version does not hold.
    """
    workflow = db.scalar(
        select(Workflow).join(WorkflowDiagram, WorkflowDiagram.workflow_id == Workflow.id)
        .where(WorkflowDiagram.id == step.diagram_id)
    )
    assert workflow is not None
    served = None if _owns(owner, workflow) else _served(db, workflow)
    if served is None:
        return fill_calls(db, user, owner, records.step_outs(db, [step]))[0]
    for diagram in versions.shape(workflow, served):
        for found in diagram.steps:
            if found.id == step.id:
                return fill_calls(db, user, owner, [found])[0]
    raise RuleError("Step not found.", 404)


def _rows(db: Session, user: User, workflow: Workflow, kept: list[WorkflowVersion]) -> list[VersionOut]:
    sources = records.workflow_refs(db, user, [v.source_workflow_id for v in kept if v.source_workflow_id])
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
    diagrams = versions.shape(workflow, version)
    actors.fill(db, user, owner, diagrams)
    fill_calls(db, user, owner, [step for diagram in diagrams for step in diagram.steps])
    return VersionDetailOut(
        **_rows(db, user, workflow, [version])[0].model_dump(), title=content["title"], purpose=content["purpose"],
        description=content["description"], perspective=content["perspective"],
        default_failure_description=content["default_failure_description"],
        default_failure_step_id=content["default_failure_step_id"], diagrams=diagrams,
    )
