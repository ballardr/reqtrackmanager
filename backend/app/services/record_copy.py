"""
Module: services.record_copy

Copy for every record type: a new draft record that starts from another record's content, in the same project (or, for
a record the organisation owns, the same organisation).

Responsibilities:
- Decide how a type is copied (`copy_capability`): the new record is made by the type's `RecordCopier.create` when it
  has one, otherwise through the `create` of its `RecordTableProvider`, which is the path an import uses, so a copy meets
  the same validation, approval gate, audit event and numbering as a record created by hand. A copier's `copy_parts`
  then copies the rows the record owns (a diagram's boxes and notes, a workflow's steps).
- Authorise the request (`copy_record`, `copy_org_record`): the source must be a record of the caller's own project or
  organisation, and the caller needs what creating that type needs.
- Carry the shared parts a column does not carry: the record's tags and its places in the component and category tree.
- Apply the person's overrides: column values for the copy, which only the column the type names as its `target` may
  take from a copier and any importable column may take on the table path (a change request raised against another
  requirement, an exception for another record).
- Record one `record_copied` audit event on the copy (the source's id, counts, never values) and commit.

Design decisions:
- A copy carries the content a person edits (the importable columns the personal-data policy lets the caller read), its
  tags and its places. It never carries comments, links, subscribers, external references, review dates, approval or
  status, or versions: those describe the source's history, not its content, so the copy starts as an unreviewed draft.
- The copy is a separate record with its own code. Its title is the source's with " (copy)" unless the caller gives one.
- A column the policy leaves out of the caller's export is left out of the copy and named in the result; a required
  column left out refuses the copy, since the record could not be created without it.
- The table path reads cells through the same `RecordColumn.get` and `parse` an export and import use, so no type needs
  copy code of its own for a copy to exist.

Dependencies: `modules.registry`, `services.record_tables`, `services.tags`, `services.placements`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import (
    RecordCellError,
    RecordColumn,
    RecordImportContext,
    RecordTableProvider,
    get_not_copyable_types,
    get_record_copiers,
)
from app.services import pubsub, validation_messages
from app.services.audit import log_event
from app.services.link_graph import ArtefactResolver
from app.services.placements import (
    COLUMN_PLACED_TYPES,
    PlacementPair,
    can_place,
    get_record_placements,
    set_record_placements,
)
from app.services.record_tables import (
    creatable_record_types,
    find_org_record,
    find_record,
    org_import_rights,
    org_tier,
    resolve_export_columns,
)
from app.services.tags import TagScope, can_tag, get_record_tags, set_record_tags

#: What a copy's title gets appended when the caller does not name one.
COPY_SUFFIX = " (copy)"


@dataclass
class CopiedRecord:
    """The result of a copy.

    Attributes:
        id: The new record's id.
        code: The new record's code as stored (bare).
        artefact_type: The record type.
        omitted_sensitivity: Sensitivity tags whose columns the policy left out of the copy.
        tags: How many tags the copy carries.
        places: How many component and category places the copy carries.
    """

    id: uuid.UUID
    code: str
    artefact_type: str
    omitted_sensitivity: list[str] = field(default_factory=list)
    tags: int = 0
    places: int = 0


def copy_capability(provider: RecordTableProvider, artefact_type: str, *, organization: bool = False) -> str | None:
    """Why `artefact_type` cannot be copied, or `None` when it can.

    The reason a module gave in `not_copyable` wins. A `RecordCopier` with a `create` makes the new record itself; any
    other type is copied through the `create` of its table (the organisation tier's, for a record the organisation owns).
    """
    reason = get_not_copyable_types().get(artefact_type)
    if reason:
        return reason
    copier = get_record_copiers().get(artefact_type)
    if copier is not None and copier.create is not None:
        return None
    table = provider.organization if organization else provider
    if table is None or table.create is None:
        return "This record type cannot be copied."
    return None


def copy_target(artefact_type: str, columns: list[RecordColumn]) -> tuple[str, str] | None:
    """The `(key, label)` of the column a copy of the type can be pointed at another record through, or `None`.

    Args:
        artefact_type: The record type.
        columns: The type's columns (the label is read from the one with the copier's `target` key).
    """
    copier = get_record_copiers().get(artefact_type)
    if copier is None or copier.target is None:
        return None
    label = next((c.label for c in columns if c.key == copier.target), copier.target)
    return copier.target, label


def _requested_title(requested: str | None) -> str | None:
    """The title the person asked for, trimmed, or `None` for the type's default."""
    return requested.strip() if requested is not None and requested.strip() else None


