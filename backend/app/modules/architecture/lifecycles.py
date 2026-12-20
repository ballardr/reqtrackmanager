"""
Module: modules.architecture.lifecycles

The status path of an element, a connection, a diagram and a state machine diagram as `LifecycleDefinition`s, so a project
can turn off Proposed and an organisation can require it (`services.lifecycles`), and so the settings, the move check and
the record's offered moves all read one source.

Responsibilities:
- Build each definition from `transitions.STATUS_MOVES` (the one map of legal moves) with the formal labels.
- Declare Proposed optional; Active is the end of the path (Withdrawn and Rejected are off it); nothing is gated, because
  no move needs a second person's decision.
- `ProjectMoves`: the moves a record in a status may make in a project, once the project's turned-off states are
  stepped over (what a record's "Change status" menu offers and the move endpoints accept), resolved once per project.

Design decisions:
- The step entry check of a type is the right its status endpoint demands (the Architect role or the type's manage
  permission), so a skip of steps never lets a person pass a step they could not enter.
- An organisation-owned element has no project to configure, so it keeps the full map.

Dependencies: `transitions`, `labels`, `_shared` (the role check), `services.lifecycles`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.architecture import _shared
from app.modules.architecture.enums import RecordStatus
from app.modules.architecture.labels import RECORD_STATUS_LABEL
from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureDiagram,
    ArchitectureElement,
    ArchitectureStateMachineDiagram,
)
from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    DIAGRAM_ARTEFACT_TYPE,
    ELEMENT_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
)
from app.modules.architecture.transitions import STATUS_MOVES, allowed_moves
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    StateAccess,
)
from app.services.lifecycles import ResolvedLifecycle, lifecycle_for, next_states, table_from_enum

_PATH = ("draft", "proposed", "active", "withdrawn")


def _entry_guard(permission: str) -> Callable[[Session, User, Project, uuid.UUID, str], None]:
    """The step entry check of a type whose status endpoint needs `permission` (or the Architect role)."""

    def guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
        _shared.require_architect(db, user, project, permission)

    return guard


def _access(model: type, artefact_type: str) -> StateAccess:
    """The `StateAccess` of one Architecture record type: its status is a column on the record and moves through the type's
    own status function with `via_withdrawal`, which leaves the overlay and the audit event to `services.withdrawal`.

    Args:
        model: The record model (element, connection, diagram or state machine diagram).
        artefact_type: Its registered type.
    """

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        record = db.get(model, record_id)
        return None if record is None else record.status

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        from app.modules.architecture import diagrams, records, state_machines
        from app.modules.architecture.records import ElementOwner, RuleError

        record = db.get(model, record_id)
        if record is None:
            raise ValueError("The record does not exist.")
        status = RecordStatus(target)
        try:
            if artefact_type == ELEMENT_ARTEFACT_TYPE:
                owner = ElementOwner.of_project(db.get(Project, record.project_id)) if record.project_id else (
                    ElementOwner.of_organization(db.get(Organization, record.organization_id))
                )
                records.change_element_status(db, owner, user, record_id, record.version, status, via_withdrawal=True)
            elif artefact_type == CONNECTION_ARTEFACT_TYPE:
                records.change_connection_status(
                    db, db.get(Project, record.project_id), user, record_id, record.version, status, via_withdrawal=True,
                )
            elif artefact_type == DIAGRAM_ARTEFACT_TYPE:
                diagrams.change_diagram_status(db, record.project_id, user, record_id, record.version, status, via_withdrawal=True)
            else:
                state_machines.change_state_machine_status(
                    db, db.get(Project, record.project_id), user, record_id, record.version, status, via_withdrawal=True,
                )
        except RuleError as exc:
            raise ValueError(str(exc)) from exc

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        record = db.get(model, record_id)
        return record is not None and record.is_archived

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        from app.modules.architecture.records import set_archive_flag

        record = db.get(model, record_id)
        if record is not None:
            set_archive_flag(record, user, archived)

    return StateAccess(current=current, move=move, is_archived=is_archived, set_archived=set_archived)


def _organization_guard(db: Session, user: User, organization_id: uuid.UUID, record_id: uuid.UUID, state: str) -> None:
    """The entry check of an organisation-owned element: the Architecture organisation administrator role."""
    _shared.require_architecture_org_admin(db, user, organization_id=organization_id)


def _definition(label: str, permission: str, model: type, artefact_type: str) -> LifecycleDefinition:
    return LifecycleDefinition(
        label=label, path=_PATH, transitions=table_from_enum(STATUS_MOVES), labels=RECORD_STATUS_LABEL,
        optional=("proposed",), entry_guard=_entry_guard(permission), record_model=model,
        organization_entry_guard=_organization_guard if artefact_type == ELEMENT_ARTEFACT_TYPE else None,
        access=_access(model, artefact_type),
        state_kinds={
            "active": STATE_KIND_APPROVED, "rejected": STATE_KIND_REJECTED, "withdrawn": STATE_KIND_WITHDRAWN,
        },
    )


LIFECYCLES: dict[str, LifecycleDefinition] = {
    ELEMENT_ARTEFACT_TYPE: _definition("Element", _shared.ELEMENT_MANAGE_PERMISSION, ArchitectureElement, ELEMENT_ARTEFACT_TYPE),
    CONNECTION_ARTEFACT_TYPE: _definition(
        "Connection", _shared.CONNECTION_MANAGE_PERMISSION, ArchitectureConnection, CONNECTION_ARTEFACT_TYPE,
    ),
    DIAGRAM_ARTEFACT_TYPE: _definition("Diagram", _shared.DIAGRAM_MANAGE_PERMISSION, ArchitectureDiagram, DIAGRAM_ARTEFACT_TYPE),
    STATE_MACHINE_ARTEFACT_TYPE: _definition(
        "State machine diagram", _shared.STATE_MACHINE_MANAGE_PERMISSION, ArchitectureStateMachineDiagram,
        STATE_MACHINE_ARTEFACT_TYPE,
    ),
}


class ProjectMoves:
    """The moves a record may make, resolved once per project for a list of records of one type.

    Attributes:
        db: Active session (read only).
        artefact_type: The record type.
    """

    def __init__(self, db: Session, artefact_type: str) -> None:
        self.db = db
        self.artefact_type = artefact_type
        self._resolved: dict[uuid.UUID, ResolvedLifecycle] = {}

    def of(self, project_id: uuid.UUID | None, status: str) -> list[str]:
        """The statuses a record in `status` may be moved to in `project_id`.

        Args:
            project_id: The record's project, `None` for an organisation-owned element, which keeps the full map.
            status: The record's current status.

        Returns:
            The legal next statuses in the order of `transitions.STATUS_MOVES` (the menu order), with a turned-off status
            replaced by the statuses beyond it, and without Withdrawn (made with the Withdraw action).
        """
        if project_id is None:
            return allowed_moves(status)
        if project_id not in self._resolved:
            self._resolved[project_id] = lifecycle_for(self.db, project_id, self.artefact_type)
        effective = next_states(self._resolved[project_id], status)
        listed = allowed_moves(status)
        moves = [m for m in listed if m in effective] + [m for m in effective if m not in listed]
        return [m for m in moves if m != RecordStatus.WITHDRAWN.value]
