"""
Module: modules.traceability.reports_definitions

The Traceability reports as report-designer definitions: T1 Traceability matrices (each matrix in effect as a table),
T2 Traceability coverage (orphans, standing against the rules and matrix reach), T3 Traceability exceptions and T4
Governance policy summary (each profile and policy row in words). They give a saved run, a report layout widget, a
report pack entry and an MCP report tool to the module.

Responsibilities:
- Declare `REPORT_DEFINITIONS` and their collectors, and mount the generated project routes (`REPORT_ROUTERS`).

Design decisions:
- The collectors call the same code as the screens and the matrix file export (`matrix_output`, `coverage`,
  `exception_views`; T4 reads the policy file through `policy_summary`), so a report states what the page shows and applies
  the same access rules: a matrix whose first column record type the viewer may not read is left out and named in a note; a
  coverage count and an exception name only record types the viewer may view.
- A run needs a known viewer: without one every collector returns no rows and says so (fail closed).
- A matrix is laid out as for a document, so a matrix beyond a document's row and column limits is left out with a note
  naming the limit; the matrix screen and its CSV download stay available for it.
- A run over several projects (a project with its children) leads every table of T1 to T3 with a Project column.
- T1 to T3 are project-level only: a matrix, a rule and an exception belong to one project. T4 also runs for the organisation
  (its profiles) and needs the right to manage governance, the right the policy file export needs.

Dependencies: `matrix_output`, `matrices`, `coverage`, `exception_views`, `modules.registry`, `services.report_framework`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.registry import ReportDefinition, ReportParamDefinition, ReportPartDefinition
from app.modules.traceability import (
    coverage,
    exception_views,
    exceptions,
    matrices,
    matrix_definition,
    matrix_output,
    policy_summary,
)
from app.modules.traceability._shared import (
    EXCEPTION_ARTEFACT_TYPE,
    GOVERNANCE_ORG_MANAGER_ROLE,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_PROJECT_GOVERNANCE,
    TRACEABILITY_EXCEPTIONS,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.enums import ExceptionStatus
from app.modules.traceability.labels import (
    EXCEPTION_NO_COVER_REASON_LABEL,
    EXCEPTION_STATUS_LABEL,
    EXCEPTION_STATUS_TONE,
    RULE_LEVEL_LABEL,
)
from app.modules.traceability.models import TraceabilityException
from app.modules.traceability.rule_tree import RuleTreeError
from app.services.ended_filter import live_flat
from app.services.markdown_text import plain_text
from app.services.project_scope import ProjectScope
from app.services.rbac import get_effective_permissions
from app.services.record_summaries import has_summaries
from app.services.report_framework import (
    ReportContext,
    ReportMetric,
    ReportResult,
    ReportSection,
    build_report_routers,
    tones_by_label,
)
from app.services.tags import TagFilter

MODULE_KEY = TRACEABILITY_MODULE_KEY
PROJECT = "Project"
NO_VIEWER_NOTE = "The report was run for no known person, so it lists nothing."
_REASON_CLIP = 300


def _no_filter() -> TagFilter:
    """A list filter that keeps every record."""
    return TagFilter(
        tag=[], tag_mode="any", component_id=[], category_id=[], external_system=[], external_key=None, record_filter=[],
    )


def _viewer(db: Session, ctx: ReportContext) -> User | None:
    """The person the report is run for, or `None` when not known."""
    return None if ctx.viewer_id is None else db.get(User, ctx.viewer_id)


def _percent(part: int, whole: int) -> str:
    """`part` of `whole` as a whole percentage, empty when there is nothing to count."""
    found = coverage.percent(part, whole)
    return "" if found is None else f"{found}%"


def _lead(many: bool, project: Project, row: list[str]) -> list[str]:
    """A row led by its project's name when the run covers more than one project."""
    return [project.name, *row] if many else row


def _heading(many: bool, columns: list[str]) -> list[str]:
    """Column headings led by Project when the run covers more than one project."""
    return [PROJECT, *columns] if many else columns


def _empty_result(key: str, title: str, ctx: ReportContext, notes: list[str], sections: list[ReportSection]) -> ReportResult:
    """A result with no rows, for a run that cannot read anything."""
    return ReportResult(
        key=key, title=title, scope_label=ctx.scope_label, generated_at=datetime.now(UTC), notes=[ctx.scope_note, *notes],
        sections=sections, eligible_projects=0,
    )


# --- T1: matrices -----------------------------------------------------------------------------------------------------


