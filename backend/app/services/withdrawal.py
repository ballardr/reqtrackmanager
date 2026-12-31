"""
Module: services.withdrawal

The one code path that ends a record of any registered type and brings it back: Withdraw, Abandon, Reinstate, Restart and
Reopen, over the standard end states (`modules.registry.STATE_KINDS`).

Responsibilities:
- `withdraw`: an approved record (a state of kind `approved`) moves to the type's Withdrawn state with a reason, an
  optional note and an optional successor.
- `abandon`: a record in a working state (draft, under review or in progress) moves to the type's Abandoned state with a
  reason and an optional note; nothing was in force, so no approval applies.
- `reinstate`: a Withdrawn record returns to the state it was in, inside the reinstate window, with a comment.
- `restart`: a Withdrawn record is started again as a copy that carries the links (the Withdrawn record is left as it was);
  a Rejected or Abandoned record, or a record of a type that cannot be copied, returns to the start of its path.
- `reopen`: a Completed record returns to a state its type allows after completion.
- `archive_record` / `unarchive_record`: the released archive calls, accepted as Abandon or Withdraw and their reversal.
- Keep the overlay (`RecordOutcome`) and write one audit event per move, with what the overlay held.
- Link a named successor to the ended record with the typed Supersedes link (`services.supersession_links`), in the same
  transaction, for each type whose module seeds that link; any other type keeps the successor on the overlay only.
- `reinstate_window`: how many days after a withdrawal a record may still be reinstated, merged from the sources that apply.

Design decisions:
- The move itself is the type's own transition (`LifecycleDefinition.access.move`), so version, audit event, side effects
  and `services.lifecycles.check_move` (a project's turned-off states, an organisation's requirements, the baseline
  checks) apply exactly as for any other move; this module adds the standard preconditions, the overlay and the audit.
- Withdraw is reachable only from a state of kind `approved` and Abandon only from a working state; anything else is refused
  (409). The right to end a record is the type's entry guard for the state entered, and the right to reinstate is its guard
  for the state entered, so an approval right and approval separation apply as they do to approving.
- The reinstate window is the shortest of the sources that set one (the organisation's, the nearest project's, and the
  governance profiles'), `0` meaning never and no value from any source meaning the server default of seven days.
- A Superseded record is not reinstated while its successor is in force: two records would both claim to be current.
- A Withdrawn record may have been relied on, so its Restart makes a new record (the old one and the marks on the links
  to it stay as they were); a Rejected or Abandoned record was never relied on, so it simply starts again.
- Nothing here commits or sends mail; the route owns the transaction.

Dependencies: `modules.registry` (definitions, kinds), `services.end_reasons`, `services.lifecycles`, `services.audit`,
`services.project_hierarchy`, `services.record_copy`, `services.link_authoring`, `services.supersession_links`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.record_outcome import (
    OUTCOME_NOTE_LIMIT,
    OrganizationReinstateWindow,
    ProjectReinstateWindow,
    RecordOutcome,
)
from app.models.user import User
from app.modules.registry import (
    END_STATE_KINDS,
    STATE_KIND_ABANDONED,
    STATE_KIND_APPROVED,
    STATE_KIND_COMPLETED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    ArtefactChange,
    LifecycleDefinition,
    StateAccess,
    get_lifecycles,
    get_not_abandonable_types,
    in_force_unapproved,
    working_states,
)
from app.services import link_review
from app.services.artefact_changes import notify_artefact_changed
from app.services.audit import log_event
from app.services.end_reasons import (
    END_ABANDONED,
    END_WITHDRAWN,
    REASON_OTHER,
    REASON_RETIRED,
    REASON_REVOKED,
    REASON_SUPERSEDED,
    SUCCESSOR_REASON_KINDS,
    resolve_reason,
)
from app.services.lifecycles import lifecycle_for, validated_type
from app.services.project_hierarchy import get_project_chain_ids
from app.services.rbac import is_org_admin
from app.services.supersession_links import SupersessionLink, ensure_supersession_link

#: Days after a withdrawal a record may be reinstated when no source sets a window.
DEFAULT_REINSTATE_WINDOW_DAYS = 7

AUDIT_WITHDRAWN = "withdrawn"
AUDIT_ABANDONED = "abandoned"
AUDIT_REINSTATED = "reinstated"
AUDIT_RESTARTED = "restarted"
AUDIT_REOPENED = "reopened"


@dataclass(frozen=True)
class RecordOwner:
    """Who owns a record: its project, or its organisation when it has no project.

    Attributes:
        organization_id: The owning organisation (the project's organisation for a project record).
        project_id: The owning project, `None` for a record the organisation owns.
    """

    organization_id: uuid.UUID
    project_id: uuid.UUID | None


@dataclass(frozen=True)
class ReinstateWindow:
    """The window in force for a record's owner.

    Attributes:
        days: Days after the withdrawal inside which Reinstate is allowed, `0` for never, `None` for no limit.
        source: Where it came from: `default`, `organization`, `project` or `profile`.
    """

    days: int | None
    source: str


@dataclass(frozen=True)
class EndRequest:
    """What a person gives when withdrawing or abandoning a record.

    Attributes:
        reason_id: A reason chosen from the list, or `None`.
        reason_kind: A bare reason kind, used when no id is given.
        note: Why, up to `OUTCOME_NOTE_LIMIT` characters; required for the reason Revoked.
        successor_type / successor_id: The record that replaces this one (offered for Superseded and Replaced), or `None`.
    """

    reason_id: uuid.UUID | None = None
    reason_kind: str | None = None
    note: str | None = None
    successor_type: str | None = None
    successor_id: uuid.UUID | None = None


def _access(definition: LifecycleDefinition) -> StateAccess:
    """The type's `StateAccess`.

    Raises:
        HTTPException: 409 for a type whose records have no end-state moves.
    """
    if definition.access is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} has no Withdraw, Reinstate or Restart.")
    return definition.access


def owner_of(db: Session, definition: LifecycleDefinition, record_id: uuid.UUID) -> RecordOwner:
    """The owner of a record, read from the type's record model, or through `StateAccess.project_id` for a type whose
    table names neither a project nor an organisation.

    Raises:
        HTTPException: 404 when the record does not exist.
    """
    model = definition.record_model
    record = None if model is None else db.get(model, record_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{definition.label} not found.")
    owning_project = None if definition.access is None else definition.access.project_id
    project_id = getattr(record, "project_id", None) if owning_project is None else owning_project(db, record_id)
    if project_id is not None or owning_project is not None:
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{definition.label} not found.")
        return RecordOwner(organization_id=project.organization_id, project_id=project.id)
    return RecordOwner(organization_id=record.organization_id, project_id=None)


def outcome_of(db: Session, artefact_type: str, record_id: uuid.UUID) -> RecordOutcome | None:
    """The overlay on one record, or `None`."""
    return db.scalar(
        select(RecordOutcome).where(RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id == record_id)
    )


def outcomes_for(db: Session, artefact_type: str, record_ids: list[uuid.UUID]) -> dict[uuid.UUID, RecordOutcome]:
    """The overlays of many records of one type in one query, for a list.

    Args:
        db: Active session (read only).
        artefact_type: The registered record type.
        record_ids: The records.

    Returns:
        `{record id: overlay}` for the records that have one.
    """
    if not record_ids:
        return {}
    return {
        row.artefact_id: row for row in db.scalars(
            select(RecordOutcome).where(
                RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id.in_(record_ids)
            ).order_by(RecordOutcome.created_at, RecordOutcome.id)
        )
    }


def _guard(
    db: Session, user: User, definition: LifecycleDefinition, owner: RecordOwner, record_id: uuid.UUID, state: str,
) -> None:
    """Runs the type's entry guard for `state` for the record's owner.

    Raises:
        HTTPException: 403 when the person may not enter the state; a record the organisation owns, whose type has no
            organisation guard, needs an organisation administrator.
    """
    if owner.project_id is not None:
        project = db.get(Project, owner.project_id)
        if definition.entry_guard is not None and project is not None:
            definition.entry_guard(db, user, project, record_id, state)
        return
    if definition.organization_entry_guard is not None:
        definition.organization_entry_guard(db, user, owner.organization_id, record_id, state)
    elif not is_org_admin(db, user.id, owner.organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may do this.")


def _read_state(db: Session, access: StateAccess, definition: LifecycleDefinition, record_id: uuid.UUID) -> str:
    """The record's current state.

    Raises:
        HTTPException: 404 when the record does not exist."""
    current = access.current(db, record_id)
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{definition.label} not found.")
    return current


def _target_of_kind(definition: LifecycleDefinition, current: str, kind: str) -> str | None:
    """The state of `kind` the record can move to from `current`, or `None`."""
    reachable = definition.transitions.get(current, frozenset())
    candidates = sorted(s for s, k in definition.state_kinds.items() if k == kind and s in reachable)
    return candidates[0] if candidates else None


def reinstate_state(
    db: Session, definition: LifecycleDefinition, artefact_type: str, current: str, outcome: RecordOutcome | None,
    project_id: uuid.UUID | None,
) -> str | None:
    """The state a Withdrawn record returns to: the one it was in, else an in-force state the type can return it to, one
    entered without approval first. A state the project turned off is chosen only when there is no other.

    Args:
        db: Active session (read only).
        definition: The type's lifecycle.
        artefact_type: The registered record type.
        current: The record's current state.
        outcome: The record's overlay, if it has one.
        project_id: The record's project, or `None` for a record the organisation owns.

    Returns:
        The state, or `None` when the type has no such move.
    """
    off = lifecycle_for(db, project_id, artefact_type).disabled if project_id is not None else frozenset()
    reachable = definition.transitions.get(current, frozenset())
    if outcome is not None and outcome.previous_state in reachable - off:
        return outcome.previous_state
    unapproved = in_force_unapproved(definition)
    candidates = sorted(
        (s for s in reachable if definition.state_kinds.get(s) == STATE_KIND_APPROVED),
        key=lambda s: (s in off, s not in unapproved, s),
    )
    return candidates[0] if candidates else None


def _do_move(
    db: Session, user: User, access: StateAccess, record_id: uuid.UUID, target: str, note: str | None,
) -> None:
    """Calls the type's own move, turning its refusal into a 409.

    Raises:
        HTTPException: 409 with the type's own message for a move it refuses."""
    try:
        access.move(db, user, record_id, target, note)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _announce(
    db: Session, owner: RecordOwner, artefact_type: str, record_id: uuid.UUID,
    kind: Literal["withdrawn", "reinstated"], summary: str, user: User,
) -> None:
    """Tells the modules a record changed state (`services.artefact_changes`); a record the organisation owns has no
    project to name, so it announces nothing."""
    if owner.project_id is None:
        return
    notify_artefact_changed(db, ArtefactChange(
        artefact_type=artefact_type, artefact_id=record_id, project_id=owner.project_id,
        kind=kind, summary=summary, actor_id=user.id,
    ))


def _check_successor(
    db: Session, request: EndRequest, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner,
) -> None:
    """Validates a named successor: both parts given, a registered type, not the record itself, and an existing record of
    the same organisation (a record of another organisation is reported as not existing).

    Raises:
        HTTPException: 422 for an unusable successor."""
    if request.successor_type is None and request.successor_id is None:
        return
    if request.successor_type is None or request.successor_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A successor needs both its type and its record.")
    if request.successor_type == artefact_type and request.successor_id == record_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A record cannot succeed itself.")
    entry = get_lifecycles().get(request.successor_type)
    missing = HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The successor record does not exist.")
    if entry is None:
        raise missing
    definition = entry[1]
    model = definition.record_model
    if model is None or db.get(model, request.successor_id) is None:
        raise missing
    try:
        successor_owner = owner_of(db, definition, request.successor_id)
    except HTTPException:
        raise missing from None
    if successor_owner.organization_id != owner.organization_id:
        raise missing


def _validated_end(
    db: Session, request: EndRequest, end_kind: str, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner,
) -> tuple[tuple[uuid.UUID | None, str, str], str | None, tuple[str | None, uuid.UUID | None]]:
    """Resolves and validates the reason, note and successor of an end.

    Returns:
        `((reason id, kind, name), note, (successor type, successor id))`.

    Raises:
        HTTPException: 422 for a reason that does not serve the end, a missing note for Revoked, a note that is too long, or
            a successor that is unusable or named for a reason that offers none."""
    try:
        reason = resolve_reason(
            db, request.reason_id, request.reason_kind, end_kind,
            organization_id=owner.organization_id, project_id=owner.project_id,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    kind = reason[1]
    note = (request.note or "").strip() or None
    if note is not None and len(note) > OUTCOME_NOTE_LIMIT:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A note is at most {OUTCOME_NOTE_LIMIT} characters.")
    if kind == REASON_REVOKED and note is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A note is required to revoke.")
    if kind in SUCCESSOR_REASON_KINDS:
        _check_successor(db, request, artefact_type, record_id, owner)
        return reason, note, (request.successor_type, request.successor_id)
    if request.successor_type is not None or request.successor_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only a Superseded withdrawal or a Replaced abandonment names a successor.",
        )
    return reason, note, (None, None)


def withdraw(db: Session, user: User, artefact_type: str, record_id: uuid.UUID, request: EndRequest) -> RecordOutcome:
    """Withdraws an approved record with a reason.

    Args:
        db: Active session (not committed).
        user: The person withdrawing.
        artefact_type: The registered record type.
        record_id: The record.
        request: The reason, note and successor.

    Returns:
        The overlay row now on the record.

    Raises:
        HTTPException: 404 unknown type or record; 403 when the person may not withdraw it; 409 when the record is not in a
            state of kind `approved` or the type refuses the move; 422 for a reason, note or successor that is not usable.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    if definition.state_kinds.get(current) != STATE_KIND_APPROVED:
        in_force = "approved"
        if in_force_unapproved(definition):
            in_force = " or ".join(definition.labels[s].lower() for s in definition.path if definition.state_kinds.get(s) == STATE_KIND_APPROVED)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only {'an' if in_force[0] in 'aeiou' else 'a'} {in_force} {definition.label} can be withdrawn; this one is "
            f"{definition.labels.get(current, current)}.",
        )
    target = _target_of_kind(definition, current, STATE_KIND_WITHDRAWN)
    if target is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} cannot be withdrawn from {current}.")
    reason, note, successor = _validated_end(db, request, END_WITHDRAWN, artefact_type, record_id, owner)
    _guard(db, user, definition, owner, record_id, target)
    previous_version = access.version_id(db, record_id) if access.version_id is not None else None
    _do_move(db, user, access, record_id, target, note)
    return record_withdrawal(
        db, user, artefact_type, record_id, owner, previous_state=current, target_state=target,
        previous_version_id=previous_version, reason=reason, note=note, successor=successor,
    )


def abandon(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, request: EndRequest, *, system: bool = False,
    audit_detail: dict[str, Any] | None = None,
) -> RecordOutcome:
    """Abandons a record in a working state with a reason: it was never in force, so no approval applies.

    Args:
        db: Active session (not committed).
        user: The person abandoning (the type's entry guard for its Abandoned state decides who may); the organisation's
            system user for an automatic abandon.
        artefact_type: The registered record type.
        record_id: The record.
        request: The reason, note and successor (for Replaced).
        system: `True` for an abandon made by policy (`services.record_staleness`): the type's rights guard is not asked,
            because the policy is the authority and `user` is the system user, who holds no right.
        audit_detail: Extra keys for the audit event (the policy source and thresholds of an automatic abandon).

    Returns:
        The overlay row now on the record.

    Raises:
        HTTPException: 404 unknown type or record; 403 when the person may not abandon it; 409 when the type cannot be
            abandoned, the record is not in a working state or the type refuses the move (a Workflow revision draft:
            Discard revision is that move); 422 for a reason, note or successor that is not usable.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    reason_not = get_not_abandonable_types().get(artefact_type)
    if reason_not is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} cannot be abandoned: {reason_not}")
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    if current not in working_states(definition):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a {definition.label} that is not yet in force can be abandoned; this one is "
            f"{definition.labels.get(current, current)}.",
        )
    target = _target_of_kind(definition, current, STATE_KIND_ABANDONED)
    if target is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} cannot be abandoned from {definition.labels.get(current, current)}.")
    reason, note, successor = _validated_end(db, request, END_ABANDONED, artefact_type, record_id, owner)
    if not system:
        _guard(db, user, definition, owner, record_id, target)
    previous_version = access.version_id(db, record_id) if access.version_id is not None else None
    _do_move(db, user, access, record_id, target, note)
    return _record_end(
        db, user, artefact_type, record_id, owner, end_kind=STATE_KIND_ABANDONED, previous_state=current, target_state=target,
        previous_version_id=previous_version, reason=reason, note=note, successor=successor, action=AUDIT_ABANDONED,
        summary_prefix="abandoned", audit_detail=audit_detail,
    )


