"""
Module: schemas.assessment

How the number under a Number criterion becomes a score, as a criterion stores it and a request gives it.

Responsibilities:
- `NumberScoring`: one of three methods with its parameters, and the rules each has to follow.

Design decisions:
- One flat model and not a union of three, because a client that reads a tool's schema fills in a flat object more reliably.
- The ranges state only their upper limit, and the last one has none, so they can neither overlap nor leave a gap.
- The model is immutable, so a calculation can share it. Figures are written without trailing zeros, so equal settings are
  stored as equal text.

Dependencies: `models.assessment`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

from app.models.assessment import NumberScoringMethod

#: The most ranges one criterion may have.
MAX_NUMBER_RANGES = 20

_plain = PlainSerializer(lambda value: f"{value.normalize():f}", return_type=str, when_used="json-unless-none")
_Figure = Annotated[Decimal, Field(max_digits=18, decimal_places=6), _plain]
_Points = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=3), _plain]

#: The fields each method uses.
_FIELDS = {
    NumberScoringMethod.RANGES: ("ranges",),
    NumberScoringMethod.PROPORTION: ("lowest_at", "highest_at"),
    NumberScoringMethod.ORDER: ("best", "top", "middle", "bottom"),
}


class NumberRange(BaseModel):
    """A range of numbers that get the same score: those above the range before it, up to and including `up_to`."""

    model_config = ConfigDict(frozen=True)

    up_to: _Figure | None = Field(default=None, description="The highest number of the range; null for the last range, which has no limit.")
    score: _Points


class NumberScoring(BaseModel):
    """How a number becomes a score. Only the fields of `method` are given.

    `ranges`: the first range whose `up_to` the number does not exceed gives the score. `proportion`: `lowest_at` gets the lowest
    score of the scale, `highest_at` the highest, and a number between them its proportional place; a number beyond either end
    gets that end's score. `order`: among the options, the best number gets `top`, the worst `bottom` and every other `middle`.
    """

    model_config = ConfigDict(frozen=True)

    method: NumberScoringMethod
    ranges: tuple[NumberRange, ...] | None = Field(
        default=None, min_length=2, max_length=MAX_NUMBER_RANGES, description="From the lowest numbers up.",
    )
    lowest_at: _Figure | None = Field(default=None, description="The number that gets the lowest score.")
    highest_at: _Figure | None = Field(default=None, description="The number that gets the highest score; below `lowest_at` where less is better.")
    best: Literal["highest", "lowest"] | None = Field(default=None, description="Which number is the best one.")
    top: _Points | None = None
    middle: _Points | None = None
    bottom: _Points | None = None

    @model_validator(mode="after")
    def parts_agree(self) -> NumberScoring:
        """Refuses a parameter that is missing or belongs to another method, and parameters that contradict each other."""
        used = _FIELDS[self.method]
        names = [name for fields in _FIELDS.values() for name in fields]
        if any(getattr(self, name) is None for name in used):
            raise ValueError(f"The method `{self.method.value}` needs {', '.join(used)}.")
        if any(getattr(self, name) is not None for name in names if name not in used):
            raise ValueError(f"The method `{self.method.value}` uses only {', '.join(used)}.")
        if self.ranges is not None:
            limits = [r.up_to for r in self.ranges[:-1]]
            if None in limits or self.ranges[-1].up_to is not None:
                raise ValueError("Every range except the last needs an upper limit, and the last has none.")
            given = [limit for limit in limits if limit is not None]
            if any(after <= before for before, after in zip(given, given[1:], strict=False)):
                raise ValueError("The upper limits of the ranges must increase.")
        if self.method is NumberScoringMethod.PROPORTION and self.lowest_at == self.highest_at:
            raise ValueError("The numbers for the lowest and the highest score must be different.")
        if self.top is not None and self.middle is not None and self.bottom is not None and not self.top >= self.middle >= self.bottom:
            raise ValueError("The best number cannot score less than the others, and the worst cannot score more.")
        return self

    def scores(self) -> Iterator[Decimal]:
        """Every score the settings name."""
        yield from (r.score for r in self.ranges or ())
        yield from (value for value in (self.top, self.middle, self.bottom) if value is not None)

    def with_scores(self, change: Callable[[Decimal], Decimal]) -> NumberScoring:
        """The same settings with every score they name put through `change`."""
        given: dict[str, Any] = {name: change(value) for name in ("top", "middle", "bottom") if (value := getattr(self, name)) is not None}
        if self.ranges is not None:
            given["ranges"] = tuple(NumberRange(up_to=r.up_to, score=change(r.score)) for r in self.ranges)
        return self.model_copy(update=given)

    def stored(self) -> dict[str, Any]:
        """The settings as their column holds them."""
        return self.model_dump(mode="json", exclude_none=True)
