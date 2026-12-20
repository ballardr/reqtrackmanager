"""
Module: modules.stakeholders.lifecycles

The status path of a Persona, a Stakeholder and a Stakeholder Need as `LifecycleDefinition`s, so the lifecycle engine
(`services.lifecycles`) holds every state path of the product and every status move goes through one check.

Responsibilities:
- Build each definition from the type's `ALLOWED_TRANSITIONS` in `service` (one source) with the formal labels.
- Declare the path Draft, Active with Withdrawn off the path. Active is the in-force (`approved` kind) state, as there is no
  approval step; no state is optional and none is gated, because no move needs a second person's decision.
- Give each type the step entry check its status endpoints make, so a skip of steps could never pass a step the person
  could not enter.

Design decisions:
- A Persona or Stakeholder owned by the organisation has no project to configure and keeps the full path; the entry
  check is the project-scope owner role, the right the project routes demand.

Dependencies: `service` (the transition maps), `labels`, `_shared`, `_stakeholder_shared`, `_need_shared` (the role checks),
`services.lifecycles`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import STATE_KIND_APPROVED, STATE_KIND_WITHDRAWN, LifecycleDefinition, StateAccess
from app.modules.stakeholders import _need_shared, _shared, _stakeholder_shared
from app.modules.stakeholders import service as s
from app.modules.stakeholders.enums import NeedStatus, PersonaScope, PersonaStatus, StakeholderScope, StakeholderStatus
from app.modules.stakeholders.labels import RECORD_STATUS_LABEL
from app.modules.stakeholders.models import Persona, Stakeholder, StakeholderNeed
from app.services.lifecycles import check_move, table_from_enum
from app.services.rbac import lock_row_for_update

_PATH = ("draft", "active")


def _persona_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) a person who may not manage Personas in the project."""
    _shared.require_persona_manage(db, user, PersonaScope.PROJECT, organization_id=project.organization_id, project_id=project.id)


def _stakeholder_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) a person who may not manage Stakeholders in the project."""
    _stakeholder_shared.require_stakeholder_manage(
        db, user, StakeholderScope.PROJECT, organization_id=project.organization_id, project_id=project.id,
    )


def _need_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) a person who may not manage Stakeholder Needs in the project."""
    _need_shared.require_need_manage(db, user, project)


def _persona_org_guard(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) a person who may not manage the organisation's Personas."""
    _shared.require_persona_manage(db, user, PersonaScope.ORGANIZATION, organization_id=organization_id, project_id=None)


def _stakeholder_org_guard(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) a person who may not manage the organisation's Stakeholders."""
    _stakeholder_shared.require_stakeholder_manage(
        db, user, StakeholderScope.ORGANIZATION, organization_id=organization_id, project_id=None,
    )


def _access(
    model: type, artefact_type: str, current_version: Callable[[Session, uuid.UUID], Any],
    apply_version: Callable[..., Any], allowed: dict, status_enum: type,
) -> StateAccess:
    """The `StateAccess` of one of the three types: they share the shape (a versioned record whose status is on the version,
    a `project_id` and an archive flag), so one builder serves them.

    Args:
        model: The record model.
        artefact_type: The registered type.
        current_version: `(db, record id)` to the current version.
        apply_version: The type's `apply_*_new_version(db, record, version, actor, *, changes, change_note)`.
        allowed: The type's transition table.
        status_enum: The type's status enum.
    """

    def row(db: Session, record_id: uuid.UUID) -> Any:
        """The record, or a `ValueError` the endpoint reports as a refused move when it does not exist."""
        found = db.get(model, record_id)
        if found is None:
            raise ValueError("The record does not exist.")
        return found

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        return None if db.get(model, record_id) is None else current_version(db, record_id).status.value

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        record = row(db, record_id)
        lock_row_for_update(db, model, record_id)
        version = current_version(db, record_id)
        new_status = status_enum(target)
        if new_status not in allowed[version.status]:
            raise ValueError(f"Cannot move from '{version.status.value}' to '{target}'.")
        check_move(db, record.project_id, artefact_type, version.status.value, target, record_id=record_id)
        apply_version(db, record, version, user, changes={"status": new_status}, change_note=note or "")

    def version_id(db: Session, record_id: uuid.UUID) -> uuid.UUID:
        return current_version(db, record_id).id

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        return bool(row(db, record_id).is_archived)

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        s.set_archive_flag(row(db, record_id), user, archived)

    return StateAccess(
        current=current, move=move, version_id=version_id, is_archived=is_archived, set_archived=set_archived,
    )


def _definition(
    label: str, transitions: dict, guard: Callable[[Session, User, Project, uuid.UUID, str], None],
    org_guard: Callable[[Session, User, uuid.UUID, uuid.UUID, str], None] | None, model: type, access: StateAccess,
) -> LifecycleDefinition:
    return LifecycleDefinition(
        label=label, path=_PATH, transitions=table_from_enum(transitions), labels=RECORD_STATUS_LABEL, entry_guard=guard,
        organization_entry_guard=org_guard, record_model=model, access=access,
        state_kinds={"active": STATE_KIND_APPROVED, "withdrawn": STATE_KIND_WITHDRAWN},
    )


LIFECYCLES: dict[str, LifecycleDefinition] = {
    s.PERSONA_ARTEFACT_TYPE: _definition(
        "Persona", s.PERSONA_ALLOWED_TRANSITIONS, _persona_guard, _persona_org_guard, Persona,
        _access(
            Persona, s.PERSONA_ARTEFACT_TYPE, s.get_current_persona_version, s.apply_persona_new_version,
            s.PERSONA_ALLOWED_TRANSITIONS, PersonaStatus,
        ),
    ),
    s.STAKEHOLDER_ARTEFACT_TYPE: _definition(
        "Stakeholder", s.STAKEHOLDER_ALLOWED_TRANSITIONS, _stakeholder_guard, _stakeholder_org_guard, Stakeholder,
        _access(
            Stakeholder, s.STAKEHOLDER_ARTEFACT_TYPE, s.get_current_stakeholder_version, s.apply_stakeholder_new_version,
            s.STAKEHOLDER_ALLOWED_TRANSITIONS, StakeholderStatus,
        ),
    ),
    s.NEED_ARTEFACT_TYPE: _definition(
        "Stakeholder Need", s.NEED_ALLOWED_TRANSITIONS, _need_guard, None, StakeholderNeed,
        _access(
            StakeholderNeed, s.NEED_ARTEFACT_TYPE, s.get_current_need_version, s.apply_need_new_version,
            s.NEED_ALLOWED_TRANSITIONS, NeedStatus,
        ),
    ),
}
