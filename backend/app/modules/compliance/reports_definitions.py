"""
Module: modules.compliance.reports_definitions

The Compliance reports as report-designer definitions: C1 Compliance assessment (a project's assessments against its
assigned standards, with the evidence register, review history and cross-standard mappings) and C2 Compliance roll-up
(one row per project and assigned standard version, with the non-compliant, pending-approval and expiring-evidence
drill-downs). They give a saved run, a report layout widget, a report pack entry and an MCP report tool to the module.

Responsibilities:
- Declare `REPORT_DEFINITIONS` and the collectors that turn the data of `reports.py` into `ReportResult`s.
- Mount the generated project and organisation routes (`REPORT_ROUTERS`).

Design decisions:
- The collectors reuse `collect_project_compliance_report` and `collect_org_compliance_report`, so the figures of a
  definition, the downloadable files of `reports.py` and `report_files.py` and the screens come from one data layer.
- The requirement cell is one line of text (section path, title and any reasoning, description, clarification,
  justification and notes behind a label), because a report cell has no markup; the downloadable PDF keeps its richer cell.
- A run over several projects (a project with its children, or the organisation) leads every table with a Project column.
- The roll-up covers every project of the organisation (`org_scope="all_org_projects"`), as the organisation roll-up
  endpoint does, and needs the organisation Compliance Manager role.
- Evidence codes follow the report code rule (`ReportContext.code`), so a saved run reads the same for everyone.

Dependencies: `modules.compliance.reports` (data collection), `modules.compliance.labels`, `services.report_framework`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.compliance.enums import ComplianceApprovalState, ComplianceStatus
from app.modules.compliance.labels import (
    COMPLIANCE_EVIDENCE_VALIDITY_STATE_TONE,
    compliance_approval_state_label,
    compliance_evidence_validity_state_label,
    compliance_status_label,
)
from app.modules.compliance.reports import (
    ComplianceReportEvidenceRow,
    ComplianceReportRequirementRow,
    collect_org_compliance_report,
    collect_project_compliance_report,
)
from app.modules.registry import ReportDefinition, ReportParamDefinition, ReportPartDefinition, is_module_enabled_for_project
from app.services.report_framework import (
    ReportContext,
    ReportMetric,
    ReportResult,
    ReportSection,
    build_report_routers,
)

MODULE_KEY = "compliance"
EVIDENCE_TYPE = "compliance_evidence"
ORG_ROLE_KEY = "compliance_manager"
_SEPARATOR = " · "
PROJECT = "Project"

_STANDARD_PARAM = ReportParamDefinition("standard_id", "uuid", description="Only this standard.")
_VERSION_PARAM = ReportParamDefinition("standard_version_id", "uuid", description="Only this standard version.")
_REQUIREMENT_PARAM = ReportParamDefinition(
    "requirement_id", "uuid", description="Only the requirements under this top-level section of a standard.",
)

_NON_COMPLIANT = compliance_status_label(ComplianceStatus.NON_COMPLIANT.value)
_PENDING = compliance_approval_state_label(ComplianceApprovalState.PENDING_APPROVAL.value)


def _enabled_projects(db: Session, ctx: ReportContext) -> list[Project]:
    """The in-scope projects where Compliance is effectively enabled."""
    return [p for p in ctx.projects if is_module_enabled_for_project(db, p.id, MODULE_KEY)]


def requirement_text(row: ComplianceReportRequirementRow) -> str:
    """One requirement as a single line: the section path, the title (with its reference) and each free-text field
    present, behind its label, separated by " · ".

    Args:
        row: The requirement row of a collected report.
    """
    title = f"{row.requirement_reference} {row.requirement_name}".strip() if row.requirement_reference else row.requirement_name
    parts = [row.ancestor_path, title] if row.ancestor_path else [title]
    for label, value in (
        ("Reasoning", row.requirement_reasoning), ("Description", row.requirement_description),
        ("Clarification", row.requirement_clarification), ("Justification", row.justification), ("Notes", row.notes),
    ):
        if value:
            parts.append(f"{label}: {value}")
    return _SEPARATOR.join(parts)


def _standard_text(row: ComplianceReportRequirementRow) -> str:
    return f"{row.standard_reference} v{row.version_label}"


def _applicability_text(row: ComplianceReportRequirementRow) -> str:
    if row.applicability_source == "Explicit":
        return row.effective_applicability
    return f"{row.effective_applicability} ({row.applicability_source})"


def _validity_tones(rows: list[ComplianceReportEvidenceRow], width: int, column: int) -> list[list[str | None]]:
    """A tone grid with the evidence validity badge's tone in `column` of each row, none elsewhere."""
    grid: list[list[str | None]] = []
    for row in rows:
        line: list[str | None] = [None] * width
        line[column] = COMPLIANCE_EVIDENCE_VALIDITY_STATE_TONE.get(row.validity_state)
        grid.append(line)
    return grid