def _title_for(source_title: str | None, requested: str | None) -> str | None:
    """The copy's title: the one asked for, else the source's with `COPY_SUFFIX`."""
    asked = _requested_title(requested)
    if asked is not None:
        return asked
    return f"{source_title}{COPY_SUFFIX}" if source_title else None


def _values_from_columns(
    ctx: RecordImportContext, columns: list[RecordColumn], prepared: Any, source: Any, omitted_required: list[str],
    provider: RecordTableProvider, title: str | None, overrides: Mapping[str, str],
) -> dict[str, Any]:
    """The values a create takes, read from the source's cells, changed by the person's overrides and parsed as an
    import parses them.

    Raises:
        HTTPException: 422 when a required column is blank or left out, an override names a column that cannot be set,
            or a value is refused.
    """
    importable = [c for c in columns if c.parse is not None]
    cells = {c.key: c.get(prepared, source) for c in importable}
    unknown = sorted(set(overrides) - set(cells))
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A copy cannot change {', '.join(unknown)}.")
    if provider.title_column in cells and title is not None:
        cells[provider.title_column] = title
    cells.update({key: value.strip() for key, value in overrides.items()})
    blank = [c.label for c in importable if c.required and not (cells[c.key] or "").strip()]
    if blank or omitted_required:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The copy needs {', '.join([*blank, *omitted_required])}, which this record does not give you access to copy.",
        )
    values: dict[str, Any] = {}
    try:
        for column in importable:
            assert column.parse is not None  # filtered above
            values[column.key] = column.parse(ctx, (cells[column.key] or "").strip())
    except RecordCellError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return values


def carry_shared_parts(
    db: Session, user: User, owner: Project | Organization, artefact_type: str, source_id: uuid.UUID, copy_id: uuid.UUID,
) -> tuple[int, int]:
    """Gives the copy the source's tags and places. Returns `(tags, places)` carried. The caller commits.

    Tags are carried only when the caller may tag the type, and the copy's own tags are read first because the create
    path of a requirement already writes its keywords; places only for a project's record of a type that keeps its
    places in the shared table (a type with the component in its own columns carries them through the columns).
    """
    tags = places = 0
    if isinstance(owner, Project):
        resolver = ArtefactResolver(db, owner, user.id)
        scope = TagScope(owner.organization_id, owner.id)
        if can_tag(resolver, artefact_type):
            names = [t.name for t in get_record_tags(db, artefact_type, source_id)]
            if names:
                set_record_tags(
                    db, scope=scope, actor_id=user.id, artefact_type=artefact_type, artefact_id=copy_id, names=names,
                    enforce_mode=False,
                )
                tags = len(names)
        if artefact_type not in COLUMN_PLACED_TYPES and can_place(resolver, artefact_type):
            pairs = [PlacementPair(p.component_id, p.category_id) for p in get_record_placements(db, artefact_type, source_id)]
            if pairs:
                set_record_placements(
                    db, project=owner, actor_id=user.id, artefact_type=artefact_type, artefact_id=copy_id, pairs=pairs,
                )
                places = len(pairs)
    else:
        names = [t.name for t in get_record_tags(db, artefact_type, source_id)]
        if names:
            set_record_tags(
                db, scope=TagScope(owner.id, None), actor_id=user.id, artefact_type=artefact_type, artefact_id=copy_id,
                names=names, enforce_mode=False,
            )
            tags = len(names)
    return tags, places