def _matrix_choices(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[tuple[str, str]]:
    """The matrices in effect for a project as `(id, name)`, for the parameter's select; none for an organisation."""
    project = None if project_id is None else db.get(Project, project_id)
    if project is None:
        return []
    return [(str(e.id), e.name) for e in matrices.effective_matrices(db, project) if not e.hidden]


def _effective(db: Session, project: Project) -> tuple[list[matrices.EffectiveMatrix], dict[uuid.UUID, list[str]]]:
    """The matrices in effect for a project that it has not hidden, and why each that cannot be generated cannot."""
    entries = [e for e in matrices.effective_matrices(db, project) if not e.hidden]
    broken = matrices.problems(db, [e for e in entries if e.source != "profile"], project.organization_id, project)
    broken.update(matrices.problems(db, [e for e in entries if e.source == "profile"], project.organization_id, None))
    return entries, broken


def _matrix_sections(
    db: Session, ctx: ReportContext, user: User, project: Project, *, many: bool, first_number: int,
) -> tuple[list[ReportSection], list[str], int]:
    """The tables of a project's matrices, the notes about them, and how many matrices were left out."""
    wanted = ctx.params.get("matrix_id")
    layout = ctx.params.get("layout") or "chain"
    gaps_only = bool(ctx.params.get("gaps_only"))
    entries, broken = _effective(db, project)
    sections: list[ReportSection] = []
    notes: list[str] = []
    left_out = 0
    for entry in entries:
        if wanted is not None and str(entry.id) != str(wanted):
            continue
        label = f"{project.name}: {entry.name}" if many else entry.name
        try:
            if entry.id in broken:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(broken[entry.id]))
            matrix = matrix_definition.parse(entry.definition)
            generated = matrix_output.generate(
                db, user, project, matrix, _no_filter(), ProjectScope("this"), gaps_only_rows=gaps_only and layout == "grid",
            )
            # Laid out as for a document, whose row and column limits are the strictest.
            result, _withheld = matrix_output.export_result(
                db, user, project, generated, title=entry.name, layout=layout, fmt="pdf", gaps_only=gaps_only,
            )
        except (HTTPException, RuleTreeError) as error:
            left_out += 1
            reason = error.detail if isinstance(error, HTTPException) else str(error)
            notes.append(f"{label} is left out: {reason}")
            continue
        notes += [f"{label}: {note}" for note in result.notes]
        source = result.sections[0]
        sections.append(ReportSection(
            key=f"matrix_{first_number + len(sections)}", title=label, columns=source.columns, rows=source.rows,
        ))
    return sections, notes, left_out


def collect_matrices(db: Session, ctx: ReportContext) -> ReportResult:
    """T1: each matrix in effect for the in-scope projects as a table, as the matrix file export lays it out.

    Args:
        db: Database session.
        ctx: The run's context; `params` may carry `matrix_id`, `layout` (`chain` or `grid`) and `gaps_only`.
    """
    projects = ctx.eligible(db, TRACEABILITY_MATRICES)
    user = _viewer(db, ctx)
    if user is None:
        return _empty_result("t1", "Traceability matrices", ctx, [NO_VIEWER_NOTE], [])
    sections: list[ReportSection] = []
    notes: list[str] = [ctx.scope_note]
    left_out = 0
    for project in projects:
        found, found_notes, skipped = _matrix_sections(
            db, ctx, user, project, many=len(projects) > 1, first_number=len(sections) + 1,
        )
        sections += found
        notes += found_notes
        left_out += skipped
    return ReportResult(
        key="t1", title="Traceability matrices", scope_label=ctx.scope_label, generated_at=datetime.now(UTC), notes=notes,
        sections=sections, eligible_projects=len(projects),
        metrics=[
            ReportMetric("Matrices", len(sections)),
            ReportMetric("Rows", sum(len(s.rows) for s in sections)),
            ReportMetric("Left out", left_out, gap=True),
        ],
    )


# --- T2: coverage -----------------------------------------------------------------------------------------------------

_TYPE_COLUMNS = [
    "Record type", "Records", "Orphans", "Linked", "Applicable", "Complete", "Inherited", "Excepted", "Incomplete", "Complete share",
]
_RULE_COLUMNS = ["Record type", "Rule", "Level", "In scope", "Met", "Inherited", "Excepted", "Unmet"]
_MATRIX_COLUMNS = ["Matrix", "First column", "Records", "Column", "Reached", "Inherited", "Missing", "Reached share"]