def _with_project(columns: list[str], rows: list[list[str]], names: list[str], many: bool) -> tuple[list[str], list[list[str]]]:
    """Leads a table with a Project column when the run covers more than one project."""
    if not many:
        return columns, rows
    return [PROJECT, *columns], [[name, *row] for name, row in zip(names, rows, strict=True)]


def _section(
    key: str, title: str, columns: list[str], rows: list[list[str]], names: list[str], many: bool, *, gap: bool = False,
    tone_column: tuple[list[ComplianceReportEvidenceRow], int] | None = None,
) -> ReportSection:
    """A section, with the Project column added when `many` and the validity tones when `tone_column` is given."""
    tones = None
    if tone_column is not None:
        evidence, column = tone_column
        tones = _validity_tones(evidence, len(columns) + (1 if many else 0), column + (1 if many else 0))
    full_columns, full_rows = _with_project(columns, rows, names, many)
    return ReportSection(key=key, title=title, columns=full_columns, rows=full_rows, gap=gap, tones=tones)


def _in_report_order(
    ctx: ReportContext, evidence: list[tuple[str, ComplianceReportEvidenceRow]], *, many: bool,
) -> list[tuple[str, ComplianceReportEvidenceRow]]:
    """Evidence in the report's record order (by code or title), grouped by project in a run over several."""
    return ctx.order_records(
        evidence, code=lambda item: item[1].unique_code or item[1].code, title=lambda item: item[1].title,
        group=(lambda item: item[0]) if many else None,
    )


def _evidence_cells(ctx: ReportContext, evidence: ComplianceReportEvidenceRow) -> list[str]:
    code = ctx.code(evidence.unique_code, evidence.project_id) if evidence.project_id is not None and evidence.unique_code else evidence.code
    return [
        code, evidence.title, evidence.issuing_organisation, evidence.issued_date, evidence.expiry_date,
        compliance_evidence_validity_state_label(evidence.validity_state), str(evidence.linked_requirement_count),
        "Yes" if evidence.is_withdrawn else "No", evidence.tags,
    ]


_EVIDENCE_COLUMNS = ["Code", "Title", "Issuing organisation", "Issued", "Expiry", "Validity", "Linked to", "Withdrawn", "Tags"]
_VALIDITY_COLUMN = _EVIDENCE_COLUMNS.index("Validity")


