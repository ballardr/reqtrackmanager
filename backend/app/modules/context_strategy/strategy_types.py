"""
Module: modules.context_strategy.strategy_types

The Strategy type: a classification a project (and the organisation) keeps as a list, which says what kind of Strategy a
record is (the default kinds are "Strategy" and "Future state"), what code prefix its records are numbered with, and which
approval rights and Traceability rules apply to it by name.

Responsibilities:
- `STRATEGY_TYPES`: the list, a `TypeVocabulary` (an organisation list; a project's rename, reorder, disable, add and hide),
  seeded with the two defaults for each new organisation. The extra column `code_prefix` is validated for form and for
  collision with another record prefix.
- Turn a type chosen in a form into a version's columns (`columns_for`, `default_columns`) and read the type, its name and
  its code prefix back (`values_of`, `name_of`, `prefix_of`).
- The seams a type offers other modules: the record sub-type, and the sub-type names a rule or approval right may name.

Design decisions:
- A project with no configuration of its own shows its nearest ancestor's list, else the organisation's.
- A project Strategy references a project row (which may stand for an organisation type); an organisation Strategy
  references an organisation type. A type in use cannot be deleted.
- A type carries no behaviour of its own except its code prefix: a rule or approval right that names it does. Selection
  is by name.
- A type chosen for a Strategy must be enabled in the project; a Strategy already holding one keeps it when the type is
  later disabled, hidden or renamed.
- The type is held on the version (see `models.StrategyVersion`), so changing it is a versioned change.

Dependencies: core `services.type_vocabulary`, `services.code_prefixes`, `code_rules`; this module's models.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import normalise_code, record_prefix_error
from app.modules.context_strategy.models import ProjectStrategyType, StrategyTypeDefinition, StrategyVersion
from app.services.code_prefixes import type_prefix_error
from app.services.type_vocabulary import TypeVocabulary

STRATEGY_ARTEFACT_TYPE = "strategy"

#: The audit entity types of a change to the organisation's list and to a project's.
ORG_ENTITY_TYPE = "strategy_type_definition"
PROJECT_ENTITY_TYPE = "strategy_type"

#: The default types every new organisation starts with and the prefix each is numbered with (`None`: the Strategy prefix).
STRATEGY_TYPE_NAME = "Strategy"
FUTURE_STATE_TYPE_NAME = "Future state"
FUTURE_STATE_PREFIX = "FUT"
FUTURE_STATE_TYPE_KEY = "future_state"
DEFAULT_TYPES: tuple[tuple[str, str | None], ...] = ((STRATEGY_TYPE_NAME, None), (FUTURE_STATE_TYPE_NAME, FUTURE_STATE_PREFIX))


def type_key(name: str) -> str:
    """A type name as a key a list filter and a report link carry (`Future state` is `future_state`): case-folded, with
    each run of blanks as an underscore, so a link needs no space."""
    return "_".join(name.casefold().split())


def clean_prefix(value: str | None) -> str | None:
    """A prefix in capitals without surrounding blanks; a blank one is `None` (the Strategy prefix).

    Raises:
        ValueError: The value is not 2 to 5 letters.
    """
    cleaned = normalise_code(value or "").strip()
    if not cleaned:
        return None
    problem = record_prefix_error(cleaned)
    if problem is not None:
        raise ValueError(problem)
    return cleaned


def _clean_extra(column: str, value: Any) -> Any:
    """`TypeVocabulary.clean_extra`: the only extra column is the code prefix."""
    return clean_prefix(value)


def _check_extras(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, extras: dict[str, Any]) -> None:
    """`TypeVocabulary.validate_extras`: a prefix may not be another record type's, the organisation's or a project's code.

    Raises:
        ValueError: With the reason.
    """
    prefix = clean_prefix(extras.get("code_prefix"))
    if prefix is None:
        return
    problem = type_prefix_error(db, organization_id, project_id, prefix)
    if problem is not None:
        raise ValueError(problem)


def _org_type_in_use(db: Session, type_id: uuid.UUID) -> bool:
    """Whether an organisation's Strategy names the organisation type."""
    return db.scalar(select(StrategyVersion.id).where(StrategyVersion.org_strategy_type_id == type_id).limit(1)) is not None


