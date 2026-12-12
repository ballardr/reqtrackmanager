"""
Module: modules.workflow_capture.export

Contributes workflows to the project and organisation bundles through `ModuleProjectBundleHooks` and
`ModuleOrgBundleHooks`.

Responsibilities:
- Export each workflow with its owner, default failure mode, lanes, areas, stages, steps, flows, hidden views, versions,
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
  step or flow end that does not resolve is dropped (`export_versions.rebuild`, shared with the versions). Long text is
  checked by the Markdown write hook.
- A call travels by the called workflow's ref, or by title for an organisation's workflow. Calls to another project's
  workflows do not travel.
- A lane's actor travels as a reference to the record and is set once every module has run (`when_restored`), then the
  actor links are made to agree. One whose record did not arrive is left out with a warning.
- That a workflow was published from another is written for information only. An import never sets it, because
  publishing again writes into the organisation workflow so related: only a publish where the records are makes that.
- Organisation workflows travel in `export_files` and `import_records`, because their records carry attachments.

Dependencies: this module's models, `actors`, `calls`, `export_versions`, `records` and `settings`; core
`services.bundle_common`, `bundle_links`, `bundle_comments`, `tags`, `placements`, `external_references`, `principals`, `sequences`, `template_reset`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture import actors, settings, versions
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.calls import drop_invalid
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    TEXT_MAX,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
)
from app.modules.workflow_capture.enums import (
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    LaneKind,
    LaneLabel,
    LineNames,
    Perspective,
    WorkflowStatus,
)
from app.modules.workflow_capture.export_versions import (
    Alloc,
    ImportedRecords,
    Rebuilt,
    Refs,
    bundle_instant,
    bundle_sections,
    export_calls,
    export_versions,
    import_versions,
    rebuild,
    reset_versions,
    set_version_actors,
)
from app.modules.workflow_capture.export_versions import bundle_name as _name
from app.modules.workflow_capture.export_versions import bundle_value as _value
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowArea,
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
_Child = TypeVar("_Child", WorkflowLane, WorkflowArea, WorkflowStage, WorkflowStep, WorkflowFlow)


def _uid(value: str | None) -> uuid.UUID | None:
    """The id a content document holds as text, or `None`."""
    return uuid.UUID(value) if value else None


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
            for lane in content["lanes"] if lane.get("actor_id")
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
    lanes = list(db.scalars(
        select(WorkflowLane).where(WorkflowLane.workflow_id.in_(ids))
        .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
    ))
    areas = list(db.scalars(
        select(WorkflowArea).where(WorkflowArea.workflow_id.in_(ids))
        .order_by(WorkflowArea.position, WorkflowArea.created_at, WorkflowArea.id)
    ))
    stages = list(db.scalars(
        select(WorkflowStage).where(WorkflowStage.workflow_id.in_(ids))
        .order_by(WorkflowStage.position, WorkflowStage.created_at, WorkflowStage.id)
    ))
    steps = list(db.scalars(
        select(WorkflowStep).where(WorkflowStep.workflow_id.in_(ids), WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
    ))
    flows = list(db.scalars(
        select(WorkflowFlow).where(WorkflowFlow.workflow_id.in_(ids)).order_by(WorkflowFlow.created_at, WorkflowFlow.id)
    ))
    step_refs = {s.id: s.unique_code for s in steps}
    step_ids = list(step_refs)
    bundle_refs = Refs(
        lanes={str(lane.id): f"lane{n}" for n, lane in enumerate(lanes, start=1)},
        areas={str(a.id): f"area{n}" for n, a in enumerate(areas, start=1)},
        stages={str(stage.id): f"stage{n}" for n, stage in enumerate(stages, start=1)},
        steps={str(s.id): s.unique_code for s in steps},
    )

    for artefact_type, record_ids in ((WORKFLOW_ARTEFACT_TYPE, ids), (STEP_ARTEFACT_TYPE, step_ids)):
        prime_record_tag_names(db, artefact_type, record_ids)
        prime_record_references(db, artefact_type, record_ids)
        if project_owned:
            prime_record_placements(db, artefact_type, record_ids)
    prime_file_links(db, WorkflowFile, "workflow_id", ids)
    comments = export_comments(db, WORKFLOW_ARTEFACT_TYPE, ids, lambda kind, key: None)
    step_comments = export_comments(db, STEP_ARTEFACT_TYPE, step_ids, lambda kind, key: None)
    creators = {w.creator_id for w in workflows} | {s.creator_id for s in steps}
    emails = {str(u.id): u.email for u in db.scalars(select(User).where(User.id.in_(creators)).order_by(User.id))}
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
            "created_by_email": emails.get(str(record.creator_id)), "created_at": _stamp(record.created_at),
            "link_key": link_key(artefact_type, record.id),
            "tags": record_tag_names(db, artefact_type, record.id),
            "placements": record_placements(db, artefact_type, record.id) if project_owned else [],
            "external_references": record_references(db, artefact_type, record.id),
        }

    named = _actor_entries(db, workflows, lanes)
    calls_of = export_calls(db, [s.called_workflow_id for s in steps if s.called_workflow_id], set(ids))
    lanes_by, areas_by, stages_by = _grouped(lanes, "workflow_id"), _grouped(areas, "workflow_id"), _grouped(stages, "workflow_id")
    steps_by, flows_by = _grouped(steps, "workflow_id"), _grouped(flows, "workflow_id")
    step_by_id = {str(s.id): s for s in steps}

    def step_extra(step_id: str) -> dict[str, Any]:
        step = step_by_id[step_id]
        return {**common(step, STEP_ARTEFACT_TYPE), **step_comments.get(step.id, {})}

    def sections_of(workflow: Workflow) -> dict[str, Any]:
        stored = {
            "hidden_views": sorted(workflow.hidden_views),
            "drawing_places": dict(workflow.drawing_places or {}),
            "lanes": [versions.lane_entry(r) for r in lanes_by.get(workflow.id, [])],
            "areas": [versions.area_entry(r) for r in areas_by.get(workflow.id, [])],
            "stages": [versions.stage_entry(r) for r in stages_by.get(workflow.id, [])],
            "steps": [versions.step_entry(r) for r in steps_by.get(workflow.id, [])],
            "flows": versions.flow_entries(flows_by.get(workflow.id, [])),
        }
        found, _ = bundle_sections(stored, bundle_refs, calls=calls_of, emails=emails, actor_entries=named, step_extra=step_extra)
        return found

    history = export_versions(
        db, workflows, refs=refs, bundle_refs=bundle_refs, own_workflow_ids=set(ids), actor_entries=named,
    )
    entries = [
        {
            "ref": w.unique_code, "title": w.title, "purpose": w.purpose, "description": w.description,
            "default_failure_description": w.default_failure_description,
            "default_failure_step": step_refs.get(w.default_failure_step_id) if w.default_failure_step_id else None,
            "perspective": w.perspective, "adopted_at": _stamp(w.adopted_at), "lane_label": w.lane_label,
            "line_names": w.line_names, "connection_routing": w.connection_routing,
            "boundary_symbol": w.boundary_symbol, "boundary_position": w.boundary_position,
            "status": w.status, "is_archived": w.status == WorkflowStatus.ARCHIVED.value,
            "derived_from": source(w), "owner": principal_to_bundle(db, w.owner_type, w.owner_id),
            "published_from_workflow_id": str(w.published_from_workflow_id) if w.published_from_workflow_id else None,
            **common(w, WORKFLOW_ARTEFACT_TYPE), **comments.get(w.id, {}),
            "attachments": export_file_links(db, WorkflowFile, "workflow_id", w.id, assets),
            **sections_of(w), **history[w.id],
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
        #: `(new step id, the call entry of its bundle entry)`.
        self.calls_wanted: list[tuple[uuid.UUID, Any]] = []
        #: `(new lane id, the actor reference of its bundle entry)`.
        self.actors_wanted: list[tuple[uuid.UUID, dict[str, Any]]] = []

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
            line_names=_value(LineNames, entry.get("line_names"), LineNames.HEADER.value),
            connection_routing=_value(ConnectionRouting, entry.get("connection_routing"), ConnectionRouting.MERGE.value),
            boundary_symbol=_value(BoundarySymbol, entry.get("boundary_symbol"), BoundarySymbol.CROSS.value),
            boundary_position=_value(BoundaryPosition, entry.get("boundary_position"), BoundaryPosition.ON_EDGE.value),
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
        self._content(workflow, entry, context)

    def _alloc(self) -> Alloc:
        """Fresh ids for every record of a live workflow, noted by bundle ref."""

        def fresh(known: dict[str, uuid.UUID]) -> Callable[[str], uuid.UUID]:
            return lambda ref: known.setdefault(ref, uuid.uuid4())

        return Alloc(
            lane=fresh(self.records.lanes), area=fresh(self.records.areas), stage=fresh(self.records.stages),
            step=lambda ref: (uuid.uuid4(), None),
        )

    def _content(self, workflow: Workflow, entry: dict[str, Any], context: str) -> None:
        """Creates the lanes, areas, stages, steps and connections of an entry, and sets the step that handles
        failures."""
        built = rebuild(
            entry, self._alloc(), creator=lambda email, role: self._creator({"created_by_email": email}, context),
        )
        content = built.content
        if built.dropped_flows:
            self.warnings.add(f"{context}: {built.dropped_flows} connections were left out because they are not allowed.")
        workflow.hidden_views = content["hidden_views"]
        workflow.drawing_places = content["drawing_places"]
        for found in content["areas"]:
            self.db.add(WorkflowArea(
                id=_uid(found["id"]), workflow_id=workflow.id, name=found["name"], position=found["position"],
                line_above=found["line_above"], line_label=found["line_label"], publish_key=_uid(found["publish_key"]),
            ))
        for found in content["stages"]:
            self.db.add(WorkflowStage(
                id=_uid(found["id"]), workflow_id=workflow.id, name=found["name"], position=found["position"],
                publish_key=_uid(found["publish_key"]),
            ))
        # A pool is written before the lanes in it.
        for found in sorted(content["lanes"], key=lambda lane: lane["kind"] != LaneKind.POOL.value):
            self.db.add(WorkflowLane(
                id=_uid(found["id"]), workflow_id=workflow.id, name=found["name"], kind=found["kind"],
                position=found["position"], pool_id=_uid(found["pool_id"]), area_id=_uid(found["area_id"]),
                publish_key=_uid(found["publish_key"]),
            ))
        self.db.flush()
        self.actors_wanted.extend((uuid.UUID(lane_id), actor) for lane_id, actor in built.actors)
        self._steps(workflow, built, context)
        for flow in content["flows"]:
            self.db.add(WorkflowFlow(
                workflow_id=workflow.id, source_step_id=uuid.UUID(flow["source_step_id"]),
                target_step_id=uuid.UUID(flow["target_step_id"]), flow_kind=flow["flow_kind"], label=flow["label"],
            ))
        self.db.flush()
        self._handler(workflow, entry, built, context)

    def _steps(self, workflow: Workflow, built: Rebuilt, context: str) -> None:
        """Creates the steps, their parents once every step exists, and their tags, places, references and comments."""
        created: dict[str, WorkflowStep] = {}
        for found in built.content["steps"]:
            step = WorkflowStep(
                workflow_id=workflow.id, **self.owner.columns,
                unique_code=generate_unique_code(self.db, self.owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
                id=_uid(found["id"]), name=found["name"], description=found["description"],
                step_type=found["step_type"], flow_role=found["flow_role"], position=found["position"], lane_id=_uid(found["lane_id"]),
                stage_id=_uid(found["stage_id"]), creator_id=_uid(found["creator_id"]),
                bpmn_x=found["bpmn_x"], bpmn_y=found["bpmn_y"], publish_key=_uid(found["publish_key"]),
            )
            self.db.add(step)
            created[found["id"]] = step
        self.db.flush()
        for found in built.content["steps"]:
            if found["parent_id"]:
                created[found["id"]].parent_step_id = uuid.UUID(found["parent_id"])
        self.db.flush()
        for ref, step_id in built.step_ids.items():
            step = created[step_id]
            self.step_ids[ref] = step.id
            self.records.steps[ref] = (step.id, step.unique_code)
            self._extras(STEP_ARTEFACT_TYPE, step.id, built.step_entries[ref], step.creator_id, f"Step {ref}")
        self.calls_wanted.extend((uuid.UUID(step_id), call) for step_id, call in built.calls)

    def _handler(self, workflow: Workflow, entry: dict[str, Any], built: Rebuilt, context: str) -> None:
        """Sets the step that handles failures, when it is a step of this workflow able to."""
        ref = entry.get("default_failure_step")
        if not ref:
            return
        step_id = built.handlers.get(str(ref))
        if step_id is None or not workflow.default_failure_description.strip():
            self.warnings.add(f"{context}: the step that handles failures could not be set, so none is recorded.")
            return
        workflow.default_failure_step_id = uuid.UUID(step_id)
        self.db.flush()

    def name_actors(self) -> None:
        """Arranges for each lane and kept version to name the imported record, once every module has run. An actor whose
        record did not arrive is left out and counted."""
        wanted, versions_wanted = self.actors_wanted, self.records.version_actors
        if not wanted and not versions_wanted:
            return

        def apply(lookup: ReferenceLookup) -> None:
            lost = 0
            changed: set[uuid.UUID] = set()
            for lane_id, actor in wanted:
                found = lookup(actor)
                lane = self.db.get(WorkflowLane, lane_id)
                if found is None or lane is None:
                    lost += 1
                    continue
                lane.actor_type, lane.actor_id = actor["type"], found
                changed.add(lane.workflow_id)
            set_version_actors(versions_wanted, lookup)
            self.db.flush()
            for workflow, _ in self.imported:
                if workflow.id in changed:
                    actors.sync_links(self.db, self.owner, self.current_user, workflow)
            if lost:
                subject = "1 lane actor was" if lost == 1 else f"{lost} lane actors were"
                self.warnings.add(f"{subject} left out: the record did not arrive here.")

        when_restored(apply)

    def called(self, call: Any) -> uuid.UUID | None:
        """The workflow a bundle's call entry names: the imported one it refers to, otherwise the organisation's workflow
        of that title when exactly one has it."""
        if not isinstance(call, dict):
            return None
        found = self.records.workflows.get(str(call.get("workflow_ref")))
        title = call.get("organization_workflow")
        if found is None and isinstance(title, str):
            matches = list(self.db.scalars(
                select(Workflow.id).where(
                    Workflow.organization_id == self.owner.organization_id, Workflow.project_id.is_(None),
                    Workflow.title == title,
                ).order_by(Workflow.id).limit(2)
            ))
            found = matches[0] if len(matches) == 1 else None
        return found

    def calls(self) -> None:
        """Makes each imported step call what its entry says, once every workflow of the bundle exists. A call whose
        workflow did not arrive, or that may not be made here, is left out."""
        if not self.calls_wanted:
            return
        steps = {
            s.id: s for s in self.db.scalars(
                select(WorkflowStep).where(WorkflowStep.id.in_([step_id for step_id, _ in self.calls_wanted]))
                .order_by(WorkflowStep.id)
            )
        }
        made: list[WorkflowStep] = []
        for step_id, call in self.calls_wanted:
            step = steps[step_id]
            step.called_workflow_id = self.called(call)
            made.append(step)
        self.db.flush()
        drop_invalid(self.db, self.owner, made)
        lost = sum(1 for step in made if step.called_workflow_id is None)
        if lost:
            subject = "1 call to another workflow was" if lost == 1 else f"{lost} calls to other workflows were"
            self.warnings.add(f"{subject} left out: the called workflow did not arrive here or cannot be called here.")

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
    steps = [step for entry in entries for step in entry.get("steps", [])]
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
