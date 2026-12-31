"""
Module: modules.architecture.diagram_copy

Copy for the two diagram types: a new draft block diagram or state machine diagram that starts as a copy of another one of
the same project (`RecordCopier` for `architecture_diagram` and `architecture_state_machine_diagram`, called by
`services.record_copy`, which makes the root through `create_diagram_copy` / `create_state_machine_copy` and then
calls the `copy_*_parts` function).

Responsibilities:
- `create_diagram_copy` / `copy_diagram_parts`: the diagram's own fields; then its placements, notes with their leaders,
  line anchors, boundary boxes and view toggles with their manual members.
- `create_state_machine_copy` / `copy_state_machine_parts`: the diagram's own fields; then its states (with codes of
  their own), transitions, and notes with their leaders.

Design decisions:
- A copy is a view or a behaviour over the same model: its placements name the same elements and connections, so nothing
  of the model is duplicated. A state is the diagram's own part, so each state is created afresh with a new code; links,
  tags and comments of a state stay with the source's state.
- Rows are copied from stored rows (already valid), not replayed through the layout save, so a stored box whose
  connection is no longer outer, or an anchor whose line is not drawn, is kept as it is in the source. What the person
  cannot use is left out instead of refusing the copy: an element the caller cannot read (or a retired one of another
  owner, or an archived one) is not placed in the copy, and the anchors, leaders and toggle members that name it go
  with it. The scope element is the diagram's identity, so a scope the caller cannot use refuses the copy.
- The copy is a draft at version 1, with no status history, comments, links or versions of the source.
- Tags and places of the diagram are carried by the engine, not here.

Dependencies: `diagrams`, `state_machines`, `visibility`, `models`, core `services.sequences`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from fastapi import HTTPException

from app.modules.architecture import boundaries as boundary_rules
from app.modules.architecture import diagrams, state_machines
from app.modules.architecture.enums import LeaderKind, LineShape
from app.modules.architecture.models import (
    ArchitectureDiagram,
    ArchitectureDiagramAnchor,
    ArchitectureDiagramBoundary,
    ArchitectureDiagramNote,
    ArchitectureDiagramPlacement,
    ArchitectureDiagramToggle,
    ArchitectureDiagramToggleMember,
    ArchitectureNoteLeader,
    ArchitectureState,
    ArchitectureStateMachineDiagram,
    ArchitectureTransition,
)
from app.modules.architecture.records import RuleError
from app.modules.architecture.schemas import DiagramCreate, StateMachineDiagramCreate
from app.modules.architecture.service import STATE_ARTEFACT_TYPE, STATE_CODE_PREFIX
from app.modules.architecture.visibility import Viewer, visible_element_ids
from app.modules.registry import RecordImportContext
from app.services.sequences import generate_unique_code


def _as_http(error: RuleError) -> HTTPException:
    """A rule refusal as the response the person reads."""
    return HTTPException(error.status_code, str(error))


def _copy_notes(
    ctx: RecordImportContext, source_notes: list[ArchitectureDiagramNote], owner: dict[str, uuid.UUID],
    keep_leader: Any, remap: Any,
) -> int:
    """Copies `source_notes` and their leaders onto the owner named by `owner` (`diagram_id` or
    `state_machine_diagram_id`). `keep_leader(leader) -> bool` says whether a leader still has something to point at and
    `remap(leader, row)` rewrites the target ids of its new row. Returns how many notes were copied."""
    leaders = diagrams.leaders_of(ctx.db, [n.id for n in source_notes])
    for note in source_notes:
        row = ArchitectureDiagramNote(
            id=uuid.uuid4(), **owner, text=note.text, x=note.x, y=note.y, width=note.width, height=note.height,
            sort_order=note.sort_order, tone=note.tone, title=note.title, text_align=note.text_align, size_mode=note.size_mode,
        )
        ctx.db.add(row)
        ctx.db.flush()
        order = 0
        for leader in leaders.get(note.id, []):
            if not keep_leader(leader):
                continue
            new_leader = ArchitectureNoteLeader(
                note_id=row.id, sort_order=order, kind=leader.kind, element_id=leader.element_id,
                connection_id=leader.connection_id, state_id=leader.state_id, transition_id=leader.transition_id, x=leader.x,
                y=leader.y, start_point=leader.start_point, points=[dict(p) for p in leader.points], line_shape=leader.line_shape,
                start_style=leader.start_style, end_style=leader.end_style,
            )
            remap(leader, new_leader)
            ctx.db.add(new_leader)
            order += 1
    ctx.db.flush()
    return len(source_notes)


def create_diagram_copy(
    ctx: RecordImportContext, source: ArchitectureDiagram, title: str | None, overrides: Mapping[str, str],
) -> ArchitectureDiagram:
    """Makes the draft diagram a copy starts as: the source's own fields, none of its content.

    Args:
        ctx: The copy's session, project and actor.
        source: The diagram to copy (the project's own).
        title: The copy's name, or `None` for the source's with " (copy)".
        overrides: Unused; a diagram copy takes none.

    Returns:
        The new diagram, flushed and not committed.

    Raises:
        HTTPException: 400 when the diagram's scope element or folder cannot be used by the caller.
    """
    try:
        return diagrams.create_diagram(
            ctx.db, ctx.project, ctx.user, DiagramCreate(
                name=title or f"{source.name} (copy)", purpose=source.purpose, scope_element_id=source.scope_element_id,
                connection_detail=source.connection_detail, line_hops=source.line_hops,
                show_connection_names=source.show_connection_names, line_shape=LineShape(source.line_shape),
                folder_id=source.folder_id, activate=False, populate=False,
            ),
        )
    except RuleError as error:
        raise _as_http(error) from None


def copy_diagram_parts(ctx: RecordImportContext, source: ArchitectureDiagram, copy: ArchitectureDiagram) -> None:
    """Copies the source's placements, anchors, boundaries, notes and toggles onto `copy`, leaving out what the caller
    cannot use (an element they cannot read, a retired one of another owner, an archived one) with the anchors, leaders
    and toggle members that name it.

    Args:
        ctx: The copy's session, project and actor.
        source: The diagram copied from.
        copy: The new diagram.
    """
    db, user = ctx.db, ctx.user
    viewer = Viewer.of_user(user, ctx.project)
    placements = diagrams.placements_of(db, source.id)
    usable = diagrams.placeable_element_ids(db, viewer, [p.element_id for p in placements])
    for placement in placements:
        if placement.element_id in usable:
            db.add(ArchitectureDiagramPlacement(
                diagram_id=copy.id, element_id=placement.element_id, x=placement.x, y=placement.y, width=placement.width,
                height=placement.height, collapsed=placement.collapsed,
            ))
    for anchor in diagrams.anchors_of(db, source.id):
        if anchor.source_element_id in usable and anchor.target_element_id in usable:
            db.add(ArchitectureDiagramAnchor(
                diagram_id=copy.id, source_element_id=anchor.source_element_id, target_element_id=anchor.target_element_id,
                connection_id=anchor.connection_id, source_point=anchor.source_point, target_point=anchor.target_point,
                points=[dict(p) for p in anchor.points], line_shape=anchor.line_shape,
            ))
    for boundary in boundary_rules.boundaries_of(db, source.id):
        db.add(ArchitectureDiagramBoundary(
            diagram_id=copy.id, connection_id=boundary.connection_id, x=boundary.x, y=boundary.y, width=boundary.width,
            height=boundary.height,
        ))
    db.flush()
    _copy_notes(
        ctx, diagrams.notes_of(db, source.id), {"diagram_id": copy.id},
        lambda leader: leader.kind != LeaderKind.ELEMENT.value or leader.element_id in usable, lambda leader, row: None,
    )
    _copy_toggles(ctx, source, copy, viewer)


def _copy_toggles(ctx: RecordImportContext, source: ArchitectureDiagram, copy: ArchitectureDiagram, viewer: Viewer) -> None:
    """Copies the diagram's toggles with the manual members the caller may read."""
    db = ctx.db
    toggles = diagrams.toggles_of(db, source.id)
    members = diagrams.toggle_members(db, [t.id for t in toggles])
    readable = visible_element_ids(db, viewer, {m.element_id for rows in members.values() for m in rows if m.element_id})
    for toggle in toggles:
        row = ArchitectureDiagramToggle(
            diagram_id=copy.id, name=toggle.name, default_on=toggle.default_on, rule=dict(toggle.rule), sort_order=toggle.sort_order,
        )
        db.add(row)
        db.flush()
        for member in members.get(toggle.id, []):
            if member.element_id is not None and member.element_id not in readable:
                continue
            db.add(ArchitectureDiagramToggleMember(toggle_id=row.id, element_id=member.element_id, connection_id=member.connection_id))
    db.flush()


def _ordered_states(states: Iterable[ArchitectureState]) -> list[ArchitectureState]:
    """The states parents first, then by code, so a child is created after its parent."""
    by_parent: dict[uuid.UUID | None, list[ArchitectureState]] = {}
    for state in states:
        by_parent.setdefault(state.parent_state_id, []).append(state)
    ordered: list[ArchitectureState] = []
    queue = sorted(by_parent.get(None, []), key=lambda s: s.unique_code)
    while queue:
        state = queue.pop(0)
        ordered.append(state)
        queue.extend(sorted(by_parent.get(state.id, []), key=lambda s: s.unique_code))
    return ordered


def create_state_machine_copy(
    ctx: RecordImportContext, source: ArchitectureStateMachineDiagram, title: str | None, overrides: Mapping[str, str],
) -> ArchitectureStateMachineDiagram:
    """Makes the draft state machine diagram a copy starts as: the source's own fields, none of its states.

    Args:
        ctx: The copy's session, project and actor.
        source: The state machine diagram to copy (the project's own).
        title: The copy's name, or `None` for the source's with " (copy)".
        overrides: Unused; a state machine copy takes none.

    Returns:
        The new diagram, flushed and not committed.

    Raises:
        HTTPException: 400 when the element the diagram describes or its folder cannot be used by the caller.
    """
    try:
        copy = state_machines.create_state_machine(
            ctx.db, ctx.project, ctx.user, StateMachineDiagramCreate(
                name=title or f"{source.name} (copy)", description=source.description, element_id=source.element_id,
                line_shape=LineShape(source.line_shape), folder_id=source.folder_id, activate=False,
            ),
        )
    except RuleError as error:
        raise _as_http(error) from None
    copy.line_hops = source.line_hops
    return copy


def copy_state_machine_parts(
    ctx: RecordImportContext, source: ArchitectureStateMachineDiagram, copy: ArchitectureStateMachineDiagram,
) -> None:
    """Copies the source's states (with new codes), transitions and notes onto `copy`.

    Args:
        ctx: The copy's session, project and actor.
        source: The state machine diagram copied from.
        copy: The new diagram.
    """
    db, project, user = ctx.db, ctx.project, ctx.user
    states = state_machines.states_of(db, source.id)
    state_map: dict[uuid.UUID, uuid.UUID] = {}
    for state in _ordered_states(states):
        row = ArchitectureState(
            state_machine_diagram_id=copy.id, project_id=project.id,
            unique_code=generate_unique_code(db, project, STATE_ARTEFACT_TYPE, STATE_CODE_PREFIX),
            name=state.name, description=state.description, kind=state.kind,
            parent_state_id=state_map.get(state.parent_state_id) if state.parent_state_id else None,
            entry_action=state.entry_action, exit_action=state.exit_action, activity=state.activity, label=state.label,
            label_position=state.label_position, x=state.x, y=state.y, width=state.width, height=state.height,
            collapsed=state.collapsed, creator_id=user.id,
        )
        db.add(row)
        db.flush()
        state_map[state.id] = row.id
        state_machines._audit_state(db, row.id, "created", user, project.id, unique_code=row.unique_code, kind=row.kind)
    transition_map: dict[uuid.UUID, uuid.UUID] = {}
    for transition in state_machines.transitions_of(db, source.id):
        row_t = ArchitectureTransition(
            state_machine_diagram_id=copy.id, source_state_id=state_map[transition.source_state_id],
            target_state_id=state_map[transition.target_state_id], event=transition.event, guard=transition.guard,
            action=transition.action, description=transition.description, sort_order=transition.sort_order,
            source_point=transition.source_point, target_point=transition.target_point,
            points=[dict(p) for p in transition.points], line_shape=transition.line_shape,
        )
        db.add(row_t)
        db.flush()
        transition_map[transition.id] = row_t.id

    def remap(leader: ArchitectureNoteLeader, row: ArchitectureNoteLeader) -> None:
        row.state_id = state_map.get(leader.state_id) if leader.state_id else None
        row.transition_id = transition_map.get(leader.transition_id) if leader.transition_id else None

    _copy_notes(ctx, diagrams.machine_notes_of(db, source.id), {"state_machine_diagram_id": copy.id}, lambda leader: True, remap)


__all__ = ["copy_diagram_parts", "copy_state_machine_parts", "create_diagram_copy", "create_state_machine_copy"]
