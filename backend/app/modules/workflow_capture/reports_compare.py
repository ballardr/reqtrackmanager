"""
Module: modules.workflow_capture.reports_compare

The report "Workflow comparison": two to four workflows, or versions of workflows, side by side, with the pain points linked
to any of them and where each records that it addresses them.

Responsibilities:
- `collect_comparison`: the readings' details, lanes, step outlines, failure paths, the pain-point matrix and a picture of
  each visible BPMN and Blueprint view.

Design decisions:
- **A reading is a workflow or one of its versions.** The `workflows` parameter lists them in the order they are shown, by
  code or title; `CODE@2` reads version 2 of that workflow (a kept copy, read-only). The first is the baseline the others
  are read against, with no meaning beyond the order.
- **The matrix states only what was recorded.** A cell is the code of the step the pain point is linked to by an *Addresses*
  link, "Whole workflow", or "No addressing link recorded"; nothing says a pain point is unaddressed or solved. A version
  reading names only the steps its copy holds.
- **Pain points are those linked, through any link type, to a compared workflow or one of its steps** that the reader may
  view (`report_traversal.linked_records`); one the reader may not view is neither named nor counted.
- **Pictures** are one per view a reading shows (`hidden_views` are skipped), drawn from its served content or its version;
  the `drawings` parameter turns them off.
- **Lane words** are those the *Lane labels* setting gives, or the `lane_labels` parameter overrides.
- At most four readings are compared; more are left out with a note, so a report stays readable.

Dependencies: `reports_support`, `related`, `drawings`; core `report_traversal`, `link_graph`, `principals`,
`markdown_text`.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.registry import ArtefactSummary, ReportDefinition, ReportParamDefinition, ReportPartDefinition
from app.modules.workflow_capture import drawings, related
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import (
    FLOW_KIND_LABEL,
    LANE_KIND_LABEL,
    LANE_LABEL_LABEL,
    STEP_TYPE_LABEL,
    VIEW_KIND_LABEL,
    WORKFLOW_STATUS_LABEL,
    FlowKind,
    ViewKind,
)
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import WorkflowVersion
from app.modules.workflow_capture.reports_support import (
    NO_READER_NOTE,
    SCOPE_NOTE,
    WHOLE_WORKFLOW,
    Held,
    held_workflows,
    hold_version,
    lane_words,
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

#: The most readings one comparison holds.
MAX_READINGS = 4
WORKFLOW_COLUMNS = ["Workflow", "Reading", "Status", "Owner", "Purpose", "Description"]
LANE_COLUMNS = ["Workflow", "Kind", "Lane", "Pool", "Area"]
STEP_COLUMNS = ["Workflow", "Step", "Type", "Parent step", "Lane", "Stage", "Description"]
FAILURE_COLUMNS = ["Workflow", "From", "To", "Description"]
NOT_RECORDED = "No addressing link recorded"
SERVED = "Served"
_TEXT_CLIP = 1000
_STEP_CLIP = 400
_DEFAULT_FAILURE_FROM = "Any failure not handled otherwise"
_READING = re.compile(r"^(?P<name>.*?)(?:@(?P<version>\d+))?$")


def _owner_text(db: Session, held: Held) -> str:
    """The name of the workflow's owner, or empty when it has none."""
    workflow = held.workflow
    if workflow.owner_type is None or workflow.owner_id is None:
        return ""
    found = principal_labels(db, [(workflow.owner_type, workflow.owner_id)])
    return found[(workflow.owner_type, workflow.owner_id)].label


def _readings(db: Session, req: ReportContext, user: User, wanted: str, notes: list[str]) -> list[Held]:
    """The readings named by `wanted` (codes or titles separated by commas, each optionally `@version number`), in the
    order given, each with the content it names. A reading that is not found, or that is repeated, is left out with a note."""
    readings: list[Held] = []
    seen: set[tuple[uuid.UUID, int | None]] = set()
    tokens = [t.strip() for t in wanted.split(",") if t.strip()]
    for token in tokens:
        parsed = _READING.match(token)
        name = (parsed.group("name") if parsed else token).strip()
        number = int(parsed.group("version")) if parsed and parsed.group("version") else None
        found = held_workflows(db, req, user, wanted=name, include_archived=True)
        if not found:
            notes.append(f'No workflow called "{name}" was found.')
            continue
        if len(found) > 1:
            notes.append(f'More than one workflow is called "{name}"; the first is read. Use its code to choose another.')
        held = found[0]
        if number is not None:
            version = db.scalar(select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == held.workflow.id, WorkflowVersion.version_no == number,
            ))
            if version is None:
                notes.append(f"{held.code(req, held.workflow.unique_code)} has no version {number}.")
                continue
            held = hold_version(db, held, version)
        key = (held.workflow.id, number)
        if key in seen:
            notes.append(f"{token} is named more than once; it is compared once.")
            continue
        seen.add(key)
        readings.append(held)
    if len(readings) > MAX_READINGS:
        notes.append(f"At most {MAX_READINGS} workflows are compared; the first {MAX_READINGS} are used.")
        readings = readings[:MAX_READINGS]
    return readings


