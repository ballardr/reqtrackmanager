"""
Module: modules.workflow_capture.export_versions

Carries a workflow's one step set in the project and organisation bundles, live and in its kept versions.

Responsibilities:
- `bundle_sections`: a stored content document (live rows or a version) as the bundle's lanes, areas, stages, steps
  and connections.
- `rebuild`: the inverse for untrusted input: a bundle's sections as a content document with ids the import chose.
- `export_versions` / `import_versions`: each workflow's versions out of and back into the bundle.
- `export_calls` and `bundle_publish_key`: the call and publish fields the live entries share with the versions.
- `reset_versions`: what a template, or an organisation that does not keep imported approval state, leaves of them.

Design decisions:
- Live entries and versions share one bundle shape, so one function writes it and one rebuilds it.
- Which version was being served does not travel: an import serves none.
- A lane's actor is written as the bundle's reference to the record and set after every module has run
  (`set_version_actors`).
- A version names lanes, areas, stages and steps by the same refs the live entries use, so an imported version refers to
  the imported records. One that no longer exists keeps a ref of its own and gets a new id on import; a deleted step has
  no code there, so restoring it numbers it afresh.
- A call travels by the called workflow's ref, or by title for an organisation's workflow; another project's is only
  marked.
- A person travels as an email address. A source workflow outside the bundle is not carried in a version, and the
  workflow a publish made a version from is written for information only.
- A bundle is untrusted input: the content is rebuilt field by field, counts and names are cut to their limits, unknown
  enum values take the default, a parent that would make a cycle, a pool or area that does not resolve and a connection
  that BPMN does not allow are dropped, and siblings are numbered afresh.

Dependencies: this module's models, `bpmn_notation`, `outline` and `records`; core `services.bundle_common`, `markdown_images`.
"""

from __future__ import annotations

import copy
import enum
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import drawing_places, outline, workflow_types
from app.modules.workflow_capture.bpmn_notation import link_problem
from app.modules.workflow_capture.constants import (
    ACTOR_TYPES,
    COMMENT_MAX,
    MAX_AREAS,
    MAX_FLOWS,
    MAX_LANES,
    MAX_STAGES,
    MAX_STEPS,
    NAME_MAX,
    TEXT_MAX,
)
from app.modules.workflow_capture.enums import (
    APPROVAL_EVENTS,
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    EventTrigger,
    FlowKind,
    FlowRole,
    LaneKind,
    LaneLabel,
    LineNames,
    StepType,
    VersionEvent,
    ViewKind,
)
from app.modules.workflow_capture.long_text import PICTURES
from app.modules.workflow_capture.models import Workflow, WorkflowVersion
from app.modules.workflow_capture.records import can_handle_failure
from app.services.bundle_common import UserResolver
from app.services.import_names import fit_name
from app.services.markdown_images import carried_pictures


def bundle_name(value: Any, default: str) -> str:
    """A name from a bundle: trimmed and cut to the column, `default` when blank, with an import warning for either."""
    return fit_name(str(value or "").strip(), Workflow.title, what="Workflow", placeholder=default)


def bundle_value(enum_class: type[enum.Enum], value: Any, default: str) -> str:
    """An enum value from a bundle (a legacy spelling the enum still reads counts), `default` when it is not one."""
    try:
        return str(enum_class(value).value)
    except (ValueError, TypeError):
        return default


def bundle_position(value: Any) -> int:
    """A non-negative position from a bundle."""
    return value if isinstance(value, int) and value >= 0 else 0


def bundle_publish_key(entry: Mapping[str, Any]) -> dict[str, uuid.UUID]:
    """The `publish_key` a bundle entry carries; none leaves the new record its own."""
    try:
        return {"publish_key": uuid.UUID(str(entry["publish_key"]))}
    except (KeyError, ValueError):
        return {}


