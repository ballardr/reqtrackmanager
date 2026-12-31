"""
Module: modules.traceability.coverage

Traceability coverage of a project, computed live: for each record type its orphans and, with traceability rules on,
how its records stand against the rules; and for each matrix how many first-column records reach each further column.

Responsibilities:
- `type_coverage`: totals, orphans and rule standing of one record type.
- `matrix_coverage`: reach per column of one matrix.

Design decisions:
- Coverage has no definition of its own for verification or any other measure: what counts is what the project's rules
  require and what its matrices ask (a matrix from requirements to verification actions measures verification).
- A record an approved exception covers is counted apart, never as complete or reached.
- A column reached only through carried-over links is counted as inherited, not as reached.
- Counts follow rule status: links into projects of the same nesting chain follow `cross_project.view_for` the viewer.
  A count names no record. The caller applies the `view` permission on the counted record type.
- Percentages are rounded down, so 100 means every record.

Dependencies: `status`, `record_lists`, `matrix_view`, `cross_project`, `services.record_summaries`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import summary_is_dropped
from app.modules.traceability import cross_project, matrix_view, record_lists
from app.modules.traceability import status as traceability_status
from app.modules.traceability.enums import RecordTraceabilityStatus, RuleLevel, TraceabilityState
from app.modules.traceability.matrix_definition import Matrix
from app.services import record_summaries


def percent(part: int, whole: int) -> int | None:
    """`part` of `whole` as a whole percentage rounded down; `None` when there is nothing to count."""
    return None if whole == 0 else part * 100 // whole


@dataclass(frozen=True)
class RuleCoverage:
    """How one rule stands over the records it applies to."""

    rule_id: uuid.UUID
    name: str
    level: RuleLevel
    in_scope: int
    met: int
    inherited: int
    excepted: int
    unmet: int


@dataclass(frozen=True)
class RulesCoverage:
    """How a record type's records stand against every rule that applies to them.

    Attributes:
        applicable: Records at least one rule applies to.
        complete / inherited / excepted / incomplete: Applicable records by overall status.
        rules: Per rule, in the project's rule order.
        unevaluated: Names of rules that could not be evaluated.
        links_left_out: A link was not counted because the viewer may not open the record it leads to.
    """

    applicable: int
    complete: int
    inherited: int
    excepted: int
    incomplete: int
    rules: tuple[RuleCoverage, ...]
    unevaluated: tuple[str, ...]
    links_left_out: bool = False


@dataclass(frozen=True)
class TypeCoverage:
    """One record type's coverage.

    Attributes:
        total: The project's live records of the type.
        orphans: Those with no link to any live record.
        rules: Their standing against the rules, `None` while traceability rules are off.
    """

    artefact_type: str
    total: int
    orphans: int
    rules: RulesCoverage | None


def type_coverage(
    db: Session, project: Project, artefact_type: str, *, viewer_id: uuid.UUID, with_rules: bool,
) -> TypeCoverage:
    """The coverage of a project's live records of one type.

    Args:
        db: Active session (read only).
        project: The project.
        artefact_type: The record type.
        viewer_id: Whose access limits counting across projects.
        with_rules: Whether traceability rules are in effect for the project.
    """
    ids = [s.id for s in record_summaries.list_summaries(db, project.id, artefact_type) if not summary_is_dropped(artefact_type, s)]
    # The rules read every link of the records they judge, which then also answers which records have none.
    judged = _rules_coverage(db, project, artefact_type, ids, viewer_id) if with_rules else None
    orphans = len(record_lists.orphans(db, project.id, artefact_type, ids)) if ids else 0
    return TypeCoverage(artefact_type, len(ids), orphans, judged)


def _rules_coverage(
    db: Session, project: Project, artefact_type: str, ids: list[uuid.UUID], viewer_id: uuid.UUID,
) -> RulesCoverage:
    found = traceability_status.record_statuses(db, project, artefact_type, ids, viewer_id=viewer_id)
    overall = dict.fromkeys(RecordTraceabilityStatus, 0)
    names: dict[uuid.UUID, tuple[str, RuleLevel]] = {}
    states: dict[uuid.UUID, dict[TraceabilityState, int]] = {}
    for record in found.records.values():
        overall[record.status] += 1
        for rule in record.rules:
            rule_id = rule.entry.rule.id
            names.setdefault(rule_id, (rule.entry.rule.name, rule.level))
            counts = states.setdefault(rule_id, dict.fromkeys(TraceabilityState, 0))
            counts[rule.state] += 1
    return RulesCoverage(
        applicable=len(found.records) - overall[RecordTraceabilityStatus.NOT_APPLICABLE],
        complete=overall[RecordTraceabilityStatus.COMPLETE], inherited=overall[RecordTraceabilityStatus.INHERITED],
        excepted=overall[RecordTraceabilityStatus.EXCEPTED], incomplete=overall[RecordTraceabilityStatus.INCOMPLETE],
        rules=tuple(
            RuleCoverage(
                rule_id, name, level, sum(states[rule_id].values()), states[rule_id][TraceabilityState.MET],
                states[rule_id][TraceabilityState.INHERITED], states[rule_id][TraceabilityState.EXCEPTED],
                states[rule_id][TraceabilityState.UNMET],
            )
            for rule_id, (name, level) in names.items()
        ),
        unevaluated=found.unevaluated, links_left_out=found.links_left_out,
    )


@dataclass(frozen=True)
class ColumnCoverage:
    """How many first-column records reach one further column.

    Attributes:
        reached: Records with a path to the column of authored or confirmed links.
        inherited: Records whose only paths use carried-over links.
        missing: Records with no path.
    """

    reached: int
    inherited: int
    missing: int


def matrix_coverage(
    db: Session, project: Project, matrix: Matrix, *, viewer_id: uuid.UUID,
) -> tuple[int, tuple[ColumnCoverage, ...], bool]:
    """`(first-column records, reach per further column, whether a link was left out for the viewer's access)` of a matrix.

    Args:
        db: Active session (read only).
        project: The project.
        matrix: The definition.
        viewer_id: Whose access limits counting across projects.
    """
    roots = matrix_view.row_records(db, project, matrix.rows)
    scope = matrix_view.CountingScope(project, cross_project.view_for(db, project, viewer_id))
    found = matrix_view.walk(db, project, matrix, roots, scope)
    columns: list[ColumnCoverage] = []
    for depth in range(1, len(matrix.levels) + 1):
        any_path, authored = found.reach(depth)
        columns.append(ColumnCoverage(len(authored), len(any_path - authored), len(roots) - len(any_path)))
    return len(roots), tuple(columns), scope.left_out
