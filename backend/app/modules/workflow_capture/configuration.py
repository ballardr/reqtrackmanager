"""
Module: modules.workflow_capture.configuration

The Workflow Capture settings a project reads through `GET /projects/{id}/configuration`: whether its workflows need
approval.

Dependencies: `approval`, `modules.seams`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.modules.workflow_capture import approval
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import WORKFLOW_SUBCOMPONENT_KEY


def _approval(scope: ConfigurationScope) -> dict[str, Any]:
    """Whether a workflow needs approval before it becomes active, and where that comes from."""
    resolved = approval.resolve(scope.db, RecordOwner.of_project(scope.project))
    return {"approval_required": resolved.required, "source": resolved.source}


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="approval", name="Workflow approval",
        description="Whether a workflow needs approval before it becomes active.",
        access="view", read=_approval, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
)
