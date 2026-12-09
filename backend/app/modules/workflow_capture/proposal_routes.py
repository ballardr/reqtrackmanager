"""
Module: modules.workflow_capture.proposal_routes

The endpoints of the current-and-proposed practice: deriving a proposal from a workflow, adopting it, and (in a project)
the records linked to a workflow and a proposal's source.

RBAC: reading needs what reading the workflow needs; deriving needs both manage permissions of the owner the proposal
will belong to; adopting needs the approver permission where approval is required and the manage permission otherwise
(`adopt`); linking what a proposal addresses needs the link permission of the shared link authoring. Derive and adopt are
registered on both routers; the records linked to a workflow belong to a project, so those routes are on the project's
router only.

Dependencies: `adopt`, `derive`, `related`, `record_routes`, `views`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.modules.workflow_capture import adopt, approval, derive, records, related, views
from app.modules.workflow_capture.record_routes import Context, as_http, project_context
from app.modules.workflow_capture.schemas import (
    AddressesRequest,
    AdoptPreviewOut,
    AdoptRequest,
    DeriveRequest,
    RelatedRecordsOut,
    WorkflowDetailOut,
)


def add_proposal_routes(router: APIRouter, context: Callable[..., Context]) -> None:
    """Adds deriving and adopting, finding the owner through `context`."""

    @router.post("/workflows/derive", response_model=WorkflowDetailOut, status_code=status.HTTP_201_CREATED)
    def derive_proposal(payload: DeriveRequest, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Makes a draft proposal that starts as a copy of a workflow, and returns it."""
        proposal = as_http(lambda: derive.derive(db, ctx.owner, ctx.user, payload))
        db.commit()
        return views.workflow_detail(db, ctx.user, ctx.owner, proposal)

    @router.get("/workflows/{workflow_id}/adopt", response_model=AdoptPreviewOut)
    def preview_adoption(workflow_id: uuid.UUID, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """What adopting the proposal would do and what stops it. Writes nothing."""
        return as_http(lambda: adopt.preview(db, ctx.owner, ctx.user, workflow_id))

    @router.post("/workflows/{workflow_id}/adopt", response_model=WorkflowDetailOut)
    def adopt_proposal(
        workflow_id: uuid.UUID, payload: AdoptRequest, ctx: Context = Depends(context), db: Session = Depends(get_db),
        channel: str = Depends(get_request_channel),
    ):
        """Makes an active proposal the current workflow, archiving the previous one when asked. Where approval is
        required, an adoption made through the MCP server also needs the project and its organisation to allow AI
        approval."""
        if channel == "mcp" and approval.resolve(db, ctx.owner).required:
            approval.require_ai_approval(db, ctx.owner, channel)
        workflow = as_http(lambda: adopt.adopt(
            db, ctx.owner, ctx.user, workflow_id, payload, via="mcp" if channel == "mcp" else None,
        ))
        db.commit()
        return views.workflow_detail(db, ctx.user, ctx.owner, workflow)


def add_related_routes(router: APIRouter) -> None:
    """Adds the records linked to a workflow, for a project's router."""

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
        workflow_id: uuid.UUID, record_type: str | None = Query(default=None, max_length=40),
        ctx: Context = Depends(project_context), db: Session = Depends(get_db),
    ):
        """The records linked to the proposal's source and its steps that the caller may open, each marked with where the
        proposal already addresses it."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: related.related_records(db, ctx.user, ctx.owner, workflow, record_type))

    @router.post("/workflows/{workflow_id}/addresses", status_code=status.HTTP_204_NO_CONTENT)
    def link_addresses(
        workflow_id: uuid.UUID, payload: AddressesRequest, ctx: Context = Depends(project_context),
        db: Session = Depends(get_db),
    ):
        """Links the proposal, or one of its steps, to a Pain Point or Risk it addresses."""
        workflow = as_http(lambda: records.get_workflow(db, ctx.owner, workflow_id))
        as_http(lambda: related.link_addresses(db, ctx.owner, ctx.user, workflow, payload))
        db.commit()
