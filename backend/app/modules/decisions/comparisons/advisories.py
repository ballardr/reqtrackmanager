"""
Module: modules.decisions.comparisons.advisories

What the approver of a Decision is told about the options comparisons it is linked to.

Responsibilities:
- `APPROVAL_ADVISORIES`: the provider `ModuleDefinition.approval_advisories` registers.

Design decisions:
- A comparison supports a Decision through any link between the two. The links that name the Decision as an option or as the source
  of a criterion are left out, because there the comparison is about the Decision and does not support it.
- Whether a Concluded comparison is enough follows the setting of the comparison's own project, as every rule that asks for an
  approved record does. Where that project does not use approval, Concluded is the last step and is enough.
- A comparison the approver may not view is not mentioned, not even as a number.

Dependencies: `services.link_graph` (who may view), `services.lifecycles`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.references import LINK_NAMES, Names
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, COMPARISON_SUBCOMPONENT_KEY, DECISION_ARTEFACT_TYPE
from app.modules.seams import ApprovalAdvisory, ApprovalAdvisoryProvider
from app.services.lifecycles import approved_states_in, lifecycle_for

_CONCLUDED, _APPROVED = ComparisonStatus.CONCLUDED.value, ComparisonStatus.APPROVED.value
_UNFINISHED = frozenset({ComparisonStatus.DRAFT.value, ComparisonStatus.IN_PROGRESS.value})


def _linked_comparisons(db: Session, decision_id: uuid.UUID) -> list[uuid.UUID]:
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


def _is_enough(db: Session, project_id: uuid.UUID, state: str) -> bool:
    """Whether a comparison of the project in `state` may be relied on as an approved record."""
    if state in (approved_states_in(db, project_id, COMPARISON_ARTEFACT_TYPE) or ()):
        return True
    lifecycle = lifecycle_for(db, project_id, COMPARISON_ARTEFACT_TYPE)
    return state == _CONCLUDED and lifecycle is not None and _APPROVED in lifecycle.disabled


def _decision_advisories(
    db: Session, project: Project, _artefact_type: str, record_id: uuid.UUID, viewer: User,
) -> list[ApprovalAdvisory]:
    """`ApprovalAdvisoryProvider.advisories` for a Decision, by the comparison's code."""
    ids = _linked_comparisons(db, record_id)
    if not ids:
        return []
    names = Names(db, project, viewer.id)
    found: list[ApprovalAdvisory] = []
    for summary in names.visible([(COMPARISON_ARTEFACT_TYPE, i) for i in ids]).values():
        home, state = summary.project_id or project.id, summary.status or ""
        if _is_enough(db, home, state):
            continue
        shown = names.label(summary)
        if state == _CONCLUDED:
            code, text = "comparison_not_approved", f"{shown} is concluded and has not been approved."
        elif state in _UNFINISHED:
            code, text = "comparison_not_concluded", f"{shown} has not been concluded."
        else:
            code, text = "comparison_ended", f"{shown} is {COMPARISON_STATUS_LABEL.get(state, state)}."
        found.append(ApprovalAdvisory(code, text, COMPARISON_ARTEFACT_TYPE, summary.id, home))
    return sorted(found, key=lambda advisory: advisory.text)


APPROVAL_ADVISORIES = (
    ApprovalAdvisoryProvider(
        "linked_comparisons", frozenset({DECISION_ARTEFACT_TYPE}), _decision_advisories, COMPARISON_SUBCOMPONENT_KEY,
    ),
)
