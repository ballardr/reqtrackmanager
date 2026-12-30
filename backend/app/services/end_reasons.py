"""
Module: services.end_reasons

The vocabulary of reasons a record may be ended for, shared by both end kinds that carry one: free names over seven closed
kinds, in two tiers (the organisation's list, and a project's view of it with hide, restore and project-local additions).

Responsibilities:
- `END_REASONS`: the two-tier `TypeVocabulary` (organisation names, project overrides, nested-project fallback).
- `seed_org_reasons`: one name per kind for an organisation that has none, run when an organisation is created and again
  lazily on first read, so an organisation created by any path has a usable list.
- `offered_for` / `kind_of_reason` / `resolve_reason`: which end kind a reason serves, and the kind and display name an end
  records, from a chosen name or a bare kind.

Design decisions:
- The **kind** carries behaviour, never the name (the stage workflow pattern: free names over a closed vocabulary):
  Superseded and Replaced offer a successor, Revoked requires a note, Inactive is the reason the automatic abandon uses.
- Withdrawn is served by Superseded, Retired and Revoked, Abandoned by Not needed, Replaced and Inactive; Other serves both,
  so an organisation name over Other (for example "Did not follow policy X") states the real reason for either end.
- An end keeps a snapshot of the name it was given (`RecordOutcome.reason_name`), so renaming or deleting a name never
  rewrites history; hence no reason is ever "in use" and deleting one is always allowed.
- A project with no configuration of its own reads its nearest ancestor's list (`inherit_from_ancestors`), as Decision types.
- A reason chosen by id is accepted only from the record owner's own lists (`kind_of_reason`), so an id of another
  organisation or of an unrelated project reads as a reason that does not exist.
- A bare kind (no name chosen) is always accepted, so a call that names only a kind (the automatic abandon, an MCP call)
  works in an organisation whose list is empty.

Dependencies: `services.type_vocabulary`, `services.project_hierarchy`, `models.record_outcome`.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.record_outcome import EndReasonDefinition, ProjectEndReason
from app.services.project_hierarchy import get_project_chain_ids
from app.services.type_vocabulary import TypeVocabulary

END_WITHDRAWN = "withdrawn"
END_ABANDONED = "abandoned"
#: The end kinds that carry a reason.
REASON_END_KINDS: tuple[str, ...] = (END_WITHDRAWN, END_ABANDONED)

REASON_SUPERSEDED = "superseded"
REASON_RETIRED = "retired"
REASON_REVOKED = "revoked"
REASON_NOT_NEEDED = "not_needed"
REASON_REPLACED = "replaced"
REASON_INACTIVE = "inactive"
REASON_OTHER = "other"
#: The closed kinds an end reason may carry.
REASON_KINDS: tuple[str, ...] = (
    REASON_SUPERSEDED, REASON_RETIRED, REASON_REVOKED, REASON_NOT_NEEDED, REASON_REPLACED, REASON_INACTIVE, REASON_OTHER,
)
#: The end kind each reason kind serves; `None` for Other, which serves both.
REASON_END_KIND: dict[str, str | None] = {
    REASON_SUPERSEDED: END_WITHDRAWN, REASON_RETIRED: END_WITHDRAWN, REASON_REVOKED: END_WITHDRAWN,
    REASON_NOT_NEEDED: END_ABANDONED, REASON_REPLACED: END_ABANDONED, REASON_INACTIVE: END_ABANDONED, REASON_OTHER: None,
}
#: The reason kinds that offer a successor.
SUCCESSOR_REASON_KINDS: frozenset[str] = frozenset({REASON_SUPERSEDED, REASON_REPLACED})
REASON_KIND_LABEL: dict[str, str] = {
    REASON_SUPERSEDED: "Superseded", REASON_RETIRED: "Retired", REASON_REVOKED: "Revoked", REASON_NOT_NEEDED: "Not needed",
    REASON_REPLACED: "Replaced", REASON_INACTIVE: "Inactive", REASON_OTHER: "Other",
}
#: What each kind means, one line each, for the picker's help.
REASON_KIND_HELP: dict[str, str] = {
    REASON_SUPERSEDED: "Superseded (withdrawn): a successor record replaces this one; the successor may be named and linked.",
    REASON_RETIRED: "Retired (withdrawn): the record reached the end of its life and nothing replaces it.",
    REASON_REVOKED: "Revoked (withdrawn): an approval taken back for cause; a note is required.",
    REASON_NOT_NEEDED: "Not needed (abandoned): the record is no longer wanted.",
    REASON_REPLACED: "Replaced (abandoned): another record is taken instead; the replacement may be named and linked.",
    REASON_INACTIVE: "Inactive (abandoned): nobody worked on the record for the period the policy sets; the automatic abandon uses it.",
    REASON_OTHER: "Other (withdrawn or abandoned): an organisation name over it states the real reason.",
}


def offered_for(kind: str, end_kind: str, stored_end_kind: str | None = None) -> bool:
    """Whether a reason of `kind` may end a record as `end_kind`.

    Args:
        kind: The reason's closed kind.
        end_kind: `withdrawn` or `abandoned`.
        stored_end_kind: The end kind a name over Other was limited to (`None` for both); ignored for the other kinds.

    Returns:
        True when the reason is offered for that end.
    """
    fixed = REASON_END_KIND.get(kind)
    if fixed is not None:
        return fixed == end_kind
    return kind == REASON_OTHER and stored_end_kind in (None, end_kind)


def clean_kind(column: str, value: Any) -> Any:
    """Validates an `extra_columns` value arriving from a bundle: the kind is one of `REASON_KINDS`, the end kind one of
    `REASON_END_KINDS` or empty.

    Raises:
        ValueError: For a kind or end kind that is not valid.
    """
    if column == "kind" and value is not None and value not in REASON_KINDS:
        raise ValueError(f"An end reason kind must be one of: {', '.join(REASON_KINDS)}.")
    if column == "end_kind" and value is not None and value not in REASON_END_KINDS:
        raise ValueError(f"An end reason applies to one of: {', '.join(REASON_END_KINDS)}.")
    return value


def normalise_extras(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, extras: dict[str, Any]) -> None:
    """Makes a request's `kind` and `end_kind` agree: every kind but Other serves one end kind, which is stored with it, and a
    name over Other may be limited to one end kind or serve both (`None`).

    Args:
        db: Active session (not used).
        organization_id: The organisation (not used).
        project_id: The project, or `None` for the organisation's list (not used).
        extras: The `kind` and `end_kind` the request sent; changed in place.

    Raises:
        ValueError: When a kind that serves one end kind is given the other.
    """
    kind = extras.get("kind")
    if kind is None:
        return
    fixed = REASON_END_KIND.get(kind)
    if fixed is not None:
        if extras.get("end_kind") not in (None, fixed):
            raise ValueError(f"The reason {REASON_KIND_LABEL[kind]!r} serves only a {fixed} record.")
        extras["end_kind"] = fixed


END_REASONS = TypeVocabulary(
    kind="end_reason",
    label="End reason",
    org_model=EndReasonDefinition,
    project_model=ProjectEndReason,
    default_names=tuple(REASON_KIND_LABEL[k] for k in REASON_KINDS),
    org_type_in_use=lambda db, type_id: False,
    project_type_in_use=lambda db, type_id: False,
    inherit_from_ancestors=True,
    extra_columns=("kind", "end_kind"),
    clean_extra=clean_kind,
    validate_extras=normalise_extras,
)


def seed_org_reasons(db: Session, organization_id: uuid.UUID) -> None:
    """Gives an organisation one reason name per kind when it has none (the caller owns the transaction).

    Args:
        db: Active session.
        organization_id: The organisation.
    """
    if db.scalar(
        select(EndReasonDefinition.id).where(EndReasonDefinition.organization_id == organization_id).limit(1)
    ) is not None:
        return
    for order, kind in enumerate(REASON_KINDS):
        db.add(EndReasonDefinition(
            organization_id=organization_id, name=REASON_KIND_LABEL[kind], kind=kind, end_kind=REASON_END_KIND[kind],
            sort_order=order, is_active=True,
        ))
    db.flush()


def kind_of_reason(
    db: Session, reason_id: uuid.UUID, organization_id: uuid.UUID, project_id: uuid.UUID | None,
) -> tuple[str, str, str | None] | None:
    """The kind, current name and Other-limit of a reason by id (an organisation definition, or a project row's own or its
    organisation definition's kind), or `None` when the id names no reason the record's owner can use: a definition of its
    organisation, or a row of its project or of an ancestor the project may read its list from.

    Args:
        db: Active session (read only).
        reason_id: An organisation definition id or a project row id.
        organization_id: The organisation that owns the record being ended (its project's organisation for a project record).
        project_id: The project that owns the record, or `None` for a record the organisation owns.

    Returns:
        `(kind, name, end kind a name over Other is limited to)`.
    """
    definition = db.get(EndReasonDefinition, reason_id)
    if definition is not None:
        if definition.organization_id != organization_id:
            return None
        return definition.kind, definition.name, definition.end_kind
    row = db.get(ProjectEndReason, reason_id)
    if row is None or project_id is None or row.project_id not in get_project_chain_ids(db, project_id):
        return None
    if row.org_type_id is not None:
        base = db.get(EndReasonDefinition, row.org_type_id)
        if base is None:
            return None
        return base.kind, row.name_override or base.name, base.end_kind
    kind = row.kind or REASON_OTHER
    return kind, row.name_override or REASON_KIND_LABEL.get(kind, "Other"), row.end_kind


def resolve_reason(
    db: Session, reason_id: uuid.UUID | None, reason_kind: str | None, end_kind: str, *,
    organization_id: uuid.UUID, project_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, str, str]:
    """The reason an end records: `(definition id, kind, name)`.

    Args:
        db: Active session (read only).
        reason_id: A reason chosen from the list, or `None`.
        reason_kind: A bare kind, used when no id is given (the name is then the kind's own label).
        end_kind: `withdrawn` or `abandoned`: the reason must serve it.
        organization_id: The organisation that owns the record being ended.
        project_id: The project that owns it, or `None` for a record the organisation owns.

    Returns:
        The id (`None` for a bare kind), the closed kind and the display name.

    Raises:
        ValueError: When neither is given, the id names no reason of the record's owner, the kind is unknown or the reason does not serve `end_kind`.
    """
    if reason_id is not None:
        found = kind_of_reason(db, reason_id, organization_id, project_id)
        if found is None:
            raise ValueError("The reason does not exist.")
        kind, name, stored = found
        if not offered_for(kind, end_kind, stored):
            raise ValueError(f"The reason {name!r} cannot be used to {_VERB[end_kind]} a record.")
        return reason_id, kind, name
    if reason_kind is None:
        raise ValueError("A reason is required.")
    if reason_kind not in REASON_KINDS:
        raise ValueError(f"A reason kind must be one of: {', '.join(REASON_KINDS)}.")
    if not offered_for(reason_kind, end_kind):
        raise ValueError(f"The reason {REASON_KIND_LABEL[reason_kind]!r} cannot be used to {_VERB[end_kind]} a record.")
    return None, reason_kind, REASON_KIND_LABEL[reason_kind]


_VERB = {END_WITHDRAWN: "withdraw", END_ABANDONED: "abandon"}