def collect_assessment(db: Session, ctx: ReportContext) -> ReportResult:
    """C1: the assessments of the in-scope projects' standard assignments, then the evidence register, review history
    and cross-standard mappings.

    Args:
        db: Database session.
        ctx: The run's context; `params` may carry `include_archived`, `standard_id`, `standard_version_id` and
            `requirement_id`.
    """
    projects = _enabled_projects(db, ctx)
    many = len(projects) > 1
    params = ctx.params
    requirements: list[tuple[str, ComplianceReportRequirementRow]] = []
    evidence: list[tuple[str, ComplianceReportEvidenceRow]] = []
    reviews: list[tuple[str, list[str]]] = []
    mappings: list[tuple[str, list[str]]] = []
    for project in projects:
        data = collect_project_compliance_report(
            db, project, include_archived=bool(params.get("include_archived")), standard_id=params.get("standard_id"),
            standard_version_id=params.get("standard_version_id"), requirement_id=params.get("requirement_id"),
        )
        requirements += [(project.name, r) for r in data.requirement_rows]
        evidence += [(project.name, e) for e in data.evidence_rows]
        reviews += [(project.name, [
            r.scope, r.frequency_label, r.next_due_date, r.status, r.schedule_state, r.outcome, r.completed_at,
            r.completed_by_email,
        ]) for r in data.review_rows]
        mappings += [(project.name, [m.from_label, m.relationship_type, m.to_label, m.notes]) for m in data.mapping_rows]

    evidence = _in_report_order(ctx, evidence, many=many)
    sections = [
        _section(
            "assessments", "Requirement assessments",
            ["Standard", "Requirement", "Applicability", "Status", "Approval", "Actions", "Evidence"],
            [[
                _standard_text(r), requirement_text(r), _applicability_text(r), r.compliance_status, r.approval_state,
                r.required_actions_summary, r.evidence_titles,
            ] for _p, r in requirements],
            [p for p, _r in requirements], many, gap=False,
        ),
        _section(
            "evidence", "Evidence register", _EVIDENCE_COLUMNS, [_evidence_cells(ctx, e) for _p, e in evidence],
            [p for p, _e in evidence], many, tone_column=([e for _p, e in evidence], _VALIDITY_COLUMN),
        ),
        _section(
            "reviews", "Review history",
            ["Scope", "Frequency", "Next due", "Status", "Schedule", "Outcome", "Completed", "Completed by"],
            [cells for _p, cells in reviews], [p for p, _c in reviews], many,
        ),
        _section(
            "mappings", "Cross-standard mappings", ["From", "Relationship", "To", "Notes"],
            [cells for _p, cells in mappings], [p for p, _c in mappings], many,
        ),
    ]
    notes = [ctx.scope_note]
    if not requirements:
        notes.append("No requirement assessments match: the project has no assigned standard, or the filters keep none.")
    return ReportResult(
        key="c1", title="Compliance assessment", scope_label=ctx.scope_label, generated_at=datetime.now(UTC), notes=notes,
        sections=sections, eligible_projects=len(projects),
        metrics=[
            ReportMetric("Assessed requirements", len(requirements)),
            ReportMetric("Non-compliant", sum(1 for _p, r in requirements if r.compliance_status == _NON_COMPLIANT), gap=True),
            ReportMetric("Awaiting approval", sum(1 for _p, r in requirements if r.approval_state == _PENDING), gap=True),
            ReportMetric("Evidence", len(evidence)),
        ],
    )


