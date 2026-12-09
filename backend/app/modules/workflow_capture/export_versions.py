"""
Module: modules.workflow_capture.export_versions

Carries a workflow's kept versions in the project and organisation bundles.

Responsibilities:
- `export_versions`: each workflow's versions with their content in bundle terms.
- `import_versions`: recreates them against the records the import has just written.
- `export_calls` and `bundle_publish_key`: the call and publish fields the live entries share with the versions.
- `reset_versions`: what a template, or an organisation that does not keep imported approval state, leaves of them.

Design decisions:
- Which version was being served does not travel: an import serves none.
- A lane's actor is written as the bundle's reference to the record and set after every module has run
  (`set_version_actors`).
- A version names diagrams, lanes, stages and steps by the same refs the live entries use, so an imported version refers to the
  imported records. One that no longer exists keeps a ref of its own and gets a new id on import; a deleted step has no
  code there, so restoring it numbers it afresh.
- A person travels as an email address. A source workflow outside the bundle is not carried in a version, and the
  workflow a publish made a version from is written for information only.
- A bundle is untrusted input: the content is rebuilt field by field, names are cut to length, unknown enum values take
  the default and a connection or lane that does not resolve is dropped. A picture the imported workflow does not hold
  becomes its alternative text. A BPMN document is made to agree with the steps and flows of its copy.

Dependencies: this module's models, `bpmn_write`, `bpmn_xml` and `records`; core `services.bundle_common`, `markdown_images`.
"""

from __future__ import annotations

import copy
import enum
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture.bpmn_write import CarriedFlow, CarriedLane, CarriedStep, carried_drawing
from app.modules.workflow_capture.bpmn_xml import MAX_ID, TAG_BY_TYPE, link_problem
from app.modules.workflow_capture.constants import ACTOR_TYPES, COMMENT_MAX, NAME_MAX, TEXT_MAX
from app.modules.workflow_capture.enums import (
    BlueprintArea,
    DiagramKind,
    FlowKind,
    LaneKind,
    LaneLabel,
    Perspective,
    StepType,
    VersionEvent,
)
from app.modules.workflow_capture.long_text import PICTURES
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram, WorkflowVersion
from app.modules.workflow_capture.records import can_handle_failure
from app.services.bundle_common import UserResolver
from app.services.markdown_images import carried_pictures


def bundle_name(value: Any, default: str) -> str:
    """A name from a bundle: trimmed and cut to the column, `default` when blank."""
    return (str(value or "").strip() or default)[:NAME_MAX]


def bundle_value(enum_class: type[enum.Enum], value: Any, default: str) -> str:
    """An enum value from a bundle, `default` when it is not one."""
    return value if value in {member.value for member in enum_class} else default


def bundle_position(value: Any) -> int:
    """A non-negative position from a bundle."""
    return value if isinstance(value, int) and value >= 0 else 0


def bundle_element_id(entry: Mapping[str, Any]) -> str | None:
    """The drawing element a bundle entry claims, or `None`."""
    found = entry.get("element_id")
    return found if isinstance(found, str) and 0 < len(found) <= MAX_ID else None


def bundle_document(entry: Mapping[str, Any]) -> str | None:
    """The BPMN document of a bundle's diagram entry, unread and untrusted."""
    found = entry.get("diagram_xml")
    return found if isinstance(found, str) and found else None


def bundle_publish_key(entry: Mapping[str, Any]) -> dict[str, uuid.UUID]:
    """The `publish_key` a bundle entry carries; none leaves the new record its own."""
    try:
        return {"publish_key": uuid.UUID(str(entry["publish_key"]))}
    except (KeyError, ValueError):
        return {}


def export_calls(db: Session, target_ids: Collection[uuid.UUID], own: Collection[uuid.UUID]) -> dict[str, dict[str, Any]]:
    """How the bundle names each called diagram.

    Args:
        db: Active session (read only).
        target_ids: The called diagrams.
        own: The diagrams the bundle holds.

    Returns:
        `{diagram id: entry}`. A diagram the bundle holds is named by its ref; an organisation's also by its workflow's
        title and its own name, so it is found where the bundle's copy of it is not; another project's is only marked,
        because the person exporting may not be able to open it. A diagram that no longer exists has no entry.
    """
    found: dict[str, dict[str, Any]] = {}
    if not target_ids:
        return found
    rows = db.execute(
        select(WorkflowDiagram.id, WorkflowDiagram.name, Workflow.title, Workflow.organization_id)
        .join(Workflow, Workflow.id == WorkflowDiagram.workflow_id).where(WorkflowDiagram.id.in_(set(target_ids)))
        .order_by(WorkflowDiagram.id)
    )
    for diagram_id, name, title, organization_id in rows:
        entry: dict[str, Any] = {"diagram_ref": str(diagram_id)} if diagram_id in own else {}
        if organization_id is not None:
            entry.update(organization_workflow=title, diagram=name)
        found[str(diagram_id)] = entry or {"outside_project": True}
    return found


