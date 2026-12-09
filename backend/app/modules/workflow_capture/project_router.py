"""
Module: modules.workflow_capture.project_router

Project-scoped API of Workflow Capture, mounted at `/api/v1/projects/{project_id}/modules/workflow_capture`: the
project's workflows with their diagrams, steps, lanes, flows, versions, attachments and comments, its approval setting,
and read access to the organisation's workflows.

RBAC: project membership and the `workflow` sub-component to read; every change needs `_shared.require_author` (the
`workflow_author` role).
"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.workflow_capture.blueprint_routes import add_blueprint_routes
from app.modules.workflow_capture.comments import add_comment_routes
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY
from app.modules.workflow_capture.drawing_routes import add_drawing_routes
from app.modules.workflow_capture.proposal_routes import add_proposal_routes, add_related_routes
from app.modules.workflow_capture.record_routes import (
    add_project_list_routes,
    add_publish_routes,
    add_record_routes,
    project_context,
)
from app.modules.workflow_capture.reports import REPORT_ROUTERS
from app.modules.workflow_capture.settings_routes import add_project_settings_routes

router = APIRouter(
    prefix=f"/api/v1/projects/{{project_id}}/modules/{WORKFLOW_CAPTURE_MODULE_KEY}", tags=["workflow-capture-project"],
)

add_project_list_routes(router)
add_record_routes(router, project_context)
add_publish_routes(router)
add_proposal_routes(router, project_context)
add_related_routes(router)
add_drawing_routes(router, project_context)
add_blueprint_routes(router, project_context)
add_comment_routes(router)
add_project_settings_routes(router)
router.include_router(REPORT_ROUTERS.project)
