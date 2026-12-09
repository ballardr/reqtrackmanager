"""
Module: modules.workflow_capture.export

Contributes workflows to the project and organisation bundles through `ModuleProjectBundleHooks` and
`ModuleOrgBundleHooks`.

Responsibilities:
- Export each workflow with its owner, default failure mode, diagrams, lanes, stages, steps, flows, versions,
  attachments, tags, places, external references and comments; the project bundle also carries the links among these records and requirements.
- Carry the module's settings: a project's own choices, and the organisation's values and locks.
- Import them with new codes, and give a template's copy fresh drafts without comments or versions.

Design decisions:
- Deleted steps travel only inside versions.
- Every imported workflow arrives as a draft with no version served, whatever its state in the file: it is submitted or
  activated where it arrives, through that place's flow check and approval gate. Its versions travel as history; where
  the organisation does not keep imported approval state they no longer record an activation.
- Cross-references travel as bundle-local refs; codes are information only. A "derived from" source outside the bundle is
  re-resolved to the organisation's workflow of the same title when exactly one exists, and otherwise left empty with a
  warning. A source in another project travels with no title or code: the person exporting may not be able to open it.
- A bundle is untrusted input: names are truncated to their column, an unknown enum value takes the default, and a lane,
  step or flow end that does not resolve is dropped. Long text is checked by the Markdown write hook. A BPMN document is
  parsed as untrusted and made to agree with the steps and flows that arrive with it.
- A call travels by the called diagram's ref, or by title and name for an organisation's diagram. Calls to another
  project's diagrams do not travel.
- A lane's actor travels as a reference to the record and is set once every module has run (`when_restored`), then the
  actor links are made to agree. One whose record did not arrive is left out with a warning.
- That a workflow was published from another is written for information only. An import never sets it, because
  publishing again writes into the organisation workflow so related: only a publish where the records are makes that.
- Organisation workflows travel in `export_files` and `import_records`, because their records carry attachments.

Dependencies: this module's models, `actors`, `bpmn_write`, `calls`, `export_versions`, `records` and `settings`; core
`services.bundle_common`, `bundle_links`, `bundle_comments`, `tags`, `placements`, `external_references`, `principals`, `sequences`, `template_reset`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture import actors, records, settings
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.bpmn_write import Carried, CarriedFlow, CarriedLane, CarriedStep, carried_drawing
from app.modules.workflow_capture.bpmn_xml import TAG_BY_TYPE
from app.modules.workflow_capture.calls import drop_invalid
from app.modules.workflow_capture.constants import (
    ACTOR_TYPES,
    NAME_MAX,
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    TEXT_MAX,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
)
from app.modules.workflow_capture.enums import (
    BlueprintArea,
    DiagramKind,
    FlowKind,
    LaneKind,
    LaneLabel,
    Perspective,
    StepType,
    WorkflowStatus,
)
from app.modules.workflow_capture.export_versions import (
    ImportedRecords,
    bundle_instant,
    export_calls,
    export_versions,
    import_versions,
    reset_versions,
    set_version_actors,
)
from app.modules.workflow_capture.export_versions import bundle_document as _document
from app.modules.workflow_capture.export_versions import bundle_element_id as _element_id
from app.modules.workflow_capture.export_versions import bundle_name as _name
from app.modules.workflow_capture.export_versions import bundle_position as _position
from app.modules.workflow_capture.export_versions import bundle_publish_key as _publish_key
from app.modules.workflow_capture.export_versions import bundle_value as _value
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFile,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.services.bundle_comments import export_comments, import_comments, strip_comments
from app.services.bundle_common import (
    BundleImportWarnings,
    UserResolver,
    export_file_links,
    import_file_links,
    prime_file_links,
)
from app.services.bundle_links import export_artefact_links, import_artefact_links
from app.services.bundle_record_links import ReferenceLookup, link_key, reference_to, restored_record, when_restored
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.sequences import generate_unique_code
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts, keeping_history, keeps_history

PROJECT_KEY = "workflows"
LINKS_KEY = "workflow_links"
ORG_KEY = "org_workflows"
SETTINGS_KEY = "workflow_settings"
ORG_SETTINGS_KEY = "org_workflow_settings"
_Child = TypeVar("_Child", WorkflowDiagram, WorkflowLane, WorkflowStage, WorkflowStep, WorkflowFlow)


def _stamp(value: datetime | None) -> str | None:
    """ISO 8601 text for an instant, or `None`."""
    return value.isoformat() if value else None


def _grouped(rows: Sequence[_Child], key: str) -> dict[uuid.UUID, list[_Child]]:
    """Rows grouped by one of their id attributes, order kept."""
    out: dict[uuid.UUID, list[_Child]] = {}
    for row in rows:
        out.setdefault(getattr(row, key), []).append(row)
    return out


def _actor_entries(
    db: Session, workflows: Sequence[Workflow], lanes: Sequence[WorkflowLane],
) -> dict[tuple[str | None, str], dict[str, Any]]:
    """`{(actor type, actor id): bundle reference}` for every actor the lanes and the kept versions name."""
    refs = {(lane.actor_type, lane.actor_id) for lane in lanes if lane.actor_type and lane.actor_id}
    # query-order-ok: fills a set
    for content in db.scalars(
        select(WorkflowVersion.content).where(WorkflowVersion.workflow_id.in_([w.id for w in workflows]))
    ):
        refs |= {
            (lane["actor_type"], uuid.UUID(lane["actor_id"]))
            for diagram in content["diagrams"] for lane in diagram["lanes"] if lane.get("actor_id")
        }
    if not refs:
        return {}
    project_id = workflows[0].project_id
    project = None if project_id is None else db.get(Project, project_id)
    organization = refs if project is None else actors.organization_owned(db, RecordOwner.of_project(project), refs)
    return {
        (artefact_type, str(record_id)): reference_to(
            artefact_type, record_id, organization=(artefact_type, record_id) in organization,
        )
        for artefact_type, record_id in refs
    }


def _export_workflows(
    db: Session, workflows: Sequence[Workflow], assets: dict[uuid.UUID, FileAsset], *, project_owned: bool,
) -> tuple[list[dict[str, Any]], dict[uuid.UUID, str], dict[uuid.UUID, str]]:
    """The bundle entries of the workflows, in a fixed number of statements.

    Returns:
        `(entries, {workflow id: ref}, {step id: ref})`.
    """
    ids = [w.id for w in workflows]
    refs = {w.id: w.unique_code for w in workflows}
    if not ids:
        return [], {}, {}
    diagrams = list(db.scalars(
        select(WorkflowDiagram).options(undefer(WorkflowDiagram.diagram_xml))
        .where(WorkflowDiagram.workflow_id.in_(ids))
        .order_by(WorkflowDiagram.position, WorkflowDiagram.created_at, WorkflowDiagram.id)
    ))
    diagram_ids = [d.id for d in diagrams]
    lanes = list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.diagram_id.in_(diagram_ids))
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ))
    stages = list(db.scalars(
        select(WorkflowStage).where(WorkflowStage.diagram_id.in_(diagram_ids))
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    ))
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.diagram_id.in_(diagram_ids), WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.diagram_id.in_(diagram_ids))
        .order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ))
    step_refs = {s.id: s.unique_code for s in steps}
    step_ids = list(step_refs)
    lane_refs = {lane.id: f"lane{n}" for n, lane in enumerate(lanes, start=1)}
    stage_refs = {stage.id: f"stage{n}" for n, stage in enumerate(stages, start=1)}

    for artefact_type, record_ids in ((WORKFLOW_ARTEFACT_TYPE, ids), (STEP_ARTEFACT_TYPE, step_ids)):
        prime_record_tag_names(db, artefact_type, record_ids)
        prime_record_references(db, artefact_type, record_ids)
        if project_owned:
            prime_record_placements(db, artefact_type, record_ids)
    prime_file_links(db, WorkflowFile, "workflow_id", ids)
    comments = export_comments(db, WORKFLOW_ARTEFACT_TYPE, ids, lambda kind, key: None)
    step_comments = export_comments(db, STEP_ARTEFACT_TYPE, step_ids, lambda kind, key: None)
    creators = {w.creator_id for w in workflows} | {s.creator_id for s in steps}
    emails = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(creators)))}
    source_ids = {w.derived_from_workflow_id for w in workflows if w.derived_from_workflow_id} - set(refs)
    # Only an organisation workflow is named: every member may read it. Another project's is marked, not described.
    outside = {
        w.id: {"title": w.title, "code": w.unique_code} if w.organization_id is not None else {"outside_project": True}
        for w in db.scalars(select(Workflow).where(Workflow.id.in_(source_ids)))
    } if source_ids else {}

    def source(workflow: Workflow) -> dict[str, Any] | None:
        source_id = workflow.derived_from_workflow_id
        if source_id is None:
            return None
        return {"ref": refs[source_id]} if source_id in refs else outside.get(source_id)

    def common(record: Workflow | WorkflowStep, artefact_type: str) -> dict[str, Any]:
        return {
            "created_by_email": emails.get(record.creator_id), "created_at": _stamp(record.created_at),
            "link_key": link_key(artefact_type, record.id),
            "tags": record_tag_names(db, artefact_type, record.id),
            "placements": record_placements(db, artefact_type, record.id) if project_owned else [],
            "external_references": record_references(db, artefact_type, record.id),
        }

    lanes_by = _grouped(lanes, "diagram_id")
    stages_by = _grouped(stages, "diagram_id")
    steps_by = _grouped(steps, "diagram_id")
    flows_by = _grouped(flows, "diagram_id")
    diagrams_by = _grouped(diagrams, "workflow_id")

    calls_of = export_calls(db, [s.called_diagram_id for s in steps if s.called_diagram_id], set(diagram_ids))

    def step_entry(step: WorkflowStep) -> dict[str, Any]:
        return {
            "ref": step.unique_code, "name": step.name, "description": step.description, "step_type": step.step_type,
            "position": step.position, "lane_ref": lane_refs.get(step.lane_id) if step.lane_id else None,
            "stage_ref": stage_refs.get(step.stage_id) if step.stage_id else None,
            "element_id": step.diagram_element_id, "publish_key": str(step.publish_key),
            "call": calls_of.get(str(step.called_diagram_id)) if step.called_diagram_id else None,
            **common(step, STEP_ARTEFACT_TYPE), **step_comments.get(step.id, {}),
        }

    named = _actor_entries(db, workflows, lanes)

    def diagram_entry(diagram: WorkflowDiagram) -> dict[str, Any]:
        return {
            "ref": str(diagram.id), "name": diagram.name, "kind": diagram.kind, "position": diagram.position,
            "is_primary": diagram.is_primary, "diagram_xml": diagram.diagram_xml, "publish_key": str(diagram.publish_key),
            "lanes": [
                {
                    "ref": lane_refs[lane.id], "name": lane.name, "kind": lane.kind, "area": lane.area,
                    "position": lane.position, "element_id": lane.diagram_element_id,
                    "publish_key": str(lane.publish_key), "actor": named.get((lane.actor_type, str(lane.actor_id))),
                }
                for lane in lanes_by.get(diagram.id, [])
            ],
            "stages": [
                {
                    "ref": stage_refs[stage.id], "name": stage.name, "position": stage.position,
                    "publish_key": str(stage.publish_key),
                }
                for stage in stages_by.get(diagram.id, [])
            ],
            "steps": [step_entry(step) for step in steps_by.get(diagram.id, [])],
            "flows": [
                {
                    "source": step_refs[f.source_step_id], "target": step_refs[f.target_step_id], "flow_kind": f.flow_kind,
                    "label": f.label, "element_id": f.diagram_element_id,
                }
                for f in flows_by.get(diagram.id, [])
                if f.source_step_id in step_refs and f.target_step_id in step_refs
            ],
        }

    history = export_versions(
        db, workflows, refs=refs, step_refs=step_refs, lane_refs=lane_refs, stage_refs=stage_refs,
        diagram_ids=diagram_ids, actor_entries=named,
    )
    entries = [
        {
            "ref": w.unique_code, "title": w.title, "purpose": w.purpose, "description": w.description,
            "default_failure_description": w.default_failure_description,
            "default_failure_step": step_refs.get(w.default_failure_step_id) if w.default_failure_step_id else None,
            "perspective": w.perspective, "adopted_at": _stamp(w.adopted_at), "lane_label": w.lane_label,
            "status": w.status, "is_archived": w.status == WorkflowStatus.ARCHIVED.value,
            "derived_from": source(w), "owner": principal_to_bundle(db, w.owner_type, w.owner_id),
            "published_from_workflow_id": str(w.published_from_workflow_id) if w.published_from_workflow_id else None,
            **common(w, WORKFLOW_ARTEFACT_TYPE), **comments.get(w.id, {}),
            "attachments": export_file_links(db, WorkflowFile, "workflow_id", w.id, assets),
            "diagrams": [diagram_entry(d) for d in diagrams_by.get(w.id, [])], **history[w.id],
        }
        for w in workflows
    ]
    return entries, refs, step_refs


class _Importer:
    """One import of workflow entries into one owner."""

    def __init__(
        self, db: Session, owner: RecordOwner, users: UserResolver, warnings: BundleImportWarnings,
        file_bytes_by_ref: dict[str, bytes], current_user: User,
    ) -> None:
        self.db = db
        self.owner = owner
        self.users = users
        self.warnings = warnings
        self.files = file_bytes_by_ref
        self.current_user = current_user
        self.records = ImportedRecords()
        self.workflow_ids = self.records.workflows
        self.step_ids: dict[str, uuid.UUID] = {}
        self.imported: list[tuple[Workflow, dict[str, Any]]] = []
        #: How many entries were beyond draft in the file.
        self.returned = 0
        #: `(new step, its diagram's kind, the call entry of its bundle entry)`.
        self.calls_wanted: list[tuple[WorkflowStep, str, Any]] = []
        #: `(new lane, the actor reference of its bundle entry)`.
        self.actors_wanted: list[tuple[WorkflowLane, dict[str, Any]]] = []

    def _creator(self, entry: dict[str, Any], context: str) -> uuid.UUID:
        found = self.users.resolve(entry.get("created_by_email"), required=True, context=f"{context} creator")
        assert found is not None
        return found

    def _extras(self, artefact_type: str, record_id: uuid.UUID, entry: dict[str, Any], actor_id: uuid.UUID, context: str) -> None:
        """Tags, places, external references and comments of one new record."""
        owner = self.owner
        restore_record_tags(
            self.db, organization_id=owner.organization_id, record_project_id=owner.project_id, actor_id=actor_id,
            artefact_type=artefact_type, artefact_id=record_id, names=entry.get("tags"),
        )
        restored_record(artefact_type, entry, record_id)
        if owner.project is not None:
            restore_record_placements(
                self.db, project_id=owner.project.id, actor_id=actor_id, artefact_type=artefact_type,
                artefact_id=record_id, entries=entry.get("placements"),
            )
        restore_record_references(
            self.db, organization_id=owner.organization_id, record_project_id=owner.project_id, actor_id=actor_id,
            artefact_type=artefact_type, artefact_id=record_id, entries=entry.get("external_references"),
        )
        import_comments(
            self.db, project=owner.project, organization=owner.organization, artefact_type=artefact_type,
            record_id=record_id, entry=entry, users=self.users, warnings=self.warnings, context=context,
            resolve_anchor=lambda kind, code: None,
        )

    def workflow(self, entry: dict[str, Any]) -> None:
        """Creates one workflow with everything its entry holds."""
        context = f"Workflow {entry.get('ref')}"
        owner = self.owner
        creator_id = self._creator(entry, context)
        workflow = Workflow(
            **owner.columns,
            unique_code=generate_unique_code(self.db, owner.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
            title=_name(entry.get("title"), "Imported workflow"), purpose=str(entry.get("purpose") or ""),
            description=str(entry.get("description") or ""),
            default_failure_description=str(entry.get("default_failure_description") or "")[:TEXT_MAX],
            perspective=_value(Perspective, entry.get("perspective"), Perspective.CURRENT.value),
            adopted_at=bundle_instant(entry.get("adopted_at")),
            lane_label=_value(LaneLabel, entry.get("lane_label"), LaneLabel.NAME.value),
            status=WorkflowStatus.DRAFT.value, creator_id=creator_id,
            **principal_columns_from_bundle(
                self.db, entry, "owner", organization_id=owner.organization_id, project_id=owner.project_id,
                users=self.users, warnings=self.warnings, context=f"{context} owner", required=False,
            ),
        )
        self.db.add(workflow)
        self.db.flush()
        self.workflow_ids[str(entry.get("ref"))] = workflow.id
        self.imported.append((workflow, entry))
        stated = _value(WorkflowStatus, entry.get("status"), WorkflowStatus.DRAFT.value)
        self.returned += stated != WorkflowStatus.DRAFT.value
        import_file_links(
            self.db, organization_id=owner.organization_id, file_model=WorkflowFile, fk="workflow_id",
            record_id=workflow.id, entries=entry.get("attachments") or [], file_bytes_by_ref=self.files,
            current_user=self.current_user, users=self.users, context=context,
            is_org_resource=owner.project is None,
        )
        self._extras(WORKFLOW_ARTEFACT_TYPE, workflow.id, entry, creator_id, context)
        names: set[str] = set()
        primary_taken = False
        for number, diagram_entry in enumerate(entry.get("diagrams") or [], start=1):
            name = _name(diagram_entry.get("name"), f"Diagram {number}")
            if name.casefold() in names:
                name = f"{name[:NAME_MAX - 8]} ({number})"
            names.add(name.casefold())
            is_primary = bool(diagram_entry.get("is_primary")) and not primary_taken
            primary_taken = primary_taken or is_primary
            self._diagram(workflow, diagram_entry, name, is_primary, context)
        self._handler(workflow, entry, context)

    def _handler(self, workflow: Workflow, entry: dict[str, Any], context: str) -> None:
        """Sets the step that handles failures, when it is a step of this workflow able to."""
        ref = entry.get("default_failure_step")
        if not ref:
            return
        own = {str(s.get("ref")) for d in entry.get("diagrams") or [] for s in d.get("steps") or []}
        step_id = self.step_ids.get(str(ref)) if str(ref) in own else None
        step = None if step_id is None else self.db.get(WorkflowStep, step_id)
        usable = step is not None and records.can_handle_failure(step.step_type)
        if not usable or not workflow.default_failure_description.strip():
            self.warnings.add(f"{context}: the step that handles failures could not be set, so none is recorded.")
            return
        workflow.default_failure_step_id = step_id
        self.db.flush()

    def _diagram(
        self, workflow: Workflow, entry: dict[str, Any], name: str, is_primary: bool, context: str,
    ) -> None:
        """Creates one diagram with its lanes, steps, flows and, for a BPMN diagram, its drawing."""
        diagram = WorkflowDiagram(
            workflow_id=workflow.id, name=name, kind=_value(DiagramKind, entry.get("kind"), DiagramKind.WRITTEN.value),
            position=_position(entry.get("position")), is_primary=is_primary, **_publish_key(entry),
        )
        self.db.add(diagram)
        self.db.flush()
        self.records.diagrams[str(entry.get("ref"))] = diagram.id
        drawn = diagram.kind == DiagramKind.BPMN.value
        lane_entries = list(entry.get("lanes") or [])
        lane_numbers = {str(found.get("ref")): number for number, found in enumerate(lane_entries)}
        lanes = {} if drawn else self._lanes(diagram, entry)
        stages = self._stages(diagram, entry)
        own_steps: dict[str, int] = {}
        steps: list[WorkflowStep] = []
        carried_steps: list[CarriedStep] = []
        for step_entry in entry.get("steps") or []:
            step_context = f"Step {step_entry.get('ref')}"
            creator_id = self._creator(step_entry, step_context)
            step_type = _value(StepType, step_entry.get("step_type"), StepType.TASK.value)
            step = WorkflowStep(
                diagram_id=diagram.id, **self.owner.columns,
                unique_code=generate_unique_code(self.db, self.owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
                name=_name(step_entry.get("name"), "Step"), description=str(step_entry.get("description") or ""),
                step_type=step_type if not drawn or step_type in TAG_BY_TYPE else StepType.TASK.value,
                position=_position(step_entry.get("position")), lane_id=lanes.get(str(step_entry.get("lane_ref"))),
                stage_id=stages.get(str(step_entry.get("stage_ref"))), creator_id=creator_id, **_publish_key(step_entry),
            )
            self.db.add(step)
            self.db.flush()
            own_steps[str(step_entry.get("ref"))] = len(steps)
            steps.append(step)
            carried_steps.append(CarriedStep(
                _element_id(step_entry), step.step_type, step.name, lane_numbers.get(str(step_entry.get("lane_ref"))),
            ))
            if step_entry.get("call"):
                self.calls_wanted.append((step, diagram.kind, step_entry["call"]))
            self.step_ids[str(step_entry.get("ref"))] = step.id
            self.records.steps[str(step_entry.get("ref"))] = (step.id, step.unique_code)
            self._extras(STEP_ARTEFACT_TYPE, step.id, step_entry, creator_id, step_context)
        carried_flows: list[CarriedFlow] = []
        for flow_entry in entry.get("flows") or []:
            source = own_steps.get(str(flow_entry.get("source")))
            target = own_steps.get(str(flow_entry.get("target")))
            if source is None or target is None:
                self.warnings.add(f"{context}: a flow with an end that is not in its diagram was left out.")
                continue
            carried_flows.append(CarriedFlow(
                _element_id(flow_entry), source, target,
                _value(FlowKind, flow_entry.get("flow_kind"), FlowKind.SEQUENCE.value),
                str(flow_entry.get("label") or "")[:NAME_MAX],
            ))
        flow_elements: list[str | None] = [None] * len(carried_flows)
        if drawn:
            carried = carried_drawing(_document(entry), carried_steps, carried_flows, [
                CarriedLane(
                    _element_id(found), _value(LaneKind, found.get("kind"), LaneKind.LANE.value),
                    _name(found.get("name"), "Lane"),
                )
                for found in lane_entries
            ])
            if carried.unreadable:
                self.warnings.add(f"{context}: the drawing of {name!r} could not be read, so its steps are not on it.")
            diagram.diagram_xml, flow_elements = carried.xml, carried.flows
            for step, element_id in zip(steps, carried.steps, strict=True):
                step.diagram_element_id = element_id
            self._drawn_lanes(diagram, carried, lane_entries, steps)
        for flow, element_id in zip(carried_flows, flow_elements, strict=True):
            if drawn and element_id is None:
                self.warnings.add(f"{context}: a flow that the drawing of {name!r} cannot hold was left out.")
                continue
            if flow.kind == FlowKind.FAILURE.value and records.failure_flow_problem(
                steps[flow.source], steps[flow.target],
            ):
                self.warnings.add(f"{context}: a failure path that is not allowed was left out of {name!r}.")
                continue
            self.db.add(WorkflowFlow(
                diagram_id=diagram.id, source_step_id=steps[flow.source].id, target_step_id=steps[flow.target].id,
                flow_kind=flow.kind, label=flow.label, diagram_element_id=element_id,
            ))
        self.db.flush()

    def _drawn_lanes(
        self, diagram: WorkflowDiagram, carried: Carried, entries: list[dict[str, Any]], steps: list[WorkflowStep],
    ) -> None:
        """Creates the lane rows of a BPMN diagram from what its drawing shows, and puts its steps in them."""
        rows = []
        for position, found in enumerate(carried.lanes):
            lane = WorkflowLane(
                diagram_id=diagram.id, name=found.name[:NAME_MAX], kind=found.kind, position=position,
                diagram_element_id=found.element_id,
                **(_publish_key(entries[found.source]) if found.source is not None else {}),
            )
            self.db.add(lane)
            self.db.flush()
            rows.append(lane)
            if found.source is not None:
                self.records.lanes[str(entries[found.source].get("ref"))] = lane.id
                self._wants_actor(lane, entries[found.source])
        for step, number in zip(steps, carried.step_lanes, strict=True):
            if number is not None:
                step.lane_id = rows[number].id

    def _lanes(self, diagram: WorkflowDiagram, entry: dict[str, Any]) -> dict[str, uuid.UUID]:
        """Creates a diagram's lanes and returns `{bundle ref: id}`."""
        lanes: dict[str, uuid.UUID] = {}
        rows = []
        blueprint = records.is_blueprint(diagram)
        for lane_entry in entry.get("lanes") or []:
            kind = _value(LaneKind, lane_entry.get("kind"), LaneKind.LANE.value)
            lane = WorkflowLane(
                diagram_id=diagram.id, name=_name(lane_entry.get("name"), "Lane"),
                kind=LaneKind.LANE.value if blueprint else kind,
                area=_value(BlueprintArea, lane_entry.get("area"), BlueprintArea.CUSTOMER_ACTIONS.value)
                if blueprint else None,
                position=_position(lane_entry.get("position")), **_publish_key(lane_entry),
            )
            self.db.add(lane)
            self.db.flush()
            rows.append(lane)
            lanes[str(lane_entry.get("ref"))] = lane.id
            self._wants_actor(lane, lane_entry)
        if blueprint:
            records.order_by_area(rows)
        self.records.lanes.update(lanes)
        return lanes

    def _wants_actor(self, lane: WorkflowLane, entry: dict[str, Any]) -> None:
        """Notes the actor a lane's entry names, to be set once every module's records exist."""
        actor = entry.get("actor")
        if isinstance(actor, dict) and actor.get("type") in ACTOR_TYPES:
            self.actors_wanted.append((lane, actor))

    def name_actors(self) -> None:
        """Arranges for each lane and kept version to name the imported record, once every module has run. An actor whose
        record did not arrive is left out and counted."""
        wanted, versions_wanted = self.actors_wanted, self.records.version_actors
        if not wanted and not versions_wanted:
            return

        def apply(lookup: ReferenceLookup) -> None:
            lost = 0
            changed: set[uuid.UUID] = set()
            for lane, actor in wanted:
                found = lookup(actor)
                if found is None:
                    lost += 1
                    continue
                lane.actor_type, lane.actor_id = actor["type"], found
                diagram = self.db.get(WorkflowDiagram, lane.diagram_id)
                assert diagram is not None
                changed.add(diagram.workflow_id)
            set_version_actors(versions_wanted, lookup)
            self.db.flush()
            for workflow, _ in self.imported:
                if workflow.id in changed:
                    actors.sync_links(self.db, self.owner, self.current_user, workflow)
            if lost:
                subject = "1 lane actor was" if lost == 1 else f"{lost} lane actors were"
                self.warnings.add(f"{subject} left out: the record did not arrive here.")

        when_restored(apply)

    def _stages(self, diagram: WorkflowDiagram, entry: dict[str, Any]) -> dict[str, uuid.UUID]:
        """Creates a service blueprint's stages and returns `{bundle ref: id}`; another kind of diagram has none."""
        if not records.is_blueprint(diagram):
            return {}
        stages: dict[str, uuid.UUID] = {}
        for position, stage_entry in enumerate(
            sorted(entry.get("stages") or [], key=lambda found: _position(found.get("position"))),
        ):
            stage = WorkflowStage(
                diagram_id=diagram.id, name=_name(stage_entry.get("name"), "Stage"), position=position,
                **_publish_key(stage_entry),
            )
            self.db.add(stage)
            self.db.flush()
            stages[str(stage_entry.get("ref"))] = stage.id
        self.records.stages.update(stages)
        return stages

    def called(self, call: Any) -> uuid.UUID | None:
        """The diagram a bundle's call entry names: the imported one it refers to, otherwise the organisation's diagram
        of that name in the one workflow of that title."""
        if not isinstance(call, dict):
            return None
        found = self.records.diagrams.get(str(call.get("diagram_ref")))
        title, name = call.get("organization_workflow"), call.get("diagram")
        if found is None and isinstance(title, str) and isinstance(name, str):
            matches = list(self.db.scalars(
                select(WorkflowDiagram.id).join(Workflow, Workflow.id == WorkflowDiagram.workflow_id)
                .where(
                    Workflow.organization_id == self.owner.organization_id, Workflow.title == title,
                    WorkflowDiagram.name == name,
                ).order_by(WorkflowDiagram.id).limit(2)
            ))
            found = matches[0] if len(matches) == 1 else None
        return found

    def calls(self) -> None:
        """Makes each imported step call what its entry says, once every diagram of the bundle exists. A call whose
        diagram did not arrive, or that may not be made here, is left out."""
        made: list[tuple[WorkflowStep, str]] = []
        for step, kind, call in self.calls_wanted:
            step.called_diagram_id = self.called(call)
            made.append((step, kind))
        self.db.flush()
        drop_invalid(self.db, self.owner, made)
        lost = sum(1 for step, _ in made if step.called_diagram_id is None)
        if lost:
            subject = "1 call to another diagram was" if lost == 1 else f"{lost} calls to other diagrams were"
            self.warnings.add(f"{subject} left out: the called diagram did not arrive here or cannot be called here.")

    def versions(self) -> None:
        """Recreates each imported workflow's versions, once every record of the bundle exists."""
        for workflow, entry in self.imported:
            import_versions(
                self.db, workflow, entry, self.records, self.users, f"Workflow {entry.get('ref')}", self.current_user,
                self.called,
            )

    def report_returned(self) -> None:
        """Says how many workflows were beyond draft in the file."""
        if self.returned:
            subject = "1 workflow was" if self.returned == 1 else f"{self.returned} workflows were"
            self.warnings.add(
                f"{subject} imported as a draft: an imported workflow is submitted or activated again where it arrives."
            )

    def sources(self, entries: Sequence[dict[str, Any]]) -> None:
        """Sets each imported workflow's "derived from", once every workflow of the bundle exists."""
        for entry in entries:
            source = entry.get("derived_from")
            workflow_id = self.workflow_ids.get(str(entry.get("ref")))
            if not source or workflow_id is None:
                continue
            source_id = self.workflow_ids.get(str(source.get("ref"))) if source.get("ref") else None
            if source_id is None and source.get("title"):
                found = list(self.db.scalars(
                    select(Workflow.id)
                    .where(Workflow.organization_id == self.owner.organization_id, Workflow.title == str(source["title"]))
                    .order_by(Workflow.id)
                ).all())
                source_id = found[0] if len(found) == 1 else None
            if source_id is None or source_id == workflow_id:
                self.warnings.add(
                    f"Workflow {entry.get('ref')}: the workflow it was derived from was not found, so none is recorded."
                )
                continue
            workflow = self.db.get(Workflow, workflow_id)
            assert workflow is not None
            workflow.derived_from_workflow_id = source_id
        self.db.flush()