def export_versions(
    db: Session, workflows: Sequence[Workflow], *, refs: Mapping[uuid.UUID, str], step_refs: Mapping[uuid.UUID, str],
    lane_refs: Mapping[uuid.UUID, str], stage_refs: Mapping[uuid.UUID, str], diagram_ids: Collection[uuid.UUID],
    actor_entries: Mapping[tuple[str | None, str], dict[str, Any]],
) -> dict[uuid.UUID, dict[str, Any]]:
    """`{workflow id: {"versions": [...]}}` in a fixed number of statements."""
    ids = [w.id for w in workflows]
    kept = list(db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id.in_(ids))
        .order_by(WorkflowVersion.workflow_id, WorkflowVersion.version_no)
    )) if ids else []
    people = {v.created_by for v in kept} | {
        uuid.UUID(step["creator_id"]) for v in kept for diagram in v.content["diagrams"] for step in diagram["steps"]
    }
    emails = {
        str(u.id): u.email for u in db.scalars(select(User).where(User.id.in_(people)).order_by(User.id))
    } if people else {}
    calls = export_calls(db, [
        uuid.UUID(step["called_diagram_id"]) for v in kept for diagram in v.content["diagrams"]
        for step in diagram["steps"] if step.get("called_diagram_id")
    ], diagram_ids)

    def content(version: WorkflowVersion) -> dict[str, Any]:
        stored = version.content
        source = stored["derived_from_workflow_id"]
        diagrams = []
        step_ref_of: dict[str, str] = {}
        for d in stored["diagrams"]:
            own_steps = {s["id"]: step_refs.get(uuid.UUID(s["id"])) or s["code"] or s["id"] for s in d["steps"]}
            own_lanes = {lane["id"]: lane_refs.get(uuid.UUID(lane["id"])) or lane["id"] for lane in d["lanes"]}
            own_stages = {stage["id"]: stage_refs.get(uuid.UUID(stage["id"])) or stage["id"] for stage in d["stages"]}
            step_ref_of.update(own_steps)
            diagrams.append({
                "ref": d["id"], "name": d["name"], "kind": d["kind"], "position": d["position"],
                "is_primary": d["is_primary"], "diagram_xml": d["diagram_xml"], "publish_key": d.get("publish_key"),
                "lanes": [
                    {
                        "ref": own_lanes[lane["id"]], "name": lane["name"], "kind": lane["kind"], "area": lane["area"],
                        "position": lane["position"], "element_id": lane["element_id"],
                        "publish_key": lane.get("publish_key"),
                        "actor": actor_entries.get((lane.get("actor_type"), str(lane.get("actor_id")))),
                    }
                    for lane in d["lanes"]
                ],
                "stages": [
                    {
                        "ref": own_stages[stage["id"]], "name": stage["name"], "position": stage["position"],
                        "publish_key": stage.get("publish_key"),
                    }
                    for stage in d["stages"]
                ],
                "steps": [
                    {
                        "ref": own_steps[s["id"]], "name": s["name"], "description": s["description"],
                        "step_type": s["step_type"], "position": s["position"],
                        "lane_ref": own_lanes.get(s["lane_id"]) if s["lane_id"] else None,
                        "stage_ref": own_stages.get(s["stage_id"]) if s["stage_id"] else None,
                        "created_by_email": emails.get(s["creator_id"]), "created_at": s["created_at"],
                        "element_id": s["element_id"], "publish_key": s.get("publish_key"),
                        "call": calls.get(s["called_diagram_id"]) if s.get("called_diagram_id") else None,
                    }
                    for s in d["steps"]
                ],
                "flows": [
                    {
                        "source": own_steps[f["source_step_id"]], "target": own_steps[f["target_step_id"]],
                        "flow_kind": f["flow_kind"], "label": f["label"], "element_id": f["element_id"],
                    }
                    for f in d["flows"]
                    if f["source_step_id"] in own_steps and f["target_step_id"] in own_steps
                ],
            })
        return {
            "title": stored["title"], "purpose": stored["purpose"], "description": stored["description"],
            "perspective": stored["perspective"], "lane_label": stored.get("lane_label"),
            "default_failure_description": stored["default_failure_description"],
            "default_failure_step": (
                step_ref_of.get(stored["default_failure_step_id"]) if stored["default_failure_step_id"] else None
            ),
            "derived_from_ref": refs.get(uuid.UUID(source)) if source else None, "diagrams": diagrams,
        }

    by_workflow: dict[uuid.UUID, list[WorkflowVersion]] = {}
    for version in kept:
        by_workflow.setdefault(version.workflow_id, []).append(version)
    return {
        workflow.id: {
            "versions": [
                {
                    "version_no": v.version_no, "event": v.event, "comment": v.comment,
                    "created_by_email": emails.get(str(v.created_by)), "created_at": v.created_at.isoformat(),
                    "content": content(v), "source_workflow_id": str(v.source_workflow_id) if v.source_workflow_id else None,
                    "source_version_no": v.source_version_no,
                }
                for v in by_workflow.get(workflow.id, [])
            ],
        }
        for workflow in workflows
    }


