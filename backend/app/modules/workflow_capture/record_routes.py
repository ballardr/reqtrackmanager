"""
Module: modules.workflow_capture.record_routes

The record endpoints, registered on both routers: `add_record_routes` adds the ones whose behaviour is the same for a
project's and the organisation's workflows, given how the router finds the owner; the two lists differ (a project list
can be widened to related projects and filtered by tags and places) and are added separately.

Responsibilities:
- Declare the routes and translate `errors.RuleError` to its HTTP status.
- Apply the list filters (`filter_workflows`, `filter_steps`) the lists and the record-table export share, so a file
  holds exactly what the page shows.

RBAC: reading needs membership and the sub-component (`require_project_subcomponent_enabled` or
`require_org_subcomponent_enabled`); every change also needs `_shared.require_author`. A project reads its
organisation's workflows but every write finds its record through the owner in the URL, so they are read-only there, and
so are its versions. A move between states has its own rules (`transitions`); restoring and discarding need both manage
permissions (`restore`). Publishing to the organisation, from a project only, has its own rules (`publish`).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import TypeVar

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.models.file import FileAsset
from app.models.user import User
from app.modules.workflow_capture import (
    actors,
    approval,
    calls,
    copying,
    publish,
    records,
    related,
    restore,
    shapes,
    supersession,
    transitions,
    views,
    workflow_types,
)
from app.modules.workflow_capture._shared import (
    RecordOwner,
    may_author,
    organization_owner,
    project_owner,
    require_author,
)
from app.modules.workflow_capture.attachments import WORKFLOW_ATTACHMENTS
from app.modules.workflow_capture.constants import (
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    STEP_ARTEFACT_TYPE,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_MANAGE_PERMISSION,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import PublishSource, StepType, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, StepsInUse, WorkflowCalled, WorkflowInvalid
from app.modules.workflow_capture.models import Workflow, WorkflowLane, WorkflowStep
from app.modules.workflow_capture.schemas import (
    AddressesRequest,
    AreaCreate,
    AreaOut,
    AreaUpdate,
    CallTarget,
    CapabilitiesOut,
    CopyRequest,
    DiscardRevisionRequest,
    FlowCheckOut,
    FlowCreate,
    FlowOut,
    FlowUpdate,
    LaneActorOptionsOut,
    LaneActorUpdate,
    LaneCreate,
    LaneOut,
    LaneUpdate,
    OutlineOut,
    PlacesUpdate,
    PublishPreviewOut,
    PublishRequest,
    RelatedRecordsOut,
    RestoreRequest,
    StageCreate,
    StageOut,
    StageUpdate,
    StartRevisionRequest,
    StepCreate,
    StepMove,
    StepOut,
    StepUpdate,
    SupersedeRequest,
    TransitionRequest,
    VersionDetailOut,
    VersionOut,
    VersionSave,
    ViewsUpdate,
    WorkflowCreate,
    WorkflowDetailOut,
    WorkflowOut,
    WorkflowRef,
    WorkflowUpdate,
)
from app.schemas.file import FileAssetOut
from app.services import module_attachments
from app.services.lookups import project_or_404
from app.services.project_scope import ProjectScope
from app.services.rbac import require_org_subcomponent_enabled, require_project_subcomponent_enabled
from app.services.tags import TagFilter

_T = TypeVar("_T")


@dataclass(frozen=True)
class Context:
    """Who is asking, about whose records."""

    owner: RecordOwner
    user: User


def project_context(
    project_id: uuid.UUID,
    current_user: User = Depends(require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)),
    db: Session = Depends(get_db),
) -> Context:
    """The caller and the project in the URL, behind the project's gate."""
    return Context(project_owner(db, project_id), current_user)


def organization_context(
    organization_id: uuid.UUID,
    current_user: User = Depends(
        require_org_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY)
    ),
    db: Session = Depends(get_db),
) -> Context:
    """The caller and the organisation in the URL, behind the organisation's gate."""
    return Context(organization_owner(db, organization_id), current_user)


