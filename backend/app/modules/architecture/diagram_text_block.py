"""
Module: modules.architecture.diagram_text_block

The text view of a block diagram: writes a diagram as text and plans the changes a text makes to it.

Responsibilities:
- Read a block diagram (its placed elements, the project's connections between them, the routes of those connections,
  its notes and its settings) into a `Document` (`block_document`).
- Compare a parsed text with the diagram and plan every change (`plan_block`): the elements and connections it creates or
  updates, the elements it takes off the diagram, the notes and the settings.
- Name every problem against the line that caused it.

Design decisions:
- A block diagram is a view of the model. A line with a code updates that record, a line with `+` creates one and places it,
  and a line that is removed takes the element off the diagram only: the record is never deleted by a text edit. A
  connection line that is removed changes nothing, because a connection is drawn whenever both its ends are placed.
- Every change goes through the record's own create and update function (version lock, audit event, validation), and a
  step runs only after the whole text has been planned without an error.
- An element another owner shares, or one the person cannot read, is a line that can be kept or removed but not edited.
  A new place for a shared element is named by its qualified code.
- Nesting is the model's parent. A parent that is not on the diagram is written `parent=CODE` on a top-level line.
- A route's ends, vertices and shape are layout: a line that leaves them out keeps what was drawn.
- Positions are not in the text: an existing box keeps its place and a new one takes a free place below the drawing.

Dependencies: `diagram_text_parser`, `diagram_text_syntax`, `diagram_text_common`, `diagrams`, `records`, `visibility`,
`service`, core `services.codes`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.architecture import diagrams, records
from app.modules.architecture._shared import CONNECTION_MANAGE_PERMISSION, ELEMENT_MANAGE_PERMISSION
from app.modules.architecture.diagram_text_common import (
    ChangeOut,
    Plan,
    TypeIndex,
    field_change,
    free_slots,
    pair_by_key,
)
from app.modules.architecture.diagram_text_syntax import BLOCK, Document, Line, Ref
from app.modules.architecture.enums import AttachPoint, LeaderKind, LineEnd, LineShape, NoteAlign, NoteSizeMode, NoteTone
from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureConnectionType,
    ArchitectureDiagram,
    ArchitectureDiagramAnchor,
    ArchitectureDiagramNote,
    ArchitectureDiagramPlacement,
    ArchitectureElement,
    ArchitectureElementType,
    ArchitectureNoteLeader,
    ArchitecturePort,
)
from app.modules.architecture.records import ElementOwner, RuleError
from app.modules.architecture.schemas import (
    ConnectionCreate,
    ConnectionUpdate,
    DiagramUpdate,
    ElementCreate,
    ElementUpdate,
    LeaderIn,
    NoteIn,
    PlacementIn,
    WaypointIn,
)
from app.modules.architecture.service import CONNECTION_ARTEFACT_TYPE, CONNECTION_TYPES, ELEMENT_ARTEFACT_TYPE, ELEMENT_TYPES
from app.modules.architecture.visibility import Viewer, visible_element_ids
from app.modules.registry import dropped_states
from app.services.codes import find_project_by_code, split_qualified
from app.services.ended_filter import live_flat

#: Phases of a block plan, in the order they run.
CREATE_ELEMENTS, UPDATE_ELEMENTS, PLACE, CONNECTIONS, ROUTES, UNPLACE, NOTES, SETTINGS = 10, 20, 30, 40, 50, 60, 70, 80

#: The size a new element's box and a new note's block are given.
ELEMENT_BOX = (160.0, 80.0)
NOTE_BOX = (160.0, 60.0)

_NIL = uuid.UUID(int=0)


# --- The diagram as it stands ----------------------------------------------


class BlockState:
    """A block diagram and everything the text can say about it, read once.

    Attributes:
        placements: The placements by element id.
        elements: The placed elements by id.
        readable: The ids of the placed elements the person may read.
        connections: The project's open connections whose two ends are placed, by code order.
        ports: The ports of every element a connection joins, by element id.
        routes: Each connection's own route, by connection id.
        notes: The notes in order with their leaders.
        element_types / connection_types: The vocabularies the project may use, by name.
    """

    def __init__(self, db: Session, project: Project, actor: User, diagram: ArchitectureDiagram) -> None:
        self.db, self.project, self.actor, self.diagram = db, project, actor, diagram
        self.viewer = Viewer.of_user(actor, project)
        rows = diagrams.placements_of(db, diagram.id)
        self.placements: dict[uuid.UUID, ArchitectureDiagramPlacement] = {p.element_id: p for p in rows}
        ids = list(self.placements)
        self.elements: dict[uuid.UUID, ArchitectureElement] = {
            e.id: e for e in db.scalars(
                select(ArchitectureElement).where(ArchitectureElement.id.in_(ids))
                .order_by(ArchitectureElement.unique_code, ArchitectureElement.id)
            )
        } if ids else {}
        self.readable = visible_element_ids(db, self.viewer, ids)
        self._owner_codes = self._load_owner_codes()
        parent_ids = {e.parent_id for e in self.elements.values() if e.parent_id is not None and e.project_id == project.id}
        self.parent_codes: dict[uuid.UUID, str] = {
            pid: code for pid, code in db.execute(
                select(ArchitectureElement.id, ArchitectureElement.unique_code).where(ArchitectureElement.id.in_(parent_ids))
            ).tuples()
        } if parent_ids else {}
        self.connections: list[ArchitectureConnection] = list(db.scalars(
            select(ArchitectureConnection).where(
                ArchitectureConnection.project_id == project.id, live_flat(CONNECTION_ARTEFACT_TYPE, ArchitectureConnection.status),
                ArchitectureConnection.source_element_id.in_(ids), ArchitectureConnection.target_element_id.in_(ids),
            ).order_by(ArchitectureConnection.unique_code, ArchitectureConnection.id)
        )) if ids else []
        end_ids = {c.source_element_id for c in self.connections} | {c.target_element_id for c in self.connections}
        self.ports = records.ports_for(db, sorted(end_ids))
        self.routes: dict[uuid.UUID, ArchitectureDiagramAnchor] = {
            a.connection_id: a for a in diagrams.anchors_of(db, diagram.id) if a.connection_id is not None
        }
        self.notes = diagrams.notes_of(db, diagram.id)
        self.leaders = diagrams.leaders_of(db, [n.id for n in self.notes])
        org_id = project.organization_id
        element_rows = ELEMENT_TYPES.resolve_effective(db, project.id, org_id).rows
        self.element_types = TypeIndex(
            element_rows, records._type_names(db, ArchitectureElementType, {e.element_type_id for e in self.elements.values()}),
            db, ArchitectureElementType,
        )
        connection_rows = CONNECTION_TYPES.resolve_effective(db, project.id, org_id).rows
        self.connection_types = TypeIndex(
            connection_rows, records._type_names(db, ArchitectureConnectionType, {c.connection_type_id for c in self.connections}),
            db, ArchitectureConnectionType,
        )

    def _load_owner_codes(self) -> dict[tuple[str, uuid.UUID], str]:
        """The code of each other project or organisation that owns a placed element, for qualified references."""
        project_ids = {e.project_id for e in self.elements.values() if e.project_id not in (None, self.project.id)}
        org_ids = {e.organization_id for e in self.elements.values() if e.organization_id is not None}
        found: dict[tuple[str, uuid.UUID], str] = {}
        if project_ids:
            for pid, code in self.db.execute(select(Project.id, Project.code).where(Project.id.in_(project_ids)).order_by(Project.id)).tuples():
                found[("project", pid)] = code.upper()
        if org_ids:
            query = select(Organization.id, Organization.code).where(Organization.id.in_(org_ids)).order_by(Organization.id)
            for oid, code in self.db.execute(query).tuples():
                found[("organization", oid)] = code.upper()
        return found

    def is_own(self, element: ArchitectureElement) -> bool:
        """Whether the project owns the element."""
        return element.project_id == self.project.id

    def code_of(self, element: ArchitectureElement) -> str:
        """The code the text names the element by: bare for the project's own, qualified for another owner's."""
        if self.is_own(element):
            return element.unique_code.upper()
        owner_id = element.project_id if element.project_id is not None else element.organization_id
        if owner_id is None:
            return element.unique_code.upper()
        key = ("project" if element.project_id is not None else "organization", owner_id)
        if key not in self._owner_codes:
            code = (
                self.db.scalar(select(Project.code).where(Project.id == owner_id)) if key[0] == "project"
                else self.db.scalar(select(Organization.code).where(Organization.id == owner_id))
            )
            self._owner_codes[key] = code.upper() if code else ""
        owner = self._owner_codes[key]
        return f"{owner}-{element.unique_code.upper()}" if owner else element.unique_code.upper()

    def route_of(self, connection: ArchitectureConnection) -> tuple[str | None, str | None, tuple[tuple[float, float], ...], str | None] | None:
        """A connection's stored route as `(source end, target end, vertices, shape)` in the connection's own direction, or
        `None` when it has none or its boxes are no longer the connection's ends."""
        anchor = self.routes.get(connection.id)
        if anchor is None:
            return None
        points = tuple((float(p["x"]), float(p["y"])) for p in anchor.points)
        if (anchor.source_element_id, anchor.target_element_id) == (connection.source_element_id, connection.target_element_id):
            return anchor.source_point, anchor.target_point, points, anchor.line_shape
        if (anchor.source_element_id, anchor.target_element_id) == (connection.target_element_id, connection.source_element_id):
            return anchor.target_point, anchor.source_point, tuple(reversed(points)), anchor.line_shape
        return None

    def port_name(self, element_id: uuid.UUID, port_id: uuid.UUID | None) -> str:
        """The name of a port of an element, empty for none."""
        if port_id is None:
            return ""
        return next((p.name for p in self.ports.get(element_id, ()) if p.id == port_id), "")

    def boxes(self) -> list[tuple[float, float, float, float]]:
        """Every box on the diagram (elements and notes), to choose a free place."""
        return [(p.x, p.y, p.width, p.height) for p in self.placements.values()] + [(n.x, n.y, n.width, n.height) for n in self.notes]


