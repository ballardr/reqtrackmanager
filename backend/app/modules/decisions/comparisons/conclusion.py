"""
Module: modules.decisions.comparisons.conclusion

What an options comparison concludes: the options it recommends, the reason where they are not the highest ranked, and what the
person should know before they conclude or approve it.

Responsibilities:
- `reason_required`: whether a set of recommended options needs a reason.
- `warnings_of`, `check`: what is incomplete, out of date, unconfirmed or not agreed.
- `recommend`: sets the recommended options.
- `conclude`: concludes the comparison and stores the version.

Design decisions:
- Recommending is optional, and a conclusion may recommend several options. A reason is asked for only when the set is not the
  first in the ranking; options that share a rank stand for each other.
- A warning never stops anyone. A missing reason does, because the record would otherwise contradict its own ranking silently, and
  so does a criterion that the comparison's type enforces and the comparison lacks.
- While evaluators' scores are sealed nothing is said about the result, because a warning would disclose what they have scored.
- Nothing here commits. The caller holds the lock on the comparison's row.

Dependencies: `matrix`, `scoring.reassessment_count`, `service` (the move), `versions`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions.comparisons import edits, enforced, matrix, parts, scoring, service, versions
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.comparisons.parts import Work, audit_name, text_or_none
from app.modules.decisions.comparisons.schemas import REASON_LIMIT
from app.modules.decisions.comparisons.version_marks import next_number
from app.modules.decisions.comparisons.version_schemas import (
    ComparisonConclude,
    ConclusionCheck,
    ConclusionWarning,
    RecommendedOption,
    WarningKind,
)

#: The most recommended options an audit event names.
_NAMED_OPTIONS = 20


def recommended(grid: matrix.Matrix) -> list[matrix.OptionRow]:
    """The recommended options, in the order of the result."""
    return [option for option in grid.ranked_order() if option.is_recommended]


def reason_required(grid: matrix.Matrix) -> bool:
    """Whether the recommended options are not the highest ranked: one is incomplete or ruled out, or their ranks are not the
    first of the ranking. No recommended option needs no reason, and neither do options that passed where nothing is ranked."""
    chosen = [grid.results[str(option.id)] for option in recommended(grid)]
    if any(result.state in ("incomplete", "ruled_out") for result in chosen):
        return True
    ranks = sorted(result.rank for result in grid.results.values() if result.rank is not None)
    held = sorted(result.rank for result in chosen if result.rank is not None)
    return held != ranks[:len(held)]


def _counted(kind: WarningKind, count: int, one: str, many: str) -> list[ConclusionWarning]:
    return [ConclusionWarning(kind=kind, count=count, text=one if count == 1 else many.format(count=count))] if count else []


def warnings_of(grid: matrix.Matrix, to_reassess: int) -> list[ConclusionWarning]:
    """What the person should know about a result whose scores are open.

    Args:
        grid: The comparison's matrix.
        to_reassess: `scoring.reassessment_count`.
    """
    if not grid.options:
        return [ConclusionWarning(kind="no_options", count=0, text="The comparison has no options.")]
    if not grid.criteria:
        return [ConclusionWarning(kind="no_criteria", count=0, text="The comparison has no evaluation criteria.")]
    found = [] if grid.weights.problem is None else [
        ConclusionWarning(kind="weights", count=1, text=f"The weights give no result: {grid.weights.problem}")
    ]
    return found + [
        *_counted(
            "incomplete", sum(result.state == "incomplete" for result in grid.results.values()),
            "1 option has no complete result.", "{count} options have no complete result.",
        ),
        *_counted(
            "needs_reassessment", to_reassess, "1 value needs reassessment, because a record it rests on changed.",
            "{count} values need reassessment, because a record they rest on changed.",
        ),
        *_counted(
            "unconfirmed", grid.proposed_values, "1 value was proposed by an AI client and has not been confirmed.",
            "{count} values were proposed by an AI client and have not been confirmed.",
        ),
        *_counted("unagreed", grid.unagreed, "1 value has not been agreed.", "{count} values have not been agreed."),
    ]


def check(db: Session, project: Project, comparison: OptionsComparison) -> ConclusionCheck:
    """What concluding, or approving, the comparison as it is now would rest on."""
    grid = matrix.load(db, comparison)
    return ConclusionCheck(
        row_version=comparison.row_version, scores_withheld=grid.withheld,
        recommended_options=[RecommendedOption(id=o.id, label=o.label) for o in grid.options if o.is_recommended],
        reason_required=None if grid.withheld else reason_required(grid),
        warnings=[] if grid.withheld else warnings_of(grid, scoring.reassessment_count(db, comparison)),
        enforced_gaps=enforced.marks(db, project, comparison, grid.criteria)[1],
    )


def _named(options: Sequence[Any]) -> list[str]:
    """The options as an audit event names them."""
    shown = [audit_name(option.label) for option in options[:_NAMED_OPTIONS]]
    return shown + ([f"and {len(options) - _NAMED_OPTIONS} more"] if len(options) > _NAMED_OPTIONS else [])


def recommend(work: Work, option_ids: Sequence[uuid.UUID] | None, reason: str | None, *, states_reason: bool) -> None:
    """Sets the recommended options and why they are not the highest ranked. Whether a reason is needed is decided when the
    comparison is concluded, because the scores may still change.

    Args:
        work: The change, to a comparison that is still being worked on.
        option_ids: The options; `None` keeps those recommended now.
        reason: The reason, in Markdown.
        states_reason: Whether the request gives a reason, blank included. Without one, the reason stays with the same options and is
            removed with them, because it was given for others.

    Raises:
        HTTPException: 404 for an option of another comparison; 422 for a reason over its limit.
    """
    db, comparison = work.db, work.comparison
    held = parts.recommended_options(db, comparison.id)
    chosen = list(held)
    changed = False
    if option_ids is not None:
        found = parts.options_by_id(db, comparison.id, set(option_ids))
        chosen = sorted(found.values(), key=lambda o: (o.position, str(o.id)))
        changed = {o.id for o in chosen} != {o.id for o in held}
        if changed:
            for option in held:
                option.is_recommended = option.id in found
            for option in chosen:
                option.is_recommended = True
    wanted = comparison.recommendation_reason
    if states_reason:
        wanted = text_or_none(reason)
        edits.check_markdown({"recommendation_reason": wanted}, {"recommendation_reason": REASON_LIMIT})
    elif changed:
        wanted = None
    if not changed and wanted == comparison.recommendation_reason:
        return
    comparison.recommendation_reason = wanted
    work.record("recommendation_changed", {"recommended": _named(chosen), **({"comment": wanted} if wanted else {})})


def conclude(work: Work, payload: ComparisonConclude) -> tuple[int, list[ConclusionWarning]]:
    """Concludes the comparison: writes the conclusion the request gives, locks the content and stores a version of it.

    Args:
        work: The change. The caller has checked the right to edit.
        payload: The conclusion.

    Returns:
        `(version number, warnings)`.

    Raises:
        ValueError: As `service.require_concludable`, or when the project's lifecycle settings refuse the move.
        HTTPException: 404 for an option of another comparison; 409 while a criterion its type enforces is missing or differs; 422 for
            text over its limit, or when the recommended options are not the highest ranked and no reason is given.
    """
    db, comparison = work.db, work.comparison
    service.require_concludable(db, comparison)
    given = payload.model_fields_set
    texts: dict[str, Any] = {name: text_or_none(getattr(payload, name)) for name in ("summary", "recommendation") if name in given}
    if texts:
        edits.stage_comparison_update(db, work.project, comparison, work.actor, texts)
    if {"recommended_option_ids", "recommendation_reason"} & given:
        recommend(
            work, payload.recommended_option_ids, payload.recommendation_reason, states_reason="recommendation_reason" in given,
        )
    db.flush()
    grid = matrix.load(db, comparison)
    held = enforced.standing(db, work.project, comparison, grid.criteria)
    enforced.require_complete(held)
    needs_reason = reason_required(grid)
    if needs_reason and not comparison.recommendation_reason:
        raise parts.unprocessable("The recommended options are not the highest ranked. Give the reason in recommendation_reason.")
    to_reassess = scoring.reassessment_count(db, comparison)
    warnings = warnings_of(grid, to_reassess)
    number = next_number(db, comparison)
    service.conclude(
        db, comparison, work.actor, comment=comparison.recommendation_reason if needs_reason else None, via_mcp=work.via_ai,
        about={
            "version": number, "recommended": _named(recommended(grid)), **({"warnings": {w.kind: w.count for w in warnings}} if warnings else {}),
        },
    )
    versions.store(db, work.project, comparison, work.actor, grid, warnings, number, to_reassess, held)
    return number, warnings
