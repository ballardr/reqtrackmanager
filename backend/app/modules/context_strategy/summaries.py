"""
Module: modules.context_strategy.summaries

`ArtefactSummaryProvider`s for the four artefact types: an `ArtefactSummary`
(label, status, owner) per record and a one-query batch lookup
(`get_many_in_project`) for the link graph. A project sees its own records of every type and, for the two types that
may be organisation-owned (Strategy, Guiding Principle), its organisation's records too, so a project
record can link to an organisation Strategy; versioned types take label and status from the current version
(`valid_to IS NULL`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.context_strategy.labels import LIFECYCLE_STATUS_LABEL, OPEN_QUESTION_STATUS_LABEL, PAIN_POINT_STATUS_LABEL
from app.modules.context_strategy.models import (
    GuidingPrinciple,
    GuidingPrincipleVersion,
    OpenQuestion,
    PainPoint,
    PainPointTypeDefinition,
    ProjectPainPointType,
    Strategy,
    StrategyVersion,
)
from app.modules.registry import ArtefactSummary, ArtefactSummaryProvider, BrowseLevel
from app.services.ended_filter import live_flat
from app.services.summary_facets import status_facet, two_tier_type_facets

_LABEL_MAX = 120

ARTEFACT_TYPE_LABELS: dict[str, str] = {
    "strategy": "Strategy",
    "pain_point": "Pain point",
    "guiding_principle": "Guiding principle",
    "open_question": "Open question",
}


def _truncate(text: str) -> str:
    """Shortens a long free-text label (an Open Question's text) for display."""
    text = " ".join(text.split())
    return text if len(text) <= _LABEL_MAX else text[: _LABEL_MAX - 1] + "…"


def _simple_provider(
    artefact_type: str, model: Any, label: Callable[[Any], str], status_labels: dict[str, str], levels: tuple[BrowseLevel, ...],
    typed_by_project_type: bool = False,
) -> ArtefactSummaryProvider:
    """Provider for an unversioned, project-only record (`PainPoint`,
    `OpenQuestion`): `label` derives the display text from the row.

    Args:
        artefact_type: The registered record type (its dropped states leave the project's list).
        model: The SQLAlchemy model (has `id`, `project_id`, `status`).
        label: Maps a row to its display label.
        status_labels: Display labels for the model's status values (the finder's status facet).
        levels: The type's finder levels (each reads a facet built here).
        typed_by_project_type: Whether rows carry `pain_point_type_id`, giving a `pain_point_type` facet.

    Returns:
        The provider.
    """

    def build(db: Session, rows: Sequence[Any]) -> list[ArtefactSummary]:
        types = (
            two_tier_type_facets(
                db, PainPointTypeDefinition, ProjectPainPointType, project_type_ids=[r.pain_point_type_id for r in rows]
            )
            if typed_by_project_type else {}
        )
        out = []
        for r in rows:
            facets = {"status": status_facet(r.status.value, status_labels)}
            if typed_by_project_type:
                facets["pain_point_type"] = types.get(("project", r.pain_point_type_id), ("", ""))
            out.append(ArtefactSummary(
                id=r.id, project_id=r.project_id, label=label(r), status=r.status.value,
                facets=facets,
            ))
        return out

    def get(db: Session, record_id: UUID) -> ArtefactSummary | None:
        row = db.get(model, record_id)
        return None if row is None else build(db, [row])[0]

    def list_for_project(db: Session, project_id: UUID) -> list[ArtefactSummary]:
        # query-order-ok: the summaries are sorted by label below
        rows = db.scalars(select(model).where(model.project_id == project_id, live_flat(artefact_type, model.status))).all()
        return sorted(build(db, rows), key=lambda s: s.label.lower())

    def get_many_in_project(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
        # query-order-ok: the caller keys the summaries by id
        rows = db.scalars(select(model).where(model.id.in_(ids), model.project_id == project_id)).all()
        return build(db, rows)

    return ArtefactSummaryProvider(
        get=get, list_for_project=list_for_project, get_many_in_project=get_many_in_project, browse_levels=levels,
    )


def _versioned_provider(
    artefact_type: str, model: Any, version_model: Any, fk_name: str, label_attr: str, status_labels: dict[str, str]
) -> ArtefactSummaryProvider:
    """Provider for a versioned record that can be org- or project-owned
    (`Strategy`, `GuidingPrinciple`); label and status come
    from the current version.

    Args:
        artefact_type: The registered record type (its dropped states leave the project's list).
        model: The record model (has `id`, `project_id`, `organization_id`).
        version_model: Its version model (has `valid_to`, `status`, and `label_attr`).
        fk_name: The version model's foreign-key attribute to the record.
        label_attr: The version attribute holding the display name.
        status_labels: Display labels for the status values (the finder's status facet).

    Returns:
        The provider.
    """
    fk = getattr(version_model, fk_name)

    def summary(row: Any, version: Any) -> ArtefactSummary:
        return ArtefactSummary(
            id=row.id, project_id=row.project_id, organization_id=row.organization_id,
            label=f"{row.unique_code} {getattr(version, label_attr)}", status=version.status.value,
            facets={"status": status_facet(version.status.value, status_labels)},
        )

    def query(*conditions: Any):
        return select(model, version_model).join(version_model, fk == model.id).where(
            version_model.valid_to.is_(None), *conditions
        )

    def get(db: Session, record_id: UUID) -> ArtefactSummary | None:
        pair = db.execute(query(model.id == record_id)).first()
        return None if pair is None else summary(*pair)

    def visible_to(db: Session, project_id: UUID) -> Any:
        """The project's own records and its organisation's."""
        organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
        return or_(model.project_id == project_id, model.organization_id == organization_id)

    def list_for_project(db: Session, project_id: UUID) -> list[ArtefactSummary]:
        pairs = db.execute(query(visible_to(db, project_id), live_flat(artefact_type, version_model.status))).all()
        return sorted((summary(*p) for p in pairs), key=lambda s: s.label.lower())

    def get_many_in_project(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
        return [summary(*p) for p in db.execute(query(model.id.in_(ids), visible_to(db, project_id))).all()]

    def list_for_organization(db: Session, organization_id: UUID) -> list[ArtefactSummary]:
        return [summary(*p) for p in db.execute(query(model.organization_id == organization_id)).all()]

    return ArtefactSummaryProvider(
        get=get, list_for_project=list_for_project, get_many_in_project=get_many_in_project,
        browse_levels=_STATUS_LEVELS, list_for_organization=list_for_organization,
    )


_STATUS_LEVELS = (BrowseLevel("status", "Status"),)

ARTEFACT_SUMMARY_PROVIDERS: dict[str, ArtefactSummaryProvider] = {
    "strategy": _versioned_provider("strategy", Strategy, StrategyVersion, "strategy_id", "title", LIFECYCLE_STATUS_LABEL),
    "guiding_principle": _versioned_provider(
        "guiding_principle", GuidingPrinciple, GuidingPrincipleVersion, "guiding_principle_id", "name", LIFECYCLE_STATUS_LABEL
    ),
    "pain_point": _simple_provider(
        "pain_point", PainPoint, lambda p: f"{p.unique_code} {p.title}", PAIN_POINT_STATUS_LABEL, (BrowseLevel("pain_point_type",
            "Pain point type"),),
        typed_by_project_type=True,
    ),
    "open_question": _simple_provider(
        "open_question", OpenQuestion, lambda q: f"{q.unique_code} {_truncate(q.question)}", OPEN_QUESTION_STATUS_LABEL, _STATUS_LEVELS
    ),
}