def _label(req: ReportContext, held: Held) -> str:
    """How a reading is named in a column or table: the workflow, with its version when it is a kept copy."""
    base = workflow_text(req, held)
    return base if held.version is None else f"{base} (version {held.version.version_no})"


def _short(req: ReportContext, held: Held) -> str:
    """A reading's code, with `@version` when it is a kept copy, for a column heading."""
    code = held.code(req, held.workflow.unique_code)
    return code if held.version is None else f"{code}@{held.version.version_no}"


def _pain_points(
    db: Session, req: ReportContext, user: User, readings: list[Held],
) -> list[tuple[ArtefactSummary, str, str]]:
    """The pain points linked to any reading or its steps: `(record, code, title)` in the report's record order."""
    first = readings[0]
    assert first.project is not None
    resolver = ArtefactResolver(db, first.project, user.id, include_related=True)
    parents = list(dict.fromkeys(
        parent for held in readings
        for parent in [(WORKFLOW_ARTEFACT_TYPE, held.workflow.id), *((STEP_ARTEFACT_TYPE, s.id) for s in held.content.steps)]
    ))
    found = linked_records(db, resolver, parents, "pain_point")
    summaries: dict[uuid.UUID, ArtefactSummary] = {}
    for parent in parents:
        for summary in found.by_parent[parent]:
            summaries[summary.id] = summary
    named = {s.id: record_text(req, resolver, s) for s in summaries.values()}
    ordered = req.order_records(list(summaries.values()), code=lambda s: named[s.id][0], title=lambda s: named[s.id][1])
    return [(s, named[s.id][0], named[s.id][1]) for s in ordered]


def _addressed_cell(req: ReportContext, held: Held, addressed: dict, summary: ArtefactSummary) -> str:
    """Where a reading records that it addresses a pain point, or `NOT_RECORDED`. A version names only steps it holds."""
    step_ids = {s.id for s in held.content.steps}
    places = [
        a for a in addressed.get(("pain_point", summary.id), []) if a.kind == "workflow" or a.id in step_ids
    ]
    words = [WHOLE_WORKFLOW if a.kind == "workflow" else held.code(req, a.unique_code) for a in places]
    return ", ".join(dict.fromkeys(words)) or NOT_RECORDED


def _without_content(result: ReportResult) -> ReportResult:
    """`result` with each of the report's tables present and empty, so its declared tables exist when nothing is
    compared."""
    result.sections += [
        ReportSection("workflows", "Workflows", WORKFLOW_COLUMNS, []),
        ReportSection("lanes", "Lanes", LANE_COLUMNS, []),
        ReportSection("steps", "Steps", STEP_COLUMNS, []),
        ReportSection("failure_paths", "Failure paths", FAILURE_COLUMNS, []),
        ReportSection("pain_points", "Pain points and where each workflow records addressing them", ["Pain point", "Title"], []),
    ]
    return result


