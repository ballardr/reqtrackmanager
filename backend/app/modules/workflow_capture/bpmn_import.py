"""
Module: modules.workflow_capture.bpmn_import

Reading a BPMN 2.0 file into a new draft workflow: a preview of what it would create and leave out, then the workflow.

Responsibilities:
- `plan`: parse an untrusted file and turn it into a workflow's content (pools, lanes, steps, connections) and a preview.
- `apply`: create the draft workflow from a plan, through the same writer a restore uses.

Design decisions:
- An import always makes a new draft workflow; it never changes an existing one. Nothing of the file is stored: its
  positions are discarded (the picture is laid out again), and what a workflow has no field for is counted in the preview
  and left out (event definitions, calls to other processes, vendor elements, groups, data stores).
- Steps are ordered by a depth-first walk from the start event over sequence and failure connections in document order, then
  any left over in document order, one pool at a time; a note follows the step it is joined to. A sub-process's contents
  become its child steps. A call activity or a sub-process becomes a task (a step with children is a sub-process).
- A connection is stored only where the order of the steps would not imply it, so the stored workflow draws what the file
  drew. Where the order implies a connection the file does not have, the preview says how many.
- Start and end events this application wrote as automatic (`bpmn_export.AUTOMATIC_ID_PREFIXES`) are left automatic.
- The content goes through `export_versions.rebuild`, which limits sizes, makes names unique, cuts parent cycles and drops
  connections the notation does not allow, as it does for a bundle.
- The file's text is never logged or audited; the audit event carries counts.

Dependencies: `bpmn_xml`, `bpmn_export`, `export_versions`, `outline`, `restore`, `versions`; core `services.audit`,
`services.sequences`, `services.principals`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models.principal import PrincipalType
from app.models.user import User
from app.modules.workflow_capture import outline, restore, versions
from app.modules.workflow_capture._shared import RecordOwner, require_author
from app.modules.workflow_capture.bpmn_export import AUTOMATIC_ID_PREFIXES
from app.modules.workflow_capture.bpmn_notation import ROLE_OF_DRAWN
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, BpmnError, Container, Link, Node
from app.modules.workflow_capture.constants import (
    NAME_MAX,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import (
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    FlowKind,
    FlowRole,
    LaneKind,
    LaneLabel,
    LineNames,
    Perspective,
    StepType,
    VersionEvent,
    WorkflowStatus,
)
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.export_versions import Alloc, rebuild
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import BpmnImportPreview, DroppedOut
from app.services.audit import log_event
from app.services.principals import PrincipalRef, principal_columns
from app.services.sequences import generate_unique_code

_DEFAULT_TITLE = "Imported BPMN workflow"
#: Step types that a workflow has no type for, and what they are read as.
_READ_AS = {
    "call_activity": StepType.TASK.value, "sub_process": StepType.TASK.value, "start_event": StepType.EVENT.value,
    "intermediate_event": StepType.EVENT.value, "end_event": StepType.EVENT.value,
}
_NOT_IN_THE_FLOW = frozenset({StepType.ANNOTATION.value, StepType.DATA_OBJECT.value})
_FOLLOWING = frozenset({FlowKind.SEQUENCE.value, FlowKind.FAILURE.value})


@dataclass
class Plan:
    """A file read: the content to create and what the preview says.

    Attributes:
        title: The new workflow's title.
        content: `lanes`, `areas`, `stages`, `steps`, `flows` and `hidden_views`, as `versions.content_of` holds them.
        preview: What the import would create and leave out.
    """

    title: str
    content: dict[str, Any]
    preview: BpmnImportPreview


def _back_edges(roots: list[str], following: dict[str, list[str]]) -> set[tuple[str, str]]:
    """The connections that close a cycle: those a depth-first walk from `roots` (then from what is left, in the order of
    `following`) finds leading to a step it is still inside."""
    state: dict[str, int] = {}
    found: set[tuple[str, str]] = set()
    for root in [*roots, *following]:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(following[root]))]
        while stack:
            node, targets = stack[-1]
            for target in targets:
                if state.get(target) == 1:
                    found.add((node, target))
                elif target not in state:
                    state[target] = 1
                    stack.append((target, iter(following[target])))
                    break
            else:
                state[node] = 2
                stack.pop()
    return found


def _walk(group: list[Node], links: list[Link]) -> list[Node]:
    """The nodes of one group in outline order: from the start events along sequence and failure connections, a step
    after every step that leads to it (a cycle's closing connection excepted), a branch finished before the next begins;
    then what that did not reach in document order. A note or data object follows the step it is joined to."""
    ids = {n.id for n in group}
    following: dict[str, list[str]] = {n.id: [] for n in group}
    for link in links:
        if link.kind in _FOLLOWING and link.source in ids and link.target in ids and link.target not in following[link.source]:
            following[link.source].append(link.target)
    by_id = {n.id: n for n in group}
    flowing = [n for n in group if n.step_type not in _NOT_IN_THE_FLOW]
    roots = [n for n in flowing if n.step_type == "start_event"] + [n for n in flowing if n.step_type != "start_event"]
    flowing_ids = {n.id for n in flowing}
    for source in following:
        following[source] = [t for t in following[source] if t in flowing_ids and source in flowing_ids]
    closing = _back_edges([n.id for n in roots], following)
    before: dict[str, set[str]] = {n.id: set() for n in flowing}
    for source, targets in following.items():
        for target in targets:
            if (source, target) not in closing:
                before[target].add(source)
    seen: set[str] = set()
    walked: list[Node] = []
    for root in roots:
        # A step waits for every step before it; one whose steps are never reached is taken when its turn comes.
        stack = [(root.id, root.step_type == "start_event" or not before[root.id])]
        while stack:
            current, forced = stack.pop()
            if current in seen or (not forced and not before[current] <= seen):
                continue
            seen.add(current)
            walked.append(by_id[current])
            stack.extend((target, False) for target in reversed(following[current]) if (current, target) not in closing)
    leftover = [n for n in flowing if n.id not in seen]
    for root in leftover:
        stack = [(root.id, True)]
        while stack:
            current, forced = stack.pop()
            if current in seen or (not forced and not before[current] <= seen):
                continue
            seen.add(current)
            walked.append(by_id[current])
            stack.extend((target, False) for target in reversed(following[current]) if (current, target) not in closing)
    joined: dict[str, list[Node]] = {}
    loose: list[Node] = []
    for note in (n for n in group if n.step_type in _NOT_IN_THE_FLOW):
        other = next((
            (link.target if link.source == note.id else link.source) for link in links
            if link.kind == FlowKind.ASSOCIATION.value and note.id in (link.source, link.target)
            and (link.target if link.source == note.id else link.source) in seen
        ), None)
        if other is None:
            loose.append(note)
        else:
            joined.setdefault(other, []).append(note)
    ordered: list[Node] = []
    for node in walked:
        ordered.append(node)
        ordered.extend(joined.get(node.id, []))
    return ordered + loose


def _place_key(node: Node, containers: dict[str, Container]) -> str | None:
    """The pool a top-level node is in, or `None`."""
    if node.lane is None:
        return None
    found = containers.get(node.lane)
    return None if found is None else found.pool


def _bundle(doc: BpmnDocument, title: str) -> dict[str, Any]:
    """The file as a bundle entry `export_versions.rebuild` reads."""
    containers = doc.containers()
    by_container = {c.id: c for c in containers}
    nodes = [
        n for n in doc.nodes()
        if not (n.id.startswith(AUTOMATIC_ID_PREFIXES) and n.step_type in ("start_event", "end_event"))
    ]
    kept = {n.id for n in nodes}
    links = [link for link in doc.links() if link.source in kept and link.target in kept]
    steps: list[dict[str, Any]] = []

    def add(group: list[Node], parent: str | None) -> None:
        for position, node in enumerate(group):
            steps.append({
                "ref": node.id, "name": node.name, "description": node.description,
                "step_type": _READ_AS.get(node.step_type, node.step_type),
                "flow_role": ROLE_OF_DRAWN.get(node.step_type, FlowRole.AUTOMATIC.value), "position": position,
                "parent": parent,
                "lane_ref": node.lane if parent is None else None,
            })

    top_nodes = [n for n in nodes if n.parent is None]
    top: list[Node] = []
    for pool in [None, *[c.id for c in containers if c.kind == LaneKind.POOL.value]]:
        group = _walk([n for n in top_nodes if _place_key(n, by_container) == pool], links)
        if pool is None:
            # A step in no pool or lane would continue the place of the step before it, so those come first.
            group = [n for n in group if n.lane is None] + [n for n in group if n.lane is not None]
        top.extend(group)
    add(top, None)
    for parent in sorted({n.parent for n in nodes if n.parent is not None}):
        add(_walk([n for n in nodes if n.parent == parent], links), parent)
    return {
        "title": title,
        "lanes": [
            {
                "ref": c.id, "name": c.name, "kind": c.kind, "position": number,
                "pool": c.pool if c.kind == LaneKind.LANE.value else None,
            }
            for number, c in enumerate(containers)
        ],
        "areas": [], "stages": [], "steps": steps,
        "flows": [
            {"source": link.source, "target": link.target, "flow_kind": link.kind, "label": link.label} for link in links
        ],
        "hidden_views": [],
    }


def _siblings(steps: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The steps that take part in the flow, grouped by parent and in outline order."""
    groups: dict[str | None, list[dict[str, Any]]] = {}
    for step in sorted(steps, key=lambda s: s["position"]):
        if step["step_type"] not in outline.OUTSIDE_THE_FLOW:
            groups.setdefault(step["parent_id"], []).append(step)
    return list(groups.values())


def _without_implied(content: dict[str, Any]) -> dict[str, int]:
    """Removes from `content["flows"]` each connection the order of the steps already implies, and returns the counts
    `{"extra": implied connections the file did not have}`."""
    effective = outline.resolve(*outline.inputs_of_content({**content, "flows": []})).effective
    flows = content["flows"]
    out_sequence: dict[str, int] = {}
    in_sequence: dict[str, int] = {}
    for flow in flows:
        if flow["flow_kind"] == FlowKind.SEQUENCE.value:
            out_sequence[flow["source_step_id"]] = out_sequence.get(flow["source_step_id"], 0) + 1
            in_sequence[flow["target_step_id"]] = in_sequence.get(flow["target_step_id"], 0) + 1
    omit: set[tuple[str, str, str]] = set()
    for group in _siblings(content["steps"]):
        for first, second in zip(group, group[1:], strict=False):
            a, b = first["id"], second["id"]
            if (first["step_type"] == StepType.EVENT.value and first["flow_role"] == FlowRole.END.value) or (
                second["step_type"] == StepType.EVENT.value and second["flow_role"] == FlowRole.START.value
            ):
                continue
            same = effective[a].pool_id == effective[b].pool_id
            if same and out_sequence.get(a, 0) == 1 and in_sequence.get(b, 0) == 1:
                omit.add((a, b, FlowKind.SEQUENCE.value))
            elif not same and out_sequence.get(a, 0) == 0 and in_sequence.get(b, 0) == 0:
                omit.add((a, b, FlowKind.MESSAGE.value))
    wanted = {(f["source_step_id"], f["target_step_id"], f["flow_kind"]) for f in flows}
    content["flows"] = [
        f for f in flows if (f["source_step_id"], f["target_step_id"], f["flow_kind"]) not in omit
    ]
    resolved = outline.resolve(*outline.inputs_of_content(content))
    implied = {(i.source_id, i.target_id, i.kind) for i in resolved.implied}
    return {"extra": len(implied - wanted), "implied": len(implied)}


def plan(text: str, title: str | None = None) -> Plan:
    """Reads a BPMN file.

    Args:
        text: The file's text.
        title: The new workflow's title; omitted, the file's own name, else a standard one.

    Returns:
        The content to create and the preview.

    Raises:
        RuleError: 400 for a file that is too large, not BPMN 2.0, declares entities, or holds too much.
    """
    try:
        doc = BpmnDocument.from_text(text)
        named = (title or "").strip() or doc.title() or _DEFAULT_TITLE
        bundle = _bundle(doc, named[:NAME_MAX])
        dropped = doc.dropped()
        drawn = doc.has_drawing()
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
    built = rebuild(
        bundle, Alloc(
            lane=lambda _ref: uuid.uuid4(), area=lambda _ref: uuid.uuid4(), stage=lambda _ref: uuid.uuid4(),
            step=lambda _ref: (uuid.uuid4(), None),
        ),
        creator=lambda _email, _role: uuid.UUID(int=0),
    )
    content = built.content
    counts = _without_implied(content)
    if built.dropped_flows:
        dropped["connections the notation does not allow"] = built.dropped_flows
    warnings = []
    if counts["extra"]:
        warnings.append(
            f"The order of the steps implies {counts['extra']} connection(s) that the file does not have; "
            "add an explicit connection or move the step to remove one."
        )
    lanes = content["lanes"]
    preview = BpmnImportPreview(
        title=named[:NAME_MAX], pools=sum(1 for lane in lanes if lane["kind"] == LaneKind.POOL.value),
        lanes=sum(1 for lane in lanes if lane["kind"] == LaneKind.LANE.value), steps=len(content["steps"]),
        connections=len(content["flows"]), implied_connections=counts["implied"],
        dropped=[DroppedOut(kind=kind, count=count) for kind, count in dropped.items()],
        positions_discarded=drawn, warnings=warnings,
    )
    return Plan(named[:NAME_MAX], content, preview)


def apply(db: Session, owner: RecordOwner, actor: User, text: str, title: str | None = None) -> tuple[Workflow, BpmnImportPreview]:
    """Creates a draft workflow from a BPMN file. The caller commits.

    Args:
        db: Active session.
        owner: The project or organisation the workflow will belong to.
        actor: Who imports it; they own the workflow.
        text: The file's text.
        title: The new workflow's title.

    Returns:
        The workflow and the preview of what was created and left out.

    Raises:
        RuleError: 400 for a file that cannot be read.
        HTTPException: 403 without both manage permissions.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    require_author(db, actor, owner, STEP_MANAGE_PERMISSION)
    found = plan(text, title)
    content = {
        **found.content, "title": found.title, "purpose": "", "description": "", "perspective": Perspective.CURRENT.value,
        "lane_label": LaneLabel.NAME.value, "line_names": LineNames.HEADER.value,
        "connection_routing": ConnectionRouting.MERGE.value, "boundary_symbol": BoundarySymbol.CROSS.value,
        "boundary_position": BoundaryPosition.ON_EDGE.value, "default_failure_description": "",
        "default_failure_step_id": None,
        "derived_from_workflow_id": None,
    }
    for step in content["steps"]:
        step["creator_id"] = str(actor.id)
    workflow = Workflow(
        **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
        title=found.title, perspective=Perspective.CURRENT.value, status=WorkflowStatus.DRAFT.value, creator_id=actor.id,
        **principal_columns("owner", PrincipalRef(type=PrincipalType.USER, id=actor.id)),
    )
    db.add(workflow)
    db.flush()
    restore.apply_content(db, owner, actor, workflow, content, set(), by="import")
    versions.keep(db, workflow, actor.id, VersionEvent.IMPORTED)
    preview = found.preview
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=workflow.id, action="imported_bpmn", actor_id=actor.id,
        detail={
            "pools": preview.pools, "lanes": preview.lanes, "steps": preview.steps, "connections": preview.connections,
            "dropped": sum(d.count for d in preview.dropped),
        },
        **owner.place,
    )
    db.flush()
    return workflow, preview
