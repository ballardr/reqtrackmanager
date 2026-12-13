"""
Module: modules.workflow_capture.reports_compare

The report "Current vs proposed workflow": a current workflow and the proposals drawn up from it, side by side, with the
pain points linked to the current workflow and where each proposal records that it addresses them.

Responsibilities:
- `collect_current_vs_proposed`: the workflows' details, lanes, step outlines, failure paths, the pain-point matrix and a
  picture of each visible BPMN and Blueprint view.

Design decisions:
- **The matrix states only what was recorded.** A cell is the code of the proposal step the pain point is linked to by an
  *Addresses* link, "Whole workflow", or "No addressing link recorded"; nothing says a pain point is unaddressed or solved.
- **Proposals are those the reader may open** (`records.proposals_of`), so a proposal of a project the reader cannot open
  is not named. The `proposals` parameter narrows them by code or title; by default every proposal is included.
- **Pictures** are one per view a workflow shows (`hidden_views` are skipped), drawn from its served content; the
  `drawings` parameter turns them off.
- **Lane words** are those the *Lane labels* setting gives, or the `lane_labels` parameter overrides.
- The pain-point rows are the readable records linked to the current workflow or one of its steps through any link type
  (`report_traversal.linked_records`); a record the reader may not view is neither named nor counted in the matrix.

Dependencies: `reports_support`, `related`, `shapes`; core `report_traversal`, `link_graph`, `principals`,
`markdown_text`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.modules.registry import ArtefactSummary, ReportDefinition, ReportParamDefinition, ReportPartDefinition
from app.modules.workflow_capture import drawings, related, shapes
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import (
    FLOW_KIND_LABEL,
    LANE_KIND_LABEL,
    LANE_LABEL_LABEL,
    PERSPECTIVE_LABEL,
    STEP_TYPE_LABEL,
    VIEW_KIND_LABEL,
    WORKFLOW_STATUS_LABEL,
    FlowKind,
    ViewKind,
)
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.reports_support import (
    NO_READER_NOTE,
    SCOPE_NOTE,
    WHOLE_WORKFLOW,
    Held,
    held_workflows,
    hold_proposal,
    lane_words,
    matches,
    reader,
    record_text,
    step_text,
    workflow_text,
)
from app.services.link_graph import ArtefactResolver
from app.services.markdown_text import plain_text
from app.services.principals import principal_labels
from app.services.record_ratings import rating_texts
from app.services.report_framework import ReportContext, ReportMetric, ReportResult, ReportSection
from app.services.report_traversal import linked_records

WORKFLOW_COLUMNS = ["Workflow", "Perspective", "Status", "Owner", "Purpose", "Description"]
LANE_COLUMNS = ["Workflow", "Kind", "Lane", "Pool", "Area"]
STEP_COLUMNS = ["Workflow", "Step", "Type", "Parent step", "Lane", "Stage", "Description"]
FAILURE_COLUMNS = ["Workflow", "From", "To", "Description"]
NOT_RECORDED = "No addressing link recorded"
_TEXT_CLIP = 1000
_STEP_CLIP = 400
_DEFAULT_FAILURE_FROM = "Any failure not handled otherwise"


def _owner_text(db: Session, held: Held) -> str:
    """The name of the workflow's owner, or empty when it has none."""
    workflow = held.workflow
    if workflow.owner_type is None or workflow.owner_id is None:
        return ""
    found = principal_labels(db, [(workflow.owner_type, workflow.owner_id)])
    return found[(workflow.owner_type, workflow.owner_id)].label


def _proposals(db: Session, req: ReportContext, user, current: Held, wanted: str) -> list[Held]:
    """The proposals drawn up from `current` that the reader may open, narrowed by `wanted` (codes or titles, separated by
    commas) when given, in the report's record order."""
    names = [n.strip() for n in wanted.split(",") if n.strip()]
    found: list[Workflow] = []
    for proposal in shapes.proposals_of(db, user, current.workflow):
        row = db.get(Workflow, proposal.id)
        if row is not None and (not names or any(matches(n, row.unique_code, row.title) for n in names)):
            found.append(row)
    ordered = req.order_records(found, code=lambda w: w.unique_code, title=lambda w: w.title)
    return [hold_proposal(db, user, w) for w in ordered]


def _pain_points(
    db: Session, req: ReportContext, user, current: Held,
) -> list[tuple[ArtefactSummary, str, str, list[str]]]:
    """The pain points linked to the current workflow or its steps: `(record, code, title, where)` with `where` the steps or
    the whole workflow the links are on."""
    assert current.project is not None
    resolver = ArtefactResolver(db, current.project, user.id, include_related=True)
    steps = current.content.steps
    whole = (WORKFLOW_ARTEFACT_TYPE, current.workflow.id)
    parents = [whole, *((STEP_ARTEFACT_TYPE, s.id) for s in steps)]
    found = linked_records(db, resolver, parents, "pain_point")
    where: dict[uuid.UUID, list[str]] = {}
    summaries: dict[uuid.UUID, ArtefactSummary] = {}
    for parent in parents:
        for summary in found.by_parent[parent]:
            summaries[summary.id] = summary
            at = WHOLE_WORKFLOW if parent == whole else step_text(req, current, next(s for s in steps if s.id == parent[1]))
            where.setdefault(summary.id, []).append(at)
    named = {s.id: record_text(req, resolver, s) for s in summaries.values()}
    ordered = req.order_records(list(summaries.values()), code=lambda s: named[s.id][0], title=lambda s: named[s.id][1])
    return [(s, named[s.id][0], named[s.id][1], where[s.id]) for s in ordered]