def collect_roll_up(db: Session, ctx: ReportContext) -> ReportResult:
    """C2: one row per in-scope project and assigned standard version, then the non-compliant requirements, pending
    approvals and expiring or expired evidence across those projects.

    Args:
        db: Database session.
        ctx: The run's context; `params` may carry `standard_id`, `standard_version_id` and `requirement_id`.
    """
    projects = _enabled_projects(db, ctx)
    params = ctx.params
    assignments: list[list[str]] = []
    non_compliant: list[tuple[str, ComplianceReportRequirementRow]] = []
    pending: list[tuple[str, ComplianceReportRequirementRow]] = []
    expiring: list[tuple[str, ComplianceReportEvidenceRow]] = []
    for project in projects:
        data = collect_org_compliance_report(
            db, project.organization_id, project_id=project.id, standard_id=params.get("standard_id"),
            standard_version_id=params.get("standard_version_id"), requirement_id=params.get("requirement_id"),
        )
        assignments += [[
            a.project_name, f"{a.standard_reference} v{a.version_label}", f"{a.compliance_percentage:.1f}%",
            a.overall_compliance_state, a.overall_approval_state, str(a.applicable_count), str(a.non_compliant_count),
            a.target_compliance_date,
        ] for a in data.assignment_rows]
        non_compliant += data.non_compliant_rows
        pending += data.pending_approval_rows
        expiring += data.expiring_evidence_rows

    expiring = _in_report_order(ctx, expiring, many=len(projects) > 1)
    evidence_cells = []
    for name, e in expiring:
        cells = _evidence_cells(ctx, e)
        evidence_cells.append([name, cells[0], cells[1], cells[4], cells[5], cells[8]])
    sections = [
        ReportSection(
            "assignments", "Standard assignments",
            [PROJECT, "Standard", "Compliance %", "Overall status", "Approval status", "Applicable", "Non-compliant", "Target date"],
            assignments,
        ),
        ReportSection(
            "non_compliant", "Non-compliant requirements", [PROJECT, "Standard", "Requirement"],
            [[name, _standard_text(r), requirement_text(r)] for name, r in non_compliant], gap=True,
        ),
        ReportSection(
            "pending_approvals", "Pending approvals", [PROJECT, "Standard", "Requirement", "Status"],
            [[name, _standard_text(r), requirement_text(r), r.compliance_status] for name, r in pending], gap=True,
        ),
        ReportSection(
            "expiring_evidence", "Expiring or expired evidence", [PROJECT, "Code", "Title", "Expiry", "Validity", "Tags"],
            evidence_cells, gap=True, tones=_validity_tones([e for _n, e in expiring], 6, 4),
        ),
    ]
    return ReportResult(
        key="c2", title="Compliance roll-up", scope_label=ctx.scope_label, generated_at=datetime.now(UTC),
        notes=[ctx.scope_note], sections=sections, eligible_projects=len(projects),
        metrics=[
            ReportMetric("Assignments", len(assignments)),
            ReportMetric("Non-compliant requirements", len(non_compliant), gap=True),
            ReportMetric("Pending approvals", len(pending), gap=True),
            ReportMetric("Expiring or expired evidence", len(expiring), gap=True),
        ],
    )


REPORT_DEFINITIONS: tuple[ReportDefinition, ...] = (
    ReportDefinition(
        "c1", "compliance-assessment", "Compliance assessment",
        "A project's assessments against its assigned standards, with the evidence register, review history and "
        "cross-standard mappings.",
        collect_assessment,
        params=(
            ReportParamDefinition("include_archived", "boolean", default=False, description="Also cover archived assignments."),
            _STANDARD_PARAM, _VERSION_PARAM, _REQUIREMENT_PARAM,
        ),
        record_types=(EVIDENCE_TYPE,), record_order="code",
        parts=(
            ReportPartDefinition("assessments", "Requirement assessments", "One row per requirement and assigned standard."),
            ReportPartDefinition("evidence", "Evidence register", "Evidence with its validity and the requirements it supports."),
            ReportPartDefinition("reviews", "Review history", "Scheduled and completed compliance reviews."),
            ReportPartDefinition("mappings", "Cross-standard mappings", "Mappings between requirements of different standards."),
        ),
    ),
    ReportDefinition(
        "c2", "compliance-roll-up", "Compliance roll-up",
        "Each project's assigned standards with their compliance, then the non-compliant requirements, pending "
        "approvals and expiring evidence.",
        collect_roll_up, org_level=True, org_role_key=ORG_ROLE_KEY, org_scope="all_org_projects",
        params=(_STANDARD_PARAM, _VERSION_PARAM, _REQUIREMENT_PARAM),
        record_types=(EVIDENCE_TYPE,), record_order="code",
        parts=(
            ReportPartDefinition("assignments", "Standard assignments", "One row per project and assigned standard version."),
            ReportPartDefinition("non_compliant", "Non-compliant requirements", "Requirements assessed as non-compliant."),
            ReportPartDefinition("pending_approvals", "Pending approvals", "Assessments awaiting approval."),
            ReportPartDefinition("expiring_evidence", "Expiring or expired evidence", "Evidence that has expired or will soon."),
        ),
    ),
)
REPORT_ROUTERS = build_report_routers(MODULE_KEY, REPORT_DEFINITIONS)