# --- Writing the diagram ---------------------------------------------------


def _element_line(
    state: BlockState, element: ArchitectureElement, depth: int, with_parent: bool, *, readable: bool | None = None,
) -> Line:
    """The line for one element (`readable` overrides the placed-element check for one that is not on the diagram yet)."""
    ref = Ref(code=state.code_of(element))
    if not (element.id in state.readable if readable is None else readable):
        return Line(number=0, kind="element", ref=ref, flags=frozenset({"locked"}))
    values = {}
    if element.display_note:
        values["note"] = element.display_note
    if element.description:
        values["desc"] = element.description
    line = Line(
        number=0, kind="element", depth=depth, ref=ref, name=element.name,
        type_name=state.element_types.name_of(element.element_type_id), values=values,
    )
    if not state.is_own(element):
        line.flags = frozenset({"shared"})
        line.depth = 0
    elif with_parent and element.parent_id is not None:
        parent = state.parent_codes.get(element.parent_id)
        line.parent_ref = Ref(code=parent.upper()) if parent else None
    return line


def _element_lines(state: BlockState) -> list[Line]:
    """The element lines: the project's own elements as a tree (a child under its placed parent), then every other owner's
    element and every element the person cannot read."""
    own = [e for e in state.elements.values() if state.is_own(e) and e.id in state.readable]
    placed_own = {e.id for e in own}
    children: dict[uuid.UUID | None, list[ArchitectureElement]] = {}
    for element in own:
        children.setdefault(element.parent_id if element.parent_id in placed_own else None, []).append(element)
    out: list[Line] = []

    def walk(parent: uuid.UUID | None, depth: int) -> None:
        for element in sorted(children.get(parent, []), key=lambda e: (e.unique_code, str(e.id))):
            out.append(_element_line(state, element, depth, with_parent=depth == 0))
            walk(element.id, depth + 1)

    walk(None, 0)
    rest = [e for e in state.elements.values() if not (state.is_own(e) and e.id in state.readable)]
    for element in sorted(rest, key=lambda e: (state.code_of(e), str(e.id))):
        out.append(_element_line(state, element, 0, with_parent=False))
    return out