def export_calls(db: Session, target_ids: Collection[uuid.UUID], own: Collection[uuid.UUID]) -> dict[str, dict[str, Any]]:
    """How the bundle names each called workflow.

    Args:
        db: Active session (read only).
        target_ids: The called workflows.
        own: The workflows the bundle holds.

    Returns:
        `{workflow id: entry}`. A workflow the bundle holds is named by its ref (its code); an organisation's also by its
        title, so it is found where the bundle's copy of it is not; another project's is only marked, because the person
        exporting may not be able to open it. A workflow that no longer exists has no entry.
    """
    found: dict[str, dict[str, Any]] = {}
    if not target_ids:
        return found
    rows = db.execute(
        select(Workflow.id, Workflow.unique_code, Workflow.title, Workflow.organization_id, Workflow.project_id)
        .where(Workflow.id.in_(set(target_ids))).order_by(Workflow.id)
    )
    for workflow_id, code, title, organization_id, project_id in rows:
        entry: dict[str, Any] = {"workflow_ref": code} if workflow_id in own else {}
        if organization_id is not None and project_id is None:
            entry["organization_workflow"] = title
        found[str(workflow_id)] = entry or {"outside_project": True}
    return found


@dataclass(frozen=True)
class Refs:
    """The bundle refs of the records of one export, by id. A record that is not in the export (one only a version holds)
    has the ref its entry names, or its id.

    Attributes:
        lanes / areas / stages / steps: `{id: ref}`.
    """

    lanes: Mapping[str, str]
    areas: Mapping[str, str]
    stages: Mapping[str, str]
    steps: Mapping[str, str]


