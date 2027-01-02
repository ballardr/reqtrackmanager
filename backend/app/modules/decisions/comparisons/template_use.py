"""
Module: modules.decisions.comparisons.template_use

Copies a comparison type's template into a comparison: its scoring settings and its evaluation criteria.

Responsibilities:
- `fill_new`: for a comparison that is being created, with the whole template or only what it enforces.
- `apply_to`: the whole template for one that has no criteria of its own yet, at the request of whoever may edit it.
- `add_missing`, `apply_enforced`: the enforced criteria for a comparison that has others.

Design decisions:
- The comparison receives copies and keeps no reference to the template, so a later change of the template or of the type
  changes no comparison.
- A whole template is applied only where there are no criteria but enforced ones and no values, so it replaces no work and cannot add
  a criterion twice, and its scale and scoring mode strand no score.
- A new type adds the criteria it enforces and changes none, because a change may delete values. Changing one that differs is asked
  for by a person.
- The weight of an enforced criterion is copied only into a comparison without criteria. Beside others its number means nothing, so
  there it starts like a weight nobody has given.
- A weight given in the template is the organisation's judgement and counts as entered, with no person's name and at the time it
  was copied. One left out counts as not given.

Dependencies: `enforced`, `service` (the template in effect), `parts`, `evaluators` (the scoring mode), `submissions`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.assessment import CriterionType, ScoreMethod, ValueBasis
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import enforced, matrix, parts, service, submissions
from app.modules.decisions.comparisons.ceilings import pairs_problem
from app.modules.decisions.comparisons.evaluators import change_mode
from app.modules.decisions.comparisons.models import ComparisonCriterion, OptionsComparison
from app.modules.decisions.comparisons.part_schemas import CriterionUpdate, ExistingScores
from app.modules.decisions.comparisons.type_templates import TemplateCriterion, TypeTemplate

_SETTINGS = ("weighting_method", "scoring_mode", "spread_threshold")


def _criterion(comparison: OptionsComparison, source: TemplateCriterion, position: int, now: datetime) -> ComparisonCriterion:
    """A new criterion of the comparison with the values of `source`."""
    given = source.is_mandatory or source.weight is not None or source.importance_rank is not None
    return ComparisonCriterion(
        id=uuid.uuid4(), comparison_id=comparison.id, label=source.label, description=source.description,
        criterion_type=source.criterion_type, is_mandatory=bool(source.is_mandatory), minimum_score=source.minimum_score,
        is_weighted=bool(source.is_weighted), given_by_evaluators=source.given_by_evaluators, unit=source.unit,
        scale_min=source.scale_min, scale_max=source.scale_max, pass_score=source.pass_score, fail_score=source.fail_score,
        number_scoring=None if source.number_scoring is None else source.number_scoring.stored(),
        score_method=source.score_method, weight=Decimal(1) if source.weight is None else source.weight,
        importance_rank=source.importance_rank, position=position, lowest_meaning=source.lowest_meaning,
        highest_meaning=source.highest_meaning, basis=ValueBasis.ENTERED, recorded_at=now if given else None,
    )


def _fill(work: parts.Work, template: TypeTemplate, held: Sequence[ComparisonCriterion] = ()) -> list[ComparisonCriterion]:
    """Gives a comparison the settings of `template` and the criteria it does not hold.

    Args:
        work: The change.
        template: The template.
        held: The comparison's criteria, each one that the template enforces. They keep their content and take their place.

    Returns:
        The criteria added.

    Raises:
        HTTPException: 422 when the template holds more criteria than the server allows now, or compares more options in pairs
            than it allows; 409 when the scoring mode cannot be changed.
    """
    comparison = work.comparison
    parts.check_criterion_count(len(template.criteria), len(template.weighted), template.weighting_method)
    if template.scoring_mode is not comparison.scoring_mode:
        change_mode(work, template.scoring_mode, confirmed=True)
    parts.set_scale(work, (template.scale_min, template.scale_max), convert=True)
    for name in _SETTINGS:
        setattr(comparison, name, getattr(template, name))
    now = datetime.now(UTC)
    present = {enforced.criterion_key(c.label): c for c in held}
    added: list[ComparisonCriterion] = []
    for position, source in enumerate(template.criteria):
        criterion = present.pop(source.key, None) if source.is_enforced else None
        if criterion is None:
            added.append(_criterion(comparison, source, position, now))
        else:
            criterion.position = position
            criterion.importance_rank = source.importance_rank if criterion.is_weighted else None
    work.db.add_all(added)
    work.db.flush()
    parts.refresh_weights(work, [*held, *added])
    return added


def _said(comparison: OptionsComparison, criteria: list[ComparisonCriterion]) -> dict[str, Any]:
    """What the audit event says: the settings and the names of the criteria."""
    return {
        "criteria": [parts.audit_name(c.label) for c in criteria], "scale_min": comparison.scale_min, "scale_max": comparison.scale_max,
        "weighting_method": comparison.weighting_method.value, "scoring_mode": comparison.scoring_mode.value,
        "spread_threshold": f"{comparison.spread_threshold.normalize():f}",
    }


def _in_pairs_where_possible(work: parts.Work, rule: TemplateCriterion, options: int) -> ScoreMethod:
    """How the options are scored under an enforced criterion: in pairs as the template says, unless there are more options than one
    set of pairs may hold. The method is not enforced, so it must not make the criterion impossible to add."""
    too_many = rule.score_method is ScoreMethod.PAIRWISE and pairs_problem(options, "options") is not None
    return ScoreMethod.SCALE if too_many else rule.score_method


def _add(
    work: parts.Work, rules: Sequence[TemplateCriterion], present: Sequence[ComparisonCriterion], *, with_weights: bool,
) -> list[ComparisonCriterion]:
    """Adds enforced criteria after those the comparison has.

    Args:
        work: The change.
        rules: The criteria, with their minimum score on the comparison's scale.
        present: The comparison's criteria.
        with_weights: Whether the template's weights and places are copied.

    Raises:
        HTTPException: 422 for more criteria than the server allows.
    """
    comparison = work.comparison
    weighted = sum(c.is_weighted for c in present) + sum(bool(rule.is_weighted) for rule in rules)
    parts.check_criterion_count(len(present) + len(rules), weighted, comparison.weighting_method)
    options = parts.option_count(work.db, comparison.id) if any(rule.score_method is ScoreMethod.PAIRWISE for rule in rules) else 0
    now = datetime.now(UTC)
    first = max((c.position for c in present), default=-1) + 1
    added = [
        _criterion(comparison, rule.model_copy(update={
            "score_method": _in_pairs_where_possible(work, rule, options), **({} if with_weights else {"weight": None, "importance_rank": None}),
        }), first + n, now)
        for n, rule in enumerate(rules)
    ]
    work.db.add_all(added)
    work.db.flush()
    parts.refresh_weights(work, [*present, *added])
    return added


def fill_new(
    db: Session, project: Project, comparison: OptionsComparison, actor: User, *, via_ai: bool = False, whole: bool = True,
) -> None:
    """Applies the template of the comparison's type, if it has one, to a comparison created in this request.

    Args:
        db: Active session.
        project / comparison: The new comparison and its project.
        actor: Who creates it.
        via_ai: The request came from an AI client.
        whole: False for only the criteria the type enforces, on the comparison's own settings.

    Raises:
        HTTPException: 422 when the template holds more criteria than the server allows now.
    """
    template = service.template_in_effect(db, project, comparison.comparison_type_id)
    if template is None:
        return
    work = parts.Work(db, project, comparison, actor, via_ai=via_ai)
    if whole:
        work.note("template_applied", _said(comparison, _fill(work, template)))
        return
    rules = enforced.standing(db, project, comparison, []).missing
    if rules:
        added = _add(work, rules, [], with_weights=template.weighting_method is comparison.weighting_method)
        work.note("enforced_criteria_added", {"criteria": [parts.audit_name(c.label) for c in added]})


def apply_to(work: parts.Work) -> int:
    """Applies the template of the comparison's type to a comparison without criteria of its own.

    Returns:
        The number of criteria added.

    Raises:
        HTTPException: 409 when the comparison has criteria that its type does not enforce, or values, its type has no template, or its
            scoring mode cannot be changed; 422 as `fill_new`, or for more options than can be compared in pairs.
    """
    db, comparison = work.db, work.comparison
    held = matrix.criteria_of(db, comparison.id)
    template = service.template_in_effect(db, work.project, comparison.comparison_type_id)
    if held:
        standing = enforced.standing(db, work.project, comparison, held)
        if any(c.id not in standing.rules for c in held):
            raise parts.conflict("This comparison has evaluation criteria. A template is applied only to a comparison without any of its own.")
        if parts.has_values(db, comparison):
            raise parts.conflict("This comparison has values. A template is applied only before the options are scored.")
    if template is None:
        raise parts.conflict("The type of this comparison has no template.")
    if any(c.score_method is ScoreMethod.PAIRWISE for c in template.criteria):
        parts.check_option_count(parts.option_count(db, comparison.id), in_pairs=True)
    criteria = _fill(work, template, held)
    work.record("template_applied", {
        **_said(comparison, criteria),
        **submissions.reopen_submissions(work, "Criteria were added", criterion_ids={c.id for c in criteria}),
    })
    return len(criteria)


def _add_missing(work: parts.Work, held: enforced.Standing, present: Sequence[ComparisonCriterion]) -> int:
    """Adds what `held` says is missing, and records it."""
    if not held.missing:
        return 0
    started = parts.scoring_started(work.db, work.comparison)
    template = service.template_in_effect(work.db, work.project, work.comparison.comparison_type_id)
    alike = template is not None and template.weighting_method is work.comparison.weighting_method
    added = _add(work, held.missing, present, with_weights=not present and alike)
    if any(c.is_weighted or c.is_mandatory for c in added):
        parts.note_weight_change(work, started=started)
    work.record("enforced_criteria_added", {
        "criteria": [parts.audit_name(c.label) for c in added],
        **submissions.reopen_submissions(work, "Criteria were added", criterion_ids={c.id for c in added}),
    })
    return len(added)


def add_missing(work: parts.Work) -> int:
    """Adds the criteria the comparison's type enforces and the comparison lacks. One that is there with other settings is left for a
    person to change.

    Returns:
        How many were added.

    Raises:
        HTTPException: 422 for more criteria than the server allows.
    """
    present = matrix.criteria_of(work.db, work.comparison.id)
    return _add_missing(work, enforced.standing(work.db, work.project, work.comparison, present), present)


def _as_enforced(
    work: parts.Work, criterion: ComparisonCriterion, rule: TemplateCriterion, *, discard_scores: bool, existing_scores: ExistingScores | None,
) -> CriterionUpdate:
    """The edit that makes a criterion fulfil its rule and keeps everything that is not enforced and still has a meaning."""
    same = criterion.criterion_type is rule.criterion_type
    kept: Any = criterion if same else rule
    scaled: Any = rule if rule.fixes_scale else kept
    is_text = rule.criterion_type is CriterionType.TEXT
    options = 0 if same else parts.option_count(work.db, work.comparison.id)
    return CriterionUpdate(
        label=criterion.label, description=criterion.description, criterion_type=rule.criterion_type, is_mandatory=bool(rule.is_mandatory),
        minimum_score=rule.minimum_score, is_weighted=not is_text and bool(kept.is_weighted), given_by_evaluators=kept.given_by_evaluators,
        unit=kept.unit, scale_min=scaled.scale_min, scale_max=scaled.scale_max, pass_score=kept.pass_score, fail_score=kept.fail_score,
        number_scoring=kept.number_scoring, score_method=criterion.score_method if same else _in_pairs_where_possible(work, rule, options),
        lowest_meaning=criterion.lowest_meaning, highest_meaning=criterion.highest_meaning, discard_scores=discard_scores,
        existing_scores=existing_scores,
    )


def apply_enforced(
    work: parts.Work, *, discard_scores: bool = False, existing_scores: ExistingScores | None = None,
) -> tuple[int, int]:
    """Gives the comparison every criterion its type enforces, as it is enforced.

    Args:
        work: The change.
        discard_scores: Whether the person asked for the values to be deleted that a criterion cannot keep with its enforced type.
        existing_scores: What the person decided about scores given on another scale than the enforced one.

    Returns:
        `(how many were added, how many were changed)`.

    Raises:
        HTTPException: 409 naming every criterion that has such values, when they were not asked to be deleted, or whose scores are to be kept
            or converted; 422 for more criteria than
            the server allows.
    """
    present = matrix.criteria_of(work.db, work.comparison.id)
    held = enforced.standing(work.db, work.project, work.comparison, present)
    questions: dict[str, list[str]] = {}
    for criterion in present:
        if criterion.id not in held.differing:
            continue
        payload = _as_enforced(work, criterion, held.rules[criterion.id], discard_scores=discard_scores, existing_scores=existing_scores)
        try:
            parts.update_criterion(work, criterion, payload, by_type=True)
        except HTTPException as exc:
            # Only the questions to the person are collected, so each is answered for all the criteria at once.
            if not (isinstance(exc.detail, dict) and "confirm_with" in exc.detail):
                raise
            questions.setdefault(exc.detail["confirm_with"], []).append(exc.detail["message"])
    if "discard_scores" in questions:
        raise parts.needs_confirmation(" ".join(questions["discard_scores"]), "discard_scores")
    if questions:
        raise parts.needs_choice(" ".join(dict.fromkeys(questions["existing_scores"])))
    return _add_missing(work, held, present), len(held.differing)