def record_withdrawal(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner, *, previous_state: str,
    target_state: str, previous_version_id: uuid.UUID | None, reason: tuple[uuid.UUID | None, str, str], note: str | None,
    successor: tuple[str | None, uuid.UUID | None] = (None, None),
) -> RecordOutcome:
    """Writes the overlay, the audit event and the announcement for a record that has just left force.

    `withdraw` calls it after the type's own move; a type whose own workflow withdraws a record (a Decision superseded
    by the approval of its successor) moves the record itself and calls this for the same overlay.

    Args:
        db: Active session (not committed).
        user: The person (or the person whose action caused it).
        artefact_type: The registered record type.
        record_id: The record.
        owner: The record's owner.
        previous_state: The state the record was in.
        target_state: The Withdrawn state it entered.
        previous_version_id: The version in force before, for a versioned type.
        reason: `(reason id, reason kind, reason name)`, as `services.end_reasons.resolve_reason` returns.
        note: The note, or `None`.
        successor: `(type, id)` of the record that replaces it, or `(None, None)`.

    Returns:
        The overlay row now on the record.
    """
    return _record_end(
        db, user, artefact_type, record_id, owner, end_kind=STATE_KIND_WITHDRAWN, previous_state=previous_state,
        target_state=target_state, previous_version_id=previous_version_id, reason=reason, note=note, successor=successor,
        action=AUDIT_WITHDRAWN, summary_prefix="withdrawn",
    )