def bundle_sections(
    stored: Mapping[str, Any], refs: Refs, *, calls: Mapping[str, dict[str, Any]], emails: Mapping[str, str],
    actor_entries: Mapping[tuple[str | None, str], dict[str, Any]],
    step_extra: Callable[[str], dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """A content document as the bundle's sections.

    Args:
        stored: A content document (`versions.content_of`, or one built from rows by the same entry functions).
        refs: The refs of the records the export holds.
        calls: `export_calls`.
        emails: `{user id: email}` for the steps' creators.
        actor_entries: The bundle reference of each lane actor.
        step_extra: Adds fields to a step's entry, given the step's id.

    Returns:
        `(sections, {step id: ref})`.
    """
    lane_ref = {lane["id"]: refs.lanes.get(lane["id"], lane["id"]) for lane in stored["lanes"]}
    area_ref = {a["id"]: refs.areas.get(a["id"], a["id"]) for a in stored["areas"]}
    stage_ref = {stage["id"]: refs.stages.get(stage["id"], stage["id"]) for stage in stored["stages"]}
    step_ref = {s["id"]: refs.steps.get(s["id"]) or s["code"] or s["id"] for s in stored["steps"]}
    sections = {
        "hidden_views": list(stored.get("hidden_views") or []),
        "places": drawing_places.to_entries(stored.get("drawing_places") or {}, {**lane_ref, **step_ref}),
        "lanes": [
            {
                "ref": lane_ref[lane["id"]], "name": lane["name"], "kind": lane["kind"], "position": lane["position"],
                "pool": lane_ref.get(lane["pool_id"]) if lane["pool_id"] else None,
                "area": area_ref.get(lane["area_id"]) if lane["area_id"] else None,
                "publish_key": lane.get("publish_key"),
                "actor": actor_entries.get((lane.get("actor_type"), str(lane.get("actor_id")))),
            }
            for lane in stored["lanes"]
        ],
        "areas": [
            {
                "ref": area_ref[a["id"]], "name": a["name"], "position": a["position"], "line_above": a["line_above"],
                "line_label": a["line_label"], "publish_key": a.get("publish_key"),
            }
            for a in stored["areas"]
        ],
        "stages": [
            {
                "ref": stage_ref[stage["id"]], "name": stage["name"], "position": stage["position"],
                "publish_key": stage.get("publish_key"),
            }
            for stage in stored["stages"]
        ],
        "steps": [
            {
                "ref": step_ref[s["id"]], "name": s["name"], "description": s["description"], "step_type": s["step_type"],
                "flow_role": s.get("flow_role", FlowRole.AUTOMATIC.value),
                "trigger": s.get("trigger", EventTrigger.NONE.value), "trigger_detail": s.get("trigger_detail", ""),
                "position": s["position"], "parent": step_ref.get(s["parent_id"]) if s.get("parent_id") else None,
                "lane_ref": lane_ref.get(s["lane_id"]) if s["lane_id"] else None,
                "stage_ref": stage_ref.get(s["stage_id"]) if s["stage_id"] else None,
                "bpmn_x": s.get("bpmn_x"), "bpmn_y": s.get("bpmn_y"), "publish_key": s.get("publish_key"),
                "created_by_email": emails.get(s["creator_id"]), "created_at": s["created_at"],
                "call": calls.get(s["called_workflow_id"]) if s.get("called_workflow_id") else None,
                **(step_extra(s["id"]) if step_extra else {}),
            }
            for s in stored["steps"]
        ],
        "flows": [
            {
                "source": step_ref[f["source_step_id"]], "target": step_ref[f["target_step_id"]],
                "flow_kind": f["flow_kind"], "label": f["label"],
            }
            for f in stored["flows"]
            if f["source_step_id"] in step_ref and f["target_step_id"] in step_ref
        ],
    }
    return sections, step_ref


def export_versions(
    db: Session, workflows: Sequence[Workflow], *, bundle_refs: Refs,
    own_workflow_ids: Collection[uuid.UUID], actor_entries: Mapping[tuple[str | None, str], dict[str, Any]],
) -> dict[uuid.UUID, dict[str, Any]]:
    """`{workflow id: {"versions": [...]}}` in a fixed number of statements."""
    ids = [w.id for w in workflows]
    kept = list(db.scalars(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id.in_(ids))
        .order_by(WorkflowVersion.workflow_id, WorkflowVersion.version_no)
    )) if ids else []
    people = {v.created_by for v in kept} | {
        uuid.UUID(step["creator_id"]) for v in kept for step in v.content["steps"]
    }
    emails = {
        str(u.id): u.email for u in db.scalars(select(User).where(User.id.in_(people)).order_by(User.id))
    } if people else {}
    calls = export_calls(db, [
        uuid.UUID(step["called_workflow_id"]) for v in kept for step in v.content["steps"] if step.get("called_workflow_id")
    ], own_workflow_ids)

    def content(version: WorkflowVersion) -> dict[str, Any]:
        stored = version.content
        sections, step_ref_of = bundle_sections(stored, bundle_refs, calls=calls, emails=emails, actor_entries=actor_entries)
        return {
            "title": stored["title"], "purpose": stored["purpose"], "description": stored["description"],
            "lane_label": stored.get("lane_label"), "type_name": stored.get("type_name"),
            "line_names": stored.get("line_names"), "connection_routing": stored.get("connection_routing"),
            "boundary_symbol": stored.get("boundary_symbol"), "boundary_position": stored.get("boundary_position"),
            "default_failure_description": stored["default_failure_description"],
            "default_failure_step": (
                step_ref_of.get(stored["default_failure_step_id"]) if stored["default_failure_step_id"] else None
            ),
            **sections,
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
    lanes: dict[str, uuid.UUID] = field(default_factory=dict)
    areas: dict[str, uuid.UUID] = field(default_factory=dict)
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


def _dicts(value: Any, limit: int) -> list[dict[str, Any]]:
    """The mappings among a bundle's list, at most `limit` of them."""
    return [found for found in (value if isinstance(value, list) else []) if isinstance(found, dict)][:limit]


@dataclass(frozen=True)
class Alloc:
    """Chooses the id of each record the content refers to.

    Attributes:
        lane / area / stage: `ref -> id`.
        step: `ref -> (id, code)`; the code is `None` for a step that has none yet.
    """

    lane: Callable[[str], uuid.UUID]
    area: Callable[[str], uuid.UUID]
    stage: Callable[[str], uuid.UUID]
    step: Callable[[str], tuple[uuid.UUID, str | None]]


@dataclass
class Rebuilt:
    """A bundle's sections as a content document.

    Attributes:
        content: `lanes`, `areas`, `stages`, `steps`, `flows` and `hidden_views`, as `versions.content_of` holds them.
        handlers: `{step ref: step id}` for the steps that may handle a failure.
        step_ids: `{step ref: step id}` for every step kept.
        step_entries: `{step ref: its bundle entry}`.
        actors: `(lane id, actor reference)` for each lane whose actor is still to be set.
        calls: `(step id, call entry)` for each step whose call is still to be made.
        dropped_flows: How many connections of the bundle were left out because they name a missing step or break a rule.
    """

    content: dict[str, Any]
    handlers: dict[str, str] = field(default_factory=dict)
    step_ids: dict[str, str] = field(default_factory=dict)
    step_entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    actors: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    calls: list[tuple[str, Any]] = field(default_factory=list)
    dropped_flows: int = 0


def _unique_names(entries: Iterable[dict[str, Any]]) -> None:
    """Gives each entry a name no earlier one has, ignoring case."""
    taken: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        name = entry["name"]
        if name.casefold() in taken:
            name = f"{name[:NAME_MAX - 8]} ({number})"
        taken.add(name.casefold())
        entry["name"] = name


def _outline_positions(steps: list[dict[str, Any]]) -> None:
    """Numbers siblings 0, 1, 2 in the order their entries give, and cuts a parent that is missing, the step itself or
    part of a cycle."""
    by_id = {s["id"]: s for s in steps}
    for step in steps:
        seen = {step["id"]}
        walker: dict[str, Any] | None = step
        while walker is not None and walker["parent_id"] is not None:
            parent = by_id.get(walker["parent_id"])
            if parent is None or parent["id"] in seen:
                walker["parent_id"] = None
                break
            seen.add(parent["id"])
            walker = parent
    groups: dict[str | None, list[dict[str, Any]]] = {}
    for step in sorted(steps, key=lambda s: s["position"]):
        groups.setdefault(step["parent_id"], []).append(step)
    for siblings in groups.values():
        for number, step in enumerate(siblings):
            step["position"] = number


def rebuild(
    bundle: Mapping[str, Any], alloc: Alloc, *, creator: Callable[[Any, str], uuid.UUID],
    called: Callable[[Any], uuid.UUID | None] | None = None,
) -> Rebuilt:
    """A bundle's lanes, areas, stages, steps and connections as a content document, from untrusted input.

    Args:
        bundle: A workflow entry or the content of a version.
        alloc: The ids the records are given.
        creator: The user a step's creator email names, given the email and a role for messages.
        called: Finds the workflow a call entry names; without it the calls are only listed in `Rebuilt.calls`.
    """
    areas: list[dict[str, Any]] = []
    area_ids: dict[str, str] = {}
    for number, entry in enumerate(_dicts(bundle.get("areas"), MAX_AREAS), start=1):
        ref = str(entry.get("ref"))
        if ref in area_ids:
            continue
        area_id = alloc.area(ref)
        area_ids[ref] = str(area_id)
        areas.append({
            "id": str(area_id), "name": bundle_name(entry.get("name"), f"Area {number}"),
            "position": bundle_position(entry.get("position")), "line_above": bool(entry.get("line_above")),
            "line_label": str(entry.get("line_label") or "")[:NAME_MAX],
            "publish_key": str(bundle_publish_key(entry).get("publish_key", area_id)),
        })
    _unique_names(areas)

    stages: list[dict[str, Any]] = []
    stage_ids: dict[str, str] = {}
    for number, entry in enumerate(_dicts(bundle.get("stages"), MAX_STAGES), start=1):
        ref = str(entry.get("ref"))
        if ref in stage_ids:
            continue
        stage_id = alloc.stage(ref)
        stage_ids[ref] = str(stage_id)
        stages.append({
            "id": str(stage_id), "name": bundle_name(entry.get("name"), f"Stage {number}"),
            "position": bundle_position(entry.get("position")),
            "publish_key": str(bundle_publish_key(entry).get("publish_key", stage_id)),
        })

    lane_entries = _dicts(bundle.get("lanes"), MAX_LANES)
    lane_ids: dict[str, str] = {}
    pools: set[str] = set()
    for entry in lane_entries:
        ref = str(entry.get("ref"))
        if ref in lane_ids:
            continue
        lane_ids[ref] = str(alloc.lane(ref))
        if bundle_value(LaneKind, entry.get("kind"), LaneKind.LANE.value) == LaneKind.POOL.value:
            pools.add(ref)
    lanes: list[dict[str, Any]] = []
    actors: list[tuple[str, dict[str, Any]]] = []
    done: set[str] = set()
    for entry in lane_entries:
        ref = str(entry.get("ref"))
        if ref in done:
            continue
        done.add(ref)
        is_pool = ref in pools
        pool = str(entry.get("pool"))
        lanes.append({
            "id": lane_ids[ref], "name": bundle_name(entry.get("name"), "Lane"),
            "kind": LaneKind.POOL.value if is_pool else LaneKind.LANE.value,
            "pool_id": lane_ids[pool] if not is_pool and pool in pools else None,
            "area_id": area_ids.get(str(entry.get("area"))) if not is_pool else None,
            "position": bundle_position(entry.get("position")),
            "publish_key": str(bundle_publish_key(entry).get("publish_key", lane_ids[ref])),
            "actor_type": None, "actor_id": None,
        })
        actor = entry.get("actor")
        if isinstance(actor, dict) and actor.get("type") in ACTOR_TYPES:
            actors.append((lane_ids[ref], actor))

    steps: list[dict[str, Any]] = []
    handlers: dict[str, str] = {}
    step_ids: dict[str, str] = {}
    step_entries: dict[str, dict[str, Any]] = {}
    calls: list[tuple[str, Any]] = []
    for entry in _dicts(bundle.get("steps"), MAX_STEPS):
        ref = str(entry.get("ref"))
        if ref in step_ids:
            continue
        step_id, code = alloc.step(ref)
        step_ids[ref] = str(step_id)
        step_entries[ref] = entry
        step_type = bundle_value(StepType, entry.get("step_type"), StepType.TASK.value)
        flow_role = (
            bundle_value(FlowRole, entry.get("flow_role"), FlowRole.AUTOMATIC.value)
            if step_type == StepType.EVENT.value else FlowRole.AUTOMATIC.value
        )
        trigger = (
            bundle_value(EventTrigger, entry.get("trigger"), EventTrigger.NONE.value)
            if step_type == StepType.EVENT.value else EventTrigger.NONE.value
        )
        trigger_detail = str(entry.get("trigger_detail") or "").strip()[:NAME_MAX] if trigger != EventTrigger.NONE.value else ""
        x, y = entry.get("bpmn_x"), entry.get("bpmn_y")
        placed = isinstance(x, int) and isinstance(y, int) and not isinstance(x, bool) and not isinstance(y, bool)
        steps.append({
            "id": str(step_id), "code": code, "name": bundle_name(entry.get("name"), "Step"),
            "description": _text(entry.get("description")), "step_type": step_type, "flow_role": flow_role,
            "trigger": trigger, "trigger_detail": trigger_detail, "position": bundle_position(entry.get("position")),
            "parent_id": None,
            "lane_id": lane_ids.get(str(entry.get("lane_ref"))), "stage_id": stage_ids.get(str(entry.get("stage_ref"))),
            "creator_id": str(creator(entry.get("created_by_email"), "step creator")),
            "created_at": _time(entry.get("created_at")).isoformat(),
            "called_workflow_id": None,
            "bpmn_x": x if placed else None, "bpmn_y": y if placed else None,
            "publish_key": str(bundle_publish_key(entry).get("publish_key", step_id)),
        })
        if can_handle_failure(step_type):
            handlers[ref] = str(step_id)
        if entry.get("call"):
            calls.append((str(step_id), entry["call"]))
    by_id = {s["id"]: s for s in steps}
    for ref, entry in step_entries.items():
        if entry.get("parent"):
            by_id[step_ids[ref]]["parent_id"] = step_ids.get(str(entry["parent"]))
    _outline_positions(steps)
    if called is not None:
        for step_id_text, call in calls:
            target = called(call)
            by_id[step_id_text]["called_workflow_id"] = str(target) if target else None

    content: dict[str, Any] = {
        "lanes": lanes, "areas": areas, "stages": stages, "steps": steps, "flows": [],
        "hidden_views": _hidden_views(bundle.get("hidden_views")),
        "drawing_places": drawing_places.from_entries(bundle.get("places"), step_ids, lane_ids),
    }
    inputs = outline.inputs_of_content(content)
    resolved = outline.resolve(*inputs)
    effective = resolved.effective
    calling = {step_id for step_id, _ in calls}
    parents = {s["parent_id"] for s in steps}
    kinds = {
        s["id"]: outline.derived_type(
            s["step_type"], calls=s["id"] in calling, has_children=s["id"] in parents,
            event_look=resolved.event_looks.get(s["id"]),
        )
        for s in steps
    }
    seen: set[tuple[str, str, str]] = set()
    dropped = 0
    for entry in _dicts(bundle.get("flows"), MAX_FLOWS):
        start, end = step_ids.get(str(entry.get("source"))), step_ids.get(str(entry.get("target")))
        kind = bundle_value(FlowKind, entry.get("flow_kind"), FlowKind.SEQUENCE.value)
        label = str(entry.get("label") or "")[:NAME_MAX]
        if start is None or end is None or (start, end, kind) in seen:
            dropped += 1
            continue
        same_pool = effective[start].pool_id == effective[end].pool_id
        if (kind == FlowKind.FAILURE.value and start == end) or link_problem(
            kind, kinds[start], kinds[end], label, same_pool=same_pool,
        ):
            dropped += 1
            continue
        seen.add((start, end, kind))
        content["flows"].append({"source_step_id": start, "target_step_id": end, "flow_kind": kind, "label": label})
    return Rebuilt(content, handlers, step_ids, step_entries, actors, calls, dropped)


def _hidden_views(value: Any) -> list[str]:
    """The hidden views of a bundle: known kinds only, and never all of them."""
    known = {member.value for member in ViewKind}
    hidden = sorted({v for v in (value if isinstance(value, list) else []) if v in known})
    return hidden if len(hidden) < len(known) else []


def import_versions(
    db: Session, workflow: Workflow, entry: dict[str, Any], records: ImportedRecords, users: UserResolver, context: str,
    current_user: User, called: Callable[[Any], uuid.UUID | None],
) -> None:
    """Recreates the versions of an imported workflow, as history only. `called` finds the workflow a call entry names.

    Call once the workflow's records and attachments are written.
    """
    db.flush()
    owner = workflow_types.owner_of(db, workflow)
    # A record that only the versions hold is given one id across all of them.
    gone: dict[tuple[str, str], uuid.UUID] = {}

    def resolved(kind: str, known: Mapping[str, uuid.UUID], ref: str) -> uuid.UUID:
        return known.get(ref) or gone.setdefault((kind, ref), uuid.uuid4())

    def person(email: Any, role: str) -> uuid.UUID:
        found = users.resolve(email, required=False, context=f"{context} {role}")
        return found or current_user.id

    def step(ref: str) -> tuple[uuid.UUID, str | None]:
        live = records.steps.get(ref)
        return live if live else (resolved("step", {}, ref), None)

    alloc = Alloc(
        lane=lambda ref: resolved("lane", records.lanes, ref), area=lambda ref: resolved("area", records.areas, ref),
        stage=lambda ref: resolved("stage", records.stages, ref), step=step,
    )

    def content(stored: dict[str, Any], named: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
        """The copy in this import's terms; `named` receives the lanes whose actor is still to be set."""
        built = rebuild(stored, alloc, creator=person, called=called)
        named.extend(built.actors)
        default_failure = _text(stored.get("default_failure_description"))
        type_name = str(stored.get("type_name") or "").strip() or None
        typed = workflow_types.columns_for_name(db, owner, type_name) if type_name else None
        return {
            "type_name": type_name,
            "project_type_id": str(typed["project_type_id"]) if typed and typed["project_type_id"] else None,
            "org_type_id": str(typed["org_type_id"]) if typed and typed["org_type_id"] else None,
            "title": bundle_name(stored.get("title"), workflow.title),
            "purpose": carried_pictures(db, PICTURES, workflow.id, _text(stored.get("purpose"))),
            "description": carried_pictures(db, PICTURES, workflow.id, _text(stored.get("description"))),
            "lane_label": bundle_value(LaneLabel, stored.get("lane_label"), LaneLabel.NAME.value),
            "line_names": bundle_value(LineNames, stored.get("line_names"), LineNames.HEADER.value),
            "connection_routing": bundle_value(
                ConnectionRouting, stored.get("connection_routing"), ConnectionRouting.MERGE.value),
            "boundary_symbol": bundle_value(BoundarySymbol, stored.get("boundary_symbol"), BoundarySymbol.CROSS.value),
            "boundary_position": bundle_value(
                BoundaryPosition, stored.get("boundary_position"), BoundaryPosition.ON_EDGE.value),
            "default_failure_description": carried_pictures(db, PICTURES, workflow.id, default_failure),
            "default_failure_step_id": (
                built.handlers.get(str(stored.get("default_failure_step"))) if default_failure.strip() else None
            ),
            **built.content,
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
            created_by=person(found.get("created_by_email"), "version author"),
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
        for lane in content["lanes"]:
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
        if version.get("event") in (event.value for event in APPROVAL_EVENTS):
            version["event"] = VersionEvent.SAVED.value
