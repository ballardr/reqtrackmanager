"""
Module: modules.workflow_capture.configuration

The Workflow Capture settings a project reads through `GET /projects/{id}/configuration`: whether its workflows need
approval, what diagrams a workflow needs before it may be activated and whether changes during a review are guarded.

Dependencies: `approval`, `settings`, `validation`, `modules.seams`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.modules.workflow_capture import approval, settings, validation
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import WORKFLOW_SUBCOMPONENT_KEY


def _approval(scope: ConfigurationScope) -> dict[str, Any]:
    """Whether a workflow needs approval before it becomes active, and where that comes from."""
    resolved = approval.resolve(scope.db, RecordOwner.of_project(scope.project))
    return {"approval_required": resolved.required, "source": resolved.source}


def _flow_check(scope: ConfigurationScope) -> dict[str, Any]:
    """What diagrams a workflow needs before it may be submitted or activated, and where that comes from."""
    owner = RecordOwner.of_project(scope.project)
    return {
        "content_rule": validation.content_rule_for(scope.db, owner),
        "source": settings.resolve(scope.db, owner, settings.CONTENT_RULE).source,
    }


def _review_guard(scope: ConfigurationScope) -> dict[str, Any]:
    """Whether a change made during a review is guarded, and where that comes from."""
    found = settings.resolve(scope.db, RecordOwner.of_project(scope.project), settings.REVIEW_GUARD)
    return {"review_guard": found.value == "true", "source": found.source}


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="flow_check", name="Workflow flow check",
        description="What diagrams a workflow needs before it may be submitted or activated.",
        access="view", read=_flow_check, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="approval", name="Workflow approval",
        description="Whether a workflow needs approval before it becomes active.",
        access="view", read=_approval, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="review_guard", name="Workflow review guard",
        description="Whether a change made during a review is flagged and stops its editor approving it.",
        access="view", read=_review_guard, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
)
