"""
Module: modules.decisions.comparisons.search

The `ArtefactSearchProvider` of an options comparison: its code, title and tags, and its question, conclusion and
recommendation as opt-in text fields.

Dependencies: this package's models, `modules.registry`, `services.search_core`.
"""

from __future__ import annotations

from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactSearchProvider, SearchColumns, SearchField
from app.services.search_core import record_comments_of

COMPARISON_SEARCH = ArtefactSearchProvider(
    from_clause=OptionsComparison.__table__,
    columns=SearchColumns(
        id=OptionsComparison.id, project_id=OptionsComparison.project_id, code=OptionsComparison.unique_code,
        title=OptionsComparison.title, status=OptionsComparison.status, updated_at=OptionsComparison.updated_at,
    ),
    fields=(
        SearchField("question", "Question", OptionsComparison.question, markdown=True),
        SearchField("summary", "Summary", OptionsComparison.summary, markdown=True),
        SearchField("recommendation", "Recommendation", OptionsComparison.recommendation, markdown=True),
    ),
    status_labels=COMPARISON_STATUS_LABEL,
    comments=record_comments_of(COMPARISON_ARTEFACT_TYPE),
)
