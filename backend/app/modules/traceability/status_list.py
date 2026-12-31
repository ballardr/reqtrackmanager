"""
Module: modules.traceability.status_list

The traceability statuses of a record type as a list: one project's or a widened scope's, filtered, ordered and paged.

Responsibilities:
- List the type's live records across the scope with their codes and titles (`status_page`).
- Evaluate the rules for the records a page shows, or for every record when the filter or the order needs it.

Design decisions:
- Evaluating rules costs in proportion to the records judged, and a scope over many projects holds tens of thousands,
  so a page ordered by code or title evaluates only its own records. A status filter, or an order by a computed column,
  needs every record's status.
- Records are ordered as the screen's own sort does: digit runs by value, ignoring case, a blank last when ascending,
  and a status or level by the label shown.
- By code, a widened scope is ordered by project (the request project first) and then by code, as a code qualified by
  its project reads and as other widened lists group their rows. Projects reuse the same code numbers, so ordering by
  the bare code would put records of every project on one page and judge each project for it.
- Each record is judged by its own project's rules.

Dependencies: `status`, `labels`, `services.record_summaries`, `services.project_scope`, `services.list_sort`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import summary_is_dropped
from app.modules.traceability import exception_views, labels
from app.modules.traceability import status as traceability_status
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES
from app.modules.traceability.enums import RecordTraceabilityStatus, TraceabilityState
from app.services import record_summaries
from app.services.list_sort import natural_key
from app.services.lookups import project_or_404
from app.services.project_scope import ProjectScope

StatusSort = Literal["code", "title", "status", "level", "unmet", "inherited", "excepted"]
#: Orders that need no rule to be evaluated.
_RECORD_SORTS = ("code", "title")


@dataclass
class Entry:
    """A record of the scope, with its status once evaluated.

    Attributes:
        record_id: The record.
        code / title: From its summary; `code` is empty for a type with none.
        found: Its status, `None` until evaluated.
        from_project_id / from_project_name / from_project_code: The other project of a widened scope that holds it.
    """

    record_id: uuid.UUID
    code: str
    title: str
    found: traceability_status.RecordStatus | None = None
    from_project_id: uuid.UUID | None = None
    from_project_name: str | None = None
    from_project_code: str | None = None

    def count(self, state: TraceabilityState) -> int:
        """Applying rules in `state`."""
        return 0 if self.found is None else sum(1 for rule in self.found.rules if rule.state == state)


@dataclass(frozen=True)
class StatusPage:
    """A page of statuses.

    Attributes:
        entries: The records of the page, each evaluated.
        total: The records matching, across every page.
        unevaluated: Names of rules that could not be evaluated for the projects judged.
        links_left_out: A link of a record judged was not counted because the viewer may not open the record it leads to.
    """

    entries: list[Entry]
    total: int
    unevaluated: list[str]
    links_left_out: bool = False


def _evaluate(
    db: Session, project: Project, artefact_type: str, entries: Sequence[Entry], viewer_id: uuid.UUID,
) -> tuple[list[Entry], list[str], bool]:
    """Sets each entry's status, one evaluation per project, and returns those the project still holds as live records,
    with the rules that could not be evaluated and whether a link was left out for the viewer's access."""
    by_project: dict[uuid.UUID, list[Entry]] = defaultdict(list)
    for entry in entries:
        by_project[entry.from_project_id or project.id].append(entry)
    unevaluated: dict[str, None] = {}
    left_out = False
    for project_id, held in by_project.items():
        owner = project if project_id == project.id else project_or_404(db, project_id)
        found = traceability_status.record_statuses(
            db, owner, artefact_type, [e.record_id for e in held], viewer_id=viewer_id,
        )
        unevaluated.update(dict.fromkeys(found.unevaluated))
        left_out = left_out or found.links_left_out
        for entry in held:
            entry.found = found.records.get(entry.record_id)
    return [e for e in entries if e.found is not None], list(unevaluated), left_out


def _sort_value(entry: Entry, sort: StatusSort) -> Any:
    """What a record is ordered by (one comparable kind per `sort`); `None` for a blank cell."""
    if sort == "title":
        return natural_key(entry.title)
    assert entry.found is not None  # computed orders are applied after evaluation
    if sort == "status":
        return natural_key(labels.RECORD_STATUS_LABEL[entry.found.status.value])
    if sort == "level":
        level = entry.found.highest_level
        return None if level is None else natural_key(labels.RULE_LEVEL_LABEL[level.value])
    state = {"unmet": TraceabilityState.UNMET, "inherited": TraceabilityState.INHERITED, "excepted": TraceabilityState.EXCEPTED}
    return entry.count(state[sort])


def _ordered(entries: Sequence[Entry], sort: StatusSort, descending: bool) -> list[Entry]:
    """`entries` in the requested order, equal values in project then code order; a blank sorts last ascending, first
    descending. `entries` arrive grouped by project, the request project first."""
    rank: dict[uuid.UUID | None, int] = {}
    for entry in entries:
        rank.setdefault(entry.from_project_id, len(rank))
    by_code = sorted(
        entries, key=lambda e: (rank[e.from_project_id], natural_key(e.code or e.title), str(e.record_id)),
    )
    if sort == "code":
        return by_code[::-1] if descending else by_code
    filled = [e for e in by_code if _sort_value(e, sort) is not None]
    blank = [e for e in by_code if _sort_value(e, sort) is None]
    filled.sort(key=lambda e: _sort_value(e, sort), reverse=descending)
    return blank + filled if descending else filled + blank


def status_page(
    db: Session, project: Project, user_id: uuid.UUID, artefact_type: str, scope: ProjectScope, *,
    record_ids: Collection[uuid.UUID] | None = None, status: RecordTraceabilityStatus | None = None,
    sort: StatusSort = "code", descending: bool = False, limit: int | None = None, offset: int = 0,
) -> StatusPage:
    """The statuses of a record type's live records, filtered, ordered and paged.

    Args:
        db: Active session (read only).
        project: The request project.
        user_id: The viewer, whose access limits the related projects read and counted.
        artefact_type: The record type; the caller applies its `view` permission for the request project.
        scope: The nested-project scope.
        record_ids: Only these records; `None` for every record.
        status: Only records with this status.
        sort / descending: The order.
        limit: At most this many records after `offset`; `None` for all.
        offset: Records to skip.

    Returns:
        The page, the number matching and the rules that could not be evaluated.
    """

    def entries_of(project_id: uuid.UUID) -> list[Entry]:
        summaries = (
            record_summaries.list_summaries(db, project_id, artefact_type) if record_ids is None
            else list(record_summaries.read_summaries(db, project_id, artefact_type, sorted(record_ids)).values())
        )
        return [Entry(s.id, *exception_views.record_code_and_title(s)) for s in summaries if not summary_is_dropped(artefact_type, s)]

    entries = scope.collect(
        db, project, user_id, artefact_type, entries_of,
        gate=(TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES), id_of=lambda e: e.record_id,
    )
    end = None if limit is None else offset + limit
    if status is None and sort in _RECORD_SORTS:
        ordered = _ordered(entries, sort, descending)
        page, unevaluated, left_out = _evaluate(db, project, artefact_type, ordered[offset:end], user_id)
        return StatusPage(page, len(ordered), unevaluated, left_out)
    judged, unevaluated, left_out = _evaluate(db, project, artefact_type, entries, user_id)
    if status is not None:
        judged = [e for e in judged if e.found is not None and e.found.status == status]
    ordered = _ordered(judged, sort, descending)
    return StatusPage(ordered[offset:end], len(ordered), unevaluated, left_out)
