"""
Module: modules.risk_management.rights

What a person may do to a Risk, for its page (`ModuleDefinition.record_rights`).

Responsibilities:
- `RECORD_RIGHTS`: the provider by record type.

Design decisions:
- Each right calls the check the routes enforce (`_shared`, `services.review_engine`), so the page and the routes cannot
  disagree. The risk's owner may assess its treatments and record a review without the right to edit it.

Dependencies: `_shared` and `service` (the checks and the current version), `services.review_engine`, `services.record_rights`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.risk_management import _shared as sh
from app.modules.risk_management.models import Risk
from app.modules.risk_management.service import RISK_ARTEFACT_TYPE, get_current_risk_version
from app.modules.seams import RecordRightsProvider
from app.services import review_engine
from app.services.principals import principal_ref
from app.services.record_rights import is_allowed, names

EDIT, ACCEPT, ASSESS, REVIEW = "edit", "accept", "assess", "review"


def _risk(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit (content, files and every move but acceptance), accept, assess the treatments, and record a review."""
    risk = db.get(Risk, record_id)
    if risk is None or risk.project_id != project.id:
        return frozenset()
    version = get_current_risk_version(db, risk.id)
    edit = is_allowed(sh.require_risk_manage, db, user, project)
    owner = sh.is_risk_owner(db, version, user.id)
    return names(
        edit=edit, accept=is_allowed(sh.require_risk_accept, db, user, project), assess=edit or owner,
        review=edit or owner or review_engine.may_review_as_default_owner(
            db, user.id, project.id, RISK_ARTEFACT_TYPE, principal_ref(version.owner_type, version.owner_id),
        ),
    )


RECORD_RIGHTS = {RISK_ARTEFACT_TYPE: RecordRightsProvider(frozenset({EDIT, ACCEPT, ASSESS, REVIEW}), _risk)}
