"""
Module: modules.decisions.comparisons.summaries

The `ArtefactSummaryProvider` of an options comparison: how the link finder, trace and reports name one, and the comparison
type it can be browsed by.

Dependencies: this package's models and service, `services.ended_filter`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.comparisons.service import comparison_type_names
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactSummary, ArtefactSummaryProvider, BrowseLevel
from app.services.ended_filter import live_flat


def _summaries(db: Session, comparisons: Sequence[OptionsComparison]) -> list[ArtefactSummary]:
    names = comparison_type_names(db, [c.comparison_type_id for c in comparisons])
    return [
        ArtefactSummary(
            id=c.id, project_id=c.project_id, label=f"{c.unique_code} {c.title}", status=c.status.value,
            facets={"comparison_type": (str(c.comparison_type_id), names.get(c.comparison_type_id, ""))},
        )
        for c in comparisons
    ]


def _get(db: Session, comparison_id: uuid.UUID) -> ArtefactSummary | None:
    comparison = db.get(OptionsComparison, comparison_id)
    return None if comparison is None else _summaries(db, [comparison])[0]


def _get_many(db: Session, project_id: uuid.UUID, comparison_ids: Sequence[uuid.UUID]) -> list[ArtefactSummary]:
    # query-order-ok: the caller keys the summaries by id
    return _summaries(db, db.scalars(
        select(OptionsComparison).where(OptionsComparison.id.in_(comparison_ids), OptionsComparison.project_id == project_id)
    ).all())


def _list(db: Session, project_id: uuid.UUID) -> list[ArtefactSummary]:
    return _summaries(db, db.scalars(
        select(OptionsComparison)
        .where(OptionsComparison.project_id == project_id, live_flat(COMPARISON_ARTEFACT_TYPE, OptionsComparison.status))
        .order_by(OptionsComparison.unique_code)
    ).all())


def comparison_ids_in_organization(db: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """Every comparison in the organisation's projects, for the clean-up when an organisation is deleted."""
    return set(db.scalars(
        select(OptionsComparison.id).join(Project, Project.id == OptionsComparison.project_id)
        .where(Project.organization_id == organization_id)
    ).all())


COMPARISON_SUMMARIES = ArtefactSummaryProvider(
    get=_get, list_for_project=_list, get_many_in_project=_get_many,
    browse_levels=(BrowseLevel("comparison_type", "Comparison type"),),
)