def _addressed_cell(req: ReportContext, proposal: Held, addressed: dict, summary: ArtefactSummary) -> str:
    """Where a proposal records that it addresses a pain point, or `NOT_RECORDED`."""
    places = addressed.get(("pain_point", summary.id), [])
    words = [WHOLE_WORKFLOW if a.kind == "workflow" else proposal.code(req, a.unique_code) for a in places]
    return ", ".join(dict.fromkeys(words)) or NOT_RECORDED


def _without_content(result: ReportResult) -> ReportResult:
    """`result` with each of the report's tables present and empty, so its declared tables exist when no workflow is
    compared."""
    result.sections += [
        ReportSection("workflows", "Workflows", WORKFLOW_COLUMNS, []),
        ReportSection("lanes", "Lanes", LANE_COLUMNS, []),
        ReportSection("steps", "Steps", STEP_COLUMNS, []),
        ReportSection("failure_paths", "Failure paths", FAILURE_COLUMNS, []),
        ReportSection(
            "pain_points", "Pain points and the proposals that record addressing them",
            ["Pain point", "Title", "Linked to the current workflow at"], [],
        ),
    ]
    return result


def collect_current_vs_proposed(db: Session, req: ReportContext) -> ReportResult:
    """The current workflow named by `workflow`, the proposals drawn up from it and the matrix of pain points.

    Args:
        db: Database session.
        req: The request; `workflow` (a code or a title) names the current workflow, `proposals` narrows the proposals,
            `lane_labels` overrides the workflows' *Lane labels* setting, `drawings` set to false omits the pictures.

    Returns:
        The report; `data` is `{"proposals": int, "pain_points": int, "drawings": int}`.
    """
    projects = req.eligible(db, WORKFLOW_SUBCOMPONENT_KEY)
    wanted = (req.params.get("workflow") or "").strip()
    notes = [req.scope_note, SCOPE_NOTE]
    sections: list[ReportSection] = []
    result = ReportResult(
        key="wf1", title="Current vs proposed workflow", scope_label=req.scope_label, generated_at=datetime.now(UTC),
        notes=notes, sections=sections, eligible_projects=len(projects),
    )
    result.data = {"proposals": 0, "pain_points": 0, "drawings": 0}
    user = reader(db, req)
    if user is None:
        notes.append(NO_READER_NOTE)
        return _without_content(result)
    if not wanted:
        notes.append("Set the workflow parameter to the code or title of the current workflow to compare.")
        return _without_content(result)
    found = held_workflows(db, req, user, wanted=wanted, include_archived=True)
    if not found:
        notes.append(f'No workflow called "{wanted}" was found.')
        return _without_content(result)
    if len(found) > 1:
        notes.append(f'More than one workflow is called "{wanted}"; the first is reported. Use its code to choose another.')
    current = found[0]
    proposals = _proposals(db, req, user, current, (req.params.get("proposals") or ""))
    shown = [current, *proposals]
    override = req.params.get("lane_labels")
    notes.append(
        "A pain point row shows the places a link was recorded. A proposal cell states where it records an Addresses link, "
        "and nothing more: it does not say whether the pain point is solved."
    )

    workflow_rows: list[list[str]] = []
    lane_rows: list[list[str]] = []
    step_rows: list[list[str]] = []
    failure_rows: list[list[str]] = []
    for held in shown:
        name = workflow_text(req, held)
        fields = held.fields
        workflow_rows.append([
            name, PERSPECTIVE_LABEL.get(fields["perspective"], fields["perspective"]),
            WORKFLOW_STATUS_LABEL.get(held.workflow.status, held.workflow.status), _owner_text(db, held),
            plain_text(fields["purpose"], limit=_TEXT_CLIP), plain_text(fields["description"], limit=_TEXT_CLIP),
        ])
        words = lane_words(db, user, held, override)
        content = held.content
        by_id = {s.id: s for s in content.steps}
        lanes = {lane.id: lane for lane in content.lanes}
        areas = {a.id: a.name for a in content.areas}
        stages = {stage.id: stage.name for stage in content.stages}
        for lane in content.lanes:
            pool = lanes.get(lane.pool_id) if lane.pool_id else None
            lane_rows.append([
                name, LANE_KIND_LABEL.get(lane.kind, lane.kind), words.get(lane.id, lane.name),
                words.get(pool.id, pool.name) if pool else "", areas.get(lane.area_id, "") if lane.area_id else "",
            ])
        for step in content.steps:
            parent = by_id.get(step.parent_step_id) if step.parent_step_id else None
            lane_id = step.effective_lane_id
            step_rows.append([
                name, step_text(req, held, step), STEP_TYPE_LABEL.get(step.step_type, step.step_type),
                step_text(req, held, parent) if parent else "",
                words.get(lane_id, step.lane_name or "") if lane_id else "",
                stages.get(step.effective_stage_id, "") if step.effective_stage_id else "",
                plain_text(step.description, limit=_STEP_CLIP),
            ])
        for flow in content.flows:
            if flow.flow_kind != FlowKind.FAILURE.value:
                continue
            source, target = by_id.get(flow.source_step_id), by_id.get(flow.target_step_id)
            failure_rows.append([
                name, step_text(req, held, source) if source else "", step_text(req, held, target) if target else "",
                flow.label or FLOW_KIND_LABEL[flow.flow_kind],
            ])
        default = fields["default_failure_description"].strip()
        if default:
            handler = by_id.get(fields["default_failure_step_id"]) if fields["default_failure_step_id"] else None
            failure_rows.append([
                name, _DEFAULT_FAILURE_FROM, step_text(req, held, handler) if handler else "",
                plain_text(default, limit=_STEP_CLIP),
            ])

    points = _pain_points(db, req, user, current)
    addressed = [related.addressed_by(db, p.owner, p.workflow) for p in proposals]
    assert current.project is not None
    ratings = rating_texts(db, current.project, "pain_point", {s.id for s, _, _, _ in points})
    matrix_columns = [
        "Pain point", "Title", *(["Score"] if ratings else []), "Linked to the current workflow at",
        *(p.code(req, p.workflow.unique_code) for p in proposals),
    ]
    matrix_rows = [
        [
            code, title, *([ratings.get(s.id, "")] if ratings else []), ", ".join(at),
            *(_addressed_cell(req, p, a, s) for p, a in zip(proposals, addressed, strict=True)),
        ]
        for s, code, title, at in points
    ]

    sections += [
        ReportSection("workflows", "Workflows", WORKFLOW_COLUMNS, workflow_rows),
        ReportSection("lanes", "Lanes", LANE_COLUMNS, lane_rows),
        ReportSection("steps", "Steps", STEP_COLUMNS, step_rows),
        ReportSection("failure_paths", "Failure paths", FAILURE_COLUMNS, failure_rows),
        ReportSection("pain_points", "Pain points and the proposals that record addressing them", matrix_columns, matrix_rows),
    ]
    pictures = 0
    if req.params.get("drawings") is not False:
        for held in shown:
            for view in (ViewKind.BPMN, ViewKind.BLUEPRINT):
                if view.value in held.content.hidden_views:
                    continue
                try:
                    picture = drawings.picture_of(db, user, held.owner, held.workflow, view, "approved", override)
                except RuleError:
                    continue
                pictures += 1
                sections.append(ReportSection(
                    f"drawing_{pictures}", f"{workflow_text(req, held)}: {VIEW_KIND_LABEL[view.value]}", [], [], screen=False,
                    drawing=picture.svg,
                ))
    result.metrics = [
        ReportMetric("Proposals", len(proposals)), ReportMetric("Steps", len(step_rows)),
        ReportMetric("Pain points linked to the current workflow", len(matrix_rows)),
    ]
    result.data = {"proposals": len(proposals), "pain_points": len(matrix_rows), "drawings": pictures}
    return result