def _connection_line(state: BlockState, connection: ArchitectureConnection) -> Line:
    """The line for one connection."""
    source, target = state.elements[connection.source_element_id], state.elements[connection.target_element_id]
    values: dict[str, str] = {}
    for key, value in (
        ("name", connection.name), ("protocol", connection.protocol), ("desc", connection.description),
        ("src-port", state.port_name(source.id, connection.source_port_id)),
        ("dst-port", state.port_name(target.id, connection.target_port_id)),
    ):
        if value:
            values[key] = value
    line = Line(
        number=0, kind="connection", ref=Ref(code=connection.unique_code.upper()), source=Ref(code=state.code_of(source)),
        target=Ref(code=state.code_of(target)), type_name=state.connection_types.name_of(connection.connection_type_id), values=values,
    )
    route = state.route_of(connection)
    if route is not None:
        first, second, points, shape = route
        if first or second:
            line.via = (first or "auto", second or "auto")
        if points:
            line.bends = points
        if shape:
            line.values["shape"] = shape
    return line


def _note_targets(state: BlockState, leaders: Sequence[ArchitectureNoteLeader]) -> tuple[Ref, ...]:
    """The references a note's leaders to elements and connections give, in order (other leaders are not in the text)."""
    by_connection = {c.id: c for c in state.connections}
    out: list[Ref] = []
    for leader in leaders:
        if leader.kind == LeaderKind.ELEMENT.value and leader.element_id in state.elements:
            out.append(Ref(code=state.code_of(state.elements[leader.element_id])))
        elif leader.kind == LeaderKind.CONNECTION.value and leader.connection_id in by_connection:
            out.append(Ref(code=by_connection[leader.connection_id].unique_code.upper()))
    return tuple(out)


def _note_line(state: BlockState, note: ArchitectureDiagramNote) -> Line:
    """The line for one note; a value left at its default is not written."""
    values = {key: value for key, value in (("title", note.title), ("text", note.text)) if value}
    for key, value, default in (
        ("tone", note.tone, NoteTone.NEUTRAL.value), ("align", note.text_align, NoteAlign.LEFT.value),
        ("size", note.size_mode, NoteSizeMode.MANUAL.value),
    ):
        if value != default:
            values[key] = value
    return Line(number=0, kind="note", values=values, targets=_note_targets(state, state.leaders.get(note.id, [])))


def block_document(state: BlockState) -> Document:
    """The diagram as a document: its settings, elements, connections and notes."""
    diagram = state.diagram
    options = {
        "detail": "on" if diagram.connection_detail else "off", "hops": "on" if diagram.line_hops else "off",
        "names": "on" if diagram.show_connection_names else "off", "shape": diagram.line_shape,
    }
    lines = _element_lines(state)
    lines += [_connection_line(state, c) for c in state.connections]
    lines += [_note_line(state, n) for n in state.notes]
    return Document(BLOCK, options, lines)


# --- Planning --------------------------------------------------------------


@dataclass
class _Elem:
    """An element line and the record it names."""

    line: Line
    element: ArchitectureElement | None = None
    own: bool = True
    readable: bool = True


@dataclass
class _Conn:
    """A connection line and the record it names."""

    line: Line
    connection: ArchitectureConnection | None = None


@dataclass
class _Run:
    """What steps share while a plan runs: the ids of records the text created, by line number."""

    created: dict[int, uuid.UUID] = field(default_factory=dict)


def _label(code: str, name: str | None) -> str:
    return f"{code} {name}".strip() if name else code


def _validate(plan: Plan, line: Line, build: Any) -> Any:
    """Builds a request model, reporting a limit it breaks against the line."""
    try:
        return build()
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "value"
        plan.error(line.number, f"{where}: {first['msg']}")
        return None