@dataclass
class ImportedRecords:
    """What the import wrote, by bundle ref."""

    workflows: dict[str, uuid.UUID] = field(default_factory=dict)
    diagrams: dict[str, uuid.UUID] = field(default_factory=dict)
    lanes: dict[str, uuid.UUID] = field(default_factory=dict)
    stages: dict[str, uuid.UUID] = field(default_factory=dict)
    steps: dict[str, tuple[uuid.UUID, str]] = field(default_factory=dict)
    #: `(new version, the lane id in its content, the actor reference of the bundle)`.
    version_actors: list[tuple[WorkflowVersion, str, dict[str, Any]]] = field(default_factory=list)


def _time(value: Any) -> datetime:
    """An instant from a bundle; the present when it is not one."""
    return bundle_instant(value) or datetime.now(UTC)


def bundle_instant(value: Any) -> datetime | None:
    """An instant (UTC when no offset is given) from a bundle, or `None` when the value is absent or not one."""
    if not value:
        return None
    try:
        found = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=UTC)


def _text(value: Any) -> str:
    return str(value or "")[:TEXT_MAX]


def import_versions(
    db: Session, workflow: Workflow, entry: dict[str, Any], records: ImportedRecords, users: UserResolver, context: str,
    current_user: User, called: Callable[[Any], uuid.UUID | None],
) -> None:
    """Recreates the versions of an imported workflow, as history only. `called` finds the diagram a call entry names.

    Call once the workflow's diagrams, steps and attachments are written.
    """
    db.flush()
    # A record that only the versions hold is given one id across all of them.
    gone: dict[tuple[str, str], uuid.UUID] = {}

    def resolved(kind: str, known: Mapping[str, uuid.UUID], ref: Any) -> uuid.UUID:
        key = str(ref)
        return known.get(key) or gone.setdefault((kind, key), uuid.uuid4())

    def person(email: Any, role: str) -> str:
        found = users.resolve(email, required=False, context=f"{context} {role}")
        return str(found or current_user.id)

    def content(stored: dict[str, Any], named: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
        """The copy in this import's terms; `named` receives the lanes whose actor is still to be set."""
        diagrams = []
        names: set[str] = set()
        primary_taken = False
        # The steps of this copy that may handle a failure, by bundle ref.
        handlers: dict[str, str] = {}
        for number, d in enumerate(stored.get("diagrams") or [], start=1):
            name = bundle_name(d.get("name"), f"Diagram {number}")
            if name.casefold() in names:
                name = f"{name[:NAME_MAX - 8]} ({number})"
            names.add(name.casefold())
            is_primary = bool(d.get("is_primary")) and not primary_taken
            primary_taken = primary_taken or is_primary
            kind = bundle_value(DiagramKind, d.get("kind"), DiagramKind.WRITTEN.value)
            drawn = kind == DiagramKind.BPMN.value
            own_lanes = list(d.get("lanes") or [])
            lanes = {str(lane.get("ref")): resolved("lane", records.lanes, lane.get("ref")) for lane in own_lanes}
            lane_numbers = {str(lane.get("ref")): number for number, lane in enumerate(own_lanes)}
            blueprint = kind == DiagramKind.SERVICE_BLUEPRINT.value
            own_stages = list(d.get("stages") or []) if blueprint else []
            stages = {
                str(stage.get("ref")): resolved("stage", records.stages, stage.get("ref")) for stage in own_stages
            }
            numbers_of: dict[str, int] = {}
            steps: list[dict[str, Any]] = []
            carried_steps: list[CarriedStep] = []
            for position, s in enumerate(d.get("steps") or []):
                ref = str(s.get("ref"))
                live = records.steps.get(ref)
                step_id, code = live if live else (resolved("step", {}, ref), None)
                numbers_of[ref] = len(steps)
                lane_id = lanes.get(str(s.get("lane_ref")))
                stage_id = stages.get(str(s.get("stage_ref")))
                step_type = bundle_value(StepType, s.get("step_type"), StepType.TASK.value)
                if drawn and step_type not in TAG_BY_TYPE:
                    step_type = StepType.TASK.value
                step_name = bundle_name(s.get("name"), "Step")
                step = {
                    "id": str(step_id), "code": code, "name": step_name,
                    "description": _text(s.get("description")), "step_type": step_type,
                    "position": position, "lane_id": str(lane_id) if lane_id else None,
                    "stage_id": str(stage_id) if stage_id else None,
                    "creator_id": person(s.get("created_by_email"), "step creator"),
                    "created_at": _time(s.get("created_at")).isoformat(), "element_id": None,
                    "publish_key": str(bundle_publish_key(s).get("publish_key", step_id)),
                    "called_diagram_id": str(target) if (target := called(s.get("call"))) else None,
                }
                steps.append(step)
                if can_handle_failure(step_type):
                    handlers[ref] = str(step_id)
                carried_steps.append(CarriedStep(
                    bundle_element_id(s), step_type, step_name, lane_numbers.get(str(s.get("lane_ref"))),
                ))
            carried_flows = [
                CarriedFlow(
                    bundle_element_id(f), numbers_of[str(f.get("source"))], numbers_of[str(f.get("target"))],
                    bundle_value(FlowKind, f.get("flow_kind"), FlowKind.SEQUENCE.value),
                    str(f.get("label") or "")[:NAME_MAX],
                )
                for f in d.get("flows") or []
                if str(f.get("source")) in numbers_of and str(f.get("target")) in numbers_of
            ]
            document: str | None = None
            flow_elements: list[str | None] = [None] * len(carried_flows)
            kept_lanes = [
                {
                    "id": str(lanes[str(lane.get("ref"))]), "name": bundle_name(lane.get("name"), "Lane"),
                    "kind": LaneKind.LANE.value if blueprint
                    else bundle_value(LaneKind, lane.get("kind"), LaneKind.LANE.value),
                    "area": bundle_value(BlueprintArea, lane.get("area"), BlueprintArea.CUSTOMER_ACTIONS.value)
                    if blueprint else None,
                    "position": bundle_position(lane.get("position")), "element_id": None,
                    "publish_key": str(bundle_publish_key(lane).get("publish_key", lanes[str(lane.get("ref"))])),
                    "actor_type": None, "actor_id": None,
                }
                for lane in own_lanes
            ]
            for lane, kept in zip(own_lanes, kept_lanes, strict=True):
                actor = lane.get("actor")
                if isinstance(actor, dict) and actor.get("type") in ACTOR_TYPES:
                    named.append((str(kept["id"]), actor))
            if drawn:
                carried = carried_drawing(bundle_document(d), carried_steps, carried_flows, [
                    CarriedLane(bundle_element_id(lane), str(kept["kind"]), str(kept["name"]))
                    for lane, kept in zip(own_lanes, kept_lanes, strict=True)
                ])
                document, flow_elements = carried.xml, carried.flows
                for step, element_id in zip(steps, carried.steps, strict=True):
                    step["element_id"] = element_id
                kept_lanes = [
                    {
                        "id": kept_lanes[found.source]["id"] if found.source is not None
                        else str(uuid.uuid5(workflow.id, found.element_id)),
                        "name": found.name, "kind": found.kind, "area": None, "position": position,
                        "element_id": found.element_id,
                        "publish_key": kept_lanes[found.source]["publish_key"] if found.source is not None
                        else str(uuid.uuid5(workflow.id, found.element_id)),
                        "actor_type": None, "actor_id": None,
                    }
                    for position, found in enumerate(carried.lanes)
                ]
                for step, lane_number in zip(steps, carried.step_lanes, strict=True):
                    if lane_number is not None:
                        step["lane_id"] = kept_lanes[lane_number]["id"]
            diagrams.append({
                "id": str(resolved("diagram", records.diagrams, d.get("ref"))), "name": name, "kind": kind,
                "position": number - 1, "is_primary": is_primary, "diagram_xml": document,
                "publish_key": str(bundle_publish_key(d).get("publish_key", resolved("diagram", records.diagrams, d.get("ref")))),
                "lanes": kept_lanes,
                "stages": [
                    {
                        "id": str(stages[str(stage.get("ref"))]), "name": bundle_name(stage.get("name"), "Stage"),
                        "position": bundle_position(stage.get("position")),
                        "publish_key": str(bundle_publish_key(stage).get("publish_key", stages[str(stage.get("ref"))])),
                    }
                    for stage in own_stages
                ],
                "steps": steps,
                "flows": [
                    {
                        "source_step_id": steps[f.source]["id"], "target_step_id": steps[f.target]["id"],
                        "flow_kind": f.kind, "label": f.label, "element_id": element_id,
                    }
                    for f, element_id in zip(carried_flows, flow_elements, strict=True)
                    if (element_id is not None or not drawn)
                    and not (f.kind == FlowKind.FAILURE.value and (
                        f.source == f.target
                        or link_problem(f.kind, steps[f.source]["step_type"], steps[f.target]["step_type"])
                    ))
                ],
            })
        source = records.workflows.get(str(stored.get("derived_from_ref")))
        default_failure = _text(stored.get("default_failure_description"))
        return {
            "title": bundle_name(stored.get("title"), workflow.title),
            "purpose": carried_pictures(db, PICTURES, workflow.id, _text(stored.get("purpose"))),
            "description": carried_pictures(db, PICTURES, workflow.id, _text(stored.get("description"))),
            "perspective": bundle_value(Perspective, stored.get("perspective"), Perspective.CURRENT.value),
            "lane_label": bundle_value(LaneLabel, stored.get("lane_label"), LaneLabel.NAME.value),
            "default_failure_description": carried_pictures(db, PICTURES, workflow.id, default_failure),
            "default_failure_step_id": (
                handlers.get(str(stored.get("default_failure_step"))) if default_failure.strip() else None
            ),
            "derived_from_workflow_id": str(source) if source and source != workflow.id else None,
            "diagrams": diagrams,
        }

    numbers: dict[int, WorkflowVersion] = {}
    for found in entry.get("versions") or []:
        number = found.get("version_no")
        if not isinstance(number, int) or number < 1 or number in numbers:
            continue
        named: list[tuple[str, dict[str, Any]]] = []
        version = WorkflowVersion(
            workflow_id=workflow.id, version_no=number,
            event=bundle_value(VersionEvent, found.get("event"), VersionEvent.SAVED.value),
            comment=str(found.get("comment") or "")[:COMMENT_MAX], content=content(found.get("content") or {}, named),
            created_by=uuid.UUID(person(found.get("created_by_email"), "version author")),
            created_at=_time(found.get("created_at")),
        )
        db.add(version)
        numbers[number] = version
        records.version_actors.extend((version, lane_id, actor) for lane_id, actor in named)
    db.flush()


def set_version_actors(
    wanted: Sequence[tuple[WorkflowVersion, str, dict[str, Any]]], lookup: Callable[[Any], uuid.UUID | None],
) -> None:
    """Names, in each imported version's content, the imported records its lanes referred to."""
    contents: dict[uuid.UUID, tuple[WorkflowVersion, dict[str, Any]]] = {}
    for version, lane_id, actor in wanted:
        found = lookup(actor)
        if found is None:
            continue
        _, content = contents.setdefault(version.id, (version, copy.deepcopy(version.content)))
        for diagram in content["diagrams"]:
            for lane in diagram["lanes"]:
                if lane["id"] == lane_id:
                    lane["actor_type"], lane["actor_id"] = actor["type"], str(found)
    for version, content in contents.values():
        version.content = content


def reset_versions(entry: dict[str, Any], *, keep_history: bool) -> None:
    """Removes what a bundle entry's history says was approved: it either goes (a template) or no longer records an
    activation."""
    if not keep_history:
        entry["versions"] = []
        return
    for version in entry.get("versions") or []:
        if version.get("event") == VersionEvent.ACTIVATED.value:
            version["event"] = VersionEvent.SAVED.value