def record_abandonment(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner, *, previous_state: str,
    target_state: str, previous_version_id: uuid.UUID | None, reason: tuple[uuid.UUID | None, str, str], note: str | None,
    successor: tuple[str | None, uuid.UUID | None] = (None, None),
) -> RecordOutcome:
    """Writes the overlay, the audit event and the announcement for a record that has just been abandoned by a move the
    type made itself (the counterpart of `record_withdrawal`).

    Args:
        db: Active session (not committed).
        user: The person (or the person whose action caused it).
        artefact_type: The registered record type.
        record_id: The record.
        owner: The record's owner.
        previous_state: The state the record was in.
        target_state: The Abandoned state it entered.
        previous_version_id: The version before, for a versioned type.
        reason: `(reason id, reason kind, reason name)`, as `services.end_reasons.resolve_reason` returns.
        note: The note, or `None`.
        successor: `(type, id)` of the record that replaces it, or `(None, None)`.

    Returns:
        The overlay row now on the record.
    """
    return _record_end(
        db, user, artefact_type, record_id, owner, end_kind=STATE_KIND_ABANDONED, previous_state=previous_state,
        target_state=target_state, previous_version_id=previous_version_id, reason=reason, note=note, successor=successor,
        action=AUDIT_ABANDONED, summary_prefix="abandoned",
    )