class _BlockPlanner:
    """Plans one text against one diagram."""

    def __init__(self, db: Session, project: Project, actor: User, diagram: ArchitectureDiagram, document: Document) -> None:
        self.db, self.project, self.actor, self.diagram, self.document = db, project, actor, diagram, document
        self.state = BlockState(db, project, actor, diagram)
        self.plan = Plan()
        self.run = _Run()
        self.elems: list[_Elem] = []
        self.by_key: dict[str, _Elem] = {}
        self.conns: list[_Conn] = []
        self.conn_by_key: dict[str, _Conn] = {}
        self.owner = ElementOwner.of_project(project)
        self.slots: list[tuple[float, float]] = []
        self._ports: dict[uuid.UUID, list[ArchitecturePort]] | None = None

    # -- lookups ----------------------------------------------------------

    def _version(self) -> int:
        return diagrams.get_diagram(self.db, self.project.id, self.diagram.id).version

    def _find_elements(self) -> None:
        """Resolves each element line's reference to a record, reading what it needs in bulk."""
        lines = [ln for ln in self.document.lines if ln.kind == "element"]
        bare = {ln.ref.code for ln in lines if ln.ref is not None and ln.ref.code and ln.ref.code.count("-") == 1}
        own_rows = {
            e.unique_code.upper(): e for e in self.db.scalars(select(ArchitectureElement).where(
                ArchitectureElement.project_id == self.project.id, ArchitectureElement.unique_code.in_(sorted(bare)),
            ).order_by(ArchitectureElement.id))
        } if bare else {}
        found: dict[int, ArchitectureElement | None] = {}
        for line in lines:
            if line.ref is not None and not line.ref.is_new:
                code = line.ref.code or ""
                found[line.number] = own_rows.get(code) if code.count("-") == 1 else self._qualified_element(code)
        readable = visible_element_ids(self.db, self.state.viewer, {e.id for e in found.values() if e is not None})
        for line in lines:
            assert line.ref is not None
            item = _Elem(line)
            if line.ref.is_new:
                if line.flags:
                    self.plan.error(line.number, "A new element has no flag.")
            else:
                code = line.ref.code or ""
                element = found.get(line.number)
                if element is None:
                    self.plan.error(line.number, f"{code} is not an element this project can use.")
                elif element.status in dropped_states(ELEMENT_ARTEFACT_TYPE):
                    self.plan.error(line.number, f"{code} is withdrawn or abandoned.")
                elif element.id not in readable and element.id not in self.state.placements:
                    self.plan.error(line.number, f"{code} is not an element this project can use.")
                else:
                    item.element = element
                    item.own = self.state.is_own(element)
                    item.readable = element.id in readable
                    if not item.readable and not line.flags and not line.bare:
                        self.plan.error(line.number, f"{code} cannot be read, so it cannot be described.")
            self.elems.append(item)
            key = line.ref.key
            if key is not None:
                self.by_key[key] = item

    def _qualified_element(self, code: str) -> ArchitectureElement | None:
        """The element a qualified code (`ACME-ELM-001`) names, when it belongs to this project, another project of the
        organisation or the organisation itself."""
        parts = split_qualified(code)
        if parts is None:
            return None
        owner, unique = parts
        project = find_project_by_code(self.db, self.project.organization_id, owner)
        if project is not None:
            return self.db.scalar(select(ArchitectureElement).where(
                ArchitectureElement.project_id == project.id, ArchitectureElement.unique_code == unique,
            ))
        organization = self.db.get(Organization, self.project.organization_id)
        if organization is not None and organization.code.upper() == owner:
            return self.db.scalar(select(ArchitectureElement).where(
                ArchitectureElement.organization_id == organization.id, ArchitectureElement.unique_code == unique,
            ))
        return None

    def _element_id(self, ref: Ref) -> uuid.UUID:
        """The id of the element a reference names, at run time (a created element has its id once its step has run)."""
        item = self.by_key[ref.key or ""]
        if item.element is not None:
            return item.element.id
        return self.run.created[item.line.number]

    # -- elements ---------------------------------------------------------

    def _desired_parent(self, item: _Elem) -> Ref | None:
        line = item.line
        if line.parent is not None:
            return self.document.lines[line.parent].ref
        return line.parent_ref

    def _plan_elements(self) -> None:
        for item in self.elems:
            line = item.line
            if line.ref is not None and line.ref.is_new:
                self._plan_new_element(item)
            elif item.element is not None:
                self._plan_existing_element(item)
            parent = self._desired_parent(item)
            if parent is not None and not parent.is_new and parent.key not in self.by_key:
                self._check_parent_exists(line, parent)

    def _check_parent_exists(self, line: Line, parent: Ref) -> None:
        """Reports a `parent=` that names no element of the project."""
        found = self.db.scalar(select(ArchitectureElement.id).where(
            ArchitectureElement.project_id == self.project.id, ArchitectureElement.unique_code == (parent.code or ""),
        ))
        if found is None:
            self.plan.error(line.number, f"{parent.text} is not an element of this project.")

    def _parent_id(self, ref: Ref | None) -> uuid.UUID | None:
        """The id a parent reference names at run time; a parent not on the diagram is looked up by code."""
        if ref is None:
            return None
        if ref.key in self.by_key:
            return self._element_id(ref)
        found = self.db.scalar(select(ArchitectureElement.id).where(
            ArchitectureElement.project_id == self.project.id, ArchitectureElement.unique_code == (ref.code or ""),
        ))
        if found is None:
            raise RuleError(f"{ref.text} is not an element of this project.", 400)
        return found

    def _plan_new_element(self, item: _Elem) -> None:
        line, plan = item.line, self.plan
        row, problem = self.state.element_types.find(line.type_name or "")
        if row is None:
            plan.error(line.number, problem)
            return
        payload = _validate(plan, line, lambda: ElementCreate(
            name=line.name or "", description=line.values.get("desc", ""), display_note=line.values.get("note", ""),
            element_type_id=row.id,
        ))
        if payload is None:
            return
        parent = self._desired_parent(item)
        self.slots.append((0.0, 0.0))
        slot_index = len(self.slots) - 1

        def create() -> None:
            element = records.create_element(
                self.db, self.owner, self.actor, payload.model_copy(update={"parent_id": self._parent_id(parent)}),
            )
            self.run.created[line.number] = element.id

        change = ChangeOut(
            action="create", record_type="element", code="", label=_label("new", line.name), line=line.number,
            fields=[
                field_change("name", None, line.name), field_change("type", None, line.type_name),
                *( [field_change("parent", None, parent.text)] if parent is not None else []),
            ],
        )
        self.plan.add(CREATE_ELEMENTS, change, create, ELEMENT_MANAGE_PERMISSION)
        self._plan_place(line, None, slot_index)

    def _plan_place(self, line: Line, element: ArchitectureElement | None, slot_index: int) -> None:
        """Adds the step that places an element on the diagram at the slot (resolved when the plan is finished)."""
        def place() -> None:
            x, y = self.slots[slot_index]
            element_id = element.id if element is not None else self.run.created[line.number]
            diagrams.add_placement(
                self.db, self.project, self.actor, self.diagram.id, self._version(),
                PlacementIn(element_id=element_id, x=x, y=y, width=ELEMENT_BOX[0], height=ELEMENT_BOX[1]),
            )

        label = _label(self.state.code_of(element) if element is not None else "new", line.name)
        change = ChangeOut(action="create", record_type="placement", label=label, line=line.number, note="Placed on this diagram.")
        self.plan.add(PLACE, change, place)

    def _plan_existing_element(self, item: _Elem) -> None:
        line, element, state, plan = item.line, item.element, self.state, self.plan
        assert element is not None
        code = state.code_of(element)
        if element.id not in state.placements:
            self.slots.append((0.0, 0.0))
            self._plan_place(line, element, len(self.slots) - 1)
        if line.bare or "locked" in line.flags or not item.readable:
            if line.bare and line.depth and item.own and item.readable:
                self._plan_element_update(item, only_parent=True)
            return
        if not item.own:
            expected = _element_line(state, element, 0, with_parent=False, readable=True)
            same = (
                line.name == expected.name and (line.type_name or "").casefold() == (expected.type_name or "").casefold()
                and line.values.get("note", "") == expected.values.get("note", "")
                and line.values.get("desc", "") == expected.values.get("desc", "")
            )
            if not same:
                plan.error(line.number, f"{code} belongs to another project or the organisation; change it there.")
            return
        self._plan_element_update(item, only_parent=False)

    def _plan_element_update(self, item: _Elem, *, only_parent: bool) -> None:
        line, element, state, plan = item.line, item.element, self.state, self.plan
        assert element is not None
        code = state.code_of(element)
        fields: dict[str, Any] = {}
        shown = []
        if not only_parent:
            if line.name != element.name:
                fields["name"] = line.name
                shown.append(field_change("name", element.name, line.name))
            current_type = state.element_types.name_of(element.element_type_id)
            if (line.type_name or "").casefold() != current_type.casefold():
                row, problem = state.element_types.find(line.type_name or "")
                if row is None:
                    plan.error(line.number, problem)
                    return
                fields["element_type_id"] = row.id
                shown.append(field_change("type", current_type, row.name))
            note = line.values.get("note", "")
            if records._clean_note(note) != element.display_note:
                fields["display_note"] = note
                shown.append(field_change("note", element.display_note, note))
            if line.values.get("desc", "") != element.description:
                fields["description"] = line.values.get("desc", "")
                shown.append(field_change("description", element.description, line.values.get("desc", "")))
        wanted_parent = self._desired_parent(item)
        skip_parent = line.bare and line.depth == 0 and wanted_parent is None
        current_parent = state.parent_codes.get(element.parent_id) if element.parent_id is not None else None
        if not skip_parent and (wanted_parent.key if wanted_parent else None) != (current_parent.upper() if current_parent else None):
            fields["parent_id"] = True
            shown.append(field_change("parent", current_parent, wanted_parent.text if wanted_parent else None))
        if not fields:
            return

        def build(version: int) -> ElementUpdate:
            given = {k: v for k, v in fields.items() if k != "parent_id"}
            if "parent_id" in fields:
                given["parent_id"] = self._parent_id(wanted_parent)
            return ElementUpdate(version=version, **given)

        plain = {k: v for k, v in fields.items() if k != "parent_id"}
        if _validate(plan, line, lambda: ElementUpdate(version=element.version, **plain)) is None:
            return

        def update() -> None:
            current = self.db.get(ArchitectureElement, element.id)
            assert current is not None
            records.update_element(self.db, self.owner, self.actor, element.id, build(current.version))

        change = ChangeOut(
            action="update", record_type="element", code=code, label=_label(code, line.name or element.name), line=line.number, fields=shown,
        )
        plan.add(UPDATE_ELEMENTS, change, update, ELEMENT_MANAGE_PERMISSION)

    # -- connections ------------------------------------------------------

    def _plan_connections(self) -> None:
        lines = [ln for ln in self.document.lines if ln.kind == "connection"]
        codes = sorted({ln.ref.code for ln in lines if ln.ref is not None and ln.ref.code})
        existing = {
            c.unique_code.upper(): c for c in self.db.scalars(select(ArchitectureConnection).where(
                ArchitectureConnection.project_id == self.project.id, ArchitectureConnection.unique_code.in_(codes),
            ).order_by(ArchitectureConnection.id))
        } if codes else {}
        for line in lines:
            assert line.ref is not None
            item = _Conn(line)
            if not line.ref.is_new:
                item.connection = existing.get(line.ref.code or "")
                if item.connection is None:
                    self.plan.error(line.number, f"{line.ref.code} is not a connection of this project.")
                    continue
                if item.connection.status in dropped_states(CONNECTION_ARTEFACT_TYPE):
                    self.plan.error(line.number, f"{line.ref.code} is withdrawn or abandoned.")
                    continue
            self.conns.append(item)
            if line.ref.key is not None:
                self.conn_by_key[line.ref.key] = item
        for item in self.conns:
            self._plan_connection(item)

    def _end(self, line: Line, ref: Ref, side: str) -> _Elem | None:
        item = self.by_key.get(ref.key or "")
        if item is None:
            self.plan.error(line.number, f"The {side} {ref.text} is not on this diagram; add a line for it.")
        return item

    def _port(self, line: Line, end: _Elem, name: str, side: str) -> uuid.UUID | None:
        """The port of an end element called `name`, or an error against the line."""
        if not name:
            return None
        if end.element is None:
            self.plan.error(line.number, f"A new element has no ports; {side}-port cannot name '{name}'.")
            return None
        if self._ports is None:
            ids = sorted({i.element.id for i in self.by_key.values() if i.element is not None})
            self._ports = records.ports_for(self.db, ids)
        ports: Sequence[ArchitecturePort] = self._ports.get(end.element.id, [])
        found = next((p for p in ports if p.name.casefold() == name.casefold()), None)
        if found is None:
            self.plan.error(line.number, f"{self.state.code_of(end.element)} has no port called '{name}'.")
            return None
        return found.id

    def _plan_connection(self, item: _Conn) -> None:
        line, state, plan = item.line, self.state, self.plan
        assert line.source is not None and line.target is not None
        source, target = self._end(line, line.source, "source"), self._end(line, line.target, "target")
        row, problem = state.connection_types.find(line.type_name or "")
        if source is None or target is None:
            return
        if row is None:
            plan.error(line.number, problem)
            return
        source_port = self._port(line, source, line.values.get("src-port", ""), "src")
        target_port = self._port(line, target, line.values.get("dst-port", ""), "dst")
        if not plan.ok:
            return
        connection = item.connection
        if connection is None:
            self._plan_new_connection(item, source, target, row, source_port, target_port)
        else:
            self._plan_update_connection(item, source, target, row, source_port, target_port)
        self._plan_route(item)

    def _plan_new_connection(self, item: _Conn, source: _Elem, target: _Elem, row: Any, sp: uuid.UUID | None, tp: uuid.UUID | None) -> None:
        line, plan = item.line, self.plan
        payload = _validate(plan, line, lambda: ConnectionCreate(
            name=line.values.get("name", ""), connection_type_id=row.id, source_element_id=_NIL, target_element_id=_NIL,
            source_port_id=sp, target_port_id=tp, protocol=line.values.get("protocol"), description=line.values.get("desc", ""),
        ))
        if payload is None:
            return
        assert line.source is not None and line.target is not None
        source_ref, target_ref = line.source, line.target

        def create() -> None:
            made = records.create_connection(self.db, self.project, self.actor, payload.model_copy(update={
                "source_element_id": self._element_id(source_ref), "target_element_id": self._element_id(target_ref),
            }))
            self.run.created[line.number] = made.id

        change = ChangeOut(
            action="create", record_type="connection", label=f"new {source_ref.text} -> {target_ref.text}", line=line.number,
            fields=[field_change("type", None, row.name), field_change("name", None, line.values.get("name"))],
        )
        plan.add(CONNECTIONS, change, create, CONNECTION_MANAGE_PERMISSION)

    def _plan_update_connection(self, item: _Conn, source: _Elem, target: _Elem, row: Any, sp: uuid.UUID | None, tp: uuid.UUID | None) -> None:
        line, plan, state = item.line, self.plan, self.state
        connection = item.connection
        assert connection is not None and line.source is not None and line.target is not None
        fields: dict[str, Any] = {}
        shown = []
        if state.connection_types.name_of(connection.connection_type_id).casefold() != (line.type_name or "").casefold():
            fields["connection_type_id"] = row.id
            shown.append(field_change("type", state.connection_types.name_of(connection.connection_type_id), row.name))
        for key, attr, column in (("name", "name", "name"), ("protocol", "protocol", "protocol"), ("desc", "description", "description")):
            if line.values.get(key, "") != getattr(connection, attr):
                fields[column] = line.values.get(key, "")
                shown.append(field_change(column, getattr(connection, attr), line.values.get(key, "")))
        source_code = state.code_of(state.elements[connection.source_element_id])
        target_code = state.code_of(state.elements[connection.target_element_id])
        ends_changed = False
        for side, ref, current_code, port_id, current_port in (
            ("source", line.source, source_code, sp, connection.source_port_id), ("target", line.target, target_code, tp, connection.target_port_id),
        ):
            if ref.key != current_code:
                ends_changed = True
                shown.append(field_change(side, current_code, ref.text))
            if ref.key != current_code or port_id != current_port:
                fields[f"{side}_port_id"] = port_id
                if port_id != current_port:
                    end_id = connection.source_element_id if side == "source" else connection.target_element_id
                    wanted_port = line.values.get("src-port" if side == "source" else "dst-port", "")
                    shown.append(field_change(f"{side} port", state.port_name(end_id, current_port), wanted_port))
        if ends_changed:
            fields["source_element_id"] = True
            fields["target_element_id"] = True
        if not fields:
            return
        source_ref, target_ref = line.source, line.target

        def build(version: int) -> ConnectionUpdate:
            given = dict(fields)
            if ends_changed:
                given["source_element_id"] = self._element_id(source_ref)
                given["target_element_id"] = self._element_id(target_ref)
            return ConnectionUpdate(version=version, **given)

        if _validate(plan, line, lambda: ConnectionUpdate(version=connection.version, **{
            k: v for k, v in fields.items() if not k.endswith("_element_id")
        })) is None:
            return

        def update() -> None:
            current = self.db.get(ArchitectureConnection, connection.id)
            assert current is not None
            records.update_connection(self.db, self.project, self.actor, connection.id, build(current.version))

        change = ChangeOut(
            action="update", record_type="connection", code=connection.unique_code, label=connection.unique_code, line=line.number, fields=shown,
        )
        plan.add(CONNECTIONS, change, update, CONNECTION_MANAGE_PERMISSION)

    def _plan_route(self, item: _Conn) -> None:
        """Plans a connection's route when its line gives `via`, `bends` or `shape`; what the line leaves out is kept."""
        line, state = item.line, self.state
        shape_given = "shape" in line.values
        if line.via is None and line.bends is None and not shape_given:
            return
        stored = state.route_of(item.connection) if item.connection is not None else None
        first, second, points, shape = stored if stored is not None else (None, None, (), None)
        if line.via is not None:
            first, second = (None if end == "auto" else end for end in line.via)
        if line.bends is not None:
            points = line.bends
        if shape_given:
            shape = None if line.values["shape"] == "default" else line.values["shape"]
        if stored is not None and (first, second, points, shape) == stored:
            return
        if stored is None and not (first or second or points or shape):
            return

        def route() -> None:
            connection_id = item.connection.id if item.connection is not None else self.run.created[line.number]
            connection = self.db.get(ArchitectureConnection, connection_id)
            assert connection is not None
            diagrams.set_connection_route(
                self.db, self.project, self.actor, self.diagram.id, self._version(), connection,
                source_point=AttachPoint(first) if first else None, target_point=AttachPoint(second) if second else None,
                points=[WaypointIn(x=x, y=y) for x, y in points], line_shape=LineShape(shape) if shape else None,
            )

        label = item.connection.unique_code if item.connection is not None else f"new {line.source.text if line.source else ''}"
        fields = [
            field_change("line ends", " ".join(p or "auto" for p in stored[:2]) if stored else None, f"{first or 'auto'} {second or 'auto'}"),
        ]
        change = ChangeOut(action="update", record_type="route", code=label, label=label, line=line.number, fields=fields)
        self.plan.add(ROUTES, change, route)

    # -- unplacing, notes, settings --------------------------------------

    def _plan_unplace(self) -> None:
        state, plan = self.state, self.plan
        final = {item.element.id for item in self.elems if item.element is not None}
        for element_id, element in state.elements.items():
            if element_id in final:
                continue
            code = state.code_of(element)
            if element_id not in state.readable:
                plan.error(0, f"{code} is on the diagram and cannot be read, so its line cannot be removed.")
                continue

            def unplace(element_id: uuid.UUID = element_id) -> None:
                diagrams.remove_placement(self.db, self.project.id, self.actor, self.diagram.id, self._version(), element_id)

            change = ChangeOut(
                action="unplace", record_type="element", code=code, label=_label(code, element.name),
                note="Taken off this diagram. The element stays in the model.",
            )
            plan.add(UNPLACE, change, unplace)
        kept = {item.connection.id for item in self.conns if item.connection is not None}
        placed_final = {i.element.id for i in self.elems if i.element is not None}
        for connection in state.connections:
            if connection.id not in kept and connection.source_element_id in placed_final and connection.target_element_id in placed_final:
                plan.warn(
                    0, f"{connection.unique_code} is not in the text. A connection is drawn whenever both its ends are on the "
                    "diagram, so it is unchanged.",
                )

    def _plan_settings(self) -> None:
        diagram, options = self.diagram, self.document.options
        wanted = {
            "connection_detail": (options.get("detail"), diagram.connection_detail), "line_hops": (options.get("hops"), diagram.line_hops),
            "show_connection_names": (options.get("names"), diagram.show_connection_names),
        }
        fields: dict[str, Any] = {}
        shown = []
        labels = {"connection_detail": "detail", "line_hops": "hops", "show_connection_names": "names"}
        for column, (text, current) in wanted.items():
            if text is not None and (text == "on") != current:
                fields[column] = text == "on"
                shown.append(field_change(labels[column], current, text == "on"))
        shape = options.get("shape")
        if shape is not None and shape != diagram.line_shape:
            fields["line_shape"] = LineShape(shape)
            shown.append(field_change("shape", diagram.line_shape, shape))
        if not fields:
            return

        def update() -> None:
            diagrams.update_diagram(self.db, self.project, self.actor, self.diagram.id, DiagramUpdate(version=self._version(), **fields))

        change = ChangeOut(action="update", record_type="settings", label="Diagram settings", fields=shown)
        self.plan.add(SETTINGS, change, update)

    def _note_target(self, line: Line, ref: Ref) -> tuple[str, str] | None:
        """The `(kind, key)` of what a note points at, or an error against the line."""
        key = ref.key or ""
        if key in self.by_key:
            return "element", key
        if key in self.conn_by_key:
            return "connection", key
        self.plan.error(line.number, f"{ref.text} is not an element or connection in this text.")
        return None

    def _target_id(self, kind: str, key: str) -> uuid.UUID:
        if kind == "element":
            return self._element_id(Ref(code=key) if not key.startswith("+") else Ref(handle=key[1:]))
        item = self.conn_by_key[key]
        return item.connection.id if item.connection is not None else self.run.created[item.line.number]

    def _plan_notes(self) -> None:
        state, plan = self.state, self.plan
        lines = [ln for ln in self.document.lines if ln.kind == "note"]
        old = list(state.notes)
        old_lines = [_note_line(state, n) for n in old]

        def key_of(line: Line) -> tuple[Any, ...]:
            values = line.values
            return (
                values.get("title", ""), values.get("text", ""), values.get("tone", "neutral"), values.get("align", "left"),
                values.get("size", "manual"), frozenset(t.text for t in line.targets),
            )

        old_keys = [key_of(n) for n in old_lines]
        pairs, loose, free_old = pair_by_key(old_keys, [key_of(line) for line in lines])
        resolved: list[list[tuple[str, str]]] = []
        for line in lines:
            found = [self._note_target(line, t) for t in line.targets]
            resolved.append([t for t in found if t is not None])
        if not plan.ok or not (loose or free_old or any(old_keys[o] != key_of(lines[n]) for n, o in pairs.items())):
            return
        base = len(self.slots)
        self.slots.extend([(0.0, 0.0)] * len(loose))
        slot_of = {index: base + n for n, index in enumerate(loose)}

        def save() -> None:
            wanted: list[NoteIn] = []
            for index, line in enumerate(lines):
                target_ids = [(kind, self._target_id(kind, key)) for kind, key in resolved[index]]
                values = line.values
                look: dict[str, Any] = {
                    "title": values.get("title", ""), "text": values.get("text", ""), "tone": NoteTone(values.get("tone", "neutral")),
                    "text_align": NoteAlign(values.get("align", "left")), "size_mode": NoteSizeMode(values.get("size", "manual")),
                }
                if index not in pairs:
                    x, y = self.slots[slot_of[index]]
                    wanted.append(NoteIn(
                        x=x, y=y, width=NOTE_BOX[0], height=NOTE_BOX[1], leaders=[_new_leader(k, i) for k, i in target_ids], **look,
                    ))
                    continue
                note = old[pairs[index]]
                kept: list[LeaderIn] = []
                covered: set[tuple[str, uuid.UUID]] = set()
                for leader in state.leaders.get(note.id, []):
                    pair = _leader_target(leader)
                    if pair is not None and (pair not in target_ids or pair in covered):
                        continue
                    if pair is not None:
                        covered.add(pair)
                    kept.append(diagrams.leader_in(leader))
                kept += [_new_leader(k, i) for k, i in target_ids if (k, i) not in covered]
                wanted.append(NoteIn(id=note.id, x=note.x, y=note.y, width=note.width, height=note.height, leaders=kept, **look))
            diagrams.save_notes(self.db, self.project, self.actor, self.diagram.id, self._version(), wanted)

        changes: list[ChangeOut] = []
        for index, line in enumerate(lines):
            if index in pairs and old_keys[pairs[index]] == key_of(line):
                continue
            title = line.values.get("title") or "Note"
            if index in pairs:
                before = old_lines[pairs[index]]
                keys = sorted(set(before.values) | set(line.values))
                fields = [field_change(k, before.values.get(k), line.values.get(k)) for k in keys if before.values.get(k) != line.values.get(k)]
                if {t.text for t in before.targets} != {t.text for t in line.targets}:
                    fields.append(field_change("points at", ", ".join(t.text for t in before.targets), ", ".join(t.text for t in line.targets)))
                changes.append(ChangeOut(action="update", record_type="note", label=title, line=line.number, fields=fields))
            else:
                changes.append(ChangeOut(
                    action="create", record_type="note", label=title, line=line.number,
                    fields=[field_change(k, None, v) for k, v in line.values.items()],
                ))
        for position in free_old:
            changes.append(ChangeOut(
                action="remove", record_type="note", label=old[position].title or "Note", destructive=True,
                note="The note belongs to this diagram only.",
            ))
        plan.add_group(NOTES, changes, save)


