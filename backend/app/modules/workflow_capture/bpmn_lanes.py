"""
Module: modules.workflow_capture.bpmn_lanes

Changes to the pools and lanes of a BPMN document made outside the diagram editor: by the written outline, the lane and
step endpoints, a file import or a bundle.

Responsibilities:
- `add_pool`, `add_lane`, `rename`, `remove`, `reorder`: the pools and lanes, with their shapes.
- `add_step_node` and `move_node`: a step drawn in, or moved to, a pool or lane, with the room it needs.

Design decisions:
- A pool reads from left to right, with its name in a band on its left and its lanes stacked beside the band. Room is made
  by growing a pool and moving what is drawn below it.
- A step moved to another pool changes process. Its sequence connections become message connections and the reverse,
  keeping their ids so their rows keep matching; where the notation allows neither, the move is refused.
- A boundary event moves with its activity. A path from one cannot leave its pool, so a move that would make it do so is
  refused.
- A pool is removed only when it is the only one, whose content then stays, or when nothing is in it.

Dependencies: `bpmn_xml`.
"""

from __future__ import annotations

from typing import Any

from lxml import etree

from app.modules.workflow_capture.bpmn_routing import Box
from app.modules.workflow_capture.bpmn_xml import (
    BPMN,
    MAX_CONTAINERS,
    SIZES,
    BpmnDocument,
    BpmnError,
    Container,
    link_problem,
)

#: The band of a pool that holds its name.
BAND = 30
LANE_HEIGHT = 150
POOL_SIZE = (600, 200)
_POOL_GAP = 40
_PADDING = 40
_STEP_GAP = 60
#: Types a lane does not name, being no flow node.
_UNNAMED_BY_LANES = frozenset({"annotation", "data_object"})


def _q(local: str) -> str:
    return f"{{{BPMN}}}{local}"


def _local(element: Any) -> str:
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _new_id(prefix: str) -> str:
    return BpmnDocument.new_id(prefix)


def _middle(box: Box) -> tuple[float, float]:
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _holds(area: Box, box: Box) -> bool:
    x, y = _middle(box)
    return area[0] <= x <= area[0] + area[2] and area[1] <= y <= area[1] + area[3]


def _find(document: BpmnDocument, container_id: str) -> Container:
    found = next((c for c in document.containers() if c.id == container_id), None)
    if found is None:
        raise BpmnError("The diagram has no such pool or lane.")
    return found


def _shape_ids(document: BpmnDocument) -> list[str]:
    """The elements that have a shape of their own."""
    return [
        s.get("bpmnElement") for s in document.plane()
        if _local(s) == "BPMNShape" and s.get("bpmnElement") and document.bounds(s.get("bpmnElement")) is not None
    ]


def _shift(document: BpmnDocument, moves: dict[str, tuple[float, float]]) -> None:
    """Moves shapes, each by its own distance, with the content of a sub-process. A connection whose ends move together
    moves with them; one with a single end moved is routed again."""
    moves = dict(moves)
    # A boundary event stays on its activity.
    for event, host in document.boundary_events():
        if host in moves:
            moves[event.get("id")] = moves[host]
        elif document.bounds(host) is not None:
            moves.pop(event.get("id"), None)
    inner_edges: set[str] = set()
    for element_id, distance in list(moves.items()):
        for inner in document.inner_ids(element_id):
            if document.bounds(inner) is not None:
                moves[inner] = distance
            else:
                inner_edges.add(inner)
                moves.setdefault(inner, distance)
    for element_id, (dx, dy) in moves.items():
        box = document.bounds(element_id)
        if box is not None:
            document.set_bounds(element_id, (box[0] + dx, box[1] + dy, box[2], box[3]))
    for element_id in inner_edges:
        points = document.waypoints(element_id)
        if points:
            dx, dy = moves[element_id]
            document.set_waypoints(element_id, [(x + dx, y + dy) for x, y in points])
    reroute: set[str] = set()
    for link in document.connections():
        a, b = moves.get(link.source), moves.get(link.target)
        points = document.waypoints(link.id)
        if not points or (a is None and b is None):
            continue
        if a == b and a is not None:
            document.set_waypoints(link.id, [(x + a[0], y + a[1]) for x, y in points])
        elif a != (0, 0) or b != (0, 0):
            reroute.update({link.source, link.target} & {key for key, value in moves.items() if value != (0, 0)})
    moved_together = {
        link.id for link in document.connections()
        if moves.get(link.source) is not None and moves.get(link.source) == moves.get(link.target)
    }
    for link in document.connections():
        if link.id not in moved_together and {link.source, link.target} & reroute and document.waypoints(link.id):
            document.set_waypoints(link.id, document.route_of(link.kind, link.source, link.target))


