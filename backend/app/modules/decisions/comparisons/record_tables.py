"""
Module: modules.decisions.comparisons.record_tables

The `RecordTableProvider` of an options comparison: the list as a table exported to CSV, PDF and Word and imported from
the same CSV.

Design decisions:
- An import writes drafts and their question, type, people and due date. The status, the conclusion and who concluded or
  approved are export-only, so a file cannot conclude or approve a comparison and a copy starts without a conclusion.
- Create and update go through `edits`, which checks the person's right to a comparison of that type, row by row.
- A new row receives the template of its type, as a comparison created elsewhere does; a copy takes the source's criteria instead.
- A blank owner on a new row is the importer; the type is written by name.

Dependencies: `edits`, `service`, `services.record_tables_core`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import edits, service, template_use
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.labels import COMPARISON_STATUS_LABEL, COMPARISON_STATUS_TONE
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, COMPARISON_SUBCOMPONENT_KEY, DECISIONS_MODULE_KEY
from app.modules.registry import RecordCellError, RecordColumn, RecordFilters, RecordImportContext, RecordTableProvider
from app.services import tags as tag_service
from app.services.ended_filter import live_flat
from app.services.lookups import project_or_404
from app.services.principals import principal_ref
from app.services.record_tables import PrincipalCells, find_many_by_code
from app.services.record_tables_core import (
    cached_lookup,
    count_rows,
    date_parser,
    enum_filter,
    instant_cell,
    list_cell,
    person_parser,
    text_parser,
)

#: The list's filters by the names its export takes: `type` is an id of the project's type list, `mine` the caller's own
#: and their groups' comparisons.
COMPARISON_FILTERS = frozenset({"include_archived", "status", "type", "mine", "overdue", "open_only", "search"})


class _Prepared:
    """Lookups handed to every column's `get`: people, tags and type names."""

    def __init__(self, db: Session, records: list[OptionsComparison]) -> None:
        self.people = PrincipalCells.load(db, [
            ref for c in records for ref in (principal_ref(c.owner_type, c.owner_id), principal_ref(c.moderator_type, c.moderator_id))
        ])
        ids = [c.id for c in records]
        self.tags = tag_service.tag_names_for_records(db, COMPARISON_ARTEFACT_TYPE, ids) if ids else {}
        self.type_names = service.comparison_type_names(db, [c.comparison_type_id for c in records])


def _list(db: Session, user: User, project_id: uuid.UUID, filters: RecordFilters) -> list[OptionsComparison]:
    type_id = filters.one("type")
    found = edits.filter_comparisons(
        db, user, project_id, include_ended=bool(filters.flag("include_archived")),
        comparison_type_id=uuid.UUID(type_id) if type_id else None,
        status_filter=enum_filter(filters, "status", ComparisonStatus), owner_mine=bool(filters.flag("mine")),
        overdue=bool(filters.flag("overdue")),
    )
    if filters.flag("open_only"):
        found = [c for c in found if c.status in edits.WORKING_STATUSES]
    return edits.search_comparisons(found, filters.one("search"))


def _type_id(ctx: RecordImportContext, name: str) -> uuid.UUID:
    """The id (an entry of the project's list) of the enabled comparison type called `name`."""
    types = cached_lookup(ctx, "options_comparison:types", lambda: {
        t.name.casefold(): t.id for t in reversed(
            service.COMPARISON_TYPES.resolve_effective(ctx.db, ctx.project.id, ctx.project.organization_id)
        ) if t.is_enabled
    })
    found = types.get(name.casefold())
    if found is None:
        raise RecordCellError(f"Unknown comparison type '{name}'.")
    return found