def _record_end(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner, *, end_kind: str,
    previous_state: str, target_state: str, previous_version_id: uuid.UUID | None,
    reason: tuple[uuid.UUID | None, str, str], note: str | None, successor: tuple[str | None, uuid.UUID | None],
    action: str, summary_prefix: str, audit_detail: dict[str, Any] | None = None,
) -> RecordOutcome:
    """Writes the overlay row, the audit event and the announcement of a Withdrawn or Abandoned record (the shared body of
    `record_withdrawal` and `abandon`)."""
    reason_id, kind, name = reason
    successor_type, successor_id = successor
    row = outcome_of(db, artefact_type, record_id)
    if row is None:
        row = RecordOutcome(artefact_type=artefact_type, artefact_id=record_id)
        db.add(row)
    row.project_id, row.organization_id = owner.project_id, (None if owner.project_id else owner.organization_id)
    row.end_kind = end_kind
    row.reason_definition_id, row.reason_kind, row.reason_name = reason_id, kind, name
    row.note, row.successor_type, row.successor_id = note, successor_type, successor_id
    row.previous_state, row.previous_version_id, row.acted_by = previous_state, previous_version_id, user.id
    db.flush()
    supersession: SupersessionLink | None = None
    if successor_type is not None and successor_id is not None:
        link_review.clear_mark_between(db, artefact_type, record_id, successor_type, successor_id)
        supersession = _link_successor(db, user, artefact_type, record_id, owner, successor_type, successor_id)
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=action, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id,
        detail={
            "from": previous_state, "to": target_state, "reason_kind": kind, "reason_name": name,
            "successor_type": successor_type, "successor_id": str(successor_id) if successor_id else None,
            "has_note": note is not None, **(audit_detail or {}),
            **({"supersession_link_id": str(supersession.link.id)} if supersession is not None else {}),
        },
    )
    _announce(db, owner, artefact_type, record_id, "withdrawn", f"{summary_prefix} ({name})", user)
    return row


