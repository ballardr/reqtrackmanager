"""
Module: schemas.action

Request/response models for requirement actions (`RequirementAction`) and
their many-to-many links to requirements (untyped `ArtefactLink` rows,
`models.relationship`). The assignee is a principal: requests send a
`PrincipalRef` (`{type, id}`; null clears it) and responses return a resolved
`PrincipalOut` (users and groups on parity).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel

from app.models.enums import ActionResultValue, RequirementActionOutcome
from app.models.requirement_action import RequirementAction
from app.schemas.names import name_of
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow


class RequirementActionCreate(BaseModel):
    """Creates a standalone action — does not link it to any requirement by
    itself (see `RequirementActionLinkCreate`/the requirement-scoped
    create-and-link endpoint for that)."""

    title: Annotated[str, name_of(RequirementAction.title)]
    description: str = ""
    action_type_id: UUID
    assignee: PrincipalRef | None = None
    due_date: date | None = None


class RequirementActionUpdate(BaseModel):
    """Edit payload. `outcome_status` is the legacy way to record a result: it is applied to every requirement the
    action serves (`services.action_results.apply_legacy_outcome`); omitting it changes no result."""

    title: Annotated[str, name_of(RequirementAction.title)]
    description: str = ""
    action_type_id: UUID
    assignee: PrincipalRef | None = None
    due_date: date | None = None
    outcome_status: RequirementActionOutcome | None = None


class ActionResultIn(BaseModel):
    """Records the result of an action for one requirement; `requirement_id` is `null` for an action that serves none."""

    requirement_id: UUID | None = None
    result: ActionResultValue
    note: str | None = None


class ActionResultOut(BaseModel):
    """The recorded result of an action for one requirement (`null` for an action that serves none)."""

    requirement_id: UUID | None = None
    result: ActionResultValue
    note: str | None = None
    recorded_by: UUID | None = None
    recorded_at: datetime


class ActionResultSummaryOut(BaseModel):
    """How many of the requirements an action serves have a result."""

    uses: int
    recorded: int
    passed: int
    failed: int


class LinkedRequirementOut(BaseModel):
    """A requirement an action is linked to, as the action's detail page lists it."""

    id: UUID
    unique_code: str
    name: str


class RequirementActionOut(ProjectScopedRow):
    id: UUID
    project_id: UUID
    unique_code: str
    action_type_id: UUID
    title: str
    description: str
    assignee: PrincipalOut | None = None
    due_date: date | None = None
    results: list[ActionResultOut] = []
    result_summary: ActionResultSummaryOut
    creator_id: UUID
    status: str
    created_at: datetime
    updated_at: datetime
    comment_count: int = 0


class LinkedRequirementActionOut(RequirementActionOut):
    """An action as one requirement lists it, with the link that joins them.

    Attributes:
        link_id: The link between the action and the requirement.
        link_note: Why the link exists when it was not authored directly (a carried-over link), else `null`.
        result: The action's result for this requirement, or `null` when none is recorded.
    """

    link_id: UUID
    link_note: str | None = None
    result: ActionResultOut | None = None


class RequirementActionLinkCreate(BaseModel):
    """Links an existing action to the requirement in the URL path."""

    action_id: UUID
