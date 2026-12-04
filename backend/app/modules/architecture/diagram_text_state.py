"""
Module: modules.architecture.diagram_text_state

The text view of a state machine diagram: writes the diagram as text and plans the changes a text makes to it.

Responsibilities:
- Read a state machine diagram (its states with their nesting, transitions, notes and settings) into a `Document`
  (`state_document`).
- Compare a parsed text with the diagram and plan every change (`plan_state`): states and transitions created, updated or
  deleted, notes and settings.
- Name every problem against the line that caused it.

Design decisions:
- A state machine owns its content, so unlike a block diagram the text is the whole truth: a state line that is removed
  deletes the state (and the transitions that touch it), and a transition line that is removed deletes the transition. Every
  deletion is listed in the preview and needs a confirmation to apply.
- A state is found by its code. A transition has no code, so it is matched to the stored one by its two states and label
  (exact match first), then by its two states in order, so an edit is an update that keeps the transition and not a delete
  and a create. A rewired transition (a different state at either end) is a delete and a create.
- State names are unique within the diagram. When a text swaps or reuses names (a rename into a name another state gives up,
  or into the name of a state the text removes), the states that give up a contested name are first moved to a temporary
  name, so the order of the changes never trips the name rule.
- Every change goes through the record's own function (version lock, audit event, nesting rules). Positions are not in the
  text: an existing state keeps its box and a new one takes a free place below the drawing.
- A line's `via`, `bends` and `shape` are layout: a line that leaves them out keeps what was drawn.

Dependencies: `diagram_text_parser`, `diagram_text_syntax`, `diagram_text_common`, `state_machines`, `state_shapes`, `diagrams`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.architecture import diagrams, state_machines
from app.modules.architecture.diagram_text_common import (
    ChangeOut,
    Plan,
    field_change,
    free_slots,
    pair_by_key,
)
from app.modules.architecture.diagram_text_syntax import STATE, Document, Line, Ref
from app.modules.architecture.enums import AttachPoint, LabelPosition, LeaderKind, LineEnd, LineShape, NoteAlign, NoteSizeMode, NoteTone, StateKind
from app.modules.architecture.models import (
    ArchitectureDiagramNote,
    ArchitectureState,
    ArchitectureStateMachineDiagram,
    ArchitectureTransition,
)
from app.modules.architecture.schemas import LeaderIn, NoteIn, StateCreate, StateMachineDiagramUpdate, StateUpdate, TransitionIn, WaypointIn
from app.modules.architecture.state_machines import MAX_STATE_DEPTH
from app.modules.architecture.state_shapes import STATE_DEFAULT_HEIGHT, STATE_DEFAULT_WIDTH, STATE_MARKERS
from app.modules.architecture.visibility import Viewer

#: Phases of a state machine plan, in the order they run.
FREE_NAMES, CREATE_STATES, UPDATE_STATES, TRANSITIONS, DELETE_STATES, FINAL_NAMES, NOTES, SETTINGS = 5, 10, 20, 30, 40, 50, 60, 70

_NOTE_BOX = (160.0, 60.0)


# --- The diagram as it stands ----------------------------------------------


class StateTextState:
    """A state machine diagram and everything the text can say about it, read once.

    Attributes:
        states / transitions: The diagram's states (by id) and transitions (in order).
        notes / leaders: The diagram's notes and their leaders.
    """

    def __init__(self, db: Session, project: Project, actor: User, diagram: ArchitectureStateMachineDiagram) -> None:
        self.db, self.project, self.actor, self.diagram = db, project, actor, diagram
        rows = state_machines.states_of(db, diagram.id)
        self.states: dict[uuid.UUID, ArchitectureState] = {s.id: s for s in rows}
        self.by_code = {s.unique_code.upper(): s for s in rows}
        self.transitions = state_machines.transitions_of(db, diagram.id)
        self.notes = diagrams.machine_notes_of(db, diagram.id)
        self.leaders = diagrams.leaders_of(db, [n.id for n in self.notes])

    def code(self, state_id: uuid.UUID) -> str:
        """The code of a state of the diagram."""
        return self.states[state_id].unique_code.upper()

    def boxes(self) -> list[tuple[float, float, float, float]]:
        """Every box on the drawing (states and notes), for finding a free place."""
        return [(s.x, s.y, s.width, s.height) for s in self.states.values()] + [(n.x, n.y, n.width, n.height) for n in self.notes]


# --- Writing the diagram ---------------------------------------------------


def _state_line(state: ArchitectureState, depth: int) -> Line:
    values: dict[str, str] = {}
    for key, value in (
        ("entry", state.entry_action), ("exit", state.exit_action), ("do", state.activity), ("label", state.label),
        ("desc", state.description),
    ):
        if value:
            values[key] = value
    if state.label_position != LabelPosition.INSIDE.value:
        values["label-at"] = state.label_position
    kind = None if state.kind == StateKind.STATE.value else state.kind
    return Line(number=0, kind="state", depth=depth, ref=Ref(code=state.unique_code.upper()), name=state.name, type_name=kind, values=values)


def _transition_line(st: StateTextState, transition: ArchitectureTransition) -> Line:
    values = {"desc": transition.description} if transition.description else {}
    if transition.line_shape:
        values["shape"] = transition.line_shape
    line = Line(
        number=0, kind="transition", source=Ref(code=st.code(transition.source_state_id)),
        target=Ref(code=st.code(transition.target_state_id)), event=transition.event, guard=transition.guard,
        action=transition.action, values=values,
    )
    if transition.source_point or transition.target_point:
        line.via = (transition.source_point or "auto", transition.target_point or "auto")
    if transition.points:
        line.bends = tuple((float(p["x"]), float(p["y"])) for p in transition.points)
    return line


def _note_line(st: StateTextState, note: ArchitectureDiagramNote) -> Line:
    values = {key: value for key, value in (("title", note.title), ("text", note.text)) if value}
    for key, value, default in (
        ("tone", note.tone, NoteTone.NEUTRAL.value), ("align", note.text_align, NoteAlign.LEFT.value),
        ("size", note.size_mode, NoteSizeMode.MANUAL.value),
    ):
        if value != default:
            values[key] = value
    targets = tuple(
        Ref(code=st.code(leader.state_id)) for leader in st.leaders.get(note.id, [])
        if leader.kind == LeaderKind.STATE.value and leader.state_id in st.states
    )
    return Line(number=0, kind="note", values=values, targets=targets)


def state_document(st: StateTextState) -> Document:
    """The diagram as a document: its settings, states (nested), transitions and notes."""
    diagram = st.diagram
    options = {"hops": "on" if diagram.line_hops else "off", "shape": diagram.line_shape}
    children: dict[uuid.UUID | None, list[ArchitectureState]] = {}
    for state in st.states.values():
        children.setdefault(state.parent_state_id if state.parent_state_id in st.states else None, []).append(state)
    lines: list[Line] = []

    def walk(parent: uuid.UUID | None, depth: int) -> None:
        for state in sorted(children.get(parent, []), key=lambda s: (s.unique_code, str(s.id))):
            lines.append(_state_line(state, depth))
            walk(state.id, depth + 1)

    walk(None, 0)
    lines += [_transition_line(st, t) for t in st.transitions]
    lines += [_note_line(st, n) for n in st.notes]
    return Document(STATE, options, lines)


# --- Planning --------------------------------------------------------------


@dataclass
class _St:
    """A state line and the stored state it names."""

    line: Line
    state: ArchitectureState | None = None
    name: str = ""


@dataclass
class _Run:
    """What steps share while a plan runs: the ids of records the text created, by line number."""

    created: dict[int, uuid.UUID] = field(default_factory=dict)


def _validate(plan: Plan, line: Line, build: Any) -> Any:
    """Builds a request model, reporting a limit it breaks against the line."""
    try:
        return build()
    except ValidationError as error:
        first = error.errors()[0]
        plan.error(line.number, f"{'.'.join(str(p) for p in first['loc']) or 'value'}: {first['msg']}")
        return None


class _StatePlanner:
    """Plans one text against one state machine diagram."""

    def __init__(self, db: Session, project: Project, actor: User, diagram: ArchitectureStateMachineDiagram, document: Document) -> None:
        self.db, self.project, self.actor, self.diagram, self.document = db, project, actor, diagram, document
        self.st = StateTextState(db, project, actor, diagram)
        self.plan = Plan()
        self.run = _Run()
        self.items: list[_St] = []
        self.by_key: dict[str, _St] = {}
        self.slots: list[tuple[float, float]] = []
        self.contested_names: set[str] = set()
        self.items_by_line: dict[int, _St] = {}

    def _version(self) -> int:
        return state_machines.get_state_machine(
            self.db, Viewer.of_user(self.actor, self.project), self.project.id, self.diagram.id,
        ).version

    def _state_id(self, ref: Ref) -> uuid.UUID:
        """The id of the state a reference names, at run time."""
        item = self.by_key[ref.key or ""]
        return item.state.id if item.state is not None else self.run.created[item.line.number]

    # -- states -----------------------------------------------------------

    def _resolve(self) -> None:
        """Finds each state line's stored state and settles every final name."""
        lines = [ln for ln in self.document.lines if ln.kind == "state"]
        for line in lines:
            assert line.ref is not None
            item = _St(line)
            if not line.ref.is_new:
                item.state = self.st.by_code.get(line.ref.code or "")
                if item.state is None:
                    self.plan.error(line.number, f"{line.ref.code} is not a state of this diagram.")
                    continue
                item.name = line.name if line.name is not None else item.state.name
            self.items.append(item)
            if line.ref.key is not None:
                self.by_key[line.ref.key] = item
        used = {item.name.casefold() for item in self.items if item.state is not None or item.line.name is not None}
        for item in self.items:
            if item.state is None:
                item.name = item.line.name if item.line.name is not None else self._default_name(item.line, used)
                used.add(item.name.casefold())
        seen: dict[str, Line] = {}
        for item in self.items:
            key = item.name.casefold()
            if key in seen:
                self.plan.error(item.line.number, f"The name '{item.name}' is already used on line {seen[key].number}.")
            seen[key] = seen.get(key, item.line)

    @staticmethod
    def _default_name(line: Line, used: set[str]) -> str:
        """The name a marker with no name is given: its kind, with a number when that is taken."""
        base = (line.type_name or "state").capitalize()
        name, count = base, 1
        while name.casefold() in used:
            count += 1
            name = f"{base} {count}"
        return name

    def _kind_of(self, item: _St) -> str:
        return item.line.type_name or StateKind.STATE.value

    def _check_lines(self) -> None:
        for item in self.items:
            line = item.line
            kind = self._kind_of(item)
            if kind == StateKind.STATE.value and (line.values.get("label") or line.values.get("label-at")) and not line.bare:
                self.plan.error(line.number, "Only an initial, final or choice state carries a label.")
            if line.parent is not None and self._kind_of(self.items_by_line[line.parent]) != StateKind.STATE.value:
                self.plan.error(line.number, "Only an ordinary state can contain other states.")
            if line.depth + 1 > MAX_STATE_DEPTH:
                self.plan.error(line.number, f"States can be nested at most {MAX_STATE_DEPTH} levels deep.")

    def _parent_ref(self, item: _St) -> Ref | None:
        return self.document.lines[item.line.parent].ref if item.line.parent is not None else None

    def _plan_states(self) -> None:
        position = {id(line): index for index, line in enumerate(self.document.lines)}
        self.items_by_line = {position[id(i.line)]: i for i in self.items}
        self._check_lines()
        if not self.plan.ok:
            return
        for item in self.items:
            if item.state is None:
                self._plan_create(item)
            else:
                self._plan_update(item)

    def _plan_create(self, item: _St) -> None:
        line, plan = item.line, self.plan
        kind = self._kind_of(item)
        values = line.values
        payload = _validate(plan, line, lambda: StateCreate(
            version=1, name=item.name, description=values.get("desc", ""), kind=StateKind(kind), entry_action=values.get("entry", ""),
            exit_action=values.get("exit", ""), activity=values.get("do", ""), label=values.get("label", ""),
            label_position=LabelPosition(values.get("label-at", "inside")),
        ))
        if payload is None:
            return
        parent = self._parent_ref(item)
        self.slots.append((0.0, 0.0))
        slot = len(self.slots) - 1
        size = STATE_MARKERS[StateKind(kind)][0] if kind != StateKind.STATE.value else None

        def create() -> None:
            x, y = self.slots[slot]
            width, height = (float(size), float(size)) if size else (float(STATE_DEFAULT_WIDTH), float(STATE_DEFAULT_HEIGHT))
            made = state_machines.add_state(self.db, self.project, self.actor, self.diagram.id, payload.model_copy(update={
                "version": self._version(), "x": x, "y": y, "width": width, "height": height,
                "parent_state_id": self._state_id(parent) if parent is not None else None,
            }))
            self.run.created[line.number] = made.id

        fields = [field_change("name", None, item.name), field_change("kind", None, kind)]
        if parent is not None:
            fields.append(field_change("inside", None, parent.text))
        plan.add(CREATE_STATES, ChangeOut(action="create", record_type="state", label=f"new {item.name}", line=line.number, fields=fields), create)

    def _plan_update(self, item: _St) -> None:
        line, state, plan = item.line, item.state, self.plan
        assert state is not None
        if line.bare and line.depth == 0:
            return
        parent = self._parent_ref(item)
        fields: dict[str, Any] = {}
        shown = []
        renamed = False
        if not line.bare:
            values = line.values
            for column, label, wanted, current in (
                ("kind", "kind", self._kind_of(item), state.kind), ("entry_action", "entry", values.get("entry", ""), state.entry_action),
                ("exit_action", "exit", values.get("exit", ""), state.exit_action), ("activity", "do", values.get("do", ""), state.activity),
                ("label", "label", values.get("label", ""), state.label),
                ("label_position", "label position", values.get("label-at", "inside"), state.label_position),
                ("description", "description", values.get("desc", ""), state.description),
            ):
                if wanted != current:
                    fields[column] = wanted
                    shown.append(field_change(label, current, wanted))
            renamed = item.name != state.name
            if renamed:
                shown.insert(0, field_change("name", state.name, item.name))
        current_parent = self._current_parent_code(state)
        if (parent.key if parent else None) != current_parent:
            fields["parent_state_id"] = True
            shown.append(field_change("inside", current_parent, parent.text if parent else None))
        if not fields and not renamed:
            return
        plain: dict[str, Any] = {k: v for k, v in fields.items() if k != "parent_state_id"}
        if "kind" in plain:
            plain["kind"] = StateKind(plain["kind"])
        if "label_position" in plain:
            plain["label_position"] = LabelPosition(plain["label_position"])
        if _validate(plan, line, lambda: StateUpdate(version=1, **plain)) is None:
            return
        freed = renamed and state.name.casefold() in self.contested_names
        name_now = item.name if renamed and not freed else None

        def update() -> None:
            given: dict[str, Any] = dict(plain)
            if name_now is not None:
                given["name"] = name_now
            if "parent_state_id" in fields:
                given["parent_state_id"] = self._state_id(parent) if parent is not None else None
            if given:
                state_machines.update_state(self.db, self.project, self.actor, state.id, StateUpdate(version=self._version(), **given))

        plan.add(UPDATE_STATES, ChangeOut(
            action="update", record_type="state", code=state.unique_code, label=f"{state.unique_code} {item.name}", line=line.number,
            fields=shown,
        ), update)
        if freed:
            self._final_rename(state, item.name)

    def _current_parent_code(self, state: ArchitectureState) -> str | None:
        return self.st.code(state.parent_state_id) if state.parent_state_id in self.st.states else None

    def _final_rename(self, state: ArchitectureState, name: str) -> None:
        """Adds the step that gives a state its final name after the temporary one."""
        def rename() -> None:
            state_machines.update_state(self.db, self.project, self.actor, state.id, StateUpdate(version=self._version(), name=name))

        self.plan.add(FINAL_NAMES, None, rename)

    def _plan_names(self) -> None:
        """Works out which names are contested and moves their holders to a temporary name first."""
        kept = {i.state.id for i in self.items if i.state is not None}
        released: dict[str, ArchitectureState] = {}
        taken: set[str] = set()
        for item in self.items:
            if item.state is None:
                taken.add(item.name.casefold())
            elif item.line.name is not None and item.name.casefold() != item.state.name.casefold():
                released[item.state.name.casefold()] = item.state
                taken.add(item.name.casefold())
        for state in self.st.states.values():
            if state.id not in kept:
                released[state.name.casefold()] = state
        self.contested_names = set(released) & taken
        for name in self.contested_names:
            state = released[name]
            temp = f"~{uuid.uuid4().hex[:16]}"

            def free(state: ArchitectureState = state, temp: str = temp) -> None:
                state_machines.update_state(self.db, self.project, self.actor, state.id, StateUpdate(version=self._version(), name=temp))

            self.plan.add(FREE_NAMES, None, free)

    def _plan_removals(self) -> None:
        kept = {i.state.id for i in self.items if i.state is not None}
        removed = [s for s in self.st.states.values() if s.id not in kept]

        def depth(state: ArchitectureState) -> int:
            count, parent_id = 0, state.parent_state_id
            while parent_id is not None and parent_id in self.st.states:
                parent_id = self.st.states[parent_id].parent_state_id
                count += 1
            return count

        for state in sorted(removed, key=lambda s: (-depth(s), s.unique_code)):
            impact = state_machines.impact_of_state(self.db, state)

            def delete(state: ArchitectureState = state) -> None:
                state_machines.delete_state(self.db, self.project, self.actor, state.id, self._version())

            note = f"Also removes {impact['links']} link(s) that name it." if impact["links"] else ""
            self.plan.add(DELETE_STATES, ChangeOut(
                action="remove", record_type="state", code=state.unique_code, label=f"{state.unique_code} {state.name}",
                note=note, destructive=True,
            ), delete)

    # -- transitions ------------------------------------------------------

    def _plan_transitions(self) -> None:
        plan, st = self.plan, self.st
        lines = [ln for ln in self.document.lines if ln.kind == "transition"]
        for line in lines:
            assert line.source is not None and line.target is not None
            for ref, side in ((line.source, "source"), (line.target, "target")):
                if ref.key not in self.by_key:
                    plan.error(line.number, f"The {side} {ref.text} is not a state in this text.")
        if not plan.ok:
            return
        old_label = [
            (st.code(t.source_state_id), st.code(t.target_state_id), t.event, t.guard, t.action) for t in st.transitions
        ]
        new_label = [(ln.source.key, ln.target.key, ln.event, ln.guard, ln.action) for ln in lines if ln.source and ln.target]
        exact: dict[int, int] = {}
        free_old = list(range(len(old_label)))
        loose: list[int] = []
        for index, key in enumerate(new_label):
            match = next((o for o in free_old if old_label[o] == key), None)
            if match is None:
                loose.append(index)
            else:
                exact[index] = match
                free_old.remove(match)
        pairs = dict(exact)
        for index in list(loose):
            ends = new_label[index][:2]
            match = next((o for o in free_old if old_label[o][:2] == ends), None)
            if match is not None:
                pairs[index] = match
                free_old.remove(match)
                loose.remove(index)
        for index, line in enumerate(lines):
            if index in pairs:
                self._plan_transition_update(line, st.transitions[pairs[index]])
            else:
                self._plan_transition_create(line)
        for position in free_old:
            transition = st.transitions[position]
            label = f"{old_label[position][0]} -> {old_label[position][1]}" + (f" : {transition.event}" if transition.event else "")

            def delete(transition: ArchitectureTransition = transition) -> None:
                state_machines.delete_transition(self.db, self.project, self.actor, self.diagram.id, transition.id, self._version())

            plan.add(TRANSITIONS, ChangeOut(action="remove", record_type="transition", label=label, destructive=True), delete)

    def _route_fields(self, line: Line, current: ArchitectureTransition | None) -> dict[str, Any]:
        """The route fields a line sets (`via`, `bends`, `shape`); what it leaves out is not in the result."""
        out: dict[str, Any] = {}
        if line.via is not None:
            first, second = (None if end == "auto" else AttachPoint(end) for end in line.via)
            out.update(source_point=first, target_point=second)
        if line.bends is not None:
            out["points"] = [WaypointIn(x=x, y=y) for x, y in line.bends]
        if "shape" in line.values:
            out["line_shape"] = None if line.values["shape"] == "default" else LineShape(line.values["shape"])
        return out

    def _plan_transition_create(self, line: Line) -> None:
        assert line.source is not None and line.target is not None
        source, target = line.source, line.target
        route = self._route_fields(line, None)
        payload = _validate(self.plan, line, lambda: TransitionIn(
            version=1, event=line.event, guard=line.guard, action=line.action, description=line.values.get("desc", ""), **route,
        ))
        if payload is None:
            return

        def create() -> None:
            state_machines.add_transition(self.db, self.project, self.actor, self.diagram.id, payload.model_copy(update={
                "version": self._version(), "source_state_id": self._state_id(source), "target_state_id": self._state_id(target),
            }))

        label = f"{source.text} -> {target.text}" + (f" : {line.event}" if line.event else "")
        self.plan.add(TRANSITIONS, ChangeOut(action="create", record_type="transition", label=label, line=line.number), create)

    def _plan_transition_update(self, line: Line, transition: ArchitectureTransition) -> None:
        assert line.source is not None and line.target is not None
        source, target = line.source, line.target
        fields: dict[str, Any] = {}
        shown = []
        for column, wanted in (("event", line.event), ("guard", line.guard), ("action", line.action), ("description", line.values.get("desc", ""))):
            if wanted != getattr(transition, column):
                fields[column] = wanted
                shown.append(field_change(column, getattr(transition, column), wanted))
        route = self._route_fields(line, transition)
        stored = {
            "source_point": AttachPoint(transition.source_point) if transition.source_point else None,
            "target_point": AttachPoint(transition.target_point) if transition.target_point else None,
            "points": [WaypointIn(x=p["x"], y=p["y"]) for p in transition.points],
            "line_shape": LineShape(transition.line_shape) if transition.line_shape else None,
        }
        for column, wanted in route.items():
            if wanted != stored[column]:
                fields[column] = wanted
                shown.append(field_change(column.replace("_", " "), "set" if stored[column] else None, "set" if wanted else None))
        if not fields:
            return
        if _validate(self.plan, line, lambda: TransitionIn(version=1, **fields)) is None:
            return

        def update() -> None:
            state_machines.update_transition(
                self.db, self.project, self.actor, self.diagram.id, transition.id, TransitionIn(version=self._version(), **fields),
            )

        label = f"{source.text} -> {target.text}" + (f" : {line.event}" if line.event else "")
        self.plan.add(TRANSITIONS, ChangeOut(action="update", record_type="transition", label=label, line=line.number, fields=shown), update)

    # -- notes and settings ----------------------------------------------

    def _plan_notes(self) -> None:
        st, plan = self.st, self.plan
        lines = [ln for ln in self.document.lines if ln.kind == "note"]
        old = list(st.notes)
        old_lines = [_note_line(st, n) for n in old]

        def key_of(line: Line) -> tuple[Any, ...]:
            v = line.values
            return (v.get("title", ""), v.get("text", ""), v.get("tone", "neutral"), v.get("align", "left"), v.get("size", "manual"),
                    frozenset(t.text for t in line.targets))

        old_keys = [key_of(n) for n in old_lines]
        pairs, loose, free_old = pair_by_key(old_keys, [key_of(line) for line in lines])
        for line in lines:
            for ref in line.targets:
                if ref.key not in self.by_key:
                    plan.error(line.number, f"{ref.text} is not a state in this text.")
        if not plan.ok or not (loose or free_old or any(old_keys[o] != key_of(lines[n]) for n, o in pairs.items())):
            return
        base = len(self.slots)
        self.slots.extend([(0.0, 0.0)] * len(loose))
        slot_of = {index: base + n for n, index in enumerate(loose)}

        def save() -> None:
            wanted: list[NoteIn] = []
            for index, line in enumerate(lines):
                state_ids = [self._state_id(t) for t in line.targets]
                v = line.values
                look: dict[str, Any] = {
                    "title": v.get("title", ""), "text": v.get("text", ""), "tone": NoteTone(v.get("tone", "neutral")),
                    "text_align": NoteAlign(v.get("align", "left")), "size_mode": NoteSizeMode(v.get("size", "manual")),
                }
                if index not in pairs:
                    x, y = self.slots[slot_of[index]]
                    wanted.append(NoteIn(x=x, y=y, width=_NOTE_BOX[0], height=_NOTE_BOX[1], leaders=[_state_leader(i) for i in state_ids], **look))
                    continue
                note = old[pairs[index]]
                kept: list[LeaderIn] = []
                covered: set[uuid.UUID] = set()
                for leader in st.leaders.get(note.id, []):
                    if leader.kind == LeaderKind.STATE.value and leader.state_id is not None:
                        if leader.state_id not in state_ids or leader.state_id in covered:
                            continue
                        covered.add(leader.state_id)
                    kept.append(diagrams.leader_in(leader))
                kept += [_state_leader(i) for i in state_ids if i not in covered]
                wanted.append(NoteIn(id=note.id, x=note.x, y=note.y, width=note.width, height=note.height, leaders=kept, **look))
            state_machines.save_notes(self.db, self.project, self.actor, self.diagram.id, self._version(), wanted)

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
                changes.append(ChangeOut(action="create", record_type="note", label=title, line=line.number,
                                         fields=[field_change(k, None, v) for k, v in line.values.items()]))
        for position in free_old:
            changes.append(ChangeOut(
                action="remove", record_type="note", label=old[position].title or "Note", destructive=True,
                note="The note belongs to this diagram only.",
            ))
        plan.add_group(NOTES, changes, save)

    def _plan_settings(self) -> None:
        diagram, options = self.diagram, self.document.options
        fields: dict[str, Any] = {}
        shown = []
        hops = options.get("hops")
        if hops is not None and (hops == "on") != diagram.line_hops:
            fields["line_hops"] = hops == "on"
            shown.append(field_change("hops", diagram.line_hops, hops == "on"))
        shape = options.get("shape")
        if shape is not None and shape != diagram.line_shape:
            fields["line_shape"] = LineShape(shape)
            shown.append(field_change("shape", diagram.line_shape, shape))
        if not fields:
            return

        def update() -> None:
            state_machines.update_state_machine(
                self.db, self.project, self.actor, self.diagram.id, StateMachineDiagramUpdate(version=self._version(), **fields),
            )

        self.plan.add(SETTINGS, ChangeOut(action="update", record_type="settings", label="Diagram settings", fields=shown), update)


def _state_leader(state_id: uuid.UUID) -> LeaderIn:
    """A leader to a state with the default look."""
    return LeaderIn(kind=LeaderKind.STATE, state_id=state_id, start_style=LineEnd.NONE, end_style=LineEnd.ARROW)


def plan_state(
    db: Session, project: Project, actor: User, diagram: ArchitectureStateMachineDiagram, document: Document,
) -> tuple[Plan, StateTextState]:
    """Plans a parsed text against a state machine diagram without writing anything.

    Args:
        db: The session.
        project: The diagram's project.
        actor: The person applying the text.
        diagram: The diagram, with its current `version`.
        document: The parsed text.

    Returns:
        The plan (problems and steps) and the diagram's state as read.
    """
    planner = _StatePlanner(db, project, actor, diagram, document)
    planner._resolve()
    if planner.plan.ok:
        planner._plan_names()
        planner._plan_states()
        planner._plan_transitions()
        planner._plan_removals()
        planner._plan_notes()
        planner._plan_settings()
    if planner.plan.ok:
        planner.slots[:] = free_slots(planner.st.boxes(), len(planner.slots), STATE_DEFAULT_WIDTH, STATE_DEFAULT_HEIGHT)
    return planner.plan, planner.st