def as_http(call: Callable[[], _T]) -> _T:
    """Runs `call`, answering an `errors.RuleError` with the HTTP status it carries. A refusal because steps have links or
    comments also names them, so a page can ask what to do with them; one because the flow check found errors lists what
    it found; and one because a workflow is called says what calls it."""
    try:
        return call()
    except StepsInUse as exc:
        in_use = {"code": "steps_in_use", "message": str(exc), "steps": [code for _, code in exc.steps]}
        raise HTTPException(exc.status_code, in_use) from exc
    except WorkflowCalled as exc:
        called = {"code": "workflow_called", "message": str(exc), **exc.used_by.model_dump(mode="json")}
        raise HTTPException(exc.status_code, called) from exc
    except WorkflowInvalid as exc:
        found = [asdict(problem) for problem in exc.problems]
        invalid = {"code": "workflow_invalid", "message": str(exc), "problems": found}
        raise HTTPException(exc.status_code, invalid) from exc
    except RuleError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def _matches(text: str | None, *haystack: str) -> bool:
    """Whether `text` (ignoring case) occurs in any of `haystack`; a blank `text` matches everything."""
    if not text or not text.strip():
        return True
    wanted = text.strip().lower()
    return any(wanted in value.lower() for value in haystack)


def filter_workflows(
    rows: list[Workflow], *, status_: str | None = None, include_archived: bool = False, search: str | None = None,
) -> list[Workflow]:
    """The workflows the list's filters keep. A status filter reads the status readers see (`Workflow.served_status`), so
    an approved workflow with a pending revision is found under Approved, not Draft. Archived and withdrawn ones are left
    out unless asked for, by `include_archived` or by filtering on the Withdrawn or Abandoned status."""
    ended = (WorkflowStatus.WITHDRAWN.value, WorkflowStatus.ABANDONED.value)
    return [
        w for w in rows
        if (status_ is None or w.served_status == status_)
        and (include_archived or status_ in ended or w.in_use)
        and _matches(search, w.unique_code, w.title, w.purpose, w.description)
    ]


def filter_steps(rows: list[WorkflowStep], *, step_type: str | None = None, search: str | None = None) -> list[WorkflowStep]:
    """The steps the list's filters keep."""
    return [
        s for s in rows
        if (step_type is None or s.step_type == step_type) and _matches(search, s.unique_code, s.name, s.description)
    ]


def add_publish_routes(router: APIRouter) -> None:
    """Adds publishing a project's workflow to the organisation."""

    @router.get("/workflows/{workflow_id}/publish", response_model=PublishPreviewOut)
    def preview_publish(
        workflow_id: uuid.UUID, source: PublishSource | None = Query(default=None),
        ctx: Context = Depends(project_context), db: Session = Depends(get_db),
    ):
        """What publishing the workflow would copy, replace and need a choice for. Writes nothing."""
        found = as_http(lambda: publish.preview(db, ctx.owner, ctx.user, workflow_id, source))
        return found

    @router.post("/workflows/{workflow_id}/publish", response_model=WorkflowRef)
    def publish_workflow(
        workflow_id: uuid.UUID, payload: PublishRequest, ctx: Context = Depends(project_context),
        db: Session = Depends(get_db),
    ):
        """Publishes the workflow to the organisation and names the organisation workflow."""
        target = as_http(lambda: publish.publish(db, ctx.owner, ctx.user, workflow_id, payload))
        published = WorkflowRef(
            id=target.id, unique_code=target.unique_code, title=target.title, organization_id=target.organization_id,
        )
        db.commit()
        return published


