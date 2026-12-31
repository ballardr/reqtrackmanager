"""
Module: modules.decisions.report_fields

The `ReportFieldProvider` for the `decision` type, so custom report layouts can
print and group Decisions: the record's text (from the search declaration), the
type name, decision date, owner and decision maker (principals shown by name).
Opt-in only. Dependencies: this module's models; `services.report_fields`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.decisions.comparisons.report_fields import COMPARISON_REPORT_FIELDS
from app.modules.decisions.models import Decision, DecisionTypeDefinition, ProjectDecisionType
from app.modules.decisions.search import SEARCH_PROVIDERS
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ReportField, ReportFieldProvider
from app.services.project_hierarchy import get_project_chain_ids
from app.services.report_fields import date_field, from_search, principal_field


def _type_name_domain(db: Session, project_ids: Sequence[uuid.UUID]) -> list[str]:
    """The Decision type names the projects (and their ancestors) can show: their organisations' types and the names
    the projects gave a type."""
    scope: set[uuid.UUID] = set()
    for project_id in project_ids:
        scope.update(get_project_chain_ids(db, project_id))
    if not scope:
        return []
    names = set(db.scalars(
        select(DecisionTypeDefinition.name).where(DecisionTypeDefinition.id.in_(
            select(ProjectDecisionType.org_type_id).where(ProjectDecisionType.project_id.in_(scope))
        ))
    ).all())
    names.update(name for name in db.scalars(select(ProjectDecisionType.name_override).where(
        ProjectDecisionType.project_id.in_(scope), ProjectDecisionType.name_override.is_not(None),
    ).order_by(ProjectDecisionType.name_override)).all() if name)
    return sorted(names, key=str.casefold)


_TYPE_NAME = (
    select(func.coalesce(ProjectDecisionType.name_override, DecisionTypeDefinition.name))
    .select_from(ProjectDecisionType)
    .outerjoin(DecisionTypeDefinition, DecisionTypeDefinition.id == ProjectDecisionType.org_type_id)
    .where(ProjectDecisionType.id == Decision.decision_type_id)
    .scalar_subquery()
)

REPORT_FIELDS: dict[str, ReportFieldProvider] = {
    COMPARISON_ARTEFACT_TYPE: COMPARISON_REPORT_FIELDS,
    "decision": from_search(
        SEARCH_PROVIDERS["decision"],
        ReportField("decision_type", "Decision type", _TYPE_NAME, "text", domain=_type_name_domain),
        date_field("decision_date", "Decision date", Decision.decision_date),
        principal_field("owner", "Owner", Decision.owner_type, Decision.owner_id),
        principal_field("decision_maker", "Decision maker", Decision.decision_maker_type, Decision.decision_maker_id),
        math_fields=(
            "decision_statement", "context", "options_considered", "chosen_option", "rationale", "consequences",
            "assumptions", "constraints", "document",
        ),
        core_fields=("decision_statement", "owner"),
    ),
}
