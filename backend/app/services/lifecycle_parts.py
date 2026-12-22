"""
Module: services.lifecycle_parts

Moves the parts of a record together with it: approving a diagram approves the elements and connections it is made of,
and withdrawing it offers to withdraw the parts nothing else uses. A type opts in through
`ModuleDefinition.lifecycle_parts`; no core file names a module's type.

Responsibilities:
- `plan`: what an approval or a withdrawal would move, with, for each part, the state it would move to, who else uses it
  and whether the caller may move it (the preview a screen shows before asking once).
- `approve_parts`: moves every part still in a working state to the type's approved state, each through its own
  transition (guard, version, lifecycle check, audit event) in the caller's transaction.
- `withdraw_parts`: withdraws the chosen approved parts that no other live record uses, through the standard withdrawal.

Design decisions:
- All or nothing: a part the caller may not move, or whose own rules refuse the move, raises an error naming the part and
  the caller's transaction is not committed, so no part and not the record changes.
- A part moves through the type's own entry guard for every state it enters, so a person never moves a part they could not
  move on its own page. A part in Draft reaches Active through Under review when the project requires that step.
- A shared part (used by another live record) is approved with the record and reported as shared; a withdrawal never takes
  one, because the other record would then draw a withdrawn part.
- One audit event on the record names the action and the codes moved; each part writes its own event.

Dependencies: `modules.registry` (the parts and lifecycle registrations), `services.lifecycles`, `services.withdrawal`,
`services.audit`.
"""

from __future__ import annotations

import uuid
from collections import deque
from dataclasses import dataclass, replace
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import (
    STATE_KIND_APPROVED,
    STATE_KIND_DRAFT,
    STATE_KIND_UNDER_REVIEW,
    STATE_KIND_WITHDRAWN,
    LifecycleDefinition,
    LifecyclePart,
    LifecycleParts,
    get_lifecycle_parts,
    states_of_kind,
)
from app.services import withdrawal
from app.services.audit import log_event
from app.services.lifecycles import effective_moves, lifecycle_for, validated_type

Action = Literal["approve", "withdraw"]

AUDIT_PARTS_MOVED = "parts_moved"


@dataclass(frozen=True)
class PartRef:
    """A part named by a request: its type and id."""

    artefact_type: str
    record_id: uuid.UUID


@dataclass(frozen=True)
class PlannedPart:
    """One part in a preview.

    Attributes:
        part: The part.
        target: The state the action would move it to, or `None` when it cannot be moved.
        blocked: Why the caller may not move it (the refusal of its own guard), or `None`.
        offered: Whether the action takes it by default: always for an approval; for a withdrawal only a part no other live
            record uses.
    """

    part: LifecyclePart
    target: str | None
    blocked: str | None
    offered: bool


def provider_of(artefact_type: str) -> LifecycleParts | None:
    """The registered `LifecycleParts` of a type, or `None` for a type with no parts."""
    return get_lifecycle_parts().get(artefact_type)


def _approved_target(artefact_type: str) -> str | None:
    """The state of kind approved the type moves to (the first by name when there are several), or `None`."""
    states = sorted(states_of_kind(artefact_type, STATE_KIND_APPROVED))
    return states[0] if states else None


def _route(db: Session, project: Project, artefact_type: str, current: str, target: str) -> list[str] | None:
    """The states a record steps through from `current` to `target` in the project, `target` last.

    A direct move is taken when the project allows it; otherwise the path goes through the states between (a project that
    requires Under review), by the shortest chain of legal moves. `None` when no chain exists.
    """
    resolved = lifecycle_for(db, project.id, artefact_type)
    definition, disabled = resolved.definition, resolved.disabled
    if target in effective_moves(definition, disabled, current):
        return [target]
    queue: deque[list[str]] = deque([[current]])
    seen = {current}
    while queue:
        trail = queue.popleft()
        for nxt in effective_moves(definition, disabled, trail[-1]):
            if nxt in seen or nxt not in definition.path:
                continue
            if nxt == target:
                return [*trail[1:], nxt]
            seen.add(nxt)
            queue.append([*trail, nxt])
    return None


def _refusal(db: Session, user: User, project: Project, definition: LifecycleDefinition, part: LifecyclePart, steps: list[str]) -> str | None:
    """Why `user` may not move the part through `steps` (the first refusal of the type's entry guard), or `None`."""
    if definition.entry_guard is None:
        return None
    for step in steps:
        try:
            definition.entry_guard(db, user, project, part.record_id, step)
        except HTTPException as exc:
            return str(exc.detail)
    return None


def plan(
    db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID, action: Action,
) -> list[PlannedPart]:
    """What approving or withdrawing the record would move.

    Args:
        db: Active session (read only).
        user: The person acting.
        project: The record's project.
        artefact_type: The record's registered type.
        record_id: The record.
        action: `approve` lists the parts in Draft or Under review; `withdraw` lists the parts in the approved state.

    Returns:
        The parts in the order they move; empty for a type with no parts or a record with none.
    """
    provider = provider_of(artefact_type)
    if provider is None:
        return []
    planned: list[PlannedPart] = []
    for part in provider.parts(db, project, record_id):
        _, definition = validated_type(part.artefact_type)
        kind = definition.state_kinds.get(part.state)
        if action == "approve":
            target = _approved_target(part.artefact_type)
            if kind not in (STATE_KIND_DRAFT, STATE_KIND_UNDER_REVIEW) or target is None:
                continue
            steps = _route(db, project, part.artefact_type, part.state, target)
            blocked = (
                f"{part.code} cannot move to {definition.labels.get(target, target)} in this project."
                if steps is None else _refusal(db, user, project, definition, part, steps)
            )
            planned.append(PlannedPart(part, target if steps is not None else None, blocked, True))
        else:
            if kind != STATE_KIND_APPROVED:
                continue
            blocked = _refusal(db, user, project, definition, part, [_withdrawn_state(definition, part.state)])
            planned.append(PlannedPart(part, _withdrawn_state(definition, part.state), blocked, not part.used_by))
    return planned