def _finish(
    db: Session, user: User, owner: Project | Organization, provider: RecordTableProvider, artefact_type: str,
    source: Any, created: Any, omitted: list[str], overrides: Mapping[str, str], *, commit: bool = True,
) -> CopiedRecord:
    """Carries the shared parts, writes the audit event (the override keys, never their values) and commits unless the
    caller owns the transaction; returns the result."""
    db.flush()
    copy_id, source_id = provider.id_of(created), provider.id_of(source)
    tags, places = carry_shared_parts(db, user, owner, artefact_type, source_id, copy_id)
    log_event(
        db, entity_type=artefact_type, entity_id=copy_id, action="record_copied", actor_id=user.id,
        project_id=owner.id if isinstance(owner, Project) else None,
        organization_id=owner.organization_id if isinstance(owner, Project) else owner.id,
        detail={
            "source_id": str(source_id), "tags": tags, "places": places, "omitted_sensitivity": omitted,
            "overrides": sorted(overrides),
        },
    )
    if commit:
        db.commit()
        if isinstance(owner, Project):
            pubsub.notify(owner.id, {"type": artefact_type, "action": "created"})
    return CopiedRecord(
        id=copy_id, code=provider.code_of(created), artefact_type=artefact_type, omitted_sensitivity=omitted, tags=tags, places=places,
    )


def _refusal(exc: Exception) -> HTTPException:
    """A refusal by the database or by the create payload as the response the person reads; values are never quoted."""
    if isinstance(exc, ValidationError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, validation_messages.summary([dict(e) for e in exc.errors()]))
    if isinstance(exc, DataError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A value is too long to copy; give the copy a shorter title.")
    return HTTPException(status.HTTP_409_CONFLICT, "The copy conflicts with an existing record.")


def _make(
    ctx: RecordImportContext, owner: Project | Organization, artefact_type: str, provider: RecordTableProvider,
    table: Any, source: Any, title: str | None, overrides: Mapping[str, str],
) -> tuple[Any, list[str]]:
    """Makes the new record: through the type's copier when it has a `create`, else through the table's `create` with
    the source's cells; then copies the rows the record owns. Returns the record and the sensitivity tags left out.

    Args:
        ctx: Session, project (or none), actor and organisation.
        owner: The project or organisation the copy belongs to.
        artefact_type: The record type.
        provider: Its table provider (the code and title lookups).
        table: The provider, or its organisation tier, whose columns and `create` apply.
        source: The record to copy.
        title: The title asked for, or `None`.
        overrides: Column values for the copy.

    Raises:
        HTTPException: 422 for an override the type does not accept or a value that cannot be copied; whatever the
            create path refuses.
    """
    copier = get_record_copiers().get(artefact_type)
    if overrides and copier is not None and copier.create is not None and set(overrides) != {copier.target}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A copy can change {copier.target}." if copier.target else "A copy of this record type cannot be changed.",
        )
    omitted: list[str] = []
    if copier is not None and copier.create is not None:
        created = copier.create(ctx, source, _requested_title(title), overrides)
    else:
        assert table.create is not None  # `copy_capability` ruled out a type with no create
        scope = {"project_id": owner.id} if isinstance(owner, Project) else {}
        organization_id = owner.organization_id if isinstance(owner, Project) else owner.id
        all_columns = list(table.columns(ctx.db, owner))
        columns, omitted = resolve_export_columns(
            ctx.db, ctx.user, all_columns, organization_id=organization_id, purpose="export", **scope,
        )
        kept = {c.key for c in columns}
        left_out = [c.label for c in all_columns if c.key not in kept and c.required and c.parse is not None]
        prepared = table.prepare(ctx.db, owner, [source]) if table.prepare is not None else None
        source_title = _cell_of(columns, provider.title_column, prepared, source)
        values = _values_from_columns(ctx, columns, prepared, source, left_out, provider, _title_for(source_title, title), overrides)
        created = table.create(ctx, values)
    if copier is not None and copier.copy_parts is not None:
        copier.copy_parts(ctx, source, created)
    return created, omitted


