"""
Module: services.withdrawal_reasons

The vocabulary of reasons a record may be withdrawn for: free names over four closed kinds, in two tiers (the
organisation's list, and a project's view of it with hide, restore and project-local additions).

Responsibilities:
- `WITHDRAWAL_REASONS`: the two-tier `TypeVocabulary` (organisation names, project overrides, nested-project fallback).
- `seed_org_reasons`: one name per kind for an organisation that has none, run when an organisation is created and again
  lazily on first read, so an organisation created by any path has a usable list.
- `kind_of_reason` / `resolve_reason`: the kind and the display name a withdrawal records, from a chosen name or a bare kind.

Design decisions:
- The **kind** carries behaviour, never the name (the stage workflow pattern: free names over a closed vocabulary):
  Superseded offers a successor, Revoked requires a note, Archived also hides the record, Retired is end of life.
- A withdrawal keeps a snapshot of the name it was given (`RecordOutcome.reason_name`), so renaming or deleting a name
  never rewrites history; hence no reason is ever "in use" and deleting one is always allowed.
- A project with no configuration of its own reads its nearest ancestor's list (`inherit_from_ancestors`), as Decision types.
- A bare kind (no name chosen) is always accepted, so Archive on an approved record and a call that names only a kind work
  in an organisation whose list is empty.

Dependencies: `services.type_vocabulary`, `models.record_outcome`.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.record_outcome import ProjectWithdrawalReason, WithdrawalReasonDefinition
from app.services.type_vocabulary import TypeVocabulary

REASON_SUPERSEDED = "superseded"
REASON_RETIRED = "retired"
REASON_ARCHIVED = "archived"
REASON_REVOKED = "revoked"
#: The closed kinds a withdrawal reason may carry.
REASON_KINDS: tuple[str, ...] = (REASON_SUPERSEDED, REASON_RETIRED, REASON_ARCHIVED, REASON_REVOKED)
REASON_KIND_LABEL: dict[str, str] = {
    REASON_SUPERSEDED: "Superseded", REASON_RETIRED: "Retired", REASON_ARCHIVED: "Archived", REASON_REVOKED: "Revoked",
}
#: What each kind means, one line each, for the picker's help.
REASON_KIND_HELP: dict[str, str] = {
    REASON_SUPERSEDED: "Superseded: a successor record replaces this one; the successor may be named and linked.",
    REASON_RETIRED: "Retired: the record reached the end of its life and nothing replaces it.",
    REASON_ARCHIVED: "Archived: the record was archived while approved; it also leaves the default lists.",
    REASON_REVOKED: "Revoked: an approval taken back for cause; a note is required.",
}


def clean_kind(column: str, value: Any) -> Any:
    """Validates an `extra_columns` value arriving from a bundle: the kind must be one of `REASON_KINDS`.

    Raises:
        ValueError: For a kind that is not one of the four.
    """
    if column == "kind" and value is not None and value not in REASON_KINDS:
        raise ValueError(f"A withdrawal reason kind must be one of: {', '.join(REASON_KINDS)}.")
    return value


WITHDRAWAL_REASONS = TypeVocabulary(
    kind="withdrawal_reason",
    label="Withdrawal reason",
    org_model=WithdrawalReasonDefinition,
    project_model=ProjectWithdrawalReason,
    default_names=tuple(REASON_KIND_LABEL[k] for k in REASON_KINDS),
    org_type_in_use=lambda db, type_id: False,
    project_type_in_use=lambda db, type_id: False,
    inherit_from_ancestors=True,
    extra_columns=("kind",),
    clean_extra=clean_kind,
)


def seed_org_reasons(db: Session, organization_id: uuid.UUID) -> None:
    """Gives an organisation one reason name per kind when it has none (the caller owns the transaction).

    Args:
        db: Active session.
        organization_id: The organisation.
    """
    if db.scalar(
        select(WithdrawalReasonDefinition.id).where(WithdrawalReasonDefinition.organization_id == organization_id).limit(1)
    ) is not None:
        return
    for order, kind in enumerate(REASON_KINDS):
        db.add(WithdrawalReasonDefinition(
            organization_id=organization_id, name=REASON_KIND_LABEL[kind], kind=kind, sort_order=order, is_active=True,
        ))
    db.flush()


def kind_of_reason(db: Session, reason_id: uuid.UUID) -> tuple[str, str] | None:
    """The kind and current name of a reason by id (an organisation definition, or a project row's own or its organisation
    definition's kind), or `None` when the id names no reason.

    Args:
        db: Active session (read only).
        reason_id: An organisation definition id or a project row id.
    """
    definition = db.get(WithdrawalReasonDefinition, reason_id)
    if definition is not None:
        return definition.kind, definition.name
    row = db.get(ProjectWithdrawalReason, reason_id)
    if row is None:
        return None
    if row.org_type_id is not None:
        base = db.get(WithdrawalReasonDefinition, row.org_type_id)
        if base is None:
            return None
        return base.kind, row.name_override or base.name
    return (row.kind or REASON_RETIRED), row.name_override or REASON_KIND_LABEL.get(row.kind or "", "Withdrawn")


def resolve_reason(db: Session, reason_id: uuid.UUID | None, reason_kind: str | None) -> tuple[uuid.UUID | None, str, str]:
    """The reason a withdrawal records: `(definition id, kind, name)`.

    Args:
        db: Active session (read only).
        reason_id: A reason chosen from the list, or `None`.
        reason_kind: A bare kind, used when no id is given (the name is then the kind's own label).

    Returns:
        The id (`None` for a bare kind), the closed kind and the display name.

    Raises:
        ValueError: When neither is given, the id names no reason, or the kind is unknown.
    """
    if reason_id is not None:
        found = kind_of_reason(db, reason_id)
        if found is None:
            raise ValueError("The withdrawal reason does not exist.")
        return reason_id, found[0], found[1]
    if reason_kind is None:
        raise ValueError("A withdrawal reason is required.")
    if reason_kind not in REASON_KINDS:
        raise ValueError(f"A withdrawal reason kind must be one of: {', '.join(REASON_KINDS)}.")
    return None, reason_kind, REASON_KIND_LABEL[reason_kind]