DEFINITION = ReportDefinition(
    "wf1", "current-vs-proposed-workflow", "Current vs proposed workflow",
    "A current workflow and the proposals drawn up from it side by side: details, lanes, steps, failure paths, "
    "and a matrix of the pain points linked to the current workflow with where each proposal records addressing them.",
    collect_current_vs_proposed, subcomponent=WORKFLOW_SUBCOMPONENT_KEY,
    params=(
        ReportParamDefinition(
            "workflow", "string", label="Current workflow", description="The code (for example WFL-001) or title of the workflow to compare.",
        ),
        ReportParamDefinition(
            "proposals", "string", label="Proposals",
            description="Codes or titles of the proposals to include, separated by commas; by default every proposal drawn up from it.",
        ),
        ReportParamDefinition(
            "lane_labels", "string", label="Lane labels", choices=tuple(LANE_LABEL_LABEL), choice_labels=LANE_LABEL_LABEL,
            description="What lanes are called: the lane name, the name and its actor, or the actor. By default each workflow's own setting.",
        ),
        ReportParamDefinition(
            "drawings", "boolean", default=True, label="Pictures",
            description="Whether to draw the BPMN and Service blueprint views each workflow shows.",
        ),
    ),
    parts=(
        ReportPartDefinition("workflows", "Workflows"), ReportPartDefinition("lanes", "Lanes"),
        ReportPartDefinition("steps", "Steps"), ReportPartDefinition("failure_paths", "Failure paths"),
        ReportPartDefinition("pain_points", "Pain points and proposals"),
    ),
    record_types=(WORKFLOW_ARTEFACT_TYPE, STEP_ARTEFACT_TYPE, "pain_point"),
)