def copy_record(
    db: Session, user: User, project: Project, artefact_type: str, provider: RecordTableProvider, code: str, *,
    title: str | None = None, overrides: Mapping[str, str] | None = None, commit: bool = True,
) -> CopiedRecord:
    """Copies one of the project's own records into a new draft in the same project.

    Args:
        db: Active session; committed on success and rolled back on any failure, unless `commit` is false.
        user: The caller (authorised to view the type by the route); creating the type is checked here.
        project: The request project (a record of any other project is never matched).
        artefact_type: The record type.
        provider: Its table provider.
        code: The source record's code, bare or qualified with the project's code.
        title: The copy's title, or `None` for the source's with `COPY_SUFFIX`.
        overrides: Column values for the copy by column key (`{"requirement": "REQ-004"}`), which replace the source's.
        commit: False when the caller owns the transaction (a Restart that goes on to copy the links): the copy is flushed
            inside a savepoint and neither committed nor announced here.

    Returns:
        The copy's id and code and what it carries.

    Raises:
        HTTPException: 422 for a type that cannot be copied, a value that cannot be copied or an override the type does
            not accept; 403 without the right to create the type; 404 for an unknown code; 409 when the database
            refuses the copy.
    """
    reason = copy_capability(provider, artefact_type)
    if reason is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, reason)
    if artefact_type not in creatable_record_types(db, user, project, [artefact_type]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to create these records.")
    source = find_record(db, project, provider, code)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No record with the code {code} in this project.")
    ctx = RecordImportContext(db=db, project=project, user=user, organization=db.get(Organization, project.organization_id), is_copy=True)
    chosen = dict(overrides or {})
    try:
        with db.begin_nested():
            created, omitted = _make(ctx, project, artefact_type, provider, provider, source, title, chosen)
        return _finish(db, user, project, provider, artefact_type, source, created, omitted, chosen, commit=commit)
    except HTTPException:
        if commit:
            db.rollback()
        raise
    except (DataError, IntegrityError, ValidationError) as exc:
        if commit:
            db.rollback()
        raise _refusal(exc) from None


def _cell_of(columns: list[RecordColumn], key: str, prepared: Any, source: Any) -> str | None:
    """The source's text in the column `key`, or `None` when the type has no such column."""
    for column in columns:
        if column.key == key:
            return column.get(prepared, source) or None
    return None


def copy_org_record(
    db: Session, user: User, organization: Organization, artefact_type: str, provider: RecordTableProvider, code: str, *,
    title: str | None = None, overrides: Mapping[str, str] | None = None,
) -> CopiedRecord:
    """`copy_record` for a record the **organisation** owns (a Strategy or a Persona shared by every project).

    Only the organisation's own records are matched and the organisation endpoint's create right applies.

    Raises:
        HTTPException: As `copy_record`.
    """
    reason = copy_capability(provider, artefact_type, organization=True)
    if reason is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, reason)
    tier = org_tier(provider)
    if not org_import_rights(db, user, organization, artefact_type, tier)[0]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to create these records.")
    source = find_org_record(db, organization, tier, code)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No record with the code {code} in this organisation.")
    ctx = RecordImportContext(db=db, project=None, user=user, organization=organization, is_copy=True)
    chosen = dict(overrides or {})
    try:
        with db.begin_nested():
            created, omitted = _make(ctx, organization, artefact_type, provider, tier, source, title, chosen)
        return _finish(db, user, organization, provider, artefact_type, source, created, omitted, chosen)
    except HTTPException:
        db.rollback()
        raise
    except (DataError, IntegrityError, ValidationError) as exc:
        db.rollback()
        raise _refusal(exc) from None
