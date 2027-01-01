"""
Module: modules.decisions.comparisons.support

The options comparisons that support a Decision: those linked to it, as the Decision's page and its approver are told of them.

Responsibilities:
- `supporting_comparison_ids`: which comparisons support a Decision.
- `supporting_comparisons`: those a reader may view, each with its status and what it recommends.

Design decisions:
- A comparison supports a Decision through any link between the two. The links that name the Decision as an option or as the source
  of a criterion are left out, because there the comparison is about the Decision and does not support it.
- A comparison the reader may not view is left out and not counted, because its existence is not theirs to know.

Dependencies: `references.Names` (who may view).
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.decisions.comparisons.models import ComparisonOption, OptionsComparison
from app.modules.decisions.comparisons.references import LINK_NAMES, Names, record_codes
from app.modules.decisions.comparisons.schemas import RecommendedOption, SupportingComparison
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, DECISION_ARTEFACT_TYPE


def supporting_comparison_ids(db: Session, decision_id: uuid.UUID) -> list[uuid.UUID]:
    """The comparisons linked to the Decision in either direction, except those that are about it."""
    link = ArtefactLink
    rows = db.execute(  # query-order-ok: a set, sorted below
        select(link.source_type, link.source_id, link.target_id)
        .outerjoin(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == link.link_type_id)
        .where(
            or_(
                and_(
                    link.source_type == COMPARISON_ARTEFACT_TYPE, link.target_type == DECISION_ARTEFACT_TYPE,
                    link.target_id == decision_id,
                ),
                and_(
                    link.source_type == DECISION_ARTEFACT_TYPE, link.source_id == decision_id,
                    link.target_type == COMPARISON_ARTEFACT_TYPE,
                ),
            ),
            or_(
                RequirementLinkTypeDefinition.id.is_(None),
                RequirementLinkTypeDefinition.forward_name.not_in(list(LINK_NAMES.values())),
            ),
        )
    ).tuples()
    return sorted({source_id if source == COMPARISON_ARTEFACT_TYPE else target_id for source, source_id, target_id in rows}, key=str)


def supporting_comparisons(db: Session, project: Project, viewer: User, decision_id: uuid.UUID) -> list[SupportingComparison]:
    """The comparisons that support a Decision and that the viewer may view, by code.

    Args:
        db: Active session (read only).
        project: The Decision's project.
        viewer: Who reads the list.
        decision_id: The Decision.
    """
    ids = supporting_comparison_ids(db, decision_id)
    seen = Names(db, project, viewer.id).visible([(COMPARISON_ARTEFACT_TYPE, i) for i in ids])
    shown = [record_id for _, record_id in seen]
    recommended: dict[uuid.UUID, list[RecommendedOption]] = {}
    for comparison_id, option_id, label in db.execute(
        select(ComparisonOption.comparison_id, ComparisonOption.id, ComparisonOption.label)
        .where(ComparisonOption.comparison_id.in_(shown), ComparisonOption.is_recommended.is_(True))
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ).tuples():
        recommended.setdefault(comparison_id, []).append(RecommendedOption(id=option_id, label=label))
    codes = record_codes(db, shown, recommended_only=True)
    rows = db.execute(
        select(OptionsComparison, Project).join(Project, Project.id == OptionsComparison.project_id)
        .where(OptionsComparison.id.in_(shown)).order_by(OptionsComparison.unique_code, OptionsComparison.id)
    ).tuples()
    return [
        SupportingComparison(
            id=comparison.id, project_id=comparison.project_id, unique_code=comparison.unique_code, title=comparison.title,
            status=comparison.status, recommendation=comparison.recommendation, recommended_options=recommended.get(comparison.id, []),
            record_codes=codes.get(comparison.id, []),
            from_project_id=None if home.id == project.id else home.id, from_project_name=None if home.id == project.id else home.name,
            from_project_code=None if home.id == project.id else home.code,
        )
        for comparison, home in rows
    ]