def _leader_target(leader: ArchitectureNoteLeader) -> tuple[str, uuid.UUID] | None:
    """What a leader to an element or a connection points at, or `None` for any other kind (kept as drawn)."""
    if leader.kind == LeaderKind.ELEMENT.value and leader.element_id is not None:
        return "element", leader.element_id
    if leader.kind == LeaderKind.CONNECTION.value and leader.connection_id is not None:
        return "connection", leader.connection_id
    return None


def _new_leader(kind: str, target_id: uuid.UUID) -> LeaderIn:
    """A leader to an element or a connection with the default look."""
    if kind == "element":
        return LeaderIn(kind=LeaderKind.ELEMENT, element_id=target_id, start_style=LineEnd.NONE, end_style=LineEnd.ARROW)
    return LeaderIn(kind=LeaderKind.CONNECTION, connection_id=target_id, start_style=LineEnd.NONE, end_style=LineEnd.ARROW)


def plan_block(db: Session, project: Project, actor: User, diagram: ArchitectureDiagram, document: Document) -> tuple[Plan, BlockState]:
    """Plans a parsed text against a block diagram without writing anything.

    Args:
        db: The session.
        project: The diagram's project.
        actor: The person applying the text.
        diagram: The diagram, with its current `version`.
        document: The parsed text.

    Returns:
        The plan (problems, steps and the permissions it needs) and the diagram's state as read.
    """
    planner = _BlockPlanner(db, project, actor, diagram, document)
    planner._find_elements()
    planner._plan_elements()
    planner._plan_connections()
    planner._plan_unplace()
    planner._plan_notes()
    planner._plan_settings()
    if planner.plan.ok:
        free = free_slots(planner.state.boxes(), len(planner.slots), ELEMENT_BOX[0], ELEMENT_BOX[1])
        planner.slots[:] = free
    return planner.plan, planner.state