def _readable(db: Session, ctx: ReportContext, project: Project, artefact_type: str) -> bool:
    """Whether the viewer may count `artefact_type` records in the project."""
    return (
        has_summaries(artefact_type)
        and ctx.can_view(db, artefact_type, project.id)
        and registry.artefact_type_enabled_for_project(db, artefact_type, project.id)
    )


def collect_coverage(db: Session, ctx: ReportContext) -> ReportResult:
    """T2: per record type its orphans and standing against the rules, and per matrix how many first-column records
    reach each further column, computed from the links as they are now.

    Args:
        db: Database session.
        ctx: The run's context; the counted types are those the viewer may read.
    """
    projects = ctx.eligible(db, TRACEABILITY_MATRICES)
    many = len(projects) > 1
    types_section = ReportSection("types", "Coverage by record type", _heading(many, _TYPE_COLUMNS), [])
    rules_section = ReportSection("rules", "Standing against the rules", _heading(many, _RULE_COLUMNS), [])
    matrices_section = ReportSection("matrices", "Matrix reach", _heading(many, _MATRIX_COLUMNS), [])
    tables = [types_section, rules_section, matrices_section]
    if ctx.viewer_id is None:
        return _empty_result("t2", "Traceability coverage", ctx, [NO_VIEWER_NOTE], tables)
    notes = [ctx.scope_note]
    orphans = 0
    for project in projects:
        rules_on = registry.is_module_subcomponent_enabled(db, project.id, MODULE_KEY, TRACEABILITY_RULES)
        if not rules_on:
            notes.append(f"{project.name}: traceability rules are off, so only orphans are counted.")
        for artefact_type in sorted(registry.get_linkable_artefact_types(), key=registry.get_artefact_type_label):
            if not _readable(db, ctx, project, artefact_type):
                continue
            found = coverage.type_coverage(db, project, artefact_type, viewer_id=ctx.viewer_id, with_rules=rules_on)
            if not found.total:
                continue
            label = registry.get_artefact_type_label(artefact_type)
            standing = found.rules
            orphans += found.orphans
            types_section.rows.append(_lead(many, project, [
                label, str(found.total), str(found.orphans), _percent(found.total - found.orphans, found.total),
                *(["", "", "", "", "", ""] if standing is None else [
                    str(standing.applicable), str(standing.complete), str(standing.inherited), str(standing.excepted),
                    str(standing.incomplete), _percent(standing.complete, standing.applicable),
                ]),
            ]))
            for rule in () if standing is None else standing.rules:
                rules_section.rows.append(_lead(many, project, [
                    label, rule.name, RULE_LEVEL_LABEL.get(rule.level.value, rule.level.value), str(rule.in_scope),
                    str(rule.met), str(rule.inherited), str(rule.excepted), str(rule.unmet),
                ]))
        _matrix_reach(db, ctx, project, matrices_section, many=many, notes=notes)
    return ReportResult(
        key="t2", title="Traceability coverage", scope_label=ctx.scope_label, generated_at=datetime.now(UTC), notes=notes,
        sections=tables, eligible_projects=len(projects),
        metrics=[ReportMetric("Record types counted", len(types_section.rows)), ReportMetric("Orphans", orphans, gap=True)],
    )


def _matrix_reach(
    db: Session, ctx: ReportContext, project: Project, section: ReportSection, *, many: bool, notes: list[str],
) -> None:
    """Adds one row per further column of each matrix in effect that the viewer may read; names in `notes` those that
    cannot be counted."""
    assert ctx.viewer_id is not None  # the caller returned already without a viewer
    entries, broken = _effective(db, project)
    for entry in entries:
        if entry.id in broken:
            notes.append(f"{entry.name} cannot be counted: {' '.join(broken[entry.id])}")
            continue
        try:
            matrix = matrix_definition.parse(entry.definition)
        except RuleTreeError as error:
            notes.append(f"{entry.name} cannot be counted: {error}")
            continue
        if not _readable(db, ctx, project, matrix.rows.artefact_type):
            continue
        total, columns, _left_out = coverage.matrix_coverage(db, project, matrix, viewer_id=ctx.viewer_id)
        labels = [matrix_output.level_label(level) for level in matrix.levels]
        for label, column in zip(labels, columns, strict=False):
            section.rows.append(_lead(many, project, [
                entry.name, matrix_output.rows_label(matrix), str(total), label, str(column.reached), str(column.inherited),
                str(column.missing), _percent(column.reached, total),
            ]))


# --- T3: exceptions ---------------------------------------------------------------------------------------------------

