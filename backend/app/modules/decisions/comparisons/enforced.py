"""
Module: modules.decisions.comparisons.enforced

Which evaluation criteria the type of a comparison enforces, and how far the comparison has them.

Responsibilities:
- `standing`: the criteria of a comparison that are enforced, and what is missing or differs.
- `require_kept`, `require_removable`: refuse a change that an enforced criterion does not allow.
- `require_complete`: refuses a conclusion while something is missing or differs.
- `marks`: the type that enforces each criterion, for showing it.

Design decisions:
- A rule is read from the type's template at the moment it matters and is never stored with the comparison. A criterion is free again
  when the type stops enforcing it or the comparison gets another type, and a criterion enforced later is asked for at the next conclusion.
- A criterion is recognised by its name. Where two have the name, the one that fulfils the rule counts, so the other may be deleted.
- A minimum score keeps its place on the default scale of the comparison, which may be another one than the template's. One that is
  stated for the criterion's own scale needs no conversion.
- A comparison that is not being worked on is never measured against the present rules: its marks come from the version it concluded with.

Dependencies: `service.template_in_effect`, `type_templates`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assessment import CriterionType
from app.models.project import Project
from app.modules.decisions.comparisons import edits, service
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonVersion, OptionsComparison
from app.modules.decisions.comparisons.part_schemas import EnforcedGap
from app.modules.decisions.comparisons.type_templates import TemplateCriterion, criterion_key, on_default_scale

#: What an enforced criterion fixes besides its name, with its words.
FIXED = {
    "criterion_type": "type", "is_mandatory": "mandatory setting", "minimum_score": "minimum score", "scale_min": "scale",
    "scale_max": "scale",
}
TYPE_WORDS = {
    CriterionType.SCALE: "Scale", CriterionType.PASS_FAIL: "Pass or Fail", CriterionType.TEXT: "Text", CriterionType.NUMBER: "Number",
}


@dataclass(frozen=True)
class Standing:
    """A comparison measured against what its type enforces.

    Attributes:
        type_name: The type.
        rules: By criterion, the rule it stands for, fulfilled or not.
        differing: By criterion, the names in `FIXED` that are not as enforced.
        missing: The enforced criteria the comparison does not have.
    """

    type_name: str = ""
    rules: dict[uuid.UUID, TemplateCriterion] = field(default_factory=dict)
    differing: dict[uuid.UUID, list[str]] = field(default_factory=dict)
    missing: list[TemplateCriterion] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        """Whether every enforced criterion is there as enforced."""
        return not self.missing and not self.differing

    def gaps(self) -> list[EnforcedGap]:
        """What is missing or differs, in words for a person."""
        return [
            *(EnforcedGap(criterion_id=None, label=rule.label, text=f'"{rule.label}" ({_wanted(rule)}) is missing.') for rule in self.missing),
            *(
                EnforcedGap(
                    criterion_id=key, label=self.rules[key].label,
                    text=f'"{self.rules[key].label}" has to be {_wanted(self.rules[key], scale="scale_min" in names or "scale_max" in names)}.',
                )
                for key, names in self.differing.items()
            ),
        ]


def _wanted(rule: TemplateCriterion, *, scale: bool = False) -> str:
    """What is enforced: "Scale, mandatory, at least 3", with its own scale if it has one. `scale` names the default scale too."""
    own = f", from {rule.scale_min} to {rule.scale_max}" if rule.scale_min is not None else ", on the default scale" if scale else ""
    minimum = "" if rule.minimum_score is None else f", at least {rule.minimum_score.normalize():f}"
    return f"{TYPE_WORDS[rule.criterion_type]}, {'mandatory' if rule.is_mandatory else 'not mandatory'}{minimum}{own}"


def _differences(criterion: ComparisonCriterion, rule: TemplateCriterion) -> list[str]:
    return [name for name in _fixed(rule) if getattr(criterion, name) != getattr(rule, name)]


def _fixed(rule: TemplateCriterion) -> list[str]:
    """The names in `FIXED` that a rule fixes."""
    return [name for name, words in FIXED.items() if words != "scale" or rule.fixes_scale]


def standing(
    db: Session, project: Project, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion],
) -> Standing:
    """Measures the comparison's criteria against what its type enforces now.

    Args:
        db: Active session (read only).
        project: The comparison's project.
        comparison: The comparison.
        criteria: Its criteria, in order.
    """
    template = service.template_in_effect(db, project, comparison.comparison_type_id)
    enforced = [] if template is None else [c for c in template.criteria if c.is_enforced]
    if template is None or not enforced:
        return Standing()
    found = Standing(type_name=service.type_name_of(db, comparison) or "")
    scales = (template.scale_min, template.scale_max), (comparison.scale_min, comparison.scale_max)
    for criterion in enforced:
        rule = on_default_scale(criterion, *scales)
        named = [(_differences(c, rule), c.id) for c in criteria if criterion_key(c.label) == rule.key]
        if not named:
            found.missing.append(rule)
            continue
        differences, criterion_id = min(named, key=lambda entry: bool(entry[0]))
        found.rules[criterion_id] = rule
        if differences:
            found.differing[criterion_id] = differences
    return found


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def require_kept(held: Standing, criterion: ComparisonCriterion, values: Mapping[str, Any]) -> None:
    """Refuses an edit that takes an enforced criterion away from its rule. A change toward the rule is allowed.

    Args:
        held: `standing`.
        criterion: The criterion as it is.
        values: Its columns as the edit sets them.

    Raises:
        HTTPException: 409 naming the type and what cannot be changed.
    """
    rule = held.rules.get(criterion.id)
    if rule is None:
        return
    fixed = list(dict.fromkeys(
        FIXED[name] for name in _fixed(rule) if values[name] != getattr(criterion, name) and values[name] != getattr(rule, name)
    ))
    if criterion_key(values["label"]) != rule.key:
        fixed.insert(0, "name")
    if fixed:
        raise _conflict(
            f'"{rule.label}" is enforced by the comparison type {held.type_name}, so its {" and ".join(fixed)} cannot be changed here.'
        )


def require_removable(held: Standing, criterion: ComparisonCriterion) -> None:
    """Refuses to delete an enforced criterion.

    Raises:
        HTTPException: 409 naming the type.
    """
    rule = held.rules.get(criterion.id)
    if rule is not None:
        raise _conflict(f'"{rule.label}" is enforced by the comparison type {held.type_name}, so it cannot be deleted.')


def require_complete(held: Standing) -> None:
    """Refuses a conclusion while an enforced criterion is missing or differs.

    Raises:
        HTTPException: 409 naming each.
    """
    if not held.is_complete:
        raise _conflict(
            f"The comparison type {held.type_name} enforces evaluation criteria. {' '.join(gap.text for gap in held.gaps())} "
            "Apply the enforced criteria before the comparison is concluded."
        )


def marks(
    db: Session, project: Project, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion],
) -> tuple[dict[uuid.UUID, str], list[EnforcedGap]]:
    """What a reader is shown.

    Returns:
        `(the type that enforces each criterion, what is missing or differs)`. Nothing is missing from a comparison that is not being
        worked on, and its marks are those of its present version.
    """
    if not edits.is_locked(comparison):
        held = standing(db, project, comparison, criteria)
        return dict.fromkeys(held.rules, held.type_name), held.gaps()
    items = db.scalar(
        select(ComparisonVersion.content["criteria"]["items"]).where(ComparisonVersion.comparison_id == comparison.id)
        .order_by(ComparisonVersion.version_number.desc()).limit(1)
    )
    # By name, because an imported version keeps the identifiers of the comparison it was exported from.
    kept = {criterion_key(item["label"]): item["enforced_by_type"] for item in items or [] if item.get("enforced_by_type")}
    return {c.id: kept[criterion_key(c.label)] for c in criteria if criterion_key(c.label) in kept}, []
