"""
Module: modules.decisions.comparisons.evaluators

Independent scoring: who scores separately, their submissions, and opening and reopening the scores.

Responsibilities:
- `Reader`: what one person may read and do in an independent scoring.
- `add_evaluators`, `update_evaluator`, `remove_evaluator`, `withdraw`, `reinstate`: the evaluators.
- `submit`, `withdraw_submission`, `require_scoring`: an evaluator's own work.
- `open_scores`, `reopen_scores`, `change_mode`: the moves between scoring, moderation and one agreed score per cell.

Design decisions:
- While scores are sealed nothing here tells anyone but the evaluator whether they have scored: a refusal, a notice, an audit
  event and the comparison's version say the same whether or not scores exist. Only submissions are shown.
- An evaluator needs no role beyond reading the comparison. A group is one evaluator, and any effective member answers for it.
- Evaluators are added and changed while scores are sealed. Once scores have been read, an evaluator is withdrawn, never
  removed, because the scores are part of the evidence.
- Nothing here commits.

Dependencies: `parts` (`Work`), `submissions`, `matrix`, `service` (rights), `services.principals`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.orm import Session

from app.models.assessment import ScoringMode
from app.models.enums import PrincipalType
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import matrix, service, submissions
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonEvaluatorCriterion,
    ComparisonOptionJudgement,
    ComparisonScore,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import Assignment, EvaluatorAdd
from app.modules.decisions.comparisons.parts import Work, audit_name, conflict, needs_confirmation, unprocessable
from app.modules.decisions.comparisons.submissions import listed, names_of, said
from app.schemas.principal import PrincipalRef
from app.services.assessment import has_value, readable_scores
from app.services.principals import (
    principal_filter_clause,
    principal_member_ids,
    principal_recipients,
    principal_ref,
    validate_principal,
)
from app.services.rbac import get_effective_project_roles

# --- who reads what ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reader:
    """One person's place in the scoring of a comparison.

    Attributes:
        own: The evaluators they are or answer for, withdrawn ones included.
        may_moderate: May open the scores and record the agreed ones.
        may_edit: May edit the comparison.
        sealed: Whether evaluators' scores are withheld.
    """

    own: tuple[ComparisonEvaluator, ...]
    may_moderate: bool
    may_edit: bool
    sealed: bool

    @property
    def is_involved(self) -> bool:
        """Whether they take part: a moderator, an editor or an evaluator who has not been withdrawn."""
        return self.may_moderate or self.may_edit or any(e.withdrawn_at is None for e in self.own)

    @property
    def reads_individual(self) -> bool:
        """Whether they may read every evaluator's scores and rationale."""
        return not self.sealed and self.is_involved

    def readable(self, table: Any) -> ColumnElement[bool]:
        """The condition of the scores or option judgements they may read."""
        return readable_scores(
            table.evaluator_id, sealed=self.sealed, own_evaluator_ids=[e.id for e in self.own], reads_others=self.is_involved,
        )


def reader_of(db: Session, user: User, project: Project, comparison: OptionsComparison) -> Reader:
    """The person's place in the scoring of the comparison."""
    own = db.scalars(
        select(ComparisonEvaluator).where(
            ComparisonEvaluator.comparison_id == comparison.id,
            principal_filter_clause(
                db, user.id, ComparisonEvaluator.evaluator_type, ComparisonEvaluator.evaluator_id, project_id=project.id,
            ),
        ).order_by(ComparisonEvaluator.created_at, ComparisonEvaluator.id)
    )
    return Reader(
        tuple(own), service.may_moderate(db, user, project, comparison), service.may_edit(db, user, project, comparison),
        matrix.is_withheld(comparison),
    )


def evaluator_or_404(db: Session, comparison_id: uuid.UUID, evaluator_id: uuid.UUID) -> ComparisonEvaluator:
    """An evaluator of this comparison.

    Raises:
        HTTPException: 404.
    """
    evaluator = db.scalar(select(ComparisonEvaluator).where(
        ComparisonEvaluator.id == evaluator_id, ComparisonEvaluator.comparison_id == comparison_id,
    ))
    if evaluator is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluator not found.")
    return evaluator


def require_own(db: Session, user: User, project: Project, comparison: OptionsComparison, evaluator: ComparisonEvaluator) -> None:
    """Refuses a person who is not the evaluator, or an effective member of the group that is.

    Raises:
        HTTPException: 403.
    """
    if evaluator.id not in {e.id for e in reader_of(db, user, project, comparison).own}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only this evaluator may do this.")


# --- the state of the scoring -----------------------------------------------------------------------------------------