def _link_successor(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner, successor_type: str,
    successor_id: uuid.UUID,
) -> SupersessionLink | None:
    """Links the named successor to the ended record with the typed Supersedes link (`services.supersession_links`), when the
    pair has such a link type and both records have the same owner; otherwise the successor stays on the overlay only."""
    entry = get_lifecycles().get(successor_type)
    if entry is None:
        return None
    try:
        if owner_of(db, entry[1], successor_id) != owner:
            return None
    except HTTPException:
        return None
    return ensure_supersession_link(
        db, actor_id=user.id, organization_id=owner.organization_id, project_id=owner.project_id,
        record=(artefact_type, record_id), successor=(successor_type, successor_id),
    )


def _direct_projects(db: Session, project_id: uuid.UUID) -> list[uuid.UUID]:
    """The project and its ancestors, nearest first."""
    return list(get_project_chain_ids(db, project_id))


def reinstate_window(db: Session, owner: RecordOwner) -> ReinstateWindow:
    """The reinstate window in force for a record's owner.

    The sources are the organisation's setting, the nearest project's (its own, else an ancestor's) and the governance
    profiles' (`modules.seams.LifecyclePolicy.reinstate_window_days`); the shortest finite value wins, `0` being the shortest
    of all, and a source that chose no limit does not shorten the others.

    Args:
        db: Active session (read only).
        owner: The record's owner.

    Returns:
        The window: its days (`None` for no limit) and the source that decided it. With no source at all the server default.
    """
    from app.modules.seams import GovernanceSeam, LifecyclePolicy
    from app.services.governance_seams import resolve_project_policy

    chosen: list[tuple[str, int | None]] = []
    org_row = db.scalar(
        select(OrganizationReinstateWindow).where(OrganizationReinstateWindow.organization_id == owner.organization_id)
    )
    if org_row is not None:
        chosen.append(("organization", org_row.days))
    if owner.project_id is not None:
        rows = {
            row.project_id: row.days for row in db.scalars(
                select(ProjectReinstateWindow).where(
                    ProjectReinstateWindow.project_id.in_(_direct_projects(db, owner.project_id))
                )
            )
        }
        for project_id in _direct_projects(db, owner.project_id):
            if project_id in rows:
                chosen.append(("project", rows[project_id]))
                break
        profile = resolve_project_policy(db, owner.project_id, GovernanceSeam.LIFECYCLE)
        if isinstance(profile, LifecyclePolicy) and profile.reinstate_window_days is not None:
            chosen.append(("profile", profile.reinstate_window_days))
    if not chosen:
        return ReinstateWindow(DEFAULT_REINSTATE_WINDOW_DAYS, "default")
    finite = [(days, source) for source, days in chosen if days is not None]
    if not finite:
        return ReinstateWindow(None, chosen[0][0])
    days, source = min(finite, key=lambda item: item[0])
    return ReinstateWindow(days, source)


