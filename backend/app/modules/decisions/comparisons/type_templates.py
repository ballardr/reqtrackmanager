"""
Module: modules.decisions.comparisons.type_templates

What a comparison type copies into a new comparison: how it is scored and its evaluation criteria.

Responsibilities:
- `TypeTemplate`, `TemplateCriterion`: the content, with the rules a comparison's own settings and criteria follow.
- `clean_template`: the stored form of a template, for the API, a bundle and a setup file alike.
- `combine_templates`: a project's own template with the criteria its organisation enforces.
- `on_default_scale`: a criterion as it is where the default scale is another one.
- `DEFAULT_TEMPLATES`: what the types of a new organisation start with.

Design decisions:
- A template is one value of the type's row (an `extra_columns` entry of the type list), so a project's override, the
  inheritance from a parent project, hiding, the bundles and the audit trail treat it as they treat the type's name.
- An empty value means that the type has no template, or in a project that it follows the organisation's. A project that wants
  none where the organisation has one stores a template without criteria.
- It names no option, person, score or record, because those belong to one comparison.
- A weight left out is one nobody has given: the comparison starts with equal weights, and an AI client may propose others.
- An enforced criterion has to be in every comparison of the type. It is known by its name, so a comparison needs no mark of its
  own and a criterion is free again once the type stops enforcing it. What is enforced is its type, that it is mandatory or not, its
  minimum score and, for a Scale, its scale or that it follows the default one. The weight, with how a number, a pass or a fail
  counts, the description and the order belong to the comparison.
- What the organisation enforces is added to a project's template when it is read, so it reaches a project whatever that has stored.
- The description is limited more tightly than a comparison's own, because every read of the type list carries it.

Dependencies: `part_schemas` (value types), `services.assessment`, `services.markdown_text`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, Field, PlainSerializer, ValidationError, field_validator, model_validator

from app.models.assessment import (
    DEFAULT_SCALE_MAX,
    DEFAULT_SCALE_MIN,
    DEFAULT_SPREAD_THRESHOLD,
    CriterionType,
    ScoreMethod,
    ScoringMode,
    WeightingMethod,
)
from app.modules.decisions.comparisons.models import ComparisonCriterion
from app.modules.decisions.comparisons.part_schemas import MAX_SCALE, _Meaning, _ScaleEnd, _Score, _Unit, _Weight
from app.schemas.assessment import NumberScoring
from app.schemas.names import name_of
from app.services.assessment import criterion_problem, on_scale, stored_score, weight_shares
from app.services.markdown_text import validate_markdown

#: The most characters of a template criterion's description.
DESCRIPTION_LIMIT = 10_000


class TemplateCriterion(BaseModel):
    """An evaluation criterion that a new comparison of the type starts with. `weight` belongs to direct weighting and
    `importance_rank`, 1 first, to ranked weighting; each may be left out. Left out, `is_weighted` is true for a `scale` only and
    `is_mandatory` for a `pass_fail` only."""

    label: Annotated[str, name_of(ComparisonCriterion.label)]
    description: str | None = None
    criterion_type: CriterionType = CriterionType.SCALE
    is_mandatory: bool | None = None
    minimum_score: _Score | None = None
    is_weighted: bool | None = None
    given_by_evaluators: bool = False
    unit: _Unit | None = None
    scale_min: _ScaleEnd | None = None
    scale_max: _ScaleEnd | None = None
    pass_score: _Score | None = None
    fail_score: _Score | None = None
    number_scoring: NumberScoring | None = None
    score_method: ScoreMethod = ScoreMethod.SCALE
    weight: _Weight | None = None
    importance_rank: int | None = Field(default=None, ge=1, le=10_000)
    lowest_meaning: _Meaning | None = None
    highest_meaning: _Meaning | None = None
    is_enforced: bool = Field(
        default=False, description=(
            "Every comparison of the type has to have this criterion, with this type, mandatory setting, minimum score and scale. It is "
            "about the comparison; `is_mandatory` is about the options."
        ),
    )
    enforced_by_organization: bool = Field(
        default=False, description="In a project: the organisation enforces it, so the project cannot leave it out. Decided by the server.",
    )

    @property
    def key(self) -> str:
        """What the criterion is known by."""
        return criterion_key(self.label)

    @property
    def fixes_scale(self) -> bool:
        """Whether its scale is enforced with it. Under any other type than a Scale the scale says how the value counts, as the
        weight does."""
        return self.criterion_type is CriterionType.SCALE

    @field_validator("description", "unit", "lowest_meaning", "highest_meaning")
    @classmethod
    def blank_is_none(cls, value: str | None) -> str | None:
        """Text sent empty is stored as not given."""
        return value if value and value.strip() else None

    @field_validator("description")
    @classmethod
    def description_is_usable(cls, value: str | None) -> str | None:
        """Refuses Markdown over its limits."""
        return value if value is None else validate_markdown(value, max_chars=DESCRIPTION_LIMIT, field="Description")

    @model_validator(mode="after")
    def importance_needs_weighting(self) -> TemplateCriterion:
        """Fills in what was left out, and refuses an importance that no total uses."""
        if self.is_mandatory is None:
            self.is_mandatory = self.criterion_type is CriterionType.PASS_FAIL
        if self.is_weighted is None:
            self.is_weighted = self.criterion_type is CriterionType.SCALE
        if not self.is_weighted and (self.weight is not None or self.importance_rank is not None):
            raise ValueError("A criterion that does not add to the total has no weight and no place in the order of importance.")
        return self


class TypeTemplate(BaseModel):
    """How a new comparison of the type is scored, and its evaluation criteria in order."""

    scale_min: int = Field(default=DEFAULT_SCALE_MIN, ge=0, le=MAX_SCALE)
    scale_max: int = Field(default=DEFAULT_SCALE_MAX, ge=1, le=MAX_SCALE)
    weighting_method: WeightingMethod = WeightingMethod.DIRECT
    scoring_mode: ScoringMode = ScoringMode.AGREED
    spread_threshold: _Score = DEFAULT_SPREAD_THRESHOLD
    criteria: list[TemplateCriterion] = []

    @property
    def weighted(self) -> list[TemplateCriterion]:
        """The criteria with a weight."""
        return [c for c in self.criteria if c.is_weighted]

    @model_validator(mode="after")
    def parts_agree(self) -> TypeTemplate:
        """Refuses a scale of one point, settings a criterion cannot have together, an importance the weighting method does not use,
        and weights that are all zero."""
        if self.scale_max <= self.scale_min:
            raise ValueError("The highest score must be greater than the lowest.")
        for criterion in self.criteria:
            problem = criterion_problem(
                criterion.criterion_type, score_method=criterion.score_method, is_mandatory=bool(criterion.is_mandatory),
                minimum=criterion.minimum_score, is_weighted=bool(criterion.is_weighted),
                given_by_evaluators=criterion.given_by_evaluators, unit=criterion.unit,
                own_scale=(criterion.scale_min, criterion.scale_max), pass_score=criterion.pass_score, fail_score=criterion.fail_score,
                number_scoring=criterion.number_scoring, default_scale=(self.scale_min, self.scale_max),
            )
            if problem is not None:
                raise ValueError(f"{criterion.label}: {problem}")
        enforced = [c.key for c in self.criteria if c.is_enforced]
        if len(set(enforced)) < len(enforced):
            raise ValueError("Two enforced criteria cannot have the same name.")
        if self.weighting_method is not WeightingMethod.DIRECT and any(c.weight is not None for c in self.criteria):
            raise ValueError("These weights are calculated, so a criterion cannot be given one.")
        if self.weighting_method is not WeightingMethod.RANKED and any(c.importance_rank is not None for c in self.criteria):
            raise ValueError("A place in the order of importance belongs to ranked weighting.")
        weight_shares({str(n): Decimal(1) if c.weight is None else c.weight for n, c in enumerate(self.weighted)})
        return self


def criterion_key(label: str) -> str:
    """The name of a criterion without its case and outer spaces, by which an enforced one is recognised."""
    return label.strip().casefold()


def on_default_scale(criterion: TemplateCriterion, scale: tuple[int, int], other: tuple[int, int]) -> TemplateCriterion:
    """A criterion where the default scale is another one: every score it names keeps its place, so a minimum of 3 on 1 to 5 is 5.5
    on 1 to 10. A criterion with its own scale stays as it is.

    Args:
        criterion: The criterion.
        scale: The default scale it was written for.
        other: The other default scale.
    """
    if scale == other or criterion.scale_min is not None:
        return criterion

    def moved(score: Decimal) -> Decimal:
        # Formatted, because a normalised 10 would be stored as 1E+1.
        return Decimal(f"{stored_score(on_scale(score, scale, other)).normalize():f}")

    return criterion.model_copy(update={
        **{name: moved(score) for name in ("minimum_score", "pass_score", "fail_score") if (score := getattr(criterion, name)) is not None},
        **({} if criterion.number_scoring is None else {"number_scoring": criterion.number_scoring.with_scores(moved)}),
    })


def _usable_importance(criterion: TemplateCriterion, method: WeightingMethod) -> dict[str, Any]:
    """The weight and place of a criterion as far as the weighting method uses them."""
    return {
        "weight": criterion.weight if method is WeightingMethod.DIRECT else None,
        "importance_rank": criterion.importance_rank if method is WeightingMethod.RANKED else None,
    }


def combine_templates(column: str, own: dict[str, Any], organization_value: dict[str, Any] | None) -> dict[str, Any]:
    """`TypeVocabulary.combine_extra`: a project's own template with every criterion the organisation enforces.

    A criterion of the same name keeps the project's weight, description and place, and takes what is enforced from the
    organisation. One the project does not have is added last. A criterion the organisation no longer enforces stays in the project's
    template as an ordinary one.

    Args:
        column: The type list's column; there is one.
        own: The project's stored template.
        organization_value: The organisation's, or `None`.
    """
    both = (own, organization_value or {})
    if not any(c.get("is_enforced") or c.get("enforced_by_organization") for value in both for c in value.get("criteria", [])):
        return own
    mine = TypeTemplate.model_validate(own)
    theirs = TypeTemplate() if organization_value is None else TypeTemplate.model_validate(organization_value)
    scale, their_scale = (mine.scale_min, mine.scale_max), (theirs.scale_min, theirs.scale_max)
    wanted = {
        c.key: on_default_scale(c, their_scale, scale).model_copy(update={
            "enforced_by_organization": True, **_usable_importance(c, mine.weighting_method),
        })
        for c in theirs.criteria if c.is_enforced
    }
    names = set(wanted)
    criteria: list[TemplateCriterion] = []
    for criterion in mine.criteria:
        rule = wanted.pop(criterion.key, None)
        if rule is None:
            held = criterion.is_enforced and not criterion.enforced_by_organization and criterion.key not in names
            criteria.append(criterion.model_copy(update={"is_enforced": held, "enforced_by_organization": False}))
        elif rule.criterion_type is not criterion.criterion_type:
            criteria.append(rule)
        else:
            criteria.append(criterion.model_copy(update={
                "label": rule.label, "is_mandatory": rule.is_mandatory, "minimum_score": rule.minimum_score, "is_enforced": True,
                "enforced_by_organization": True, **({"scale_min": rule.scale_min, "scale_max": rule.scale_max} if rule.fixes_scale else {}),
            }))
    combined = mine.model_copy(update={"criteria": [*criteria, *wanted.values()]}).model_dump(mode="json")
    try:
        TypeTemplate.model_validate(combined)
    except ValidationError:
        # The enforced type may have taken the only weight above zero.
        for entry in combined["criteria"]:
            entry["weight"] = None
    return combined


def stored(template: TypeTemplate | None) -> dict[str, Any] | None:
    """The template as its column holds it."""
    return None if template is None else template.model_dump(mode="json")


#: A template in a request: the list's endpoints write the dumped value to the column.
TemplateIn = Annotated[TypeTemplate | None, PlainSerializer(stored, return_type=dict[str, Any] | None)]


def clean_template(column: str, value: Any) -> dict[str, Any]:
    """`TypeVocabulary.clean_extra`: the stored form of a template that arrives from a bundle or a file.

    Raises:
        ValueError: When it is not a usable template.
    """
    return TypeTemplate.model_validate(value).model_dump(mode="json")


#: What the types of a new organisation start with, by name: one or two criteria each, to be changed by an administrator.
#: Evaluation of tenders starts with independent scoring, which the comparison may change.
DEFAULT_TEMPLATES: dict[str, TypeTemplate] = {
    "Solution selection": TypeTemplate(criteria=[
        TemplateCriterion(
            label="Fit with the need", description="How completely the option solves the problem stated in the question.",
            lowest_meaning="Solves little of it", highest_meaning="Solves all of it",
        ),
        TemplateCriterion(
            label="Total cost", description="The cost to introduce and to operate the option over its expected life.",
            lowest_meaning="Highest cost", highest_meaning="Lowest cost",
        ),
    ]),
    "Architecture": TypeTemplate(criteria=[
        TemplateCriterion(
            label="Quality attributes", description="How well the option meets the performance, availability and security that are required.",
            lowest_meaning="Meets few of them", highest_meaning="Meets all of them",
        ),
        TemplateCriterion(
            label="Ease of change", description="How easily the option can be maintained and extended.",
            lowest_meaning="Costly to change", highest_meaning="Simple to change",
        ),
    ]),
    "Product selection": TypeTemplate(criteria=[
        TemplateCriterion(
            label="Functional fit", description="How much of the required functionality the product provides without modification.",
            lowest_meaning="Little of it", highest_meaning="All of it",
        ),
        TemplateCriterion(
            label="Total cost of ownership", description="Licences, introduction, operation and support over the expected period of use.",
            lowest_meaning="Highest cost", highest_meaning="Lowest cost",
        ),
    ]),
    "Tender evaluation": TypeTemplate(scoring_mode=ScoringMode.INDEPENDENT, criteria=[
        TemplateCriterion(
            label="Compliance with the mandatory conditions",
            description="Whether the tender meets every condition stated as mandatory in the request for tender.",
            criterion_type=CriterionType.PASS_FAIL,
        ),
        TemplateCriterion(
            label="Value for money", description="The quality of what is offered in relation to its price.",
            lowest_meaning="Poor value", highest_meaning="Excellent value",
        ),
    ]),
    "Prioritisation": TypeTemplate(criteria=[
        TemplateCriterion(
            label="Benefit", description="The improvement that is expected once the item is delivered.",
            lowest_meaning="Little benefit", highest_meaning="Greatest benefit",
        ),
        TemplateCriterion(
            label="Effort", description="The work needed to deliver the item.",
            lowest_meaning="Most effort", highest_meaning="Least effort",
        ),
    ]),
}
