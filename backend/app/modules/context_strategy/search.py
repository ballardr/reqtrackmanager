"""
Module: modules.context_strategy.search

`ArtefactSearchProvider`s for the five artefact types: the columns the search
reads and the opt-in free-text fields it may match. An organisation-owned
Strategy, Future State or Guiding Principle is gated like its organisation
list (`organization_subcomponent`) and opens at its organisation page.
Dependencies: this module's models and labels; `services.search_core`.
"""

from __future__ import annotations

from sqlalchemy import func

from app.modules.context_strategy.labels import LIFECYCLE_STATUS_LABEL, OPEN_QUESTION_STATUS_LABEL, PAIN_POINT_STATUS_LABEL
from app.modules.context_strategy.models import (
    FutureState,
    FutureStateVersion,
    GuidingPrinciple,
    GuidingPrincipleVersion,
    OpenQuestion,
    PainPoint,
    Strategy,
    StrategyVersion,
)
from app.modules.context_strategy.service import (
    FUTURE_STATE_ARTEFACT_TYPE,
    GUIDING_PRINCIPLE_ARTEFACT_TYPE,
    OPEN_QUESTION_ARTEFACT_TYPE,
    PAIN_POINT_ARTEFACT_TYPE,
    STRATEGY_ARTEFACT_TYPE,
)
from app.modules.registry import ArtefactSearchProvider, SearchColumns, SearchField
from app.services.search_core import record_comments_of, versioned_provider

_QUESTION_TITLE_CHARS = 120


def _simple_provider(model, title, status_labels, fields, comments) -> ArtefactSearchProvider:
    """Provider for an unversioned, project-only record (`PainPoint`, `OpenQuestion`)."""
    return ArtefactSearchProvider(
        from_clause=model.__table__,
        columns=SearchColumns(
            id=model.id, project_id=model.project_id, code=model.unique_code, title=title, status=model.status,
            is_archived=model.is_archived, updated_at=model.updated_at,
        ),
        fields=fields,
        status_labels=status_labels,
        comments=comments,
    )


SEARCH_PROVIDERS: dict[str, ArtefactSearchProvider] = {
    "strategy": versioned_provider(
        Strategy, StrategyVersion, "strategy_id", title=StrategyVersion.title, organization_subcomponent="strategy",
        comments=record_comments_of(STRATEGY_ARTEFACT_TYPE),
        status_labels=LIFECYCLE_STATUS_LABEL,
        fields=(
            SearchField("objective", "Objective", StrategyVersion.objective, markdown=True),
            SearchField("current_state", "Current state", StrategyVersion.current_state, markdown=True),
            SearchField("desired_future_state", "Desired future state", StrategyVersion.desired_future_state, markdown=True),
            SearchField("rationale", "Rationale", StrategyVersion.rationale, markdown=True),
            SearchField("expected_outcomes", "Expected outcomes", StrategyVersion.expected_outcomes, markdown=True),
            SearchField("constraints", "Constraints", StrategyVersion.constraints, markdown=True),
            SearchField("measures_of_success", "Measures of success", StrategyVersion.measures_of_success, markdown=True),
        ),
    ),
    "future_state": versioned_provider(
        FutureState, FutureStateVersion, "future_state_id", title=FutureStateVersion.title,
        organization_subcomponent="future_state",
        comments=record_comments_of(FUTURE_STATE_ARTEFACT_TYPE),
        status_labels=LIFECYCLE_STATUS_LABEL,
        fields=(
            SearchField("current_state", "Current state", FutureStateVersion.current_state, markdown=True),
            SearchField("desired_state", "Desired state", FutureStateVersion.desired_state, markdown=True),
            SearchField("outcomes", "Outcomes", FutureStateVersion.outcomes, markdown=True),
            SearchField("success_measures", "Success measures", FutureStateVersion.success_measures, markdown=True),
            SearchField("constraints", "Constraints", FutureStateVersion.constraints, markdown=True),
            SearchField("assumptions", "Assumptions", FutureStateVersion.assumptions, markdown=True),
        ),
    ),
    "guiding_principle": versioned_provider(
        GuidingPrinciple, GuidingPrincipleVersion, "guiding_principle_id", title=GuidingPrincipleVersion.name,
        organization_subcomponent="guiding_principle",
        comments=record_comments_of(GUIDING_PRINCIPLE_ARTEFACT_TYPE),
        status_labels=LIFECYCLE_STATUS_LABEL,
        fields=(
            SearchField("principle_statement", "Principle statement", GuidingPrincipleVersion.principle_statement, markdown=True),
            SearchField("rationale", "Rationale", GuidingPrincipleVersion.rationale, markdown=True),
        ),
    ),
    "pain_point": _simple_provider(
        PainPoint, PainPoint.title, PAIN_POINT_STATUS_LABEL,
        (
            SearchField("description", "Description", PainPoint.description, markdown=True),
            SearchField("source", "Source", PainPoint.source, markdown=True),
            SearchField("impact", "Impact", PainPoint.impact, markdown=True),
            SearchField("evidence", "Evidence", PainPoint.evidence, markdown=True),
        ),
        record_comments_of(PAIN_POINT_ARTEFACT_TYPE),
    ),
    "open_question": _simple_provider(
        OpenQuestion, func.left(OpenQuestion.question, _QUESTION_TITLE_CHARS), OPEN_QUESTION_STATUS_LABEL,
        (
            SearchField("question", "Question", OpenQuestion.question, markdown=True),
            SearchField("context", "Context", OpenQuestion.context, markdown=True),
            SearchField("evidence", "Evidence", OpenQuestion.evidence, markdown=True),
        ),
        record_comments_of(OPEN_QUESTION_ARTEFACT_TYPE),
    ),
}