def window_closes_at(outcome: RecordOutcome, window: ReinstateWindow) -> datetime | None:
    """When the window of `outcome` closes, or `None` for no limit."""
    if window.days is None:
        return None
    return outcome.created_at + timedelta(days=window.days)


def _successor_in_force(db: Session, outcome: RecordOutcome) -> bool:
    """Whether the successor a Superseded record names exists and is in a state of kind `approved`."""
    if outcome.successor_type is None or outcome.successor_id is None:
        return False
    entry = get_lifecycles().get(outcome.successor_type)
    if entry is None or entry[1].access is None:
        return False
    state = entry[1].access.current(db, outcome.successor_id)
    return state is not None and entry[1].state_kinds.get(state) == STATE_KIND_APPROVED


def reinstate(db: Session, user: User, artefact_type: str, record_id: uuid.UUID, comment: str) -> None:
    """Returns a Withdrawn record to the state it was in, inside the reinstate window.

    Args:
        db: Active session (not committed).
        user: The person reinstating (an approval act: the type's guard for the state entered applies).
        artefact_type: The registered record type.
        record_id: The record.
        comment: Why; required.

    Raises:
        HTTPException: 404 unknown type or record; 403 when the person may not enter the state; 409 when the record is not
            withdrawn, the window has closed or its successor is in force; 422 for an empty comment.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    if definition.state_kinds.get(current) != STATE_KIND_WITHDRAWN:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This {definition.label} is not withdrawn.")
    text = (comment or "").strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A comment is required to reinstate.")
    outcome = outcome_of(db, artefact_type, record_id)
    window = reinstate_window(db, owner)
    if window.days == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "A withdrawn record cannot be reinstated here; start it again as a draft.")
    if outcome is not None:
        closes = window_closes_at(outcome, window)
        if closes is not None and datetime.now(UTC) > closes:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"The window to reinstate this {definition.label} closed {closes.date().isoformat()}; start it again as a draft.",
            )
        if outcome.reason_kind == REASON_SUPERSEDED and _successor_in_force(db, outcome):
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Its successor is in force; withdraw the successor first or start this one again as a draft.",
            )
    target = reinstate_state(db, definition, artefact_type, current, outcome, owner.project_id)
    if target is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} cannot be reinstated from {current}.")
    _guard(db, user, definition, owner, record_id, target)
    _do_move(db, user, access, record_id, target, text)
    held = _outcome_detail(outcome)
    if outcome is not None:
        db.delete(outcome)
    db.flush()
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_REINSTATED, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id,
        detail={"from": current, "to": target, "previous_outcome": held},
    )
    _announce(db, owner, artefact_type, record_id, "reinstated", "reinstated", user)


def _outcome_detail(outcome: RecordOutcome | None) -> dict[str, object] | None:
    """What an overlay held, for the audit event of the move that removes it (no note text)."""
    if outcome is None:
        return None
    return {
        "end_kind": outcome.end_kind, "reason_kind": outcome.reason_kind, "reason_name": outcome.reason_name,
        "successor_type": outcome.successor_type, "successor_id": str(outcome.successor_id) if outcome.successor_id else None,
    }


@dataclass(frozen=True)
class Restarted:
    """What a Restart produced.

    Attributes:
        copy_id: The new record when a Withdrawn record was started again as a copy, else `None` (the same record returned
            to the start of its path).
        copy_code: The new record's code as stored (bare), or `None`.
        links_copied: How many links the copy carries.
        links_skipped: How many links were not carried (structural links, links the person may not make, a rule that
            refuses the pair).
    """

    copy_id: uuid.UUID | None = None
    copy_code: str | None = None
    links_copied: int = 0
    links_skipped: int = 0


def restart(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, comment: str | None = None,
) -> Restarted:
    """Starts a ended record again.

    A Withdrawn record was relied on, so it stays as it was (and so do the marks on the links to it): a new draft is made
    from it with its own code, carrying its content, tags, places and the links the person may make, and the Withdrawn
    record names the copy as its successor. A Rejected or Abandoned record, and a Withdrawn record of a type that cannot be
    copied (or that an organisation owns), returns to the start of its path with the move kept in the history.

    Args:
        db: Active session (not committed).
        user: The person restarting (the right to create the type for a copy, the type's guard for the first state otherwise).
        artefact_type: The registered record type.
        record_id: The record.
        comment: An optional note for the type's own move.

    Returns:
        What was produced: the copy and the count of its links, or nothing for a restart of the same record.

    Raises:
        HTTPException: 404 unknown type or record; 403 when the person may not; 409 when the record is not Withdrawn,
            Rejected or Abandoned, or the type has no such move.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    kind = definition.state_kinds.get(current)
    if kind not in (STATE_KIND_WITHDRAWN, STATE_KIND_REJECTED, STATE_KIND_ABANDONED):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A {definition.label} can be restarted only when it is withdrawn, rejected or abandoned.",
        )
    if kind == STATE_KIND_WITHDRAWN and owner.project_id is not None:
        copied = _restart_as_copy(db, user, definition, artefact_type, record_id, owner, current)
        if copied is not None:
            return copied
    target = definition.path[0]
    if target not in definition.transitions.get(current, frozenset()):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {definition.label} cannot be restarted from {definition.labels.get(current, current)}.")
    _guard(db, user, definition, owner, record_id, target)
    _do_move(db, user, access, record_id, target, (comment or "").strip() or None)
    outcome = outcome_of(db, artefact_type, record_id)
    held = _outcome_detail(outcome)
    if outcome is not None:
        db.delete(outcome)
    db.flush()
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_RESTARTED, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id,
        detail={"from": current, "to": target, "previous_outcome": held},
    )
    _announce(db, owner, artefact_type, record_id, "reinstated", "restarted as a draft", user)
    return Restarted()


