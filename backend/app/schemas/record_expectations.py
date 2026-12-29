"""
Module: schemas.record_expectations

Response shapes of `GET /projects/{project_id}/artefacts/{artefact_type}/expectations`.

Responsibilities:
- Mirror the contracts of `modules.seams` (`RecordExpectation` and its parts), with the label of each record type beside
  its key.

Design decisions:
- A need states its `kind` (`group`, `link` or `field`), so a reader tells the three apart without guessing from the fields
  present.

External dependencies: Pydantic.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.registry import get_artefact_type_label
from app.modules.seams import ExpectationGroup, ExpectationLevel, ExpectationNeed, ExpectedLink, RecordExpectation


class ExpectedLinkTypeOut(BaseModel):
    """One way to make the link: pass `link_type_id` and `direction` when creating it."""

    link_type_id: UUID
    direction: Literal["outgoing", "incoming"]
    phrase: str
    other_types: list[str]


class ExpectedRecordOut(BaseModel):
    """A kind of record that satisfies the link, with the conditions it must meet."""

    type: str
    label: str
    subtype: str | None
    conditions: list[str]


class ExpectedLinkOut(BaseModel):
    """Links the record is expected to have: `minimum` to `maximum` records at the other end, `found` so far."""

    kind: Literal["link"] = "link"
    label: str
    minimum: int
    maximum: int | None
    found: int | None
    records: list[ExpectedRecordOut]
    link_types: list[ExpectedLinkTypeOut]
    more_link_types: int
    projects: list[str]


class ExpectedFieldOut(BaseModel):
    """A field the record is expected to have filled."""

    kind: Literal["field"] = "field"
    key: str
    label: str


class ExpectationGroupOut(BaseModel):
    """Several needs: every one of `items` (`all`) or any one of them (`any`)."""

    kind: Literal["group"] = "group"
    match: Literal["all", "any"]
    items: list[ExpectationNeedOut]


ExpectationNeedOut = Annotated[ExpectationGroupOut | ExpectedLinkOut | ExpectedFieldOut, Field(discriminator="kind")]


class RecordExpectationOut(BaseModel):
    """One thing the project asks of the record.

    `level` is `blocking`, `warning` or `note`; `enforced_at` says what is refused until it is satisfied (empty: nothing is);
    `applies_when` and `subtype` limit the records it is asked of."""

    source: Literal["rule", "policy"]
    name: str
    level: ExpectationLevel
    subtype: str | None
    applies_when: str
    enforced_at: list[str]
    needs: ExpectationNeedOut


class RecordExpectationsOut(BaseModel):
    """What the project asks of the record type, or what one record still lacks, the strongest level first."""

    record_type: str
    record_id: UUID | None
    entries: list[RecordExpectationOut]
    unevaluated: list[str]


def _need_out(need: ExpectationNeed) -> ExpectationGroupOut | ExpectedLinkOut | ExpectedFieldOut:
    """A need as the response carries it."""
    if isinstance(need, ExpectationGroup):
        return ExpectationGroupOut(match=need.match, items=[_need_out(item) for item in need.items])
    if isinstance(need, ExpectedLink):
        return ExpectedLinkOut(
            label=need.label, minimum=need.minimum, maximum=need.maximum, found=need.found,
            records=[
                ExpectedRecordOut(
                    type=r.artefact_type, label=get_artefact_type_label(r.artefact_type), subtype=r.subtype,
                    conditions=list(r.conditions),
                )
                for r in need.records
            ],
            link_types=[
                ExpectedLinkTypeOut(
                    link_type_id=t.link_type_id, direction=t.direction, phrase=t.phrase, other_types=list(t.other_types),
                )
                for t in need.link_types
            ],
            more_link_types=need.more_link_types, projects=list(need.projects),
        )
    return ExpectedFieldOut(key=need.key, label=need.label)


def expectation_out(entry: RecordExpectation) -> RecordExpectationOut:
    """An expectation as the response carries it."""
    return RecordExpectationOut(
        source=entry.source, name=entry.name, level=entry.level, subtype=entry.subtype, applies_when=entry.applies_when,
        enforced_at=list(entry.enforced_at), needs=_need_out(entry.needs),
    )
