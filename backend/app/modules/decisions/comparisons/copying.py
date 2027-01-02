"""
Module: modules.decisions.comparisons.copying

What a copy of a comparison takes besides its own fields (`RecordCopier.copy_parts`).

Design decisions:
- A copy is a new assessment of the same choice, so it takes how the source is scored, its options, criteria, weights and the
  records they name, and never its scores, pairwise answers, evaluators, files or conclusion.
- Weights judged in pairs rest on answers that are not copied, so the copy starts with their values as direct weights.
- A weight keeps whose judgement it is, so a weight that an AI client proposed still needs to be confirmed in the copy.
- A copy has what its type enforces now, whether or not the source does.
- A record the person may not view is left out, as they could not have named it.

Dependencies: `matrix`, `references`, `parts` (ceilings).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.assessment import WeightingMethod
from app.modules.decisions.comparisons import matrix, template_use
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonOption,
    ComparisonReference,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import RecordRefIn
from app.modules.decisions.comparisons.parts import (
    Work,
    check_criterion_count,
    check_option_count,
    judged_standing,
    standing_of,
    takes_judged_standing,
)
from app.modules.decisions.comparisons.references import Names, Role, set_references
from app.modules.registry import RecordImportContext

_SETTINGS = ("scale_min", "scale_max", "scoring_mode", "spread_threshold")
_CRITERION = (
    "label", "description", "criterion_type", "is_mandatory", "minimum_score", "is_weighted", "given_by_evaluators", "unit",
    "scale_min", "scale_max", "pass_score", "fail_score", "number_scoring", "score_method", "weight", "importance_rank", "position",
    "lowest_meaning", "highest_meaning", "importance_rationale",
)
_OPTION = ("label", "description", "position", "supplier", "external_reference", "url")


def copy_comparison_parts(ctx: RecordImportContext, source: OptionsComparison, copy: OptionsComparison) -> None:
    """Fills the new draft `copy` from `source`. Does not commit.

    Args:
        ctx: Session, project and the person copying.
        source: The comparison copied from.
        copy: The new comparison.

    Raises:
        HTTPException: 422 when the source holds more options or criteria than the server allows now.
    """
    db = ctx.db
    for name in _SETTINGS:
        setattr(copy, name, getattr(source, name))
    pairwise = source.weighting_method is WeightingMethod.PAIRWISE
    copy.weighting_method = WeightingMethod.DIRECT if pairwise else source.weighting_method
    options = list(db.scalars(
        select(ComparisonOption).where(ComparisonOption.comparison_id == source.id)
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ))
    criteria = matrix.criteria_of(db, source.id)
    check_criterion_count(len(criteria), sum(c.is_weighted for c in criteria), copy.weighting_method)
    check_option_count(len(options), in_pairs=any(matrix.scored_in_pairs(c) for c in criteria))
    weighted = [c for c in criteria if c.is_weighted]
    judged = judged_standing(db, weighted) if pairwise else None
    new_ids = {part_id: uuid.uuid4() for part_id in (*(o.id for o in options), *(c.id for c in criteria))}
    db.add_all([
        ComparisonOption(id=new_ids[o.id], comparison_id=copy.id, **{name: getattr(o, name) for name in _OPTION}) for o in options
    ])
    db.add_all([
        ComparisonCriterion(
            id=new_ids[c.id], comparison_id=copy.id, **{name: getattr(c, name) for name in _CRITERION},
            **(judged if judged is not None and takes_judged_standing(c) else standing_of(c)),
        )
        for c in criteria
    ])
    db.flush()

    names = Names(db, ctx.project, ctx.user.id)
    for role, part_ids in ((Role.OPTION, [o.id for o in options]), (Role.SOURCE, [c.id for c in criteria])):
        column = getattr(ComparisonReference, role.value)
        rows = list(db.scalars(
            select(ComparisonReference).where(column.in_(part_ids), ComparisonReference.record_id.is_not(None))
            .order_by(ComparisonReference.created_at, ComparisonReference.id)
        ))
        seen = names.visible({(row.record_type, row.record_id) for row in rows if row.record_id is not None})
        wanted: dict[uuid.UUID, list[RecordRefIn]] = {}
        for row in rows:
            if row.record_id is not None and (row.record_type, row.record_id) in seen:
                wanted.setdefault(new_ids[getattr(row, role.value)], []).append(RecordRefIn(type=row.record_type, id=row.record_id))
        set_references(db, ctx.project, copy, ctx.user.id, names, role, wanted)
    template_use.apply_enforced(Work(db, ctx.project, copy, ctx.user))