def _make_room(document: BpmnDocument, below: float, height: float) -> None:
    """Moves everything drawn at or under `below` down by `height` (up when negative)."""
    moves = {}
    for element_id in _shape_ids(document):
        box = document.bounds(element_id)
        assert box is not None
        if box[1] >= below:
            moves[element_id] = (0.0, height)
    _shift(document, moves)


def _widen(document: BpmnDocument, pool_id: str, by: float) -> None:
    """Makes a pool and its lanes wider."""
    for container in document.containers():
        if container.pool != pool_id:
            continue
        box = document.bounds(container.id)
        if box is not None:
            document.set_bounds(container.id, (box[0], box[1], box[2] + by, box[3]))


def add_pool(document: BpmnDocument, name: str) -> str:
    """Adds a pool and returns its element id. The first pool takes in everything already drawn.

    Raises:
        BpmnError: The diagram holds as many pools and lanes as it may.
    """
    if len(document.containers()) >= MAX_CONTAINERS:
        raise BpmnError(f"A diagram holds at most {MAX_CONTAINERS} pools and lanes.")
    pool_id = _new_id("Participant")
    collaboration = document.collaboration()
    if collaboration is None:
        process = document.main_process()
        boxes = [box for box in (document.bounds(i) for i in _shape_ids(document)) if box is not None]
        if boxes:
            left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
            right, bottom = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
            box: Box = (
                left - BAND - _PADDING, top - _PADDING,
                max(POOL_SIZE[0], right - left + BAND + 2 * _PADDING), max(POOL_SIZE[1], bottom - top + 2 * _PADDING),
            )
        else:
            box = (130, 80, *POOL_SIZE)
        collaboration = etree.Element(_q("collaboration"), id=_new_id("Collaboration"))
        process.addprevious(collaboration)
        document.plane().set("bpmnElement", collaboration.get("id"))
    else:
        process = document.new_process()
        pools = [b for b in (document.bounds(p.get("id")) for p in document.participants()) if b is not None]
        box = (
            (min(b[0] for b in pools), max(b[1] + b[3] for b in pools) + _POOL_GAP, max(b[2] for b in pools), POOL_SIZE[1])
            if pools else (130, 80, *POOL_SIZE)
        )
    participant = etree.Element(_q("participant"), id=pool_id, name=name, processRef=process.get("id"))
    position = 0
    for index, child in enumerate(collaboration):
        if _local(child) in ("documentation", "extensionElements", "participant"):
            position = index + 1
    collaboration.insert(position, participant)
    document.add_container_shape(pool_id, box)
    return pool_id


def _lane_set(holder: Any, tag: str) -> Any:
    """The lane set of a process, or the child lane set of a lane, created when it has none."""
    found = holder.find(_q(tag))
    if found is None:
        found = etree.Element(_q(tag), id=_new_id("LaneSet"))
        position = 0
        earlier = ("documentation", "extensionElements", "auditing", "monitoring", "property", "flowNodeRef", "partitionElement")
        for index, child in enumerate(holder):
            if _local(child) in earlier:
                position = index + 1
        holder.insert(position, found)
    return found


def _process_of_pool(document: BpmnDocument, pool_id: str) -> Any:
    """The process of a pool, giving a pool that shows none an empty one."""
    participant = next(p for p in document.participants() if p.get("id") == pool_id)
    process = document.process_by_id(participant.get("processRef"))
    if process is None:
        process = document.new_process()
        participant.set("processRef", process.get("id"))
    return process


