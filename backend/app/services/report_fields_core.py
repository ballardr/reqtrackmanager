"""
Module: services.report_fields_core

The `ReportFieldProvider`s for the core artefact types (requirements, actions, change requests).

Responsibilities:
- Declare each core type's typed fields on top of the search's text fields (a requirement's component, category,
  level, stage and owner; an action's type, assignee and due date; a change request's kind and times).

Design decisions:
- Core owns these types, so they register here; a module's types are registered by the module.
- A requirement is read through its current version (`valid_to IS NULL`), joins shared with the search declaration;
  component and category are names via correlated subquery so a layout groups by the words a person sees.
- Review notes, comments and file contents are not fields; free text is limited to vetted search columns.

Dependencies: core models, `services.search_core`, `services.report_fields`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from app.models.action_type import ActionTypeDefinition
from app.models.change_request import ChangeRequest
from app.models.enums import ChangeRequestKind, RequirementLevel, StagePhaseKind
from app.models.project import ProjectCategory, ProjectComponent, ProjectStage
from app.models.requirement import Requirement, RequirementVersion
from app.models.requirement_action import RequirementAction
from app.models.requirement_alias import RequirementAlias
from app.models.requirement_type import ProjectRequirementType, RequirementTypeDefinition
from app.models.stage_workflow import StagePhasePlan, StageWorkflowPhase
from app.modules.registry import ReportFieldProvider
from app.services.report_fields import (
    bool_field,
    date_field,
    enum_field,
    from_search,
    instant_field,
    name_lookup_field,
    number_field,
    principal_field,
    text_field,
)
from app.services.search_core import CORE_SEARCH_PROVIDERS


def _target_stage_phase(column: Any) -> Any:
    """A correlated subquery for `column` of the phase the requirement's target stage is in."""
    return (
        select(column)
        .join(ProjectStage, ProjectStage.phase_id == StageWorkflowPhase.id)
        .where(ProjectStage.id == RequirementVersion.target_stage_id)
        .scalar_subquery()
    )


def _target_stage_plan(column: Any) -> Any:
    """A correlated subquery for `column` of the schedule row of the phase the requirement's target stage is in
    (the stage's own track, not a component's), NULL when that phase has no dates or was never entered."""
    return (
        select(column)
        .join(ProjectStage, (ProjectStage.id == StagePhasePlan.stage_id) & (ProjectStage.phase_id == StagePhasePlan.phase_id))
        .where(StagePhasePlan.component_id.is_(None), ProjectStage.id == RequirementVersion.target_stage_id)
        .scalar_subquery()
    )


def _alias_codes() -> Any:
    """A correlated subquery: the active alias codes of the requirement, `; `-separated (NULL when it has none)."""
    return (
        select(func.string_agg(RequirementAlias.unique_code, "; "))
        .where(RequirementAlias.requirement_id == Requirement.id, RequirementAlias.is_retired.is_(False))
        .scalar_subquery()
    )


def _requirement_type_name() -> Any:
    """A correlated subquery: the name of the requirement type the current version holds (NULL when untyped)."""
    return (
        select(func.coalesce(ProjectRequirementType.name_override, RequirementTypeDefinition.name))
        .select_from(ProjectRequirementType)
        .outerjoin(RequirementTypeDefinition, RequirementTypeDefinition.id == ProjectRequirementType.org_type_id)
        .where(ProjectRequirementType.id == RequirementVersion.project_type_id)
        .scalar_subquery()
    )


def _requirement_type_rank() -> Any:
    """A correlated subquery: the rank of the requirement type the current version holds (NULL when untyped or unranked)."""
    return (
        select(func.coalesce(ProjectRequirementType.rank, RequirementTypeDefinition.rank))
        .select_from(ProjectRequirementType)
        .outerjoin(RequirementTypeDefinition, RequirementTypeDefinition.id == ProjectRequirementType.org_type_id)
        .where(ProjectRequirementType.id == RequirementVersion.project_type_id)
        .scalar_subquery()
    )


CORE_REPORT_FIELDS: dict[str, ReportFieldProvider] = {
    "requirement": from_search(
        CORE_SEARCH_PROVIDERS["requirement"],
        name_lookup_field(
            "component", "Component", ProjectComponent.name, ProjectComponent.id, Requirement.component_id,
            ProjectComponent.project_id,
        ),
        name_lookup_field(
            "category", "Category", ProjectCategory.name, ProjectCategory.id, Requirement.category_id,
            ProjectCategory.project_id,
        ),
        name_lookup_field(
            "target_stage", "Target stage", ProjectStage.name, ProjectStage.id, RequirementVersion.target_stage_id,
            ProjectStage.project_id,
        ),
        # The phase the target stage is in, and its kind (what that phase does): a requirement's stage is a name
        # a project chooses, so the kind is what a filter can rely on across projects.
        text_field("target_stage_phase", "Target stage status", _target_stage_phase(StageWorkflowPhase.name)),
        enum_field("target_stage_phase_kind", "Target stage status type", _target_stage_phase(StageWorkflowPhase.kind), StagePhaseKind),
        # The schedule of that phase: when it is expected to end (a calendar date) and when it was entered (UTC).
        date_field("target_stage_phase_expected_end", "Target stage status expected end", _target_stage_plan(StagePhasePlan.expected_to)),
        instant_field("target_stage_phase_started_at", "Target stage status started at", _target_stage_plan(StagePhasePlan.started_at)),
        enum_field("level", "Level", RequirementVersion.level, RequirementLevel),
        text_field("requirement_type", "Requirement type", _requirement_type_name()),
        number_field("requirement_type_rank", "Requirement type rank", _requirement_type_rank()),
        # The codes of the further places the requirement sits in (its aliases), so a layout can print them.
        text_field("alias_codes", "Alias codes", _alias_codes()),
        principal_field("owner", "Owner", RequirementVersion.owner_type, RequirementVersion.owner_id),
        principal_field("reviewer", "Reviewer", RequirementVersion.reviewer_type, RequirementVersion.reviewer_id),
        date_field("review_date", "Review date", RequirementVersion.review_date),
        bool_field("is_completed", "Completed", Requirement.is_completed),
        instant_field("completed_at", "Completed at", Requirement.completed_at),
        math_fields=("description", "reasoning", "clarification"),
        core_fields=("description", "owner"),
    ),
    "requirement_action": from_search(
        CORE_SEARCH_PROVIDERS["requirement_action"],
        name_lookup_field(
            "action_type", "Action type", ActionTypeDefinition.name, ActionTypeDefinition.id, RequirementAction.action_type_id,
            ActionTypeDefinition.project_id,
        ),
        principal_field("assignee", "Assignee", RequirementAction.assignee_type, RequirementAction.assignee_id),
        date_field("due_date", "Due date", RequirementAction.due_date),
        instant_field("completed_at", "Completed at", RequirementAction.completed_at),
        core_fields=("description", "assignee"),
    ),
    "change_request": from_search(
        CORE_SEARCH_PROVIDERS["change_request"],
        enum_field("kind", "Kind", ChangeRequest.kind, ChangeRequestKind),
        instant_field("submitted_at", "Submitted at", ChangeRequest.submitted_at),
        instant_field("decided_at", "Decided at", ChangeRequest.decided_at),
        math_fields=("reason", "description"),
        core_fields=("description",),
    ),
}

__all__ = ["CORE_REPORT_FIELDS"]
