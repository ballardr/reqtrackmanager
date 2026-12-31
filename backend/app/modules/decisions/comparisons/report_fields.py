"""
Module: modules.decisions.comparisons.report_fields

The `ReportFieldProvider` of an options comparison, so custom report layouts can print and group comparisons: its text
(from the search declaration), type, people, due date and when it was concluded and approved.

Dependencies: this package's models and search declaration, `services.report_fields`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions.comparisons.models import ComparisonTypeDefinition, OptionsComparison, ProjectComparisonType
from app.modules.decisions.comparisons.search import COMPARISON_SEARCH
from app.modules.decisions.comparisons.service import COMPARISON_TYPES
from app.modules.registry import ReportField
from app.services.report_fields import date_field, from_search, principal_field


def _type_name_domain(db: Session, project_ids: Sequence[uuid.UUID]) -> list[str]:
    """The comparison type names the projects can show."""
    names: set[str] = set()
    # query-order-ok: fills a set of names
    for project in db.scalars(select(Project).where(Project.id.in_(project_ids))):
        names.update(e.name for e in COMPARISON_TYPES.resolve_effective(db, project.id, project.organization_id))
    return sorted(names, key=str.casefold)


_TYPE_NAME = (
    select(func.coalesce(ProjectComparisonType.name_override, ComparisonTypeDefinition.name))
    .select_from(ProjectComparisonType)
    .outerjoin(ComparisonTypeDefinition, ComparisonTypeDefinition.id == ProjectComparisonType.org_type_id)
    .where(ProjectComparisonType.id == OptionsComparison.comparison_type_id)
    .scalar_subquery()
)

COMPARISON_REPORT_FIELDS = from_search(
    COMPARISON_SEARCH,
    ReportField("comparison_type", "Comparison type", _TYPE_NAME, "text", domain=_type_name_domain),
    principal_field("owner", "Owner", OptionsComparison.owner_type, OptionsComparison.owner_id),
    principal_field("moderator", "Moderator", OptionsComparison.moderator_type, OptionsComparison.moderator_id),
    date_field("due_date", "Due date", OptionsComparison.due_date),
    math_fields=("question", "summary", "recommendation"),
    core_fields=("question", "recommendation", "owner"),
)