def _name_in_lane(lane: Any, element_id: str) -> None:
    reference = etree.Element(_q("flowNodeRef"))
    reference.text = element_id
    position = 0
    for index, child in enumerate(lane):
        if _local(child) in ("documentation", "extensionElements", "auditing", "monitoring", "categoryValueRef", "flowNodeRef", "partitionElement"):
            position = index + 1
    lane.insert(position, reference)


def add_lane(document: BpmnDocument, name: str, pool_name: str, pool_id: str | None = None) -> str:
    """Adds a lane at the foot of a pool (the last one, unless named; a pool called `pool_name` is added where there is
    none) and returns its element id. A pool's first lane takes in the pool's steps.

    Raises:
        BpmnError: The diagram holds as many pools and lanes as it may.
    """
    if len(document.containers()) >= MAX_CONTAINERS:
        raise BpmnError(f"A diagram holds at most {MAX_CONTAINERS} pools and lanes.")
    participants = document.participants()
    if pool_id is None:
        pool_id = participants[-1].get("id") if participants else add_pool(document, pool_name)
    process = _process_of_pool(document, pool_id)
    pool = document.bounds(pool_id) or (130, 80, *POOL_SIZE)
    lanes = [c for c in document.containers() if c.parent == pool_id and c.kind == "lane"]
    lane_id = _new_id("Lane")
    lane = etree.SubElement(_lane_set(process, "laneSet"), _q("lane"), id=lane_id, name=name)
    if lanes:
        foot = pool[1] + pool[3]
        _make_room(document, foot, LANE_HEIGHT)
        document.set_bounds(pool_id, (pool[0], pool[1], pool[2], pool[3] + LANE_HEIGHT))
        document.add_container_shape(lane_id, (pool[0] + BAND, foot, pool[2] - BAND, LANE_HEIGHT))
    else:
        document.add_container_shape(lane_id, (pool[0] + BAND, pool[1], pool[2] - BAND, pool[3]))
        for node in document.nodes():
            if node.lane == pool_id and node.step_type not in _UNNAMED_BY_LANES:
                _name_in_lane(lane, node.id)
    return lane_id


def rename(document: BpmnDocument, container_id: str, name: str) -> None:
    found = _find(document, container_id)
    if found.kind == "pool":
        element = next(p for p in document.participants() if p.get("id") == container_id)
    else:
        element = document.lane_element(container_id)
    element.set("name", name)


def _deepest(document: BpmnDocument, container_id: str, *, last: bool) -> list[str]:
    """A lane with the first or last lane inside it, down to one with none."""
    chain = [container_id]
    while True:
        inner = [c.id for c in document.containers() if c.parent == chain[-1] and c.kind == "lane"]
        if not inner:
            return chain
        chain.append(inner[-1 if last else 0])


def _remove_lane_element(document: BpmnDocument, lane_id: str) -> None:
    lane = document.lane_element(lane_id)
    lane_set = lane.getparent()
    lane_set.remove(lane)
    if not any(_local(child) == "lane" for child in lane_set):
        lane_set.getparent().remove(lane_set)
    document.remove_di(lane_id)


def remove(document: BpmnDocument, container_id: str) -> None:
    """Removes a pool or lane. A lane's steps stay: the lane beside it takes its room and its steps.

    Raises:
        BpmnError: The pool has steps in it and is not the only pool.
    """
    found = _find(document, container_id)
    if found.kind == "lane":
        _remove_lane(document, found)
        return
    participants = document.participants()
    participant = next(p for p in participants if p.get("id") == container_id)
    process = document.process_by_id(participant.get("processRef"))
    alone = len(participants) == 1
    if not alone and process is not None and any(
        node.getparent() is process for node, _ in document.node_elements()
    ):
        raise BpmnError("Move or delete the steps in this pool first.")
    collaboration = document.collaboration()
    for link in document.connections():
        if link.kind == "message" and (alone or container_id in (link.source, link.target)):
            document.remove_link(link.id)
    if not alone and process is not None:
        for container in document.containers():
            if container.pool == container_id:
                document.remove_di(container.id)
        document.root.remove(process)
    collaboration.remove(participant)
    document.remove_di(container_id)
    if alone:
        main = document.main_process()
        for child in collaboration:
            if _local(child) in ("textAnnotation", "association", "group"):
                main.append(child)
        document.root.remove(collaboration)
        document.plane().set("bpmnElement", main.get("id"))


