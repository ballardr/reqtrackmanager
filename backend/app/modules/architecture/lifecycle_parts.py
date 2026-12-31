"""
Module: modules.architecture.lifecycle_parts

The records that move with an Architecture diagram: what a diagram is made of, so approving or withdrawing it can move
its parts in the same action (`services.lifecycle_parts`).

Responsibilities:
- A block diagram's parts: the project's own elements it places and the connections it draws, found with the
  resolver's roll-up rule (`diagram_resolver.resolve` with no toggle switched off).
- A state machine diagram's parts: the element it describes and that element's connections.
- Which other live diagrams and state machine diagrams use each part (`used_by`), so a shared part is reported and a
  withdrawal keeps it.
- `move`: one part to a state through its own transition (guard, version, lifecycle check, audit event).

Design decisions:
- Only records the project owns are parts; an element of the organisation, or of another project shared in, is never
  listed or moved, because another owner approves it.
- Parts are listed in the order they move: elements deepest first (a child is finished before its parent), then
  connections by code.
- A diagram's own state never depends on its parts; the parts follow it, not the reverse.

Dependencies: `records`, `diagrams`, `state_machines`, `diagram_resolver`, `visibility`, `registry` (the part types).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.architecture import diagrams, records
from app.modules.architecture.diagram_resolver import ModelConnection, resolve
from app.modules.architecture.enums import RecordStatus
from app.modules.architecture.labels import INACTIVE_STATUSES
from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureDiagram,
    ArchitectureDiagramPlacement,
    ArchitectureElement,
    ArchitectureStateMachineDiagram,
)
from app.modules.architecture.records import ElementOwner, RuleError
from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    DIAGRAM_ARTEFACT_TYPE,
    ELEMENT_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
)
from app.modules.architecture.visibility import ancestor_parents
from app.modules.registry import LifecyclePart, LifecycleParts


def _element_part(element: ArchitectureElement, used_by: Iterable[str]) -> LifecyclePart:
    return LifecyclePart(ELEMENT_ARTEFACT_TYPE, element.id, element.unique_code, element.name, element.status, tuple(used_by))


def _connection_part(connection: ArchitectureConnection, used_by: Iterable[str]) -> LifecyclePart:
    title = connection.name or connection.unique_code
    return LifecyclePart(CONNECTION_ARTEFACT_TYPE, connection.id, connection.unique_code, title, connection.status, tuple(used_by))


def _live_connections(db: Session, project_id: uuid.UUID) -> list[ArchitectureConnection]:
    """The project's connections that are not withdrawn, abandoned or rejected, in code order."""
    return [
        c for c in records.list_connections(db, project_id, include_archived=True) if c.status not in INACTIVE_STATUSES
    ]


def _drawn(
    placed: Iterable[uuid.UUID], parents: Mapping[uuid.UUID, uuid.UUID | None], connections: Iterable[ArchitectureConnection],
) -> set[uuid.UUID]:
    """The connections a diagram that places `placed` draws on a line, by the resolver's rule with nothing switched off."""
    known = [c for c in connections if c.source_element_id in parents and c.target_element_id in parents]
    resolution = resolve(
        placed=list(placed), parents=parents,
        connections=[ModelConnection(c.id, c.source_element_id, c.target_element_id, True) for c in known],
        merge_parallel=False,
    )
    return {connection_id for line in resolution.lines for connection_id in line.connection_ids}


def _depth(element_id: uuid.UUID, parents: Mapping[uuid.UUID, uuid.UUID | None]) -> int:
    """How many ancestors `element_id` has in `parents` (the walk is capped, so a corrupt cycle ends)."""
    depth, current = 0, parents.get(element_id)
    while current is not None and depth < 32:
        depth += 1
        current = parents.get(current)
    return depth


def _users_of(
    db: Session, project_id: uuid.UUID, elements: Mapping[uuid.UUID, ArchitectureElement],
    connections: list[ArchitectureConnection], parents: Mapping[uuid.UUID, uuid.UUID | None],
    *, skip_diagram: uuid.UUID | None, skip_machine: uuid.UUID | None,
) -> tuple[dict[uuid.UUID, list[str]], dict[uuid.UUID, list[str]]]:
    """The codes of the other live diagrams and state machine diagrams that use each element and connection.

    A block diagram uses an element it places and a connection it draws; a state machine diagram uses the element it
    describes and that element's connections.

    Args:
        db: Active session (read only).
        project_id: The project.
        elements: The elements asked about, by id.
        connections: The connections asked about.
        parents: `{element id: parent id}` covering every placed element and connection end.
        skip_diagram / skip_machine: The record whose parts these are, left out of the users.

    Returns:
        `({element id: codes}, {connection id: codes})`, codes sorted.
    """
    element_users: dict[uuid.UUID, set[str]] = {i: set() for i in elements}
    connection_users: dict[uuid.UUID, set[str]] = {c.id: set() for c in connections}

    live = [
        d for d in db.scalars(select(ArchitectureDiagram).where(
            ArchitectureDiagram.project_id == project_id, ArchitectureDiagram.status.not_in(INACTIVE_STATUSES),
        ).order_by(ArchitectureDiagram.unique_code, ArchitectureDiagram.id))
        if d.id != skip_diagram
    ]
    placements: dict[uuid.UUID, list[uuid.UUID]] = {d.id: [] for d in live}
    if live:
        for diagram_id, element_id in db.execute(
            select(ArchitectureDiagramPlacement.diagram_id, ArchitectureDiagramPlacement.element_id)
            .where(ArchitectureDiagramPlacement.diagram_id.in_(placements))
            .order_by(ArchitectureDiagramPlacement.diagram_id, ArchitectureDiagramPlacement.element_id)
        ):
            placements[diagram_id].append(element_id)
    for diagram in live:
        placed = placements[diagram.id]
        for element_id in placed:
            if element_id in element_users:
                element_users[element_id].add(diagram.unique_code)
        for connection_id in _drawn(placed, parents, connections):
            connection_users[connection_id].add(diagram.unique_code)

    machines = db.execute(
        select(ArchitectureStateMachineDiagram.id, ArchitectureStateMachineDiagram.unique_code, ArchitectureStateMachineDiagram.element_id)
        .where(
            ArchitectureStateMachineDiagram.project_id == project_id,
            ArchitectureStateMachineDiagram.status.not_in(INACTIVE_STATUSES),
        ).order_by(ArchitectureStateMachineDiagram.unique_code, ArchitectureStateMachineDiagram.id)
    ).all()
    for machine_id, code, element_id in machines:
        if machine_id == skip_machine:
            continue
        if element_id in element_users:
            element_users[element_id].add(code)
        for connection in connections:
            if element_id in (connection.source_element_id, connection.target_element_id):
                connection_users[connection.id].add(code)
    return (
        {i: sorted(codes) for i, codes in element_users.items()},
        {i: sorted(codes) for i, codes in connection_users.items()},
    )


