"""
Module: modules.context_strategy.rights

What a person may do to a Strategy, Guiding Principle, Pain Point or Open Question, for its page
(`ModuleDefinition.record_rights`).

Responsibilities:
- `RECORD_RIGHTS`: the providers by record type.

Design decisions:
- Each right calls the check the routes enforce (`_shared`), so the page and the routes cannot disagree.
- A Strategy or Guiding Principle the organisation owns is changed from the organisation's own page only, so nothing is held
  on it in a project.
- Whether the creator must leave an approval to somebody else is not a right: the page reads it with the approval status.

Dependencies: `_shared` (the checks), `services.record_rights`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.context_strategy import _shared as sh
from app.modules.context_strategy.enums import GuidingPrincipleScope, StrategyScope
from app.modules.context_strategy.models import GuidingPrinciple, OpenQuestion, PainPoint, Strategy
from app.modules.context_strategy.service import (
    GUIDING_PRINCIPLE_ARTEFACT_TYPE,
    OPEN_QUESTION_ARTEFACT_TYPE,
    PAIN_POINT_ARTEFACT_TYPE,
    STRATEGY_ARTEFACT_TYPE,
)
from app.modules.seams import RecordRightsProvider
from app.services.record_rights import is_allowed, names

EDIT, SUBMIT, APPROVE, DECIDE, ACCEPT, RESOLVE = "edit", "submit", "approve", "decide", "accept", "resolve"


def _strategy_rights(
    db: Session, user: User, strategy: Strategy, scope: StrategyScope, organization_id: uuid.UUID, project_id: uuid.UUID | None,
) -> frozenset[str]:
    """Edit (content and files), propose and submit for review, and approve (return, supersede, retire too)."""
    edit = is_allowed(sh.require_manage_role, db, user, scope, organization_id=organization_id, project_id=project_id)
    return names(
        edit=edit, submit=edit or user.id == strategy.creator_id,
        approve=is_allowed(
            sh.require_approve_permission, db, user, scope, organization_id=organization_id, project_id=project_id, strategy=strategy,
        ),
    )


def _strategy(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """The rights on a Strategy of the project."""
    strategy = db.get(Strategy, record_id)
    if strategy is None or strategy.project_id != project.id:
        return frozenset()
    return _strategy_rights(db, user, strategy, StrategyScope.PROJECT, project.organization_id, project.id)


def _organization_strategy(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID) -> frozenset[str]:
    """The rights on a Strategy of the organisation."""
    strategy = db.get(Strategy, record_id)
    if strategy is None or strategy.project_id is not None:
        return frozenset()
    return _strategy_rights(db, user, strategy, StrategyScope.ORGANIZATION, organization_id, None)


def _principle_rights(
    db: Session, user: User, principle: GuidingPrinciple, scope: GuidingPrincipleScope, organization_id: uuid.UUID,
    project_id: uuid.UUID | None,
) -> frozenset[str]:
    """Edit (content and files), propose, and approve (return, supersede, retire too)."""
    edit = is_allowed(
        sh.require_guiding_principle_manage_role, db, user, scope, organization_id=organization_id, project_id=project_id,
    )
    return names(
        edit=edit, submit=edit or user.id == principle.creator_id,
        approve=is_allowed(
            sh.require_guiding_principle_approve_permission, db, user, scope, organization_id=organization_id, project_id=project_id,
        ),
    )


def _principle(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """The rights on a Guiding Principle of the project."""
    principle = db.get(GuidingPrinciple, record_id)
    if principle is None or principle.project_id != project.id:
        return frozenset()
    return _principle_rights(db, user, principle, GuidingPrincipleScope.PROJECT, project.organization_id, project.id)


def _organization_principle(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID) -> frozenset[str]:
    """The rights on a Guiding Principle of the organisation."""
    principle = db.get(GuidingPrinciple, record_id)
    if principle is None or principle.project_id is not None:
        return frozenset()
    return _principle_rights(db, user, principle, GuidingPrincipleScope.ORGANIZATION, organization_id, None)


def _pain_point(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, scores, removal of files), decide (triage, reject, mark as duplicate, address, close) and accept."""
    pain_point = db.get(PainPoint, record_id)
    if pain_point is None or pain_point.project_id != project.id:
        return frozenset()
    return names(
        edit=sh.can_manage_pain_points(db, user, organization_id=project.organization_id, project_id=project.id),
        decide=sh.pain_point_decide_allowed(db, user, organization_id=project.organization_id, project_id=project.id),
        accept=is_allowed(sh.require_pain_point_acceptor, db, user, organization_id=project.organization_id, project_id=project.id),
    )


def _open_question(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, investigation, removal of files) and resolve."""
    question = db.get(OpenQuestion, record_id)
    if question is None or question.project_id != project.id:
        return frozenset()
    return names(
        edit=is_allowed(
            sh.require_open_question_manage_role, db, user, organization_id=project.organization_id, project_id=project.id,
        ),
        resolve=is_allowed(
            sh.require_open_question_resolve_permission, db, user, organization_id=project.organization_id, project_id=project.id,
        ),
    )


RECORD_RIGHTS = {
    STRATEGY_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, SUBMIT, APPROVE}), _strategy, _organization_strategy),
    GUIDING_PRINCIPLE_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, SUBMIT, APPROVE}), _principle, _organization_principle),
    PAIN_POINT_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, DECIDE, ACCEPT}), _pain_point),
    OPEN_QUESTION_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, RESOLVE}), _open_question),
}