def _withdrawn_state(definition: LifecycleDefinition, current: str) -> str:
    """The Withdrawn state the type reaches from `current` (as `services.withdrawal` picks it)."""
    target = withdrawal._target_of_kind(definition, current, STATE_KIND_WITHDRAWN)
    return target if target is not None else current


def _label(part: LifecyclePart) -> str:
    return f"{part.code} {part.title}".strip()


def _record_event(
    db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID, action: Action, moved: list[LifecyclePart],
) -> None:
    """Writes the one event on the record that names the parts the action moved."""
    log_event(
        db, entity_type=artefact_type, entity_id=record_id, action=AUDIT_PARTS_MOVED, actor_id=user.id,
        organization_id=project.organization_id, project_id=project.id,
        detail={"action": action, "count": len(moved), "codes": [p.code for p in moved]},
    )


def approve_parts(
    db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID,
) -> list[LifecyclePart]:
    """Moves every part of the record that is in a working state to the approved state of its type.

    The caller commits. Nothing is moved when any part is refused: the first refusal raises and the caller's transaction is
    rolled back.

    Args:
        db: Active session.
        user: The person approving.
        project: The record's project.
        artefact_type: The record's registered type.
        record_id: The record.

    Returns:
        The parts moved, in the order they moved (empty for a type with no parts or nothing to move).

    Raises:
        HTTPException: 403 naming a part the person may not move; 409 naming a part whose own rules refuse the move.
    """
    provider = provider_of(artefact_type)
    if provider is None:
        return []
    planned = plan(db, user, project, artefact_type, record_id, "approve")
    for row in planned:
        if row.blocked is not None:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN if row.target is not None else status.HTTP_409_CONFLICT,
                f"{_label(row.part)} cannot be approved with the record: {row.blocked}",
            )
    moved: list[LifecyclePart] = []
    for row in planned:
        assert row.target is not None
        steps = _route(db, project, row.part.artefact_type, row.part.state, row.target) or [row.target]
        try:
            for step in steps:
                provider.move(db, user, project, row.part, step)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{_label(row.part)} cannot be approved with the record: {exc.detail}") from exc
        moved.append(replace(row.part, state=row.target))
    if moved:
        _record_event(db, user, project, artefact_type, record_id, "approve", moved)
    return moved


def approve_with_record(
    db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID, target: str,
) -> list[LifecyclePart]:
    """`approve_parts` for a status move the caller has just made on the record.

    Args:
        db: Active session.
        user: The person moving the record.
        project: The record's project.
        artefact_type: The record's registered type.
        record_id: The record.
        target: The state the record was moved to.

    Returns:
        The parts moved.

    Raises:
        HTTPException: 422 when `target` is not an approved state of the type (parts follow an approval only); the errors of
            `approve_parts`.
    """
    if target not in states_of_kind(artefact_type, STATE_KIND_APPROVED):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parts move with the record only when it is approved.")
    return approve_parts(db, user, project, artefact_type, record_id)


def withdraw_parts(
    db: Session, user: User, project: Project, artefact_type: str, record_id: uuid.UUID,
    chosen: list[PartRef], request: withdrawal.EndRequest,
) -> list[LifecyclePart]:
    """Withdraws the chosen parts of the record with the record's reason and note (never its successor).

    The caller commits. Nothing is withdrawn when any chosen part is refused.

    Args:
        db: Active session.
        user: The person withdrawing.
        project: The record's project.
        artefact_type: The record's registered type.
        record_id: The record.
        chosen: The parts to withdraw, each an approved part of the record.
        request: The reason, note and successor of the record's own withdrawal; the successor is left out for a part.

    Returns:
        The parts withdrawn, in the order they were withdrawn.

    Raises:
        HTTPException: 422 for a chosen record that is not an approved part of this record; 409 for a part another live
            record uses; 403 or 409 naming a part the person may not withdraw or whose own rules refuse it.
    """
    if not chosen:
        return []
    by_ref = {(row.part.artefact_type, row.part.record_id): row for row in plan(db, user, project, artefact_type, record_id, "withdraw")}
    selected = []
    for ref in chosen:
        row = by_ref.get((ref.artefact_type, ref.record_id))
        if row is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A chosen record is not an approved part of this record.")
        if not row.offered:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{_label(row.part)} is also used by {', '.join(row.part.used_by)} and stays in force.",
            )
        selected.append(row)
    ordered = [row for key, row in by_ref.items() if row in selected]
    part_request = replace(request, successor_type=None, successor_id=None)
    moved: list[LifecyclePart] = []
    for row in ordered:
        try:
            withdrawal.withdraw(db, user, row.part.artefact_type, row.part.record_id, part_request)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{_label(row.part)} cannot be withdrawn with the record: {exc.detail}") from exc
        moved.append(replace(row.part, state=row.target or row.part.state))
    if moved:
        _record_event(db, user, project, artefact_type, record_id, "withdraw", moved)
    return moved