def _project_type_in_use(db: Session, type_id: uuid.UUID) -> bool:
    """Whether a project Strategy names the project's type row."""
    return db.scalar(select(StrategyVersion.id).where(StrategyVersion.project_strategy_type_id == type_id).limit(1)) is not None


STRATEGY_TYPES = TypeVocabulary(
    kind="strategy_type", label="Strategy type", org_model=StrategyTypeDefinition, project_model=ProjectStrategyType,
    default_names=tuple(name for name, _ in DEFAULT_TYPES), org_type_in_use=_org_type_in_use,
    project_type_in_use=_project_type_in_use, inherit_from_ancestors=True, extra_columns=("code_prefix",),
    clean_extra=_clean_extra, subtype_of=STRATEGY_ARTEFACT_TYPE, validate_extras=_check_extras,
)


def seed_org_defaults(db: Session, organization_id: uuid.UUID) -> None:
    """`ModuleDefinition.on_org_created`: gives a new organisation the default Strategy types with their prefixes."""
    for order, (name, prefix) in enumerate(DEFAULT_TYPES):
        db.add(StrategyTypeDefinition(
            organization_id=organization_id, name=name, sort_order=order, is_active=True, code_prefix=prefix,
        ))


# --- Choosing a type -------------------------------------------------------


@dataclass(frozen=True)
class TypeValue:
    """A Strategy's type as a reader is shown it.

    Attributes:
        id: The id of the entry a form selects (the project row, or the organisation type); `None` for no type.
        name: Its effective name.
        code_prefix: The prefix its records are numbered with, or `None` for the Strategy prefix.
    """

    id: uuid.UUID | None
    name: str | None
    code_prefix: str | None = None


NO_TYPE = {"project_strategy_type_id": None, "org_strategy_type_id": None}