def restarts_as_copy(definition: LifecycleDefinition, artefact_type: str, owner: RecordOwner) -> bool:
    """Whether a Withdrawn record of this type is restarted as a copy: a project record of a copyable type.

    Args:
        definition: The type's lifecycle.
        artefact_type: The registered record type.
        owner: Who owns the record.

    Returns:
        `True` when `restart` makes a copy for a Withdrawn record, so no move back along the path is needed.
    """
    from app.modules.registry import get_record_table_providers
    from app.services.record_copy import copy_capability

    provider = get_record_table_providers().get(artefact_type)
    return not (
        provider is None or definition.record_model is None or owner.project_id is None
        or copy_capability(provider, artefact_type) is not None
    )


def _restart_as_copy(
    db: Session, user: User, definition: LifecycleDefinition, artefact_type: str, record_id: uuid.UUID, owner: RecordOwner,
    current: str,
) -> Restarted | None:
    """Starts a Withdrawn project record again as a copy with its links, or returns `None` for a type that cannot be copied
    (the caller then restarts the same record).

    Raises:
        HTTPException: 403 without the right to create the type; whatever the copy engine refuses."""
    from app.modules.registry import get_record_table_providers
    from app.services import restart_links
    from app.services.record_copy import copy_capability, copy_record

    provider = get_record_table_providers().get(artefact_type)
    model = definition.record_model
    if provider is None or model is None or owner.project_id is None or copy_capability(provider, artefact_type) is not None:
        return None
    project = db.get(Project, owner.project_id)
    source = db.get(model, record_id)
    if project is None or source is None:
        return None
    source_code = provider.code_of(source)
    copy = copy_record(db, user, project, artefact_type, provider, source_code, commit=False)
    carried = restart_links.carry_links(db, user, project, artefact_type, record_id, copy.id, source_code)
    outcome = outcome_of(db, artefact_type, record_id)
    if outcome is not None and outcome.successor_id is None:
        outcome.successor_type, outcome.successor_id = artefact_type, copy.id
        _link_successor(db, user, artefact_type, record_id, owner, artefact_type, copy.id)
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_RESTARTED, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id,
        detail={
            "from": current, "copy_id": str(copy.id), "links_copied": carried.copied, "links_skipped": carried.skipped,
            "previous_outcome": _outcome_detail(outcome),
        },
    )
    _announce(db, owner, artefact_type, record_id, "reinstated", "restarted as a copy", user)
    return Restarted(copy_id=copy.id, copy_code=copy.code, links_copied=carried.copied, links_skipped=carried.skipped)


def reopen_targets(definition: LifecycleDefinition, current: str) -> list[str]:
    """The states a Completed record may be reopened to: its type's moves out of the completed state."""
    if definition.state_kinds.get(current) != STATE_KIND_COMPLETED:
        return []
    return sorted(definition.transitions.get(current, frozenset()))