def add_project_link_routes(router: APIRouter) -> None:
    """Adds what depends on links, for a project's router (links belong to projects): the records linked to a workflow,
    the related-records panel and what it links, and what a workflow replaces."""

    @router.get("/workflows/{workflow_id}/linked-records", response_model=RelatedRecordsOut)
    def get_linked_records(
        workflow_id: uuid.UUID, record_type: str | None = Query(default=None, max_length=40),
        ctx: Context = Depends(project_context), db: Session = Depends(get_db),
    ):
        """The records linked to the workflow or its steps that the caller may open."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: related.linked_records(db, ctx.user, ctx.owner, workflow, record_type))

    @router.get("/workflows/{workflow_id}/related-records", response_model=RelatedRecordsOut)
    def get_related_records(
        workflow_id: uuid.UUID, source_workflow_id: uuid.UUID | None = None,
        record_type: str | None = Query(default=None, max_length=40),
        ctx: Context = Depends(project_context), db: Session = Depends(get_db),
    ):
        """The records linked to a source workflow and its steps that the caller may open, each marked with where this
        workflow already addresses it. The source is `source_workflow_id`, else the first workflow this one replaces."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: related.related_records(db, ctx.user, ctx.owner, workflow, source_workflow_id, record_type))

    @router.post("/workflows/{workflow_id}/addresses", status_code=status.HTTP_204_NO_CONTENT)
    def link_addresses(
        workflow_id: uuid.UUID, payload: AddressesRequest, ctx: Context = Depends(project_context),
        db: Session = Depends(get_db),
    ):
        """Links the workflow, or one of its steps, to a Pain Point or Risk it addresses."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        as_http(lambda: related.link_addresses(db, ctx.owner, ctx.user, workflow, payload))
        db.commit()

    @router.post("/workflows/{workflow_id}/supersede", response_model=WorkflowDetailOut)
    def supersede_workflow(
        workflow_id: uuid.UUID, payload: SupersedeRequest, ctx: Context = Depends(project_context),
        db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
    ):
        """Records that this workflow replaces another workflow of the project. When this workflow is already Approved the
        replaced one is archived at once (`archive_outcomes` says what happened); otherwise when this one is approved."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        replaced = as_http(lambda: records.read_workflow(db, ctx.owner, payload.replaced_workflow_id))
        outcomes = as_http(lambda: supersession.supersede(
            db, ctx.owner, ctx.user, workflow, replaced, via="mcp" if channel == "mcp" else None,
        ))
        db.commit()
        found = views.workflow_detail(db, ctx.user, ctx.owner, as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id)))
        found.archive_outcomes = supersession.outcomes_out(db, ctx.user, outcomes)
        return found

    @router.delete("/workflows/{workflow_id}/supersede/{replaced_workflow_id}", response_model=WorkflowDetailOut)
    def remove_supersession(
        workflow_id: uuid.UUID, replaced_workflow_id: uuid.UUID, ctx: Context = Depends(project_context),
        db: Session = Depends(get_db),
    ):
        """Removes the record that this workflow replaces another. A workflow already archived stays archived."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        replaced = as_http(lambda: records.read_workflow(db, ctx.owner, replaced_workflow_id))
        as_http(lambda: supersession.remove(db, ctx.owner, ctx.user, workflow, replaced))
        db.commit()
        return views.workflow_detail(db, ctx.user, ctx.owner, as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id)))


def add_record_routes(router: APIRouter, context: Callable[..., Context]) -> None:
    """Adds the routes both scopes share, finding the owner through `context`."""

    def workflow_author(db: Session, ctx: Context) -> None:
        require_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION)

    def step_author(db: Session, ctx: Context) -> None:
        require_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION)

    def detail(
        db: Session, ctx: Context, workflow_id: uuid.UUID, view: views.View | None = None,
        version_id: uuid.UUID | None = None,
    ) -> WorkflowDetailOut:
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: views.workflow_detail(db, ctx.user, ctx.owner, workflow, view, version_id))

    def lane_response(db: Session, ctx: Context, lane: WorkflowLane) -> LaneOut:
        found = shapes.lane_out(lane)
        actors.fill_lanes(db, ctx.user, ctx.owner, [found])
        return found

    def step_out(db: Session, ctx: Context, step: WorkflowStep) -> StepOut:
        return views.fill_calls(db, ctx.user, ctx.owner, shapes.step_outs(db, [step]))[0]

    @router.get("/capabilities", response_model=CapabilitiesOut)
    def get_capabilities(ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """What the caller may change here, for screens that show an action only to someone it will work for."""
        return CapabilitiesOut(
            manage_workflows=may_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION),
            manage_steps=may_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION),
            approve_workflows=approval.may_approve_some(db, ctx.user, ctx.owner),
            publish_workflows=publish.organization_side(db, ctx.user, ctx.owner) is not None,
        )

    # --- Workflows ---------------------------------------------------------

    @router.post("/workflows", response_model=WorkflowDetailOut, status_code=status.HTTP_201_CREATED)
    def create_workflow(payload: WorkflowCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Creates a draft workflow."""
        workflow_author(db, ctx)
        workflow = as_http(lambda: records.create_workflow(db, ctx.owner, ctx.user, payload))
        db.commit()
        return detail(db, ctx, workflow.id)

    @router.get("/workflows/{workflow_id}", response_model=WorkflowDetailOut)
    def get_workflow(
        workflow_id: uuid.UUID, view: views.View | None = None, version_id: uuid.UUID | None = None,
        ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """One workflow with its lanes, areas, stages, steps and flows. While a revision is pending, `view` chooses the
        draft or the version still served; `version_id` shows one kept version instead (404 for another owner's
        workflow)."""
        return detail(db, ctx, workflow_id, view, version_id)

    @router.put("/workflows/{workflow_id}", response_model=WorkflowDetailOut)
    def update_workflow(
        workflow_id: uuid.UUID, payload: WorkflowUpdate, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Edits a workflow; the body quotes the `row_version` it was based on (409 if stale)."""
        workflow_author(db, ctx)
        as_http(lambda: records.update_workflow(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_workflow(
        workflow_id: uuid.UUID, delete_links: bool = False, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Deletes a draft workflow. 409 while a step has links or comments, unless `delete_links` is set."""
        workflow_author(db, ctx)
        as_http(lambda: records.delete_workflow(db, ctx.owner, ctx.user, workflow_id, delete_links=delete_links))
        db.commit()

    # --- States and versions -----------------------------------------------

    @router.get("/workflows/{workflow_id}/check", response_model=FlowCheckOut)
    def check_workflow(
        workflow_id: uuid.UUID, view: views.View | None = None, version_id: uuid.UUID | None = None,
        ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """The flow check of a workflow: what would stop it being submitted or approved, and warnings. Changes nothing.
        `version_id` checks one kept version instead of the content `view` chooses."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: views.flow_check(db, ctx.user, ctx.owner, workflow, view, version_id))

    @router.post("/workflows/{workflow_id}/transition", response_model=WorkflowDetailOut)
    def transition_workflow(
        workflow_id: uuid.UUID, payload: TransitionRequest, ctx: Context = Depends(context),
        db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
    ):
        """Moves a workflow to another state. Who may make each move is decided by the move. An approval made through the
        MCP server also needs the project and its organisation to allow AI approval. Approving also archives the workflows
        the approved one replaces; `archive_outcomes` says what happened to each."""
        if payload.to == WorkflowStatus.APPROVED.value:
            approval.require_ai_approval(db, ctx.owner, channel)
        outcomes: list[supersession.Outcome] = []
        as_http(lambda: transitions.transition(
            db, ctx.owner, ctx.user, workflow_id, payload.to, row_version=payload.row_version,
            comment=payload.comment, via="mcp" if channel == "mcp" else None, outcomes=outcomes,
        ))
        db.commit()
        found = detail(db, ctx, workflow_id)
        found.archive_outcomes = supersession.outcomes_out(db, ctx.user, outcomes)
        return found

    @router.post("/workflows/copy", response_model=WorkflowDetailOut, status_code=status.HTTP_201_CREATED)
    def copy_workflow(payload: CopyRequest, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Makes a draft workflow that starts as a copy of another, optionally replacing it, and returns it."""
        created = as_http(lambda: copying.copy_workflow(db, ctx.owner, ctx.user, payload))
        db.commit()
        return views.workflow_detail(db, ctx.user, ctx.owner, created)

    @router.post("/workflows/{workflow_id}/start-revision", response_model=WorkflowDetailOut)
    def start_revision(
        workflow_id: uuid.UUID, payload: StartRevisionRequest, ctx: Context = Depends(context),
        db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
    ):
        """Starts a draft revision of an Approved workflow, which keeps serving its approved version until the revision
        is approved. 409 when the workflow is not Approved or `row_version` is stale."""
        as_http(lambda: transitions.start_revision(
            db, ctx.owner, ctx.user, workflow_id, row_version=payload.row_version,
            via="mcp" if channel == "mcp" else None,
        ))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.post("/workflows/{workflow_id}/archive", response_model=WorkflowDetailOut)
    def archive_workflow(
        workflow_id: uuid.UUID, payload: StartRevisionRequest, ctx: Context = Depends(context),
        db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
    ):
        """Archives a workflow: an Approved one is withdrawn with the reason Retired, any other is abandoned. 409
        when something calls it or `row_version` is stale."""
        as_http(lambda: transitions.archive(
            db, ctx.owner, ctx.user, workflow_id, row_version=payload.row_version, via="mcp" if channel == "mcp" else None,
        ))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.post("/workflows/{workflow_id}/unarchive", response_model=WorkflowDetailOut)
    def unarchive_workflow(
        workflow_id: uuid.UUID, payload: StartRevisionRequest, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Restores a withdrawn or abandoned workflow (reinstating a withdrawn one inside the window)."""
        as_http(lambda: transitions.unarchive(db, ctx.owner, ctx.user, workflow_id, row_version=payload.row_version))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.get("/workflows/{workflow_id}/versions", response_model=list[VersionOut])
    def list_versions(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """The kept versions of one of the owner's workflows, newest first."""
        return views.version_rows(db, ctx.user, as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id)))

    @router.post(
        "/workflows/{workflow_id}/versions", response_model=VersionDetailOut, status_code=status.HTTP_201_CREATED,
    )
    def save_version(
        workflow_id: uuid.UUID, payload: VersionSave, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Keeps a version of the workflow as it stands."""
        workflow_author(db, ctx)
        version_id = as_http(lambda: transitions.save_version(db, ctx.owner, ctx.user, workflow_id, payload.comment))
        db.commit()
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        return views.version_detail(db, ctx.user, ctx.owner, workflow, version_id)

    @router.get("/workflows/{workflow_id}/versions/{version_id}", response_model=VersionDetailOut)
    def get_version(
        workflow_id: uuid.UUID, version_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """One kept version with its content."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: views.version_detail(db, ctx.user, ctx.owner, workflow, version_id))

    @router.post("/workflows/{workflow_id}/versions/{version_id}/restore", response_model=WorkflowDetailOut)
    def restore_version(
        workflow_id: uuid.UUID, version_id: uuid.UUID, payload: RestoreRequest, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Makes a version's content the draft. 409 while a step it lacks has links or comments and `linked_steps` is
        not given."""
        as_http(lambda: restore.restore_version(
            db, ctx.owner, ctx.user, workflow_id, version_id, row_version=payload.row_version,
            linked_steps=payload.linked_steps,
        ))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.post("/workflows/{workflow_id}/discard-revision", response_model=WorkflowDetailOut)
    def discard_revision(
        workflow_id: uuid.UUID, payload: DiscardRevisionRequest, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Returns a workflow being revised to the version still served."""
        as_http(lambda: restore.discard_revision(
            db, ctx.owner, ctx.user, workflow_id, row_version=payload.row_version, delete_links=payload.delete_links,
        ))
        db.commit()
        return detail(db, ctx, workflow_id)

    # --- Views -------------------------------------------------------------

    @router.put("/workflows/{workflow_id}/views", response_model=WorkflowDetailOut)
    def set_views(
        workflow_id: uuid.UUID, payload: ViewsUpdate, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Chooses which views of the workflow are hidden; the data of a hidden view is kept."""
        workflow_author(db, ctx)
        as_http(lambda: records.set_views(db, ctx.owner, ctx.user, workflow_id, payload.hidden_views))
        db.commit()
        return detail(db, ctx, workflow_id)

    @router.put("/workflows/{workflow_id}/places", response_model=PlacesUpdate)
    def set_drawing_places(
        workflow_id: uuid.UUID, payload: PlacesUpdate, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Replaces where the BPMN view draws the automatic start and end events and the error boundary events."""
        step_author(db, ctx)
        places = as_http(lambda: records.set_drawing_places(db, ctx.owner, ctx.user, workflow_id, payload.places))
        db.commit()
        return PlacesUpdate(places=places)

    @router.get("/workflows/{workflow_id}/outline", response_model=OutlineOut)
    def get_outline(
        workflow_id: uuid.UUID, view: views.View | None = None, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """The steps as a tree with the connections that apply to it, from the content the reader is shown."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        content, _ = views.content_in_view(db, ctx.user, ctx.owner, workflow, view)
        return shapes.outline_out(views.for_reader(db, ctx.user, ctx.owner, content))

    # --- Lanes -------------------------------------------------------------

    lanes = "/workflows/{workflow_id}/lanes"

    @router.post(lanes, response_model=LaneOut, status_code=status.HTTP_201_CREATED)
    def add_lane(workflow_id: uuid.UUID, payload: LaneCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Adds a pool or lane."""
        workflow_author(db, ctx)
        lane = as_http(lambda: records.add_lane(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return lane_response(db, ctx, lane)

    @router.put(f"{lanes}/{{lane_id}}", response_model=LaneOut)
    def update_lane(
        workflow_id: uuid.UUID, lane_id: uuid.UUID, payload: LaneUpdate, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Renames, moves between pools and areas, or reorders a lane."""
        workflow_author(db, ctx)
        lane = as_http(lambda: records.update_lane(db, ctx.owner, ctx.user, workflow_id, lane_id, payload))
        db.commit()
        return lane_response(db, ctx, lane)

    @router.put(f"{lanes}/{{lane_id}}/actor", response_model=LaneOut)
    def set_lane_actor(
        workflow_id: uuid.UUID, lane_id: uuid.UUID, payload: LaneActorUpdate, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Names the Persona, Stakeholder, Stakeholder Group or architecture element a lane stands for, or clears it.
        The workflow is linked to every record its lanes name."""
        workflow_author(db, ctx)
        lane = as_http(lambda: records.set_lane_actor(db, ctx.owner, ctx.user, workflow_id, lane_id, payload))
        db.commit()
        return lane_response(db, ctx, lane)

    @router.get("/workflows/{workflow_id}/actor-options", response_model=LaneActorOptionsOut)
    def get_actor_options(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """The records a lane of this workflow may name."""
        workflow_author(db, ctx)
        as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        return LaneActorOptionsOut(records=actors.options(db, ctx.user, ctx.owner))

    @router.delete(f"{lanes}/{{lane_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_lane(workflow_id: uuid.UUID, lane_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Deletes a lane; its steps stay."""
        workflow_author(db, ctx)
        as_http(lambda: records.delete_lane(db, ctx.owner, ctx.user, workflow_id, lane_id))
        db.commit()

    # --- Areas -------------------------------------------------------------

    areas = "/workflows/{workflow_id}/areas"

    @router.post(areas, response_model=AreaOut, status_code=status.HTTP_201_CREATED)
    def add_area(workflow_id: uuid.UUID, payload: AreaCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Adds an area, a horizontal band that lanes sit in."""
        workflow_author(db, ctx)
        area = as_http(lambda: records.add_area(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return shapes.area_out(area)

    @router.post(f"{areas}/standard", response_model=list[AreaOut], status_code=status.HTTP_201_CREATED)
    def add_standard_areas(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Adds the standard service blueprint areas that the workflow does not have."""
        workflow_author(db, ctx)
        added = as_http(lambda: records.add_standard_areas(db, ctx.owner, ctx.user, workflow_id))
        db.commit()
        return [shapes.area_out(a) for a in added]

    @router.put(f"{areas}/{{area_id}}", response_model=AreaOut)
    def update_area(
        workflow_id: uuid.UUID, area_id: uuid.UUID, payload: AreaUpdate, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Renames, reorders or changes the line above an area."""
        workflow_author(db, ctx)
        area = as_http(lambda: records.update_area(db, ctx.owner, ctx.user, workflow_id, area_id, payload))
        db.commit()
        return shapes.area_out(area)

    @router.delete(f"{areas}/{{area_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_area(workflow_id: uuid.UUID, area_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Deletes an area; its lanes stay."""
        workflow_author(db, ctx)
        as_http(lambda: records.delete_area(db, ctx.owner, ctx.user, workflow_id, area_id))
        db.commit()

    # --- Stages ------------------------------------------------------------

    stages = "/workflows/{workflow_id}/stages"

    @router.post(stages, response_model=StageOut, status_code=status.HTTP_201_CREATED)
    def add_stage(workflow_id: uuid.UUID, payload: StageCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Adds a stage."""
        workflow_author(db, ctx)
        stage = as_http(lambda: records.add_stage(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return shapes.stage_out(stage)

    @router.put(f"{stages}/{{stage_id}}", response_model=StageOut)
    def update_stage(
        workflow_id: uuid.UUID, stage_id: uuid.UUID, payload: StageUpdate, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Renames or reorders a stage."""
        workflow_author(db, ctx)
        stage = as_http(lambda: records.update_stage(db, ctx.owner, ctx.user, workflow_id, stage_id, payload))
        db.commit()
        return shapes.stage_out(stage)

    @router.delete(f"{stages}/{{stage_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_stage(workflow_id: uuid.UUID, stage_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Deletes a stage; its steps stay."""
        workflow_author(db, ctx)
        as_http(lambda: records.delete_stage(db, ctx.owner, ctx.user, workflow_id, stage_id))
        db.commit()

    # --- Steps -------------------------------------------------------------

    @router.get("/workflows/{workflow_id}/call-targets", response_model=list[CallTarget])
    def list_call_targets(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """The workflows a step of the workflow may call."""
        step_author(db, ctx)
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        return calls.targets(db, ctx.owner, ctx.user, workflow)

    @router.post("/workflows/{workflow_id}/steps", response_model=StepOut, status_code=status.HTTP_201_CREATED)
    def add_step(workflow_id: uuid.UUID, payload: StepCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Adds a step, at the top level or under another step."""
        step_author(db, ctx)
        step = as_http(lambda: records.add_step(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return step_out(db, ctx, step)

    @router.get("/steps/{step_id}", response_model=StepOut)
    def get_step(step_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """One step."""
        step = as_http(lambda: records.read_step(db, ctx.owner, step_id))
        return as_http(lambda: views.step_view(db, ctx.user, ctx.owner, step))

    @router.put("/steps/{step_id}", response_model=StepOut)
    def update_step(step_id: uuid.UUID, payload: StepUpdate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Edits a step; the body quotes the `row_version` it was based on (409 if stale)."""
        step_author(db, ctx)
        step = as_http(lambda: records.update_step(db, ctx.owner, ctx.user, step_id, payload))
        db.commit()
        return step_out(db, ctx, step)

    @router.put("/steps/{step_id}/move", response_model=StepOut)
    def move_step(step_id: uuid.UUID, payload: StepMove, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Moves a step in the outline; its links, comments and tags stay with it, and so do its children."""
        step_author(db, ctx)
        step = as_http(lambda: records.move_step(db, ctx.owner, ctx.user, step_id, payload))
        db.commit()
        return step_out(db, ctx, step)

    @router.delete("/steps/{step_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_step(
        step_id: uuid.UUID, delete_links: bool = False, children: records.ChildrenChoice = "move_up",
        ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Deletes a step. 409 while it has links or comments, unless `delete_links` is set. Its children move up one
        level or are deleted with it, as `children` says."""
        step_author(db, ctx)
        as_http(lambda: records.delete_step(
            db, ctx.owner, ctx.user, step_id, delete_links=delete_links, children=children,
        ))
        db.commit()

    # --- Flows -------------------------------------------------------------

    flows = "/workflows/{workflow_id}/flows"

    @router.post(flows, response_model=FlowOut, status_code=status.HTTP_201_CREATED)
    def add_flow(workflow_id: uuid.UUID, payload: FlowCreate, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Connects two steps."""
        workflow_author(db, ctx)
        flow = as_http(lambda: records.add_flow(db, ctx.owner, ctx.user, workflow_id, payload))
        db.commit()
        return shapes.flow_out(flow)

    @router.put(f"{flows}/{{flow_id}}", response_model=FlowOut)
    def update_flow(
        workflow_id: uuid.UUID, flow_id: uuid.UUID, payload: FlowUpdate, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Changes a flow's ends, kind or label."""
        workflow_author(db, ctx)
        flow = as_http(lambda: records.update_flow(db, ctx.owner, ctx.user, workflow_id, flow_id, payload))
        db.commit()
        return shapes.flow_out(flow)

    @router.delete(f"{flows}/{{flow_id}}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_flow(workflow_id: uuid.UUID, flow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Removes a flow."""
        workflow_author(db, ctx)
        as_http(lambda: records.delete_flow(db, ctx.owner, ctx.user, workflow_id, flow_id))
        db.commit()

    # --- Attachments -------------------------------------------------------

    @router.post(
        "/workflows/{workflow_id}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED,
    )
    async def upload_workflow_file(
        workflow_id: uuid.UUID, file: UploadFile = File(...), ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ) -> FileAsset:
        """Attaches a file to a workflow."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        workflow_author(db, ctx)
        # An organisation upload passes no scope: the shared helper records it against the organisation.
        scope = {"project_id": ctx.owner.project_id} if ctx.owner.project_id else {}
        return await module_attachments.attach_file(
            db, WORKFLOW_ATTACHMENTS, workflow, ctx.user, file, organization_id=ctx.owner.organization_id, **scope,
        )

    @router.get("/workflows/{workflow_id}/files", response_model=list[FileAssetOut])
    def list_workflow_files(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """The files attached to a workflow."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return module_attachments.list_files(db, WORKFLOW_ATTACHMENTS, workflow)

    @router.delete("/workflows/{workflow_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
    def unlink_workflow_file(
        workflow_id: uuid.UUID, file_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Removes an attachment and deletes the file."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        workflow_author(db, ctx)
        module_attachments.unlink_file(db, WORKFLOW_ATTACHMENTS, workflow, file_id, ctx.user, **ctx.owner.place)


def add_project_list_routes(router: APIRouter) -> None:
    """Adds the project's two lists."""
    gate = require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)

    @router.get("/workflows", response_model=list[WorkflowOut])
    def list_workflows(
        project_id: uuid.UUID, status_filter: WorkflowStatus | None = Query(None, alias="status"),
        include_archived: bool = False, search: str | None = None, type: list[str] = Query(default=[]),
        tag_filter: TagFilter = Depends(),
        current_user: User = Depends(gate), db: Session = Depends(get_db), project_scope: ProjectScope = Depends(),
    ):
        """The project's workflows; archived ones only when asked for. `type` (repeatable) keeps those of the named
        workflow types."""

        def rows_for(pid: uuid.UUID) -> list[WorkflowOut]:
            found = filter_workflows(
                records.list_workflows(db, project_owner(db, pid)),
                status_=status_filter.value if status_filter else None,
                include_archived=include_archived, search=search,
            )
            found = workflow_types.keep_types(db, found, type)
            return shapes.workflow_outs(db, current_user, tag_filter.keep(db, pid, WORKFLOW_ARTEFACT_TYPE, found))

        return project_scope.collect(
            db, project_or_404(db, project_id), current_user.id, WORKFLOW_ARTEFACT_TYPE, rows_for,
            gate=(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY),
        )

    @router.get("/steps", response_model=list[StepOut])
    def list_steps(
        project_id: uuid.UUID, workflow_id: uuid.UUID | None = None, step_type: StepType | None = None,
        include_archived: bool = False, search: str | None = None, tag_filter: TagFilter = Depends(),
        current_user: User = Depends(gate), db: Session = Depends(get_db), project_scope: ProjectScope = Depends(),
    ):
        """The project's steps, optionally those of one workflow."""

        def rows_for(pid: uuid.UUID) -> list[StepOut]:
            found = filter_steps(
                records.list_steps(
                    db, project_owner(db, pid), workflow_id=workflow_id, include_archived=include_archived,
                ),
                step_type=step_type.value if step_type else None, search=search,
            )
            return shapes.step_outs(db, tag_filter.keep(db, pid, STEP_ARTEFACT_TYPE, found))

        return project_scope.collect(
            db, project_or_404(db, project_id), current_user.id, STEP_ARTEFACT_TYPE, rows_for,
            gate=(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY),
        )


def add_organization_list_routes(router: APIRouter) -> None:
    """Adds the organisation's two lists, readable by every member of the organisation."""

    @router.get("/workflows", response_model=list[WorkflowOut])
    def list_org_workflows(
        status_filter: WorkflowStatus | None = Query(None, alias="status"), include_archived: bool = False,
        search: str | None = None, type: list[str] = Query(default=[]), ctx: Context = Depends(organization_context),
        db: Session = Depends(get_db),
    ):
        """The organisation's own workflows. `type` (repeatable) keeps those of the named workflow types."""
        found = filter_workflows(
            records.list_workflows(db, ctx.owner), status_=status_filter.value if status_filter else None,
            include_archived=include_archived, search=search,
        )
        return shapes.workflow_outs(db, ctx.user, workflow_types.keep_types(db, found, type))

    @router.get("/steps", response_model=list[StepOut])
    def list_org_steps(
        workflow_id: uuid.UUID | None = None, step_type: StepType | None = None, include_archived: bool = False,
        search: str | None = None, ctx: Context = Depends(organization_context), db: Session = Depends(get_db),
    ):
        """The steps of the organisation's own workflows."""
        return shapes.step_outs(db, filter_steps(
            records.list_steps(db, ctx.owner, workflow_id=workflow_id, include_archived=include_archived),
            step_type=step_type.value if step_type else None, search=search,
        ))