# --- Project ---------------------------------------------------------------


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[uuid.UUID, FileAsset]]:
    """`ModuleProjectBundleHooks.export`: the project's workflows (archived included — a bundle is a backup) and the links
    among their records and requirements."""
    assets: dict[uuid.UUID, FileAsset] = {}
    workflows = list(db.scalars(
        select(Workflow).where(Workflow.project_id == project.id).order_by(Workflow.unique_code, Workflow.id)
    ))
    entries, refs, step_refs = _export_workflows(db, workflows, assets, project_owned=True)
    links = export_artefact_links(db, project, {WORKFLOW_ARTEFACT_TYPE: refs, STEP_ARTEFACT_TYPE: step_refs})
    return {
        PROJECT_KEY: entries, LINKS_KEY: links, SETTINGS_KEY: settings.export_project(db, project),
    }, assets


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: restores the settings and recreates the project's workflows, numbered
    afresh, with their versions and links."""
    settings.import_project(db, project, data.get(SETTINGS_KEY))
    entries = data.get(PROJECT_KEY) or []
    if not entries:
        return
    importer = _Importer(db, RecordOwner.of_project(project), users, warnings, file_bytes_by_ref, current_user)
    for entry in entries:
        importer.workflow(entry)
    importer.sources(entries)
    importer.calls()
    importer.versions()
    importer.name_actors()
    importer.report_returned()
    import_artefact_links(
        db, project, data.get(LINKS_KEY) or [],
        {WORKFLOW_ARTEFACT_TYPE: importer.workflow_ids, STEP_ARTEFACT_TYPE: importer.step_ids}, current_user, users,
        warnings, context="Workflows",
    )
    db.flush()


def _to_drafts(entries: list[dict[str, Any]]) -> None:
    """Returns workflow entries to drafts with nothing approved, as `fresh_drafts` does."""
    fresh_drafts(entries, status=WorkflowStatus.DRAFT.value)
    for entry in entries:
        entry["adopted_at"] = None
        reset_versions(entry, keep_history=keeps_history())


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: starter workflows become fresh drafts without comments or versions;
    archived ones are left out."""
    entries = data.get(PROJECT_KEY) or []
    _to_drafts(entries)
    if keeps_history():
        return
    strip_comments(entries)
    steps = [step for entry in entries for diagram in entry.get("diagrams", []) for step in diagram.get("steps", [])]
    strip_comments(steps)
    for step in steps:
        step.update(created_by_email=None, created_at=None)


