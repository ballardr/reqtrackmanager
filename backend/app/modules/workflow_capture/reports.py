"""
Module: modules.workflow_capture.reports

Workflow Capture's reports, declared through `REPORT_DEFINITIONS` (the framework builds the routes, the catalogue entry and
the MCP tools): WF1 Current vs proposed workflow (`reports_compare`), WF2 Steps with no requirement, WF3 Pain points by
step, WF4 Workflows with unlinked steps and WF5 Workflows relying on the default failure mode.

Design decisions:
- **Wording states what was recorded.** A coverage table is headed "No requirement linked", never "missing" or "defect"; a
  figure that counts a gap is flagged `gap` so a summary pack can re-list it.
- **Judged steps are activities and blueprint steps** (`reports_support.JUDGED_STEP_TYPES`): events, gateways and notes are
  not expected to carry a requirement or a link.
- **A gap is judged on every link, a name on the readable ones.** A step counts as having a requirement when any link to a
  Requirement exists, including one the reader may not view; only the Requirements the reader may view are named.
  `report_traversal.linked_records` supplies both, through the link graph's visibility rules.
- **The failure figure reads the stored rows.** A step relies on the workflow's default failure mode when it is an
  activity with no failure path of its own, as the flow check judges it; a BPMN boundary event that is not a stored
  failure path is not read from the document.
- Reports are read-only and are not audit-logged (framework rule); every record is named by the report's code rule.

Dependencies: `reports_support`, `reports_compare`; core `report_traversal`, `link_graph`, `relationships`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.modules.registry import ReportDefinition, ReportParamDefinition, ReportPartDefinition
from app.modules.workflow_capture.bpmn_xml import ACTIVITIES
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import STEP_TYPE_LABEL, WORKFLOW_STATUS_LABEL, FlowKind
from app.modules.workflow_capture.reports_compare import DEFINITION as CURRENT_VS_PROPOSED
from app.modules.workflow_capture.reports_support import (
    NO_READER_NOTE,
    SCOPE_NOTE,
    WHOLE_WORKFLOW,
    Held,
    counted_steps,
    held_workflows,
    reader,
    record_text,
    step_text,
    workflow_text,
)
from app.modules.workflow_capture.schemas import DiagramOut, StepOut
from app.services.link_graph import ArtefactResolver
from app.services.relationships import link_rows_by_record
from app.services.report_framework import (
    ReportContext,
    ReportMetric,
    ReportResult,
    ReportSection,
    build_report_routers,
)
from app.services.report_traversal import linked_records

REQUIREMENT_COLUMNS = ["Workflow", "Step", "Type", "Diagram", "Requirements linked", "Requirements"]
GAP_COLUMNS = ["Workflow", "Step", "Type", "Diagram", "Lane"]
COVERAGE_COLUMNS = ["Workflow", "Status", "Steps judged", "Steps with a requirement", "Steps with no requirement linked"]
POINT_COLUMNS = ["Pain point", "Title", "Workflow", "Linked at", "Diagram"]
LINK_COLUMNS = ["Workflow", "Status", "Steps judged", "Steps with no link"]
DEFAULT_COLUMNS = [
    "Workflow", "Status", "Default failure mode", "Handled by", "Activities relying on it", "Activities with a failure path",
    "Activities with neither",
]
RELYING_COLUMNS = ["Workflow", "Step", "Type", "Diagram"]

_WORKFLOW = ReportParamDefinition(
    "workflow", "string", label="Workflow", description="Only the workflow with this code (for example WFL-001) or title.",
)
_ARCHIVED = ReportParamDefinition(
    "include_archived", "boolean", default=False, label="Include archived", description="Whether archived workflows are covered.",
)
_TEXT_CLIP = 300


def _setup(db: Session, req: ReportContext, key: str, title: str, notes: list[str]) -> tuple[ReportResult, list[Held]]:
    """The empty result and the workflows a coverage report covers (none, with a note, when no reader is known)."""
    projects = req.eligible(db, WORKFLOW_SUBCOMPONENT_KEY)
    result = ReportResult(
        key=key, title=title, scope_label=req.scope_label, generated_at=datetime.now(UTC),
        notes=[req.scope_note, SCOPE_NOTE, *notes], sections=[], eligible_projects=len(projects),
    )
    user = reader(db, req)
    if user is None:
        result.notes.append(NO_READER_NOTE)
        return result, []
    return result, held_workflows(
        db, req, user, wanted=(req.params.get("workflow") or "").strip(),
        include_archived=bool(req.params.get("include_archived")),
    )


def _by_project(held: list[Held]) -> dict[uuid.UUID, list[Held]]:
    """The workflows grouped by project, in their order."""
    groups: dict[uuid.UUID, list[Held]] = {}
    for h in held:
        assert h.project is not None
        groups.setdefault(h.project.id, []).append(h)
    return groups


def _status(held: Held) -> str:
    return WORKFLOW_STATUS_LABEL.get(held.workflow.status, held.workflow.status)


def collect_steps_without_requirement(db: Session, req: ReportContext) -> ReportResult:
    """WF2 — each judged step with the Requirements linked to it, and the steps with none.

    Args:
        db: Database session.
        req: The request; `workflow` and `include_archived` narrow the workflows.

    Returns:
        The report; `data` is `{"steps": int, "without_requirement": int}`.
    """
    result, held = _setup(db, req, "wf2", "Steps with no requirement", [
        "A step has a requirement when a link to a Requirement exists, whether or not you may open it; only Requirements you "
        "may open are named. Events, gateways and notes are not judged.",
    ])
    user = reader(db, req)
    step_rows: list[list[str]] = []
    gap_rows: list[list[str]] = []
    workflow_rows: list[list[str]] = []
    if user is not None:
        for group in _by_project(held).values():
            project = group[0].project
            assert project is not None
            resolver = ArtefactResolver(db, project, user.id, include_related=True)
            parents = [(STEP_ARTEFACT_TYPE, s.id) for h in group for _, s in counted_steps(h)]
            found = linked_records(db, resolver, parents, "requirement")
            for h in group:
                judged = counted_steps(h)
                with_requirement = 0
                for diagram, step in judged:
                    key = (STEP_ARTEFACT_TYPE, step.id)
                    named = found.by_parent[key]
                    total = len(named) + found.hidden.get(key, 0) + found.unavailable.get(key, 0)
                    codes = ", ".join(record_text(req, resolver, s)[0] for s in named)
                    step_rows.append([
                        workflow_text(req, h), step_text(req, h, step), STEP_TYPE_LABEL.get(step.step_type, step.step_type),
                        diagram.name, str(total), codes,
                    ])
                    if total:
                        with_requirement += 1
                    else:
                        gap_rows.append(_gap_row(req, h, diagram, step))
                workflow_rows.append([
                    workflow_text(req, h), _status(h), str(len(judged)), str(with_requirement), str(len(judged) - with_requirement),
                ])
    result.sections = [
        ReportSection("steps", "Steps and their requirements", REQUIREMENT_COLUMNS, step_rows),
        ReportSection("no_requirement", "Steps with no requirement linked", GAP_COLUMNS, gap_rows, gap=True),
        ReportSection("workflows", "Workflows", COVERAGE_COLUMNS, workflow_rows),
    ]
    result.metrics = [
        ReportMetric("Steps judged", len(step_rows)), ReportMetric("Steps with no requirement linked", len(gap_rows), gap=True),
    ]
    result.data = {"steps": len(step_rows), "without_requirement": len(gap_rows)}
    return result


def _gap_row(req: ReportContext, held: Held, diagram: DiagramOut, step: StepOut) -> list[str]:
    """One row of a table of steps: workflow, step, type, diagram and lane."""
    return [
        workflow_text(req, held), step_text(req, held, step), STEP_TYPE_LABEL.get(step.step_type, step.step_type),
        diagram.name, step.lane_name or "",
    ]


def collect_pain_points_by_step(db: Session, req: ReportContext) -> ReportResult:
    """WF3 — the Pain Points linked to workflows and steps, with where each is linked.

    Args:
        db: Database session.
        req: The request; `workflow` and `include_archived` narrow the workflows.

    Returns:
        The report; `data` is `{"links": int, "pain_points": int, "steps": int}`.
    """
    result, held = _setup(db, req, "wf3", "Pain points by step", [
        "A row is a Pain Point you may open that is linked, by any link type, to a workflow or to one of its steps.",
    ])
    user = reader(db, req)
    rows: list[tuple[str, str, str, str, str]] = []
    pain_points: set[uuid.UUID] = set()
    steps_with: set[uuid.UUID] = set()
    if user is not None:
        for group in _by_project(held).values():
            project = group[0].project
            assert project is not None
            resolver = ArtefactResolver(db, project, user.id, include_related=True)
            parents = [(WORKFLOW_ARTEFACT_TYPE, h.workflow.id) for h in group] + [
                (STEP_ARTEFACT_TYPE, s.id) for h in group for d in h.diagrams for s in d.steps
            ]
            found = linked_records(db, resolver, parents, "pain_point")
            for h in group:
                name = workflow_text(req, h)
                for summary in found.by_parent[(WORKFLOW_ARTEFACT_TYPE, h.workflow.id)]:
                    code, title = record_text(req, resolver, summary)
                    pain_points.add(summary.id)
                    rows.append((code, title, name, WHOLE_WORKFLOW, ""))
                for diagram in h.diagrams:
                    for step in diagram.steps:
                        for summary in found.by_parent[(STEP_ARTEFACT_TYPE, step.id)]:
                            code, title = record_text(req, resolver, summary)
                            pain_points.add(summary.id)
                            steps_with.add(step.id)
                            rows.append((code, title, name, step_text(req, h, step), diagram.name))
    ordered = req.order_records(rows, code=lambda r: r[0], title=lambda r: r[1])
    result.sections = [ReportSection("pain_points", "Pain points by step", POINT_COLUMNS, [list(r) for r in ordered])]
    result.metrics = [
        ReportMetric("Pain points linked", len(pain_points)), ReportMetric("Steps with a pain point", len(steps_with)),
    ]
    result.data = {"links": len(rows), "pain_points": len(pain_points), "steps": len(steps_with)}
    return result


def collect_unlinked_steps(db: Session, req: ReportContext) -> ReportResult:
    """WF4 — the workflows and their judged steps that have no link of any kind.

    Args:
        db: Database session.
        req: The request; `workflow` and `include_archived` narrow the workflows.

    Returns:
        The report; `data` is `{"steps": int, "unlinked": int}`.
    """
    result, held = _setup(db, req, "wf4", "Workflows with unlinked steps", [
        "A step is unlinked when it has no link of any type to any record, whether or not you may open the record. Events, "
        "gateways and notes are not judged.",
    ])
    gap_rows: list[list[str]] = []
    workflow_rows: list[list[str]] = []
    judged_total = 0
    for group in _by_project(held).values():
        step_ids = [s.id for h in group for _, s in counted_steps(h)]
        links = link_rows_by_record(db, STEP_ARTEFACT_TYPE, step_ids) if step_ids else {}
        for h in group:
            judged = counted_steps(h)
            judged_total += len(judged)
            unlinked = [(d, s) for d, s in judged if not links.get(s.id)]
            gap_rows += [_gap_row(req, h, d, s) for d, s in unlinked]
            workflow_rows.append([workflow_text(req, h), _status(h), str(len(judged)), str(len(unlinked))])
    result.sections = [
        ReportSection("workflows", "Workflows", LINK_COLUMNS, workflow_rows),
        ReportSection("unlinked_steps", "Steps with no link", GAP_COLUMNS, gap_rows, gap=True),
    ]
    result.metrics = [
        ReportMetric("Steps judged", judged_total), ReportMetric("Steps with no link", len(gap_rows), gap=True),
    ]
    result.data = {"steps": judged_total, "unlinked": len(gap_rows)}
    return result


def collect_default_failure(db: Session, req: ReportContext) -> ReportResult:
    """WF5 — the workflows with a default failure mode and the activities that rely on it.

    Args:
        db: Database session.
        req: The request; `workflow` and `include_archived` narrow the workflows.

    Returns:
        The report; `data` is `{"workflows": int, "relying": int, "neither": int}`.
    """
    result, held = _setup(db, req, "wf5", "Workflows relying on the default failure mode", [
        "An activity relies on the default failure mode when it has no failure path of its own and its workflow states what "
        "happens to any failure not handled otherwise.",
    ])
    workflow_rows: list[list[str]] = []
    relying_rows: list[list[str]] = []
    neither = 0
    relying_total = 0
    for h in held:
        activities = [(d, s) for d in h.diagrams for s in d.steps if s.step_type in ACTIVITIES]
        failing = {f.source_step_id for d in h.diagrams for f in d.flows if f.flow_kind == FlowKind.FAILURE.value}
        own = [(d, s) for d, s in activities if s.id in failing]
        without = [(d, s) for d, s in activities if s.id not in failing]
        default = h.fields["default_failure_description"].strip()
        if not default:
            neither += len(without)
            if without:
                workflow_rows.append([workflow_text(req, h), _status(h), "", "", "0", str(len(own)), str(len(without))])
            continue
        handler = next((s for d in h.diagrams for s in d.steps if s.id == h.fields["default_failure_step_id"]), None)
        relying_total += len(without)
        relying_rows += [
            [workflow_text(req, h), step_text(req, h, s), STEP_TYPE_LABEL.get(s.step_type, s.step_type), d.name]
            for d, s in without
        ]
        workflow_rows.append([
            workflow_text(req, h), _status(h), default[:_TEXT_CLIP], step_text(req, h, handler) if handler else "",
            str(len(without)), str(len(own)), "0",
        ])
    result.sections = [
        ReportSection("workflows", "Workflows", DEFAULT_COLUMNS, workflow_rows),
        ReportSection("relying", "Activities relying on the default failure mode", RELYING_COLUMNS, relying_rows),
    ]
    result.metrics = [
        ReportMetric("Activities relying on the default", relying_total),
        ReportMetric("Activities with no failure handling", neither, gap=True),
    ]
    result.data = {"workflows": len(workflow_rows), "relying": relying_total, "neither": neither}
    return result


_BOTH = (WORKFLOW_ARTEFACT_TYPE, STEP_ARTEFACT_TYPE)

REPORT_DEFINITIONS: tuple[ReportDefinition, ...] = (
    CURRENT_VS_PROPOSED,
    ReportDefinition(
        "wf2", "steps-without-requirement", "Steps with no requirement",
        "Each activity or blueprint step with the Requirements linked to it, and the steps that have none.",
        collect_steps_without_requirement, subcomponent=WORKFLOW_SUBCOMPONENT_KEY, params=(_WORKFLOW, _ARCHIVED),
        parts=(
            ReportPartDefinition("steps", "Steps and their requirements"),
            ReportPartDefinition("no_requirement", "Steps with no requirement linked"),
            ReportPartDefinition("workflows", "Workflows"),
        ),
        record_types=(*_BOTH, "requirement"),
    ),
    ReportDefinition(
        "wf3", "pain-points-by-step", "Pain points by step",
        "The Pain Points linked to workflows and their steps, with where each is linked.",
        collect_pain_points_by_step, subcomponent=WORKFLOW_SUBCOMPONENT_KEY, params=(_WORKFLOW, _ARCHIVED),
        parts=(ReportPartDefinition("pain_points", "Pain points by step"),),
        record_types=(*_BOTH, "pain_point"),
    ),
    ReportDefinition(
        "wf4", "workflows-with-unlinked-steps", "Workflows with unlinked steps",
        "The workflows with the activities and blueprint steps that have no link to any record.",
        collect_unlinked_steps, subcomponent=WORKFLOW_SUBCOMPONENT_KEY, params=(_WORKFLOW, _ARCHIVED),
        parts=(ReportPartDefinition("workflows", "Workflows"), ReportPartDefinition("unlinked_steps", "Steps with no link")),
        record_types=_BOTH,
    ),
    ReportDefinition(
        "wf5", "workflows-relying-on-default-failure", "Workflows relying on the default failure mode",
        "The workflows that state a default failure mode and the activities that rely on it for want of a failure path.",
        collect_default_failure, subcomponent=WORKFLOW_SUBCOMPONENT_KEY, params=(_WORKFLOW, _ARCHIVED),
        parts=(ReportPartDefinition("workflows", "Workflows"), ReportPartDefinition("relying", "Activities relying on the default")),
        record_types=_BOTH,
    ),
)

# The project router to include; the reports have no organisation-wide variant.
REPORT_ROUTERS = build_report_routers(WORKFLOW_CAPTURE_MODULE_KEY, REPORT_DEFINITIONS)
