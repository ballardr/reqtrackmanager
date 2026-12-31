"""
Module: modules.context_strategy.report_fields

The `ReportFieldProvider`s for the four artefact types, so custom report
layouts can print and group them: text fields from the search declaration
plus typed fields (priority, time horizon, owner, dates, flags). An owner is
a principal shown by name; per-persona Pain Point scores are not flat fields.
Dependencies: this module's models; `services.report_fields`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.context_strategy.enums import (
    OpenQuestionPriority,
    PainPointPriority,
    StrategyPriority,
    StrategyTimeHorizon,
)
from app.modules.context_strategy.models import (
    OpenQuestion,
    PainPoint,
    ProjectStrategyType,
    StrategyTypeDefinition,
    StrategyVersion,
)
from app.modules.context_strategy.search import SEARCH_PROVIDERS
from app.modules.registry import ReportField, ReportFieldProvider
from app.services.project_hierarchy import get_project_chain_ids
from app.services.report_fields import bool_field, date_field, enum_field, from_search, principal_field


def _type_name_domain(db: Session, project_ids: Sequence[uuid.UUID]) -> list[str]:
    """The Strategy type names the projects (and their ancestors) can show: their organisations' types and the names the
    projects gave a type."""
    scope: set[uuid.UUID] = set()
    for project_id in project_ids:
        scope.update(get_project_chain_ids(db, project_id))
    if not scope:
        return []
    names = set(db.scalars(
        select(StrategyTypeDefinition.name).where(StrategyTypeDefinition.id.in_(
            select(ProjectStrategyType.org_type_id).where(ProjectStrategyType.project_id.in_(scope))
        ))
    ).all())
    names.update(name for name in db.scalars(select(ProjectStrategyType.name_override).where(
        ProjectStrategyType.project_id.in_(scope), ProjectStrategyType.name_override.is_not(None),
    ).order_by(ProjectStrategyType.name_override)).all() if name)
    return sorted(names, key=str.casefold)


_PROJECT_TYPE_NAME = (
    select(func.coalesce(ProjectStrategyType.name_override, StrategyTypeDefinition.name))
    .select_from(ProjectStrategyType)
    .outerjoin(StrategyTypeDefinition, StrategyTypeDefinition.id == ProjectStrategyType.org_type_id)
    .where(ProjectStrategyType.id == StrategyVersion.project_strategy_type_id)
    .scalar_subquery()
)
_ORG_TYPE_NAME = (
    select(StrategyTypeDefinition.name).where(StrategyTypeDefinition.id == StrategyVersion.org_strategy_type_id)
    .scalar_subquery()
)
_TYPE_NAME = func.coalesce(_PROJECT_TYPE_NAME, _ORG_TYPE_NAME)

REPORT_FIELDS: dict[str, ReportFieldProvider] = {
    "strategy": from_search(
        SEARCH_PROVIDERS["strategy"],
        enum_field("priority", "Priority", StrategyVersion.priority, StrategyPriority),
        enum_field("time_horizon", "Time horizon", StrategyVersion.time_horizon, StrategyTimeHorizon),
        ReportField("strategy_type", "Strategy type", _TYPE_NAME, "text", domain=_type_name_domain),
        date_field("target_date", "Target date", StrategyVersion.target_date),
        core_fields=("objective",),
    ),
    "guiding_principle": from_search(SEARCH_PROVIDERS["guiding_principle"], core_fields=("principle_statement",)),
    "pain_point": from_search(
        SEARCH_PROVIDERS["pain_point"],
        enum_field("priority", "Priority", PainPoint.priority, PainPointPriority),
        principal_field("owner", "Owner", PainPoint.owner_type, PainPoint.owner_id),
        date_field("date_identified", "Date identified", PainPoint.date_identified),
        bool_field("is_intentional", "Intentional", PainPoint.is_intentional),
        math_fields=("description", "source", "impact", "evidence"),
        core_fields=("description", "owner"),
    ),
    "open_question": from_search(
        SEARCH_PROVIDERS["open_question"],
        enum_field("priority", "Priority", OpenQuestion.priority, OpenQuestionPriority),
        principal_field("owner", "Owner", OpenQuestion.owner_type, OpenQuestion.owner_id),
        date_field("due_date", "Due date", OpenQuestion.due_date),
        math_fields=("question", "context", "evidence"),
        core_fields=("question", "owner"),
    ),
}