def collect_comparison(db: Session, req: ReportContext) -> ReportResult:
    """The workflows named by `workflows`, side by side, with the matrix of pain points.

    Args:
        db: Database session.
        req: The request; `workflows` names two to four readings (a code or title, `CODE@2` for version 2),
            `lane_labels` overrides the workflows' *Lane labels* setting, `drawings` set to false omits the pictures.

    Returns:
        The report; `data` is `{"workflows": int, "pain_points": int, "drawings": int}`.
    """
    projects = req.eligible(db, WORKFLOW_SUBCOMPONENT_KEY)
    wanted = (req.params.get("workflows") or "").strip()
    notes = [req.scope_note, SCOPE_NOTE]
    sections: list[ReportSection] = []
    result = ReportResult(
        key="wf1", title="Workflow comparison", scope_label=req.scope_label, generated_at=datetime.now(UTC),
        notes=notes, sections=sections, eligible_projects=len(projects),
    )
    result.data = {"workflows": 0, "pain_points": 0, "drawings": 0}
    user = reader(db, req)
    if user is None:
        notes.append(NO_READER_NOTE)
        return _without_content(result)
    if not wanted:
        notes.append("Set the workflows parameter to the codes or titles of two to four workflows to compare.")
        return _without_content(result)
    readings = _readings(db, req, user, wanted, notes)
    if len(readings) < 2:
        notes.append("Name at least two workflows, or versions of workflows, that can be found to compare them.")
        return _without_content(result)
    override = req.params.get("lane_labels")
    notes.append(
        "A pain point row shows each workflow's recorded Addresses link: a step code, the whole workflow or no link. It "
        "does not say whether the pain point is solved."
    )

    workflow_rows: list[list[str]] = []
    lane_rows: list[list[str]] = []
    step_rows: list[list[str]] = []
    failure_rows: list[list[str]] = []
    for held in readings:
        name = _label(req, held)
        fields = held.fields
        workflow_rows.append([
            name, SERVED if held.version is None else f"Version {held.version.version_no}",
            WORKFLOW_STATUS_LABEL.get(held.workflow.served_status, held.workflow.served_status), _owner_text(db, held),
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

    points = _pain_points(db, req, user, readings)
    addressed = {
        held.workflow.id: related.addressed_by(db, held.owner, held.workflow) for held in readings if held.project is not None
    }
    assert readings[0].project is not None
    ratings = rating_texts(db, readings[0].project, "pain_point", {s.id for s, _, _ in points})
    headings: list[str] = []
    for held in readings:
        heading = _short(req, held)
        headings.append(heading if heading not in headings else f"{heading} ({len(headings) + 1})")
    matrix_columns = ["Pain point", "Title", *(["Score"] if ratings else []), *headings]
    matrix_rows = [
        [
            code, title, *([ratings.get(s.id, "")] if ratings else []),
            *(_addressed_cell(req, held, addressed.get(held.workflow.id, {}), s) for held in readings),
        ]
        for s, code, title in points
    ]

    sections += [
        ReportSection("workflows", "Workflows", WORKFLOW_COLUMNS, workflow_rows),
        ReportSection("lanes", "Lanes", LANE_COLUMNS, lane_rows),
        ReportSection("steps", "Steps", STEP_COLUMNS, step_rows),
        ReportSection("failure_paths", "Failure paths", FAILURE_COLUMNS, failure_rows),
        ReportSection(
            "pain_points", "Pain points and where each workflow records addressing them", matrix_columns, matrix_rows,
        ),
    ]
    pictures = 0
    if req.params.get("drawings") is not False:
        for held in readings:
            for view in (ViewKind.BPMN, ViewKind.BLUEPRINT):
                if view.value in held.content.hidden_views:
                    continue
                try:
                    picture = drawings.picture_of(
                        db, user, held.owner, held.workflow, view, "approved", override,
                        held.version.id if held.version is not None else None,
                    )
                except RuleError:
                    continue
                pictures += 1
                sections.append(ReportSection(
                    f"drawing_{pictures}", f"{_label(req, held)}: {VIEW_KIND_LABEL[view.value]}", [], [], screen=False,
                    drawing=picture.svg,
                ))
    result.metrics = [
        ReportMetric("Workflows compared", len(readings)), ReportMetric("Steps", len(step_rows)),
        ReportMetric("Pain points linked to a compared workflow", len(matrix_rows)),
    ]
    result.data = {"workflows": len(readings), "pain_points": len(matrix_rows), "drawings": pictures}
    return result


DEFINITION = ReportDefinition(
    "wf1", "workflow-comparison", "Workflow comparison",
    "Two to four workflows, or versions of workflows, side by side: details, lanes, steps, failure paths, and a matrix of "
    "the pain points linked to any of them with where each workflow records addressing them.",
    collect_comparison, subcomponent=WORKFLOW_SUBCOMPONENT_KEY,
    params=(
        ReportParamDefinition(
            "workflows", "string", label="Workflows",
            description=(
                "The codes (for example WFL-001) or titles of two to four workflows, separated by commas, in the order to "
                "show them. WFL-001@2 reads version 2 of WFL-001."
            ),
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
        ReportPartDefinition("pain_points", "Pain points and workflows"),
    ),
    record_types=(WORKFLOW_ARTEFACT_TYPE, STEP_ARTEFACT_TYPE, "pain_point"),
)