def _columns(db: Session, project: Project) -> list[RecordColumn]:
    types = [t for t in service.COMPARISON_TYPES.resolve_effective(db, project.id, project.organization_id) if t.is_enabled]
    return [
        RecordColumn("title", "Title", lambda t, r: r.title, text_parser, editable=True, required=True),
        RecordColumn("question", "Question", lambda t, r: r.question or "", text_parser, editable=True, markdown=True),
        RecordColumn(
            "type", "Type", lambda t, r: t.type_names.get(r.comparison_type_id, ""), _type_id, kind="enum",
            editable=True, required=True, choices=tuple(x.name for x in types),
        ),
        RecordColumn("owner", "Owner", lambda t, r: t.people.text(r.owner_type, r.owner_id), person_parser("owner"), kind="principal"),
        RecordColumn(
            "moderator", "Moderator", lambda t, r: t.people.text(r.moderator_type, r.moderator_id), person_parser("moderator"),
            kind="principal",
        ),
        RecordColumn(
            "due_date", "Due date", lambda t, r: r.due_date.isoformat() if r.due_date else "", date_parser("Due date"),
            kind="date", editable=True,
        ),
        RecordColumn("tags", "Tags", lambda t, r: list_cell(t.tags.get(r.id, [])), kind="list"),
        RecordColumn(
            "status", "Status", lambda t, r: COMPARISON_STATUS_LABEL[r.status.value], kind="enum",
            tones={COMPARISON_STATUS_LABEL[value]: tone for value, tone in COMPARISON_STATUS_TONE.items()},
        ),
        RecordColumn("summary", "Summary", lambda t, r: r.summary or "", markdown=True),
        RecordColumn("recommendation", "Recommendation", lambda t, r: r.recommendation or "", markdown=True),
        RecordColumn("concluded_at", "Concluded", lambda t, r: instant_cell(r.concluded_at), kind="instant"),
        RecordColumn("approved_at", "Approved", lambda t, r: instant_cell(r.approved_at), kind="instant"),
    ]


def _fields(values: Mapping[str, Any]) -> dict[str, Any]:
    """The `edits` arguments for the cells in `values`."""
    fields = {key: values[key] for key in ("title", "question", "owner", "moderator", "due_date") if key in values}
    if "type" in values:
        fields["comparison_type_id"] = values["type"]
    return fields


def _may_import(db: Session, user: User, project_id: uuid.UUID) -> bool:
    return service.may_manage_some(db, user, project_or_404(db, project_id))


def _create(ctx: RecordImportContext, values: Mapping[str, Any]) -> OptionsComparison:
    comparison = edits.stage_comparison(ctx.db, ctx.project, ctx.user, **_fields(values))
    if not ctx.is_copy:
        template_use.fill_new(ctx.db, ctx.project, comparison, ctx.user)
    return comparison


def _update(ctx: RecordImportContext, comparison: OptionsComparison, values: Mapping[str, Any]) -> None:
    edits.stage_comparison_update(ctx.db, ctx.project, comparison, ctx.user, _fields(values))


def _find(db: Session, project: Project, code: str) -> OptionsComparison | None:
    return db.scalar(select(OptionsComparison).where(
        OptionsComparison.project_id == project.id, OptionsComparison.unique_code == code.upper(),
    ))


COMPARISON_TABLE = RecordTableProvider(
    label="Options comparisons",
    columns=_columns,
    list_records=_list,
    find=_find,
    find_many=find_many_by_code(OptionsComparison, "project_id"),
    prepare=lambda db, project, records: _Prepared(db, records),
    create=_create,
    update=_update,
    filter_params=COMPARISON_FILTERS,
    gate=(DECISIONS_MODULE_KEY, COMPARISON_SUBCOMPONENT_KEY),
    can_create=_may_import,
    can_update=_may_import,
    approval_gated=True,
    read_only_reason=lambda t, r: "This comparison is no longer in progress." if edits.is_locked(r) else None,
    count=lambda db, user, project_id: count_rows(
        db, OptionsComparison, project_id, live=live_flat(COMPARISON_ARTEFACT_TYPE, OptionsComparison.status),
    ),
)