def reopen(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, comment: str | None = None, to: str | None = None,
) -> None:
    """Returns a Completed record to a state its type allows after completion (by default the first).

    Args:
        db: Active session (not committed).
        user: The person reopening (the type's guard for the state entered).
        artefact_type: The registered record type.
        record_id: The record.
        comment: An optional note for the type's own move.
        to: The state to reopen to; one of `reopen_targets`, else the first.

    Raises:
        HTTPException: 404 unknown type or record; 403 when the person may not; 409 when the record is not Completed or has
            nowhere to go; 422 for a state that is not a reopen target.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    targets = reopen_targets(definition, current)
    if not targets:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This {definition.label} cannot be reopened.")
    target = to or targets[0]
    if target not in targets:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Reopen to one of: {', '.join(targets)}.")
    _guard(db, user, definition, owner, record_id, target)
    _do_move(db, user, access, record_id, target, (comment or "").strip() or None)
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_REOPENED, actor_id=user.id,
        organization_id=owner.organization_id, project_id=owner.project_id, detail={"from": current, "to": target},
    )


def delete_outcomes(db: Session, artefact_type: str, record_ids: list[uuid.UUID]) -> None:
    """Removes the overlays of records that are being deleted for good."""
    if record_ids:
        db.execute(delete(RecordOutcome).where(
            RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id.in_(record_ids)
        ))


def archive_record(db: Session, user: User, artefact_type: str, record_id: uuid.UUID, note: str | None = None) -> None:
    """The released archive call, accepted as a move to an end state: an approved record is withdrawn with the reason
    Retired, a record in a working state is abandoned with the reason Other and the note "Archived", and an ended record is
    left as it is.

    Args:
        db: Active session (not committed).
        user: The person archiving.
        artefact_type: The registered record type.
        record_id: The record.
        note: The person's note, kept on the end (an abandonment without one reads "Archived").

    Raises:
        HTTPException: 404 unknown type or record; 403 or 409 from the withdrawal or abandonment when the person may not
            end it or the type refuses (a type that cannot be abandoned).
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    current = _read_state(db, access, definition, record_id)
    kind = definition.state_kinds.get(current)
    if kind in END_STATE_KINDS:
        return
    if kind == STATE_KIND_APPROVED:
        withdraw(db, user, artefact_type, record_id, EndRequest(reason_kind=REASON_RETIRED, note=note))
        return
    abandon(db, user, artefact_type, record_id, EndRequest(reason_kind=REASON_OTHER, note=note or "Archived"))


def unarchive_record(db: Session, user: User, artefact_type: str, record_id: uuid.UUID) -> None:
    """The released unarchive call, accepted as the way back from an end: a withdrawn record is reinstated inside the
    reinstate window and otherwise started again, an abandoned or rejected record is started again, and any other record is
    left as it is.

    Args:
        db: Active session (not committed).
        user: The person restoring.
        artefact_type: The registered record type.
        record_id: The record.

    Raises:
        HTTPException: 404 unknown type or record; 403 or 409 from the move.
    """
    _, definition = validated_type(artefact_type)
    access = _access(definition)
    owner = owner_of(db, definition, record_id)
    current = _read_state(db, access, definition, record_id)
    kind = definition.state_kinds.get(current)
    if kind == STATE_KIND_WITHDRAWN:
        outcome = outcome_of(db, artefact_type, record_id)
        window = reinstate_window(db, owner)
        closes = window_closes_at(outcome, window) if outcome is not None else None
        if window.days != 0 and (closes is None or datetime.now(UTC) <= closes):
            reinstate(db, user, artefact_type, record_id, "Restored from the archive.")
            return
        restart(db, user, artefact_type, record_id)
    elif kind in (STATE_KIND_ABANDONED, STATE_KIND_REJECTED):
        restart(db, user, artefact_type, record_id)


def record_rejection_successor(
    db: Session, user: User, artefact_type: str, record_id: uuid.UUID, *, previous_state: str, successor_type: str,
    successor_id: uuid.UUID,
) -> RecordOutcome:
    """Names the record a Rejected record duplicates (its successor), after the type has moved it to Rejected.

    A duplicate is Rejected with the original as its successor; a plain rejection has no overlay row. Restart and unmerging
    remove the row.

    Args:
        db: Active session (not committed).
        user: The person who rejected the record.
        artefact_type: The registered record type.
        record_id: The Rejected record.
        previous_state: The state it was rejected from.
        successor_type: The original's type.
        successor_id: The original.

    Returns:
        The overlay row.

    Raises:
        HTTPException: 404 unknown type or record; 422 for an unusable successor.
    """
    _, definition = validated_type(artefact_type)
    owner = owner_of(db, definition, record_id)
    _check_successor(
        db, EndRequest(successor_type=successor_type, successor_id=successor_id), artefact_type, record_id, owner,
    )
    row = outcome_of(db, artefact_type, record_id)
    if row is None:
        row = RecordOutcome(artefact_type=artefact_type, artefact_id=record_id)
        db.add(row)
    row.project_id, row.organization_id = owner.project_id, (None if owner.project_id else owner.organization_id)
    row.end_kind = STATE_KIND_REJECTED
    row.reason_definition_id = row.reason_kind = row.reason_name = row.note = None
    row.successor_type, row.successor_id = successor_type, successor_id
    row.previous_state, row.previous_version_id, row.acted_by = previous_state, None, user.id
    db.flush()
    link_review.clear_mark_between(db, artefact_type, record_id, successor_type, successor_id)
    return row