def _remove_lane(document: BpmnDocument, found: Container) -> None:
    siblings = [c.id for c in document.containers() if c.parent == found.parent and c.kind == "lane" and c.pool == found.pool]
    at = siblings.index(found.id)
    held = [(e, c) for c in _deepest(document, found.id, last=False) for e in _references(document, c)]
    if len(siblings) == 1:
        _remove_lane_element(document, found.id)
        return
    neighbour = siblings[at - 1] if at else siblings[at + 1]
    box = document.bounds(found.id)
    chain = _deepest(document, neighbour, last=bool(at))
    if box is not None:
        for lane_id in chain:
            area = document.bounds(lane_id)
            if area is not None:
                top = area[1] if at else area[1] - box[3]
                document.set_bounds(lane_id, (area[0], top, area[2], area[3] + box[3]))
    inside = [c.id for c in document.containers() if c.id == found.id or _descends(document, c, found.id)]
    for lane_id in inside[1:]:
        document.remove_di(lane_id)
    _remove_lane_element(document, found.id)
    target = document.lane_element(chain[-1])
    for element_id, _ in held:
        _name_in_lane(target, element_id)


def _descends(document: BpmnDocument, container: Container, ancestor: str) -> bool:
    parents = {c.id: c.parent for c in document.containers()}
    current = container.parent
    while current is not None:
        if current == ancestor:
            return True
        current = parents.get(current)
    return False


def _references(document: BpmnDocument, lane_id: str) -> list[str]:
    lane = document.lane_element(lane_id)
    return [(c.text or "").strip() for c in lane if _local(c) == "flowNodeRef"] if lane is not None else []


def reorder(document: BpmnDocument, lane_id: str, other_id: str) -> None:
    """Moves a lane to where a lane beside it is, with everything drawn in each lane."""
    found = _find(document, lane_id)
    siblings = [c.id for c in document.containers() if c.parent == found.parent and c.kind == "lane" and c.pool == found.pool]
    if other_id not in siblings or other_id == lane_id:
        return
    order = [i for i in siblings if i != lane_id]
    order.insert(siblings.index(other_id), lane_id)
    boxes = {i: document.bounds(i) for i in siblings}
    if any(box is None for box in boxes.values()):
        return
    moves: dict[str, tuple[float, float]] = {}
    containers = {c.id for c in document.containers()}
    top = min(box[1] for box in boxes.values() if box is not None)
    for sibling in order:
        area = boxes[sibling]
        assert area is not None
        distance = (0.0, top - area[1])
        for element_id in _shape_ids(document):
            box = document.bounds(element_id)
            assert box is not None
            inner_lane = element_id in containers and box[3] <= area[3]
            if element_id == sibling or (
                element_id not in siblings and _holds(area, box) and (element_id not in containers or inner_lane)
            ):
                moves[element_id] = distance
        top += area[3]
    _shift(document, moves)


def _default_container(document: BpmnDocument) -> str | None:
    """Where a step with no lane named is drawn on a diagram with pools: the first pool."""
    participants = document.participants()
    return participants[0].get("id") if participants else None


def _room_in(document: BpmnDocument, container: Container, width: float, height: float, ignoring: str | None) -> tuple[float, float]:
    """Where a shape of this size goes in a pool or lane, widening the pool when there is no room."""
    area = document.bounds(container.id) or (130, 80, *POOL_SIZE)
    if container.kind == "pool":
        area = (area[0] + BAND, area[1], area[2] - BAND, area[3])
    inside = [
        box for box in (document.bounds(i) for i in document.node_types() if i != ignoring)
        if box is not None and _holds(area, box)
    ]
    if inside:
        last = max(inside, key=lambda b: b[0] + b[2])
        x, y = last[0] + last[2] + _STEP_GAP, last[1] + last[3] / 2 - height / 2
    else:
        x, y = area[0] + _PADDING, area[1] + (area[3] - height) / 2
    short = x + width + _PADDING / 2 - (area[0] + area[2])
    if short > 0 and container.pool is not None:
        _widen(document, container.pool, short)
    return x, min(max(y, area[1]), max(area[1], area[1] + area[3] - height))


