"""
Module: services.action_results

Results of an action, recorded per requirement it serves (`RequirementActionResult`).

Responsibilities:
- read the uses of actions (the requirements each is linked to) and their results in bulk, so a list needs a fixed
  number of statements;
- record and clear one result, each audited, and apply a legacy `outcome_status` to every use;
- summarise a result set (uses, recorded, passed, failed) for lists, exports and the overdue rule.

An action serving no requirement has one result with no requirement. The action itself has no outcome state.
Depends on `models.requirement_action`, `models.relationship` and `services.audit`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ActionResultValue, ArtefactType, RequirementActionOutcome
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_action import RESULT_NOTE_LIMIT, RequirementAction, RequirementActionResult
from app.models.user import User
from app.services.audit import log_event


@dataclass(frozen=True)
class ResultSummary:
    """How many uses of an action have a result.

    Attributes:
        uses: The number of requirements the action serves (1 when it serves none, for its one unlinked result).
        recorded: Uses with a result.
        passed: Results that are Passed.
        failed: Results that are Failed.
    """

    uses: int
    recorded: int
    passed: int
    failed: int

    @property
    def unrecorded(self) -> int:
        """Uses with no result yet."""
        return max(self.uses - self.recorded, 0)


def uses_of(db: Session, action_ids: Collection[UUID]) -> dict[UUID, list[UUID]]:
    """The requirements each action serves, in one statement.

    Args:
        db: Active session (read only).
        action_ids: The actions.

    Returns:
        Action id to its requirement ids; an action serving none is absent.
    """
    if not action_ids:
        return {}
    rows = db.execute(
        select(ArtefactLink.source_id, ArtefactLink.target_id)
        .where(
            ArtefactLink.source_type == ArtefactType.REQUIREMENT_ACTION.value,
            ArtefactLink.target_type == ArtefactType.REQUIREMENT.value,
            ArtefactLink.link_type_id.is_(None),
            ArtefactLink.source_project_id.is_(None),
            ArtefactLink.source_id.in_(action_ids),
        )
        .order_by(ArtefactLink.source_id, ArtefactLink.target_id)
    ).all()
    uses: dict[UUID, list[UUID]] = defaultdict(list)
    for action_id, requirement_id in rows:
        uses[action_id].append(requirement_id)
    return dict(uses)


def results_of(db: Session, action_ids: Collection[UUID]) -> dict[UUID, list[RequirementActionResult]]:
    """The recorded results of each action, in one statement.

    Args:
        db: Active session (read only).
        action_ids: The actions.

    Returns:
        Action id to its results, oldest first; an action with none is absent.
    """
    if not action_ids:
        return {}
    rows = db.scalars(
        select(RequirementActionResult)
        .where(RequirementActionResult.action_id.in_(action_ids))
        .order_by(RequirementActionResult.recorded_at, RequirementActionResult.id)
    ).all()
    found: dict[UUID, list[RequirementActionResult]] = defaultdict(list)
    for row in rows:
        found[row.action_id].append(row)
    return dict(found)


def summarise(uses: Sequence[UUID], results: Sequence[RequirementActionResult]) -> ResultSummary:
    """Counts an action's uses and results.

    Args:
        uses: The requirements the action serves.
        results: The action's recorded results.

    Returns:
        The summary; an action serving none counts as one use, so its one unlinked result is complete.
    """
    passed = sum(1 for r in results if r.result == ActionResultValue.PASSED.value)
    failed = sum(1 for r in results if r.result == ActionResultValue.FAILED.value)
    return ResultSummary(uses=max(len(uses), 1), recorded=len(results), passed=passed, failed=failed)


def _clean_note(note: str | None) -> str | None:
    """The note trimmed to `None` when empty.

    Raises:
        HTTPException: 400 when the note is longer than `RESULT_NOTE_LIMIT`.
    """
    text = (note or "").strip()
    if len(text) > RESULT_NOTE_LIMIT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"A note is at most {RESULT_NOTE_LIMIT} characters.")
    return text or None


def _existing(db: Session, action_id: UUID, requirement_id: UUID | None) -> RequirementActionResult | None:
    """The result of one use, or `None`."""
    query = select(RequirementActionResult).where(RequirementActionResult.action_id == action_id)
    if requirement_id is None:
        query = query.where(RequirementActionResult.requirement_id.is_(None))
    else:
        query = query.where(RequirementActionResult.requirement_id == requirement_id)
    return db.scalar(query)


def _check_use(db: Session, action: RequirementAction, requirement_id: UUID | None) -> None:
    """Checks that `requirement_id` is a requirement the action serves, or that the action serves none.

    Raises:
        HTTPException: 400 when the requirement is not served by the action, or no requirement is named for an
            action that serves some.
    """
    uses = uses_of(db, [action.id]).get(action.id, [])
    if requirement_id is None:
        if uses:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Name the requirement the result is for.")
        return
    if requirement_id not in uses:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This action does not serve that requirement.")


def record_result(
    db: Session, project: Project, actor: User, action: RequirementAction, *, requirement_id: UUID | None,
    result: ActionResultValue, note: str | None = None,
) -> RequirementActionResult:
    """Records or replaces the result of one use of an action and audits it (the caller commits).

    Args:
        db: Active session.
        project: The action's project.
        actor: The user recording it.
        action: The action.
        requirement_id: The requirement the result is for, or `None` for an action that serves none.
        result: Passed or Failed.
        note: What was found.

    Returns:
        The stored result.

    Raises:
        HTTPException: 400 for a requirement the action does not serve or a note that is too long.
    """
    _check_use(db, action, requirement_id)
    clean = _clean_note(note)
    row = _existing(db, action.id, requirement_id)
    if row is None:
        row = RequirementActionResult(action_id=action.id, requirement_id=requirement_id, result=result.value)
        db.add(row)
    row.result = result.value
    row.note = clean
    row.recorded_by = actor.id
    row.recorded_at = datetime.now(UTC)
    db.flush()
    log_event(
        db, entity_type="requirement_action", entity_id=action.id, action="result_recorded", actor_id=actor.id,
        project_id=project.id, organization_id=project.organization_id,
        detail={"requirement_id": str(requirement_id) if requirement_id else None, "result": result.value},
    )
    return row


def clear_result(
    db: Session, project: Project, actor: User, action: RequirementAction, *, requirement_id: UUID | None
) -> bool:
    """Clears the result of one use and audits it when there was one (the caller commits).

    Args:
        db: Active session.
        project: The action's project.
        actor: The user clearing it.
        action: The action.
        requirement_id: The requirement, or `None` for the unlinked result.

    Returns:
        Whether a result was removed.
    """
    row = _existing(db, action.id, requirement_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    log_event(
        db, entity_type="requirement_action", entity_id=action.id, action="result_cleared", actor_id=actor.id,
        project_id=project.id, organization_id=project.organization_id,
        detail={"requirement_id": str(requirement_id) if requirement_id else None},
    )
    return True


def apply_legacy_outcome(
    db: Session, project: Project, actor: User, action: RequirementAction, outcome: RequirementActionOutcome
) -> None:
    """Applies a legacy `outcome_status` to every use of the action (the caller commits).

    `completed` records Passed, `failed` records Failed and `pending` clears every result; an action serving no
    requirement gets or loses its one unlinked result.

    Args:
        db: Active session.
        project: The action's project.
        actor: The user applying it.
        action: The action.
        outcome: The legacy outcome.
    """
    uses: list[UUID | None] = list(uses_of(db, [action.id]).get(action.id, [])) or [None]
    for requirement_id in uses:
        if outcome == RequirementActionOutcome.PENDING:
            clear_result(db, project, actor, action, requirement_id=requirement_id)
        else:
            value = ActionResultValue.PASSED if outcome == RequirementActionOutcome.COMPLETED else ActionResultValue.FAILED
            record_result(db, project, actor, action, requirement_id=requirement_id, result=value)


def has_failed_result(results: Sequence[RequirementActionResult]) -> bool:
    """Whether any result is Failed."""
    return any(r.result == ActionResultValue.FAILED.value for r in results)
