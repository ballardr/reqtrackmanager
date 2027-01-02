"""
Module: services.record_rights_core

What a person may do to a record of a core type, for its page (`services.record_rights`), and why a core type states none.

Responsibilities:
- `CORE_RECORD_RIGHTS`: the providers by record type, beside each module's `ModuleDefinition.record_rights`.
- `CORE_NO_RECORD_RIGHTS`: the types whose page reads what the person may do elsewhere, with the reason.

Design decisions:
- A right calls the check the type's routes enforce, so the page and the routes cannot disagree.

Dependencies: `services.actions` (the action-editing roles), `modules.seams`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.seams import RecordRightsProvider
from app.services.actions import may_edit_actions
from app.services.record_rights import names


def _action(db: Session, user: User, project: Project, record_id: uuid.UUID) -> frozenset[str]:
    """Edit: the fields, the results and the files."""
    return names(edit=may_edit_actions(db, user, project.id))


CORE_RECORD_RIGHTS: dict[str, RecordRightsProvider] = {
    "requirement_action": RecordRightsProvider(frozenset({"edit"}), _action),
}

CORE_NO_RECORD_RIGHTS: dict[str, str] = {
    "requirement": "Its page reads the person's project roles and the approval status of the requirement.",
    "change_request": "Its page reads the person's project roles and the approval status of the request.",
}