def add_step_node(document: BpmnDocument, step_type: str, name: str, container_id: str | None = None) -> str:
    """Draws a new step in a pool or lane (the first pool when none is named) and returns its element id."""
    container_id = container_id or _default_container(document)
    if container_id is None:
        return document.add_node(step_type, name)
    container = _find(document, container_id)
    width, height = SIZES.get(step_type, SIZES["task"])
    process = _process_of_pool(document, container.pool) if container.pool else None
    at = _room_in(document, container, width, height, None)
    element_id = document.add_node(step_type, name, process_id=process.get("id") if process is not None else None, at=at)
    if container.kind == "lane" and step_type not in _UNNAMED_BY_LANES:
        _name_in_lane(document.lane_element(container_id), element_id)
    return element_id


def move_node(document: BpmnDocument, element_id: str, container_id: str | None) -> dict[str, str]:
    """Moves a step to a pool or lane (`None` takes it out of its lane). Returns `{connection id: kind}` of the
    connections whose kind changed.

    Raises:
        BpmnError: A connection of the step cannot cross to the other pool.
    """
    types = document.node_types()
    if element_id not in types:
        raise BpmnError("The diagram has no such step.")
    step_type = types[element_id]
    if container_id is None:
        document.remove_lane_references(element_id)
        return {}
    container = _find(document, container_id)
    element = next(e for e, _ in document.node_elements() if e.get("id") == element_id)
    changed: dict[str, str] = {}
    old_pool = document.pool_of(element_id)
    if container.pool is not None and old_pool != container.pool:
        process = _process_of_pool(document, container.pool)
        hosts = {event.get("id"): host for event, host in document.boundary_events()}
        attached = document.attached_to(element_id)
        moving = {element_id, *attached}
        flows = [
            link for link in document.connections()
            if link.kind in ("sequence", "message") and moving & {link.source, link.target}
        ]
        for link in flows:
            if link.source in hosts and link.kind == "sequence":
                host_pool, target_pool = (
                    container.pool if end in moving else document.pool_of(end)
                    for end in (hosts[link.source], link.target)
                )
                if host_pool != target_pool:
                    path = "failure path" if link.source in document.error_boundaries() else "sequence connection"
                    raise BpmnError(f"A {path} cannot leave its pool. Remove that connection first.")
                continue
            other = link.target if link.source == element_id else link.source
            same = other == element_id or document.pool_of(other) == container.pool
            kind = "sequence" if same else "message"
            problem = link_problem(
                kind, document.end_type(link.source), document.end_type(link.target), link.label, same_pool=same,
            )
            if problem is not None:
                raise BpmnError(f"{problem} Remove that connection first.")
            if kind != link.kind:
                changed[link.id] = kind
        document.move_to_process(element, process)
        for event, host in document.boundary_events():
            if host == element_id:
                document.move_to_process(event, process)
        # A connection from the step back to itself, or from its own boundary event, belongs to the same process.
        for link in flows:
            if link.kind == "sequence" and link.id not in changed and {link.source, link.target} <= moving:
                document.move_link(link.id, process)
        for link_id, kind in changed.items():
            document.change_flow_kind(link_id, kind)
    document.remove_lane_references(element_id)
    box = document.bounds(element_id)
    width, height = (box[2], box[3]) if box is not None else SIZES[step_type]
    area = document.bounds(container_id)
    if box is None or area is None or not _holds(area, box):
        x, y = _room_in(document, container, width, height, element_id)
        start = box or (x, y, width, height)
        if box is None:
            document.set_bounds(element_id, (x, y, width, height))
        else:
            _shift(document, {element_id: (x - start[0], y - start[1])})
    if container.kind == "lane" and step_type not in _UNNAMED_BY_LANES:
        _name_in_lane(document.lane_element(container_id), element_id)
    document.reroute({element_id, *document.attached_to(element_id)})
    return changed