def _parts_of_elements(
    db: Session, project: Project, elements: dict[uuid.UUID, ArchitectureElement], connections: list[ArchitectureConnection],
    parents: Mapping[uuid.UUID, uuid.UUID | None], *, skip_diagram: uuid.UUID | None, skip_machine: uuid.UUID | None,
) -> list[LifecyclePart]:
    """The parts for `elements` and `connections`, elements deepest first and then connections by code."""
    element_users, connection_users = _users_of(
        db, project.id, elements, connections, parents, skip_diagram=skip_diagram, skip_machine=skip_machine,
    )
    ordered = sorted(elements.values(), key=lambda e: (-_depth(e.id, parents), e.unique_code, str(e.id)))
    return [_element_part(e, element_users[e.id]) for e in ordered] + [
        _connection_part(c, connection_users[c.id]) for c in connections
    ]


def _diagram_parts(db: Session, project: Project, diagram_id: uuid.UUID) -> list[LifecyclePart]:
    """The elements a block diagram places and the connections it draws (those the project owns)."""
    diagram = db.get(ArchitectureDiagram, diagram_id)
    if diagram is None or diagram.project_id != project.id:
        return []
    placed = [p.element_id for p in diagrams.placements_of(db, diagram_id)]
    connections = _live_connections(db, project.id)
    involved = set(placed) | {c.source_element_id for c in connections} | {c.target_element_id for c in connections}
    parents = ancestor_parents(db, involved)
    drawn = _drawn(placed, parents, connections)
    owned = {
        e.id: e for e in db.scalars(select(ArchitectureElement).where(
            ArchitectureElement.id.in_(placed), ArchitectureElement.project_id == project.id,
        ))
    } if placed else {}
    return _parts_of_elements(
        db, project, owned, [c for c in connections if c.id in drawn], parents, skip_diagram=diagram_id, skip_machine=None,
    )


def _machine_parts(db: Session, project: Project, machine_id: uuid.UUID) -> list[LifecyclePart]:
    """The element a state machine diagram describes and that element's connections (those the project owns)."""
    machine = db.get(ArchitectureStateMachineDiagram, machine_id)
    if machine is None or machine.project_id != project.id:
        return []
    element = db.get(ArchitectureElement, machine.element_id)
    if element is None or element.project_id != project.id:
        return []
    connections = [
        c for c in _live_connections(db, project.id) if element.id in (c.source_element_id, c.target_element_id)
    ]
    involved = {element.id} | {c.source_element_id for c in connections} | {c.target_element_id for c in connections}
    parents = ancestor_parents(db, involved)
    return _parts_of_elements(db, project, {element.id: element}, connections, parents, skip_diagram=None, skip_machine=machine_id)


def _move(db: Session, user: User, project: Project, part: LifecyclePart, target: str) -> None:
    """Moves one part to `target` through its type's own status function (row lock, version, lifecycle check, audit event)."""
    status = RecordStatus(target)
    try:
        if part.artefact_type == ELEMENT_ARTEFACT_TYPE:
            element = db.scalar(select(ArchitectureElement).where(ArchitectureElement.id == part.record_id).with_for_update())
            if element is None:
                raise RuleError("Element not found.", 404)
            records.change_element_status(db, ElementOwner.of_project(project), user, element.id, element.version, status)
        else:
            connection = db.scalar(select(ArchitectureConnection).where(ArchitectureConnection.id == part.record_id).with_for_update())
            if connection is None:
                raise RuleError("Connection not found.", 404)
            records.change_connection_status(db, project, user, connection.id, connection.version, status)
    except RuleError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


LIFECYCLE_PARTS: dict[str, LifecycleParts] = {
    DIAGRAM_ARTEFACT_TYPE: LifecycleParts(parts=_diagram_parts, move=_move),
    STATE_MACHINE_ARTEFACT_TYPE: LifecycleParts(parts=_machine_parts, move=_move),
}