def require_independent(comparison: OptionsComparison) -> None:
    """Refuses an action that belongs to independent scoring.

    Raises:
        HTTPException: 409.
    """
    if comparison.scoring_mode is not ScoringMode.INDEPENDENT:
        raise conflict("This comparison is scored directly. Change the scoring mode to independent first.")


def _require_sealed(comparison: OptionsComparison) -> None:
    require_independent(comparison)
    if not matrix.is_withheld(comparison):
        raise conflict("The evaluators' scores are open. Reopen the scoring first.")


def require_scoring(evaluator: ComparisonEvaluator, comparison: OptionsComparison) -> None:
    """Refuses a change to an evaluator's scores that can no longer be made.

    Raises:
        HTTPException: 409 when the scores are open or submitted, or the evaluator was withdrawn.
    """
    _require_sealed(comparison)
    if evaluator.withdrawn_at is not None:
        raise conflict("This evaluator has been withdrawn, so their scores can no longer be changed.")
    if evaluator.submitted_at is not None:
        raise conflict("These scores have been submitted. Withdraw the submission to change them.")


# --- evaluators -------------------------------------------------------------------------------------------------------


def _chosen(db: Session, comparison: OptionsComparison, wanted: Assignment) -> list[ComparisonCriterion]:
    """The criteria an assignment names.

    Raises:
        HTTPException: 404 for a criterion of another comparison; 422 for one that evaluators do not score.
    """
    criteria = matrix.criteria_of(db, comparison.id)
    if wanted.all_criteria:
        return [c for c in criteria if matrix.given_by_evaluators(c)]
    ids = set(wanted.criterion_ids)
    chosen = [c for c in criteria if c.id in ids]
    if len(chosen) != len(ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation criterion not found.")
    once = next((c for c in chosen if not matrix.given_by_evaluators(c)), None)
    if once is not None:
        raise unprocessable(f'"{audit_name(once.label)}" is entered once for the comparison, so it cannot be assigned to an evaluator.')
    return chosen


def _assignment_detail(wanted: Assignment, chosen: Sequence[ComparisonCriterion]) -> dict[str, Any]:
    return {"all_criteria": True} if wanted.all_criteria else {"criteria": [audit_name(c.label) for c in chosen]}


def add_evaluators(work: Work, payload: EvaluatorAdd) -> list[ComparisonEvaluator]:
    """Adds a person or a group, or each person who is a member of the group now.

    Raises:
        HTTPException: 400 for a person or group the project cannot use; 404 for a criterion of another comparison; 409 when
            the scores are open or the evaluator is listed already; 422 for `each_member` with a person or an empty group, or
            more evaluators than the server allows.
    """
    db, comparison = work.db, work.comparison
    _require_sealed(comparison)
    named = payload.evaluator
    validate_principal(db, named, organization_id=work.project.organization_id, project_id=work.project.id, field="evaluator")
    chosen = _chosen(db, comparison, payload)
    wanted = [named]
    if payload.each_member:
        if named.type is PrincipalType.USER:
            raise unprocessable("Only a group has members to add.")
        wanted = [PrincipalRef(type=PrincipalType.USER, id=i) for i in sorted(principal_recipients(db, [named]), key=str)]
        if not wanted:
            raise unprocessable("This group has no active members.")
    held = submissions.evaluators_of(db, comparison.id)
    present = {(e.evaluator_type, e.evaluator_id): e for e in held}
    again = [found for ref in wanted if (found := present.get((ref.type.value, ref.id))) is not None]
    if again and not payload.each_member:
        raise conflict(
            "This evaluator was withdrawn. Reinstate them instead." if again[0].withdrawn_at else "This evaluator is listed already."
        )
    new = [ref for ref in wanted if (ref.type.value, ref.id) not in present]
    submissions.check_evaluator_count(len(held) + len(new))
    if again:
        work.notices.append(f"Listed already, and not changed: {listed(names_of(db, again).values())}.")
    if not new:
        return []
    now = datetime.now(UTC)
    added = [
        ComparisonEvaluator(
            id=uuid.uuid4(), comparison_id=comparison.id, evaluator_type=ref.type.value, evaluator_id=ref.id,
            all_criteria=payload.all_criteria, created_at=now, updated_at=now,
        )
        for ref in new
    ]
    db.add_all(added)
    db.flush()
    if not payload.all_criteria:
        db.add_all([ComparisonEvaluatorCriterion(evaluator_id=e.id, criterion_id=c.id) for e in added for c in chosen])
    _warn_without_access(work, added)
    _warn_counted_twice(work, [*held, *added], {e.id for e in added})
    work.record("evaluators_added", {
        "evaluators": [said(e) for e in added], **_assignment_detail(payload, chosen),
        **({"members_of": {"type": named.type.value, "id": str(named.id)}} if payload.each_member else {}),
    })
    return added


def _warn_without_access(work: Work, added: Sequence[ComparisonEvaluator]) -> None:
    """Tells the person which of the people added have no role in the project, and so cannot open the comparison."""
    outside = [
        e for e in added if e.evaluator_type == PrincipalType.USER.value
        and not get_effective_project_roles(work.db, e.evaluator_id, work.project.id)
    ]
    if outside:
        work.notices.append(
            f"These evaluators have no role in the project, so they cannot score until they are given one: "
            f"{listed(names_of(work.db, outside).values())}."
        )


def _warn_counted_twice(work: Work, evaluators: Sequence[ComparisonEvaluator], new: Collection[uuid.UUID]) -> None:
    """Tells the person who is an evaluator and also a member of a group that is one, because their view then counts twice."""
    active = [e for e in evaluators if e.withdrawn_at is None]
    people = {e.evaluator_id: e for e in active if e.evaluator_type == PrincipalType.USER.value}
    if not people:
        return
    twice: dict[uuid.UUID, ComparisonEvaluator] = {}
    for group in active:
        ref = principal_ref(group.evaluator_type, group.evaluator_id)
        if ref is None or ref.type is PrincipalType.USER or (group.id not in new and not any(p.id in new for p in people.values())):
            continue
        for user_id in principal_member_ids(work.db, ref) & set(people):
            if group.id in new or people[user_id].id in new:
                twice[user_id] = people[user_id]
    if twice:
        work.notices.append(
            f"These evaluators are also members of a group that is an evaluator, so their view may count twice: "
            f"{listed(names_of(work.db, twice.values()).values())}."
        )


def update_evaluator(work: Work, evaluator: ComparisonEvaluator, payload: Assignment) -> None:
    """Changes which criteria an evaluator scores. Anything entered under a criterion taken away is deleted, and a submission
    returns to the evaluator when a criterion is added.

    Raises:
        HTTPException: 404 as `_chosen`; 409 when the scores are open, the evaluator was withdrawn, or a criterion would
            be taken away after the scores have been read.
    """
    db, comparison = work.db, work.comparison
    _require_sealed(comparison)
    if evaluator.withdrawn_at is not None:
        raise conflict("This evaluator has been withdrawn. Reinstate them first.")
    chosen = _chosen(db, comparison, payload)
    before = submissions.assigned(db, [evaluator], matrix.criteria_of(db, comparison.id))[evaluator.id]
    removed = [c for c in before if c.id not in {x.id for x in chosen}]
    added = [c for c in chosen if c.id not in {x.id for x in before}]
    if not removed and not added and evaluator.all_criteria == payload.all_criteria:
        return
    name = names_of(db, [evaluator])[evaluator.id]
    if removed:
        if comparison.rescored_after_opening:
            raise conflict("The scores have been read since the scoring started, so a criterion can no longer be taken from an evaluator.")
        ids = [c.id for c in removed]
        for table in (ComparisonScore, ComparisonOptionJudgement):
            db.execute(delete(table).where(table.evaluator_id == evaluator.id, table.criterion_id.in_(ids)))
        # The same sentence whether or not anything was entered, because that is not for the reader to know.
        work.notices.append(f"Anything {name} entered under the criteria taken away is deleted.")
    db.execute(delete(ComparisonEvaluatorCriterion).where(ComparisonEvaluatorCriterion.evaluator_id == evaluator.id))
    evaluator.all_criteria = payload.all_criteria
    if not payload.all_criteria:
        db.add_all([ComparisonEvaluatorCriterion(evaluator_id=evaluator.id, criterion_id=c.id) for c in chosen])
    db.flush()
    detail = {"evaluator": said(evaluator), **_assignment_detail(payload, chosen)}
    if added and evaluator.submitted_at is not None:
        evaluator.submitted_at = evaluator.submitted_by_id = None
        work.notices.append(f"{name} has to complete and submit their scores again.")
        detail["submissions_reopened"] = [said(evaluator)]
    work.record("evaluator_changed", detail)


def remove_evaluator(work: Work, evaluator: ComparisonEvaluator) -> None:
    """Removes an evaluator, with anything they entered.

    Raises:
        HTTPException: 409 when the scores are open or have been read, or the evaluator has submitted.
    """
    _require_sealed(work.comparison)
    if evaluator.submitted_at is not None or work.comparison.rescored_after_opening:
        raise conflict("This evaluator's scores have been submitted or read, so they are kept. Withdraw the evaluator instead.")
    detail = {"evaluator": said(evaluator)}
    work.db.delete(evaluator)
    work.db.flush()
    work.record("evaluator_removed", detail)


def withdraw(work: Work, evaluator: ComparisonEvaluator, reason: str) -> None:
    """Takes an evaluator out of the mean and the spread. Their scores stay readable.

    Raises:
        HTTPException: 409 when they are withdrawn already or the comparison is scored directly.
    """
    require_independent(work.comparison)
    if evaluator.withdrawn_at is not None:
        raise conflict("This evaluator has been withdrawn already.")
    evaluator.withdrawn_at, evaluator.withdrawn_reason = datetime.now(UTC), reason
    work.record("evaluator_withdrawn", {"evaluator": said(evaluator), "comment": reason})


def reinstate(work: Work, evaluator: ComparisonEvaluator) -> None:
    """Counts a withdrawn evaluator's scores again.

    Raises:
        HTTPException: 409 when they are not withdrawn or the comparison is scored directly.
    """
    require_independent(work.comparison)
    if evaluator.withdrawn_at is None:
        raise conflict("This evaluator has not been withdrawn.")
    evaluator.withdrawn_at = evaluator.withdrawn_reason = None
    detail: dict[str, Any] = {"evaluator": said(evaluator)}
    # Options and criteria may have been added while the evaluator was out, which reopens only counted submissions.
    if evaluator.submitted_at is not None and matrix.is_withheld(work.comparison):
        evaluator.submitted_at = evaluator.submitted_by_id = None
        detail["submissions_reopened"] = [said(evaluator)]
        work.notices.append(f"{names_of(work.db, [evaluator])[evaluator.id]} has to submit their scores again.")
    work.record("evaluator_reinstated", detail)


# --- an evaluator's own work ------------------------------------------------------------------------------------------


def submit(work: Work, evaluator: ComparisonEvaluator) -> None:
    """Submits an evaluator's scores, which locks them.

    Raises:
        HTTPException: 409 as `require_scoring`; 422 when there is nothing to score or a score is missing, naming the criteria.
    """
    require_scoring(evaluator, work.comparison)
    criteria = submissions.assigned(work.db, [evaluator], matrix.criteria_of(work.db, work.comparison.id))[evaluator.id]
    if not criteria:
        raise unprocessable("No evaluation criterion is assigned to this evaluator.")
    if not matrix.has_options(work.db, work.comparison.id):
        raise unprocessable("The comparison has no options to score.")
    left = submissions.missing(work.db, evaluator, criteria)
    if left:
        gaps = [
            f'"{audit_name(c.label)}" ({left[c.id]} option{"" if left[c.id] == 1 else "s"} {submissions.value_kind(c)})'
            for c in criteria if c.id in left
        ]
        more = f" and {len(gaps) - 5} more criteria" if len(gaps) > 5 else ""
        raise unprocessable(f"The scores cannot be submitted yet: {', '.join(gaps[:5])}{more}.")
    evaluator.submitted_at, evaluator.submitted_by_id = datetime.now(UTC), work.actor.id
    work.note("scores_submitted", {"evaluator": said(evaluator)})


def withdraw_submission(work: Work, evaluator: ComparisonEvaluator) -> None:
    """Takes a submission back so the evaluator can change their scores.

    Raises:
        HTTPException: 409 when the scores are open, the evaluator was withdrawn or nothing was submitted.
    """
    _require_sealed(work.comparison)
    if evaluator.withdrawn_at is not None:
        raise conflict("This evaluator has been withdrawn, so their scores can no longer be changed.")
    if evaluator.submitted_at is None:
        raise conflict("These scores have not been submitted.")
    evaluator.submitted_at = evaluator.submitted_by_id = None
    work.note("submission_withdrawn", {"evaluator": said(evaluator)})


# --- opening and reopening --------------------------------------------------------------------------------------------


def open_scores(work: Work, reason: str | None) -> None:
    """Opens the evaluators' scores for moderation. What an evaluator entered without submitting is read and counted too,
    except proposals of an AI client that they have not confirmed.

    Raises:
        HTTPException: 409 when they are open or the comparison is scored directly; 422 when no reason is given and an evaluator
            has not submitted, or there is no evaluator.
    """
    db, comparison = work.db, work.comparison
    _require_sealed(comparison)
    active = [e for e in submissions.evaluators_of(db, comparison.id) if e.withdrawn_at is None]
    outstanding = [e for e in active if e.submitted_at is None]
    if reason is None and not active:
        raise unprocessable("Nobody scores this comparison yet. Give a reason to continue without evaluators.")
    if outstanding:
        waiting = listed(names_of(db, outstanding).values())
        if reason is None:
            raise unprocessable(f"Not every evaluator has submitted. Give a reason to open the scores without: {waiting}.")
        work.notices.append(
            "Opened before these evaluators submitted; anything they entered is counted, and proposals they have not confirmed are "
            f"not: {waiting}."
        )
    comparison.scoring_opened_at, comparison.scoring_opened_by_id = datetime.now(UTC), work.actor.id
    comparison.scoring_opened_reason = reason
    work.record("scoring_opened", {
        "evaluators": len(active), "outstanding": [said(e) for e in outstanding], **({"comment": reason} if reason else {}),
    })


def reopen_scores(work: Work, reason: str, evaluator_ids: Collection[uuid.UUID] | None) -> None:
    """Seals the scores again so that evaluators can change them. The comparison is marked, because the scores were read and
    are no longer independent. Agreed scores are kept and withheld until the scores are opened again.

    Args:
        work: The change.
        reason: Why.
        evaluator_ids: The evaluators who have to submit again; every one that counts when `None`.

    Raises:
        HTTPException: 404 for an evaluator of another comparison; 409 when the scores are not open.
    """
    db, comparison = work.db, work.comparison
    require_independent(comparison)
    if matrix.is_withheld(comparison):
        raise conflict("The evaluators' scores are not open.")
    active = {e.id: e for e in submissions.evaluators_of(db, comparison.id) if e.withdrawn_at is None}
    ids = set(active) if evaluator_ids is None else set(evaluator_ids)
    if not ids <= set(active):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluator not found.")
    for evaluator_id in ids:
        active[evaluator_id].submitted_at = active[evaluator_id].submitted_by_id = None
    comparison.scoring_opened_at = comparison.scoring_opened_by_id = comparison.scoring_opened_reason = None
    comparison.rescored_after_opening = True
    work.record("scoring_reopened", {
        "comment": reason, "evaluators": [said(e) for e in active.values() if e.id in ids],
    })


def change_mode(work: Work, mode: ScoringMode, *, confirmed: bool) -> None:
    """Changes between one agreed score per cell and independent scoring. No score is deleted. The caller records the change.

    Raises:
        HTTPException: 409 when agreed scores would be withheld and that was not confirmed, or evaluators' scores are sealed.
    """
    db, comparison = work.db, work.comparison
    if mode is ScoringMode.INDEPENDENT:
        comparison.scoring_mode = mode
        if matrix.is_withheld(comparison) and matrix.has_agreed_values(db, comparison.id):
            if not confirmed:
                comparison.scoring_mode = ScoringMode.AGREED
                raise needs_confirmation(
                    "This comparison has scores. They are kept as agreed scores and withheld until the evaluators' scores are opened. "
                    "Confirm the change to continue.",
                    "confirm_mode_change",
                )
            work.notices.append("The scores entered so far are kept as agreed scores and withheld until the evaluators' scores are opened.")
        return
    if matrix.is_withheld(comparison) and submissions.evaluators_of(db, comparison.id):
        raise conflict("The evaluators' scores are sealed. Open them before the comparison is scored directly.")
    unagreed = matrix.load(db, comparison).unagreed if not matrix.is_withheld(comparison) else 0
    comparison.scoring_mode = mode
    if unagreed:
        subject = "1 cell has" if unagreed == 1 else f"{unagreed:,} cells have"
        work.notices.append(f"{subject} no agreed score and {'is' if unagreed == 1 else 'are'} empty now. The evaluators' scores are kept.")


def mark_agreed(db: Session, criterion_id: uuid.UUID, option_ids: Collection[uuid.UUID]) -> None:
    """Marks the agreed values of the cells for reassessment, because an evaluator's value they rest on changed."""
    now = datetime.now(UTC)
    db.execute(
        update(ComparisonScore).where(
            ComparisonScore.criterion_id == criterion_id, ComparisonScore.option_id.in_(option_ids),
            ComparisonScore.evaluator_id.is_(None), ComparisonScore.needs_reassessment_since.is_(None),
            has_value(ComparisonScore),
        ).values(needs_reassessment_since=now).execution_options(synchronize_session=False)
    )
    table = ComparisonOptionJudgement
    db.execute(
        update(table).where(
            table.criterion_id == criterion_id, table.evaluator_id.is_(None), table.needs_reassessment_since.is_(None),
            table.preferred_id.in_(option_ids) | table.other_id.in_(option_ids),
        ).values(needs_reassessment_since=now).execution_options(synchronize_session=False)
    )
