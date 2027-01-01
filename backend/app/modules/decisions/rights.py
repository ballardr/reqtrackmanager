"""
Module: modules.decisions.rights

What a person may do to a Decision or an options comparison, for its page (`ModuleDefinition.record_rights`).

Responsibilities:
- `RECORD_RIGHTS`: the providers by record type.

Design decisions:
- Each right is the check the routes enforce, called here and not restated, so the page and the routes cannot disagree.
- Whether the creator must leave an approval to somebody else is not a right: the page reads it with the approval status.

Dependencies: `edits` and `comparisons.service` (the checks), `services.approval_policy`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.decisions import edits
from app.modules.decisions.comparisons import service as comparisons
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.models import Decision
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, DECISION_ARTEFACT_TYPE, decision_type_names
from app.modules.seams import RecordRightsProvider
from app.services import approval_policy

EDIT, SUBMIT, APPROVE, SAVE_TEMPLATE = "edit", "submit", "approve", "save_template"


def _names(**held: bool) -> frozenset[str]:
    """The names of the rights that are held."""
    return frozenset(name for name, has in held.items() if has)


def _decision(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files, supersession), submit for review, and approve or reject."""
    decision = db.get(Decision, record_id)
    if decision is None:
        return frozenset()
    return _names(
        edit=edits.user_is_decision_owner(db, user, project),
        submit=edits.may_submit(db, user, project, decision),
        approve=approval_policy.may_approve(
            db, user, artefact_type=DECISION_ARTEFACT_TYPE, organization_id=project.organization_id, project_id=project.id,
            subtype=decision_type_names(db, [decision.decision_type_id]).get(decision.decision_type_id),
        ),
    )


def _comparison(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files, start, conclude, reopen), approve or return, and replace the template of the type."""
    comparison = db.get(OptionsComparison, record_id)
    if comparison is None:
        return frozenset()
    return _names(
        edit=comparisons.may_edit(db, user, project, comparison),
        approve=comparisons.may_approve(db, user, project, comparison),
        save_template=comparisons.may_manage(db, user, project),
    )


RECORD_RIGHTS = {
    DECISION_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, SUBMIT, APPROVE}), _decision),
    COMPARISON_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, APPROVE, SAVE_TEMPLATE}), _comparison),
}
