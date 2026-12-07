"""
Module: modules.workflow_capture.router

Organisation-scoped API of Workflow Capture, mounted at `/api/v1/orgs/{organization_id}/modules/workflow_capture`: the
organisation's own workflows with their diagrams, steps, lanes, flows and attachments.

RBAC: organisation membership and the `organization_workflows` sub-component to read; every change needs
`_shared.require_author` (the `org_workflow_author` role).
"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY
from app.modules.workflow_capture.record_routes import (
    add_organization_list_routes,
    add_record_routes,
    organization_context,
)

router = APIRouter(
    prefix=f"/api/v1/orgs/{{organization_id}}/modules/{WORKFLOW_CAPTURE_MODULE_KEY}", tags=["workflow-capture-org"],
)

add_organization_list_routes(router)
add_record_routes(router, organization_context)
