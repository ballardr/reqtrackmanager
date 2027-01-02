"""
Module: modules.decisions.comparisons.template_use

Copies a comparison type's template into a comparison: its scoring settings and its evaluation criteria.

Responsibilities:
- `fill_new`: for a comparison that is being created.
- `apply_to`: for one that has no criteria yet, at the request of whoever may edit it.

Design decisions:
- The comparison receives copies and keeps no reference to the template, so a later change of the template or of the type
  changes no comparison.
- A template is applied only where there are no criteria, so it replaces no work and cannot add a criterion twice. Without
  criteria there are no scores either, so its scale and scoring mode strand none.
- A weight the template gives is a person's judgement, recorded at the time it is copied and under nobody's name: whoever
  creates the comparison did not choose it. An AI client can therefore not replace it with a proposal of its own.
- Nothing here commits.

Dependencies: `type_templates`, `service` (the template in effect), `parts`, `evaluators` (change of scoring mode).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.models.assessment import ScoreMethod, ValueBasis
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import matrix, parts, service, submissions
from app.modules.decisions.comparisons.evaluators import change_mode
from app.modules.decisions.comparisons.models import ComparisonCriterion, OptionsComparison
from app.modules.decisions.comparisons.type_templates import TemplateCriterion, TypeTemplate

_SETTINGS = ("scale_min", "scale_max", "weighting_method", "scoring_mode", "spread_threshold")


def _criterion(comparison: OptionsComparison, source: TemplateCriterion, position: int, now: datetime) -> ComparisonCriterion:
    """A new criterion of the comparison with the values of `source`."""
    given = source.is_mandatory or source.weight is not None or source.importance_rank is not None
    return ComparisonCriterion(
        id=uuid.uuid4(), comparison_id=comparison.id, label=source.label, description=source.description,
        criterion_type=source.criterion_type, is_mandatory=bool(source.is_mandatory), minimum_score=source.minimum_score,
        is_weighted=bool(source.is_weighted), given_by_evaluators=source.given_by_evaluators, unit=source.unit,
        score_method=source.score_method, weight=Decimal(1) if source.weight is None else source.weight,
        importance_rank=source.importance_rank, position=position, lowest_meaning=source.lowest_meaning,
        highest_meaning=source.highest_meaning, basis=ValueBasis.ENTERED, recorded_at=now if given else None,
    )


def _fill(work: parts.Work, template: TypeTemplate) -> list[ComparisonCriterion]:
    """Gives a comparison without criteria the settings and criteria of `template`.

    Raises:
        HTTPException: 422 when the template holds more criteria than the server allows now, or compares more options in pairs
            than it allows; 409 when the scoring mode cannot be changed.
    """
    comparison = work.comparison
    parts.check_criterion_count(len(template.criteria), len(template.weighted), template.weighting_method)
    if template.scoring_mode is not comparison.scoring_mode:
        change_mode(work, template.scoring_mode, confirmed=True)
    for name in _SETTINGS:
        setattr(comparison, name, getattr(template, name))
    now = datetime.now(UTC)
    criteria = [_criterion(comparison, source, position, now) for position, source in enumerate(template.criteria)]
    work.db.add_all(criteria)
    work.db.flush()
    parts.refresh_weights(work, criteria)
    return criteria


def _said(comparison: OptionsComparison, criteria: list[ComparisonCriterion]) -> dict[str, Any]:
    """What the audit event says: the settings and the names of the criteria."""
    return {
        "criteria": [parts.audit_name(c.label) for c in criteria], "scale_min": comparison.scale_min, "scale_max": comparison.scale_max,
        "weighting_method": comparison.weighting_method.value, "scoring_mode": comparison.scoring_mode.value,
        "spread_threshold": f"{comparison.spread_threshold.normalize():f}",
    }


def fill_new(db: Session, project: Project, comparison: OptionsComparison, actor: User, *, via_ai: bool = False) -> None:
    """Applies the template of the comparison's type, if it has one, to a comparison created in this request.

    Args:
        db: Active session.
        project / comparison: The new comparison and its project.
        actor: Who creates it.
        via_ai: The request came from an AI client.

    Raises:
        HTTPException: 422 when the template holds more criteria than the server allows now.
    """
    template = service.template_in_effect(db, project, comparison.comparison_type_id)
    if template is None:
        return
    work = parts.Work(db, project, comparison, actor, via_ai=via_ai)
    work.note("template_applied", _said(comparison, _fill(work, template)))


def apply_to(work: parts.Work) -> int:
    """Applies the template of the comparison's type to a comparison that has no criteria.

    Returns:
        The number of criteria added.

    Raises:
        HTTPException: 409 when the comparison has criteria, its type has no template, or its scoring mode cannot be changed;
            422 as `fill_new`, or for more options than can be compared in pairs.
    """
    db, comparison = work.db, work.comparison
    if matrix.criteria_of(db, comparison.id):
        raise parts.conflict("This comparison has evaluation criteria. A template is applied only to a comparison without any.")
    template = service.template_in_effect(db, work.project, comparison.comparison_type_id)
    if template is None:
        raise parts.conflict("The type of this comparison has no template.")
    if any(c.score_method is ScoreMethod.PAIRWISE for c in template.criteria):
        parts.check_option_count(parts.option_count(db, comparison.id), in_pairs=True)
    criteria = _fill(work, template)
    work.record("template_applied", {
        **_said(comparison, criteria),
        **submissions.reopen_submissions(work, "Criteria were added", criterion_ids={c.id for c in criteria}),
    })
    return len(criteria)
