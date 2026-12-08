"""
Module: modules.workflow_capture.blueprint_routes

The endpoints of a service blueprint's grid, registered on both routers by `add_blueprint_routes`: reading it with what
marks its steps, and saving it whole.

RBAC: reading needs what reading the workflow needs; saving needs the right to manage workflows, and the right to manage
steps when a step changes. Downloading is `drawing_routes`.

Design decisions:
- A reader is shown the same content the workflow's page shows them (the version still served during a revision).

Dependencies: `record_routes`, `blueprint_save`, `blueprint_markers`, `views`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.modules.workflow_capture import blueprint_markers, blueprint_save, records, views
from app.modules.workflow_capture._shared import require_author
from app.modules.workflow_capture.constants import STEP_MANAGE_PERMISSION, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.record_routes import Context, as_http
from app.modules.workflow_capture.schemas import BlueprintOut, BlueprintSave


def add_blueprint_routes(router: APIRouter, context: Callable[..., Context]) -> None:
    """Adds the grid routes, finding the owner through `context`."""
    path = "/workflows/{workflow_id}/diagrams/{diagram_id}/blueprint"

    def blueprint(
        db: Session, ctx: Context, workflow_id: uuid.UUID, diagram_id: uuid.UUID, view: views.View | None,
    ) -> BlueprintOut:
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        diagram = as_http(lambda: views.blueprint_view(db, ctx.user, ctx.owner, workflow, diagram_id, view))
        markers = blueprint_markers.markers_of(db, ctx.user, ctx.owner, [step.id for step in diagram.steps])
        return BlueprintOut(diagram=diagram, markers=markers)

    @router.get(path, response_model=BlueprintOut)
    def get_blueprint(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, view: views.View | None = None, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """A service blueprint with the Pain Points and tags that mark its steps. `view` chooses as it does for the
        workflow."""
        return blueprint(db, ctx, workflow_id, diagram_id, view)

    @router.put(path, response_model=BlueprintOut)
    def save_blueprint(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: BlueprintSave, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Makes a service blueprint hold the lanes, stages, steps and connections given; `ids` answers with the id of
        each one created. The body quotes the diagram's `row_version` (409 if stale). 409 while a step that has links or
        comments is left out and `linked_steps` is not given. Changing any step also needs the right to manage steps."""
        require_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION)
        ids = as_http(lambda: blueprint_save.save_blueprint(
            db, ctx.owner, ctx.user, workflow_id, diagram_id, payload,
            require_step_author=lambda: require_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION),
        ))
        db.commit()
        return blueprint(db, ctx, workflow_id, diagram_id, "draft").model_copy(update={"ids": ids})