_EXCEPTION_COLUMNS = [
    "Code", "Title", "Status", "Record", "Rule", "Reason", "Requester", "Approver", "Expires", "Review date", "Decided by",
    "Decided", "In force", "Not in force because", "Tags",
]


def _day(value: date | datetime | None) -> str:
    """A date, or the UTC date of an instant, as `YYYY-MM-DD`; empty for none."""
    if value is None:
        return ""
    return value.astimezone(UTC).date().isoformat() if isinstance(value, datetime) else value.isoformat()


def collect_exceptions(db: Session, ctx: ReportContext) -> ReportResult:
    """T3: the traceability exceptions of the in-scope projects whose excepted record type the viewer may read, with
    their approval and whether each covers its rule now.

    Args:
        db: Database session.
        ctx: The run's context; `params` may carry `status`, `open_only` and `include_archived`.
    """
    projects = ctx.eligible(db, TRACEABILITY_EXCEPTIONS)
    many = len(projects) > 1
    section = ReportSection("exceptions", "Traceability exceptions", _heading(many, _EXCEPTION_COLUMNS), [])
    if ctx.viewer_id is None:
        return _empty_result("t3", "Traceability exceptions", ctx, [NO_VIEWER_NOTE], [section])
    wanted = ctx.params.get("status")
    in_force = 0
    for project in projects:
        query = select(TraceabilityException).where(TraceabilityException.project_id == project.id)
        if not ctx.params.get("include_archived"):
            query = query.where(live_flat(EXCEPTION_ARTEFACT_TYPE, TraceabilityException.status))
        if wanted:
            query = query.where(TraceabilityException.status == ExceptionStatus(wanted))
        held = get_effective_permissions(db, ctx.viewer_id, project_id=project.id)
        stored = db.scalars(query.order_by(TraceabilityException.unique_code, TraceabilityException.id))  # not-a-list: input below
        rows = exceptions.readable(held, list(stored))
        rows = ctx.order_records(rows, code=lambda e: e.unique_code, title=lambda e: e.title)
        tags = ctx.tag_text(db, EXCEPTION_ARTEFACT_TYPE, [e.id for e in rows])
        for out in exception_views.rows_out(db, project, rows):
            if ctx.params.get("open_only") and not exception_views.is_open(out):
                continue
            in_force += 1 if out.covers else 0
            record = f"{ctx.code(out.record.code, project.id)} {out.record.label}".strip() if out.record.code else out.record.label
            section.rows.append(_lead(many, project, [
                ctx.code(out.unique_code, project.id), out.title, EXCEPTION_STATUS_LABEL.get(out.status.value, out.status.value),
                f"{out.record.artefact_type_label}: {record}".strip(), out.rule_name, plain_text(out.reason, limit=_REASON_CLIP),
                "" if out.requester is None else out.requester.label, "" if out.approver is None else out.approver.label,
                _day(out.expires_on), _day(out.review_date), out.decided_by_name or "", _day(out.decided_at),
                "Yes" if out.covers else "No",
                "" if out.no_cover_reason is None else EXCEPTION_NO_COVER_REASON_LABEL.get(out.no_cover_reason.value, ""),
                tags.get(out.id, ""),
            ]))
    return ReportResult(
        key="t3", title="Traceability exceptions", scope_label=ctx.scope_label, generated_at=datetime.now(UTC),
        notes=[ctx.scope_note], sections=[section], eligible_projects=len(projects),
        metrics=[ReportMetric("Exceptions", len(section.rows)), ReportMetric("In force", in_force)],
    )


# --- T4: governance policy summary ------------------------------------------------------------------------------------