# --- Organisation ----------------------------------------------------------


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export`: the settings. The organisation's workflows carry files, so `export_org_files`
    writes them."""
    return {ORG_SETTINGS_KEY: settings.export_organization(db, org)}


def export_org_files(db: Session, org: Organization, assets: dict[uuid.UUID, FileAsset]) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export_files`: the organisation's own workflows with their attachments."""
    workflows = list(db.scalars(
        select(Workflow).where(Workflow.organization_id == org.id).order_by(Workflow.unique_code, Workflow.id)
    ))
    entries, _, _ = _export_workflows(db, workflows, assets, project_owned=False)
    return {ORG_KEY: entries}


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_`: the settings; for the workflows see `import_org_records`."""
    settings.import_organization(db, org, data.get(ORG_SETTINGS_KEY))


def import_org_records(
    db: Session, org: Organization, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings, resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_records`: recreates the organisation's workflows, leaving out one whose title the
    organisation already has."""
    existing = set(db.scalars(select(Workflow.title).where(Workflow.organization_id == org.id)))
    entries = []
    for entry in data.get(ORG_KEY) or []:
        if entry.get("title") in existing:
            warnings.add(f"Workflow {entry.get('title')!r} already exists in the organisation and was not imported.")
            continue
        entries.append(entry)
    if not entries:
        return
    if not org.allow_imported_approval_state:
        # The count is of the file's own states, so it is taken before the reset changes them.
        stated = sum(1 for entry in entries if entry.get("status") != WorkflowStatus.DRAFT.value)
        with keeping_history():
            _to_drafts(entries)
    else:
        stated = 0
    importer = _Importer(db, RecordOwner.of_organization(org), users, warnings, file_bytes_by_ref, current_user)
    for entry in entries:
        importer.workflow(entry)
    importer.sources(entries)
    importer.calls()
    importer.versions()
    importer.name_actors()
    importer.returned += stated
    importer.report_returned()