def effective_names(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[str]:
    """The names of the types the owner offers a new Strategy, in order: a project's enabled effective list, or the
    organisation's active types."""
    if project_id is not None:
        return [e.name for e in STRATEGY_TYPES.resolve_effective(db, project_id, organization_id) if e.is_enabled]
    return [t.name for t in STRATEGY_TYPES.active_org_types(db, organization_id)]


def columns_for(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, type_id: uuid.UUID,
) -> dict[str, uuid.UUID | None]:
    """The version columns that hold the type chosen in a form.

    Args:
        db: Active session.
        organization_id: The owning organisation.
        project_id: The owning project, `None` for an organisation-owned Strategy.
        type_id: An entry of the owner's list (an effective entry's id for a project; an organisation type's id for the
            organisation).

    Returns:
        `{"project_strategy_type_id": ..., "org_strategy_type_id": ...}`, one of them set.

    Raises:
        ValueError: The id is not an enabled type of the owner's list.
    """
    if project_id is not None:
        row = STRATEGY_TYPES.usable_row_id(db, project_id, organization_id, type_id)
        return {"project_strategy_type_id": row, "org_strategy_type_id": None}
    found = db.get(StrategyTypeDefinition, type_id)
    if found is None or found.organization_id != organization_id or not found.is_active:
        raise ValueError("This is not a valid Strategy type for this organisation.")
    return {"project_strategy_type_id": None, "org_strategy_type_id": found.id}


def columns_for_name(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: Any,
) -> dict[str, uuid.UUID | None] | None:
    """The version columns for the enabled type of the owner's list called `name` (case-insensitive), or `None` when the
    list has none like it. Nothing is added to the list."""
    wanted = str(name or "").strip().casefold()
    if not wanted:
        return None
    if project_id is not None:
        found = next((
            e for e in STRATEGY_TYPES.resolve_effective(db, project_id, organization_id)
            if e.is_enabled and e.name.casefold() == wanted
        ), None)
        if found is None:
            return None
        return {
            "project_strategy_type_id": STRATEGY_TYPES.usable_row_id(db, project_id, organization_id, found.id),
            "org_strategy_type_id": None,
        }
    org = next((t for t in STRATEGY_TYPES.active_org_types(db, organization_id) if t.name.casefold() == wanted), None)
    return None if org is None else {"project_strategy_type_id": None, "org_strategy_type_id": org.id}


def default_columns(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> dict[str, uuid.UUID | None]:
    """The columns of the type a Strategy takes when none is chosen: the type called "Strategy" if the owner offers it,
    else the first enabled type.

    Raises:
        ValueError: The owner's list offers no enabled type.
    """
    found = columns_for_name(db, organization_id, project_id, STRATEGY_TYPE_NAME)
    if found is not None:
        return found
    if project_id is not None:
        entries = [e for e in STRATEGY_TYPES.resolve_effective(db, project_id, organization_id) if e.is_enabled]
        if entries:
            return columns_for(db, organization_id, project_id, entries[0].id)
    else:
        active = STRATEGY_TYPES.active_org_types(db, organization_id)
        if active:
            return columns_for(db, organization_id, None, active[0].id)
    raise ValueError("No Strategy type is available. Add or restore a type before creating a Strategy.")


# --- Reading a type ----------------------------------------------------------


def prefix_of(db: Session, org_type_id: uuid.UUID | None, project_type_id: uuid.UUID | None) -> str | None:
    """The code prefix of the type a version references: the project row's own, else its organisation type's; `None`
    when there is none (the Strategy prefix applies)."""
    if project_type_id is not None:
        row = db.get(ProjectStrategyType, project_type_id)
        if row is None:
            return None
        if row.code_prefix is not None:
            return row.code_prefix
        org = db.get(StrategyTypeDefinition, row.org_type_id) if row.org_type_id else None
        return org.code_prefix if org is not None else None
    if org_type_id is not None:
        org = db.get(StrategyTypeDefinition, org_type_id)
        return org.code_prefix if org is not None else None
    return None


def values_of(db: Session, versions: Sequence[StrategyVersion]) -> dict[uuid.UUID, TypeValue]:
    """Each version's type, for many versions in two statements (the names, then the organisation types behind them).

    Returns:
        `{version id: type}`; a version with none maps to `TypeValue(None, None)`.
    """
    refs = {(v.org_strategy_type_id, v.project_strategy_type_id) for v in versions if v.org_strategy_type_id or v.project_strategy_type_id}
    names = STRATEGY_TYPES.display_names(db, refs) if refs else {}
    return {
        v.id: TypeValue(
            v.project_strategy_type_id or v.org_strategy_type_id, names.get((v.org_strategy_type_id, v.project_strategy_type_id)),
        )
        for v in versions
    }


def name_of(db: Session, version: StrategyVersion) -> str | None:
    """The version's type name, or `None`."""
    return STRATEGY_TYPES.display_name(
        db, org_type_id=version.org_strategy_type_id, project_type_id=version.project_strategy_type_id,
    )


def type_names_by_version(db: Session, versions: Sequence[StrategyVersion]) -> dict[uuid.UUID, str]:
    """`{version id: type name}` for the versions that have a type, in two statements."""
    return {vid: value.name for vid, value in values_of(db, versions).items() if value.name is not None}


# --- Seams other modules read ----------------------------------------------


def record_subtypes(db: Session, project_id: uuid.UUID, record_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """`ModuleDefinition.record_subtypes["strategy"]`: each of the project's Strategies' type name (the current version's),
    in bulk; a Strategy with no type is absent."""
    from app.modules.context_strategy.models import Strategy

    rows = db.execute(  # query-order-ok: fills a dict keyed by record id
        select(Strategy.id, StrategyVersion).join(StrategyVersion, StrategyVersion.strategy_id == Strategy.id)
        .where(Strategy.id.in_(record_ids), Strategy.project_id == project_id, StrategyVersion.valid_to.is_(None))
    ).all()
    versions = [version for _id, version in rows]
    names = type_names_by_version(db, versions)
    return {strategy_id: names[version.id] for strategy_id, version in rows if version.id in names}


def subtype_names(db: Session, organization_id: uuid.UUID) -> list[str]:
    """`ModuleDefinition.subtype_providers["strategy"]`: the organisation's active type names. A project-only type cannot
    scope a permission, because permission atoms are organisation-wide."""
    return [t.name for t in STRATEGY_TYPES.active_org_types(db, organization_id)]


def subtype_options(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[str]:
    """`ModuleDefinition.record_subtype_options["strategy"]`: the names a rule may name: the project's enabled effective
    list, or for a profile's rule (no project) the organisation's active types."""
    if project_id is None:
        return [t.name for t in STRATEGY_TYPES.active_org_types(db, organization_id)]
    return [e.name for e in STRATEGY_TYPES.resolve_effective(db, project_id, organization_id) if e.is_enabled]