def collect_policy_summary(db: Session, ctx: ReportContext) -> ReportResult:
    """T4: every governance profile and policy row, in words. An organisation run covers the organisation's profiles; a
    project run covers every profile whose policy applies to the project and the own policy it follows.

    Args:
        db: Database session.
        ctx: The run's context; `profile_id` limits the run to one profile.

    Raises:
        HTTPException: 403 when the viewer lacks the right to manage governance where the report is run (the right the
            policy file export needs); 422 for a profile id that is not a UUID.
    """
    if ctx.viewer_id is None:
        return ReportResult(
            key="t4", title="Governance policy summary", scope_label=ctx.scope_label, generated_at=datetime.now(UTC),
            notes=[NO_VIEWER_NOTE], sections=[], eligible_projects=len(ctx.projects),
        )
    project = ctx.root_project
    held = get_effective_permissions(
        db, ctx.viewer_id, project_id=project.id if project is not None else None,
        organization_id=None if project is not None else ctx.organization.id,
    )
    needed = MANAGE_PROJECT_GOVERNANCE if project is not None else MANAGE_ORG_GOVERNANCE
    if needed not in held:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Managing governance is needed to summarise its policy.")
    wanted = ctx.params.get("profile_id")
    try:
        profile_id = uuid.UUID(str(wanted)) if wanted else None
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The profile is not a valid identifier.") from None
    file = policy_summary.file_for(db, ctx.organization, project, profile_id)
    sections, metrics = policy_summary.tables(file)
    generated = datetime.now(UTC)
    return ReportResult(
        key="t4", title="Governance policy summary", scope_label=ctx.scope_label, generated_at=generated,
        notes=[
            "Covers this project and the policy in effect for it." if project is not None else "Covers the organisation's governance profiles.",
            f"Generated {generated:%Y-%m-%d %H:%M} UTC.",
        ],
        sections=sections, metrics=[*metrics], eligible_projects=len(ctx.projects),
    )


REPORT_DEFINITIONS: tuple[ReportDefinition, ...] = (
    ReportDefinition(
        "t1", "traceability-matrices", "Traceability matrices",
        "Each traceability matrix in effect for the project, as a table of the records and the links between them.",
        collect_matrices, subcomponent=TRACEABILITY_MATRICES, record_types=("requirement",),
        params=(
            ReportParamDefinition(
                "matrix_id", "string", description="Only the matrix with this id; default every matrix in effect.", label="Matrix",
                choices_for=_matrix_choices,
            ),
            ReportParamDefinition(
                "layout", "string", default="chain", choices=("chain", "grid"), label="Layout",
                description="`chain` is one row per path; `grid` is rows against columns, for a two-column matrix only.",
                choice_labels={"chain": "Chain", "grid": "Grid"},
            ),
            ReportParamDefinition("gaps_only", "boolean", default=False, description="Only the rows with a gap."),
        ),
    ),
    ReportDefinition(
        "t2", "traceability-coverage", "Traceability coverage",
        "How many records of each type are linked and complete against the rules, and how far each matrix is reached.",
        collect_coverage, subcomponent=TRACEABILITY_MATRICES, record_types=("requirement",),
        parts=(
            ReportPartDefinition("types", "Coverage by record type", "Records, orphans and standing against the rules."),
            ReportPartDefinition("rules", "Standing against the rules", "Records met, inherited, excepted and unmet per rule."),
            ReportPartDefinition("matrices", "Matrix reach", "First-column records reaching each further column."),
        ),
    ),
    ReportDefinition(
        "t3", "traceability-exceptions", "Traceability exceptions",
        "The accepted departures from traceability rules, with their approval, expiry and whether each is in force.",
        collect_exceptions, subcomponent=TRACEABILITY_EXCEPTIONS, record_types=(EXCEPTION_ARTEFACT_TYPE,),
        cell_tones={"Status": tones_by_label((EXCEPTION_STATUS_LABEL, EXCEPTION_STATUS_TONE))},
        params=(
            ReportParamDefinition(
                "status", "string", choices=tuple(s.value for s in ExceptionStatus), label="Status",
                description="Only exceptions in this status.", choice_labels=dict(EXCEPTION_STATUS_LABEL),
            ),
            ReportParamDefinition("open_only", "boolean", default=False, description="Only those awaiting a decision or in force."),
            ReportParamDefinition("include_archived", "boolean", default=False, description="Also list archived exceptions."),
        ),
        parts=(ReportPartDefinition("exceptions", "Traceability exceptions", "One row per exception."),),
    ),
    ReportDefinition(
        "t4", "governance-policy", "Governance policy summary",
        "Each governance profile and policy row in words: its mode, reach, source, what it requires or locks and its exemptions.",
        collect_policy_summary, org_level=True, org_role_key=GOVERNANCE_ORG_MANAGER_ROLE, org_scope="all_org_projects",
        params=(
            ReportParamDefinition(
                "profile_id", "string", label="Profile", description="Only this profile; default every profile.",
                choices_for=policy_summary.profile_choices,
            ),
        ),
        parts=(
            ReportPartDefinition("policy", "Policy rows", "One row per policy row of each profile."),
            ReportPartDefinition("profiles", "Profiles", "One row per profile."),
            ReportPartDefinition("exemptions", "Exemptions", "One row per exempt project."),
        ),
    ),
)
REPORT_ROUTERS = build_report_routers(MODULE_KEY, REPORT_DEFINITIONS)
