"""
Module: modules.workflow_capture.configuration

The Workflow Capture settings a project reads through `GET /projects/{id}/configuration`: what steps a workflow needs before it
may be approved and whether changes during a review are guarded.

Dependencies: `settings`, `validation`, `workflow_types`, `modules.seams`, core `project_configuration`.
"""

from __future__ import annotations

from typing import Any

from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.modules.workflow_capture import settings, validation
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.workflow_types import WORKFLOW_TYPES
from app.services.project_configuration import vocabulary_values


def _flow_check(scope: ConfigurationScope) -> dict[str, Any]:
    """What steps a workflow needs before it may be submitted or approved, and where that comes from."""
    owner = RecordOwner.of_project(scope.project)
    return {
        "content_rule": validation.content_rule_for(scope.db, owner),
        "source": settings.resolve(scope.db, owner, settings.CONTENT_RULE).source,
    }


def _type_rule(scope: ConfigurationScope) -> dict[str, Any]:
    """Whether a workflow needs a type, and where that comes from."""
    owner = RecordOwner.of_project(scope.project)
    return {
        "type_rule": validation.type_rule_for(scope.db, owner),
        "source": settings.resolve(scope.db, owner, settings.TYPE_RULE).source,
    }


def _step_types(scope: ConfigurationScope) -> dict[str, Any]:
    """The step types the type chooser lists first, and where that comes from."""
    owner = RecordOwner.of_project(scope.project)
    return {
        "common_step_types": settings.common_step_types(scope.db, owner),
        "source": settings.resolve(scope.db, owner, settings.COMMON_STEP_TYPES).source,
    }


def _workflow_types(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The workflow types as in effect in the project."""
    return vocabulary_values(scope.db, scope.project, WORKFLOW_TYPES)


def _review_guard(scope: ConfigurationScope) -> dict[str, Any]:
    """Whether a change made during a review is guarded, and where that comes from."""
    found = settings.resolve(scope.db, RecordOwner.of_project(scope.project), settings.REVIEW_GUARD)
    return {"review_guard": found.value == "true", "source": found.source}


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="flow_check", name="Workflow flow check",
        description="What steps a workflow needs before it may be submitted or approved.",
        access="view", read=_flow_check, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="type_rule", name="Workflow type rule",
        description="Whether a workflow needs a type, before it is submitted or approved or from when it is created.",
        access="view", read=_type_rule, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="common_step_types", name="Workflow common step types",
        description="The step types the type chooser lists first; the others are listed under More types.",
        access="view", read=_step_types, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="workflow_types", name="Workflow types", description="The workflow types as in effect in the project.",
        access="view", read=_workflow_types, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="review_guard", name="Workflow review guard",
        description="Whether a change made during a review is flagged and stops its editor approving it.",
        access="view", read=_review_guard, sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
)
