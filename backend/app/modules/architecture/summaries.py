"""
Module: modules.architecture.summaries

The `ArtefactSummaryProvider`s for the `architecture_element`, `architecture_connection` and
`architecture_diagram`, `architecture_state_machine_diagram` and `architecture_state` artefact types, so core (the link
graph, the "Add a link" finder) and other modules can label, status-badge and visibility-check a record without
importing its models.

Responsibilities:
- Build an `ArtefactSummary` (`ELM-001 name`, `CON-001 name (ELM-001 → ELM-002)`, status, archived
  flag) with a `status` facet for the finder, and offer one-query batch lookups for a viewing project.

Design decisions:
- A project sees its own records here and the elements other owners share with it (`visibility.Viewer.of_project`:
  collection grants to the project or an ancestor with descendants). The hooks have no person, so a grant to a
  group, or access through another project the person can open, is not applied here; that is only ever less
  than the person's own view. An organisation-owned element carries no project and its organisation, and no
  `list_for_organization` is offered: core resolves an organisation-qualified code for any member of the
  organisation, which would show an element nobody shared with them. A caller that has the person asks
  `organization_records_for_user`, which applies that person's organisation-level visibility.
- A connection with no name is labelled by its code and its ends. A diagram is the project's own record
  (`DGM-001 name`) and is never shared, so its provider reads the project's rows only.

Dependencies: this module's models and labels; `modules.registry` for the summary dataclasses;
`services.summary_facets`.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models.project import Project
from app.models.user import User
from app.modules.architecture.labels import INACTIVE_STATUSES, RECORD_STATUS_LABEL
from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureDiagram,
    ArchitectureElement,
    ArchitectureState,
    ArchitectureStateMachineDiagram,
)
from app.modules.architecture.service import CONNECTION_ARTEFACT_TYPE, DIAGRAM_ARTEFACT_TYPE, ELEMENT_ARTEFACT_TYPE, STATE_MACHINE_ARTEFACT_TYPE
from app.modules.architecture.visibility import Viewer, granted_element_ids, visible_element_ids
from app.modules.registry import ArtefactSummary, ArtefactSummaryProvider, BrowseLevel, summary_is_dropped
from app.services.ended_filter import live_flat
from app.services.summary_facets import status_facet

BROWSE_LEVELS = (BrowseLevel("status", "Status"),)


def _facets(status: str) -> dict[str, Any]:
    """The `status` facet a summary carries for the scoped finder."""
    return {"status": status_facet(status, RECORD_STATUS_LABEL)}


def _element_query(*conditions: Any):
    return select(ArchitectureElement).where(*conditions)


def _element_summaries(elements: Sequence[ArchitectureElement]) -> list[ArtefactSummary]:
    return [
        ArtefactSummary(
            id=e.id, project_id=e.project_id, organization_id=e.organization_id, label=f"{e.unique_code} {e.name}",
            status=e.status, facets=_facets(e.status),
        )
        for e in elements
    ]


def _get_element(db: Session, element_id: UUID) -> ArtefactSummary | None:
    element = db.scalar(_element_query(ArchitectureElement.id == element_id))
    return None if element is None else _element_summaries([element])[0]


def _viewer(db: Session, project_id: UUID) -> Viewer:
    """The project as a viewer with no person (see the module docstring)."""
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    assert organization_id is not None
    return Viewer.of_project(project_id, organization_id)


def _list_elements(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    """The project's own open-or-draft elements and the unarchived, unretired elements shared with it."""
    shared = granted_element_ids(db, _viewer(db, project_id))
    rows = db.scalars(_element_query(
        live_flat(ELEMENT_ARTEFACT_TYPE, ArchitectureElement.status),
        (ArchitectureElement.project_id == project_id)
        | (ArchitectureElement.id.in_(shared) & ArchitectureElement.status.not_in(INACTIVE_STATUSES)),
    )).all()
    return sorted(_element_summaries(rows), key=lambda s: s.label)


def _get_many_elements(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    visible = visible_element_ids(db, _viewer(db, project_id), ids)
    if not visible:
        return []
    return _element_summaries(db.scalars(_element_query(ArchitectureElement.id.in_(visible))).all())


def _organization_elements_for_user(
    db: Session, organization_id: UUID, user: User, ids: Collection[UUID] | None,
) -> list[ArtefactSummary]:
    """The organisation-owned elements `user` may read at organisation level, ordered by label; archived elements
    are included, for the caller to leave out."""
    conditions: list[Any] = [ArchitectureElement.organization_id == organization_id]
    if ids is not None:
        conditions.append(ArchitectureElement.id.in_(list(ids)))
    # query-order-ok: the result is sorted by label below
    rows = db.scalars(_element_query(*conditions)).all()
    visible = visible_element_ids(db, Viewer.of_organization(user, organization_id), [row.id for row in rows])
    return sorted(_element_summaries([row for row in rows if row.id in visible]), key=lambda s: (s.label, str(s.id)))


ELEMENT_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_element, list_for_project=_list_elements, get_many_in_project=_get_many_elements,
    browse_levels=BROWSE_LEVELS, organization_records_for_user=_organization_elements_for_user,
)


def _connection_query(*conditions: Any):
    source, target = aliased(ArchitectureElement), aliased(ArchitectureElement)
    return select(ArchitectureConnection, source.unique_code, target.unique_code).join(
        source, source.id == ArchitectureConnection.source_element_id,
    ).join(target, target.id == ArchitectureConnection.target_element_id).where(*conditions)


def _connection_summaries(rows: Sequence[Any]) -> list[ArtefactSummary]:
    return [
        ArtefactSummary(
            id=c.id, project_id=c.project_id,
            label=f"{c.unique_code} {c.name + ' ' if c.name else ''}({source} → {target})",
            status=c.status, facets=_facets(c.status),
        )
        for c, source, target in rows
    ]


def _get_connection(db: Session, connection_id: UUID) -> ArtefactSummary | None:
    row = db.execute(_connection_query(ArchitectureConnection.id == connection_id)).first()
    return None if row is None else _connection_summaries([tuple(row)])[0]


def _list_connections(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    rows = db.execute(_connection_query(
        ArchitectureConnection.project_id == project_id, live_flat(CONNECTION_ARTEFACT_TYPE, ArchitectureConnection.status),
    )).all()
    return sorted(_connection_summaries([tuple(r) for r in rows]), key=lambda s: s.label)


def _get_many_connections(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    rows = db.execute(_connection_query(
        ArchitectureConnection.id.in_(ids), ArchitectureConnection.project_id == project_id,
    )).all()
    return _connection_summaries([tuple(r) for r in rows])


CONNECTION_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_connection, list_for_project=_list_connections, get_many_in_project=_get_many_connections,
    browse_levels=BROWSE_LEVELS,
)


def _diagram_summaries(rows: Sequence[ArchitectureDiagram]) -> list[ArtefactSummary]:
    return [
        ArtefactSummary(
            id=d.id, project_id=d.project_id, label=f"{d.unique_code} {d.name}", status=d.status,
            facets=_facets(d.status),
        )
        for d in rows
    ]


def _get_diagram(db: Session, diagram_id: UUID) -> ArtefactSummary | None:
    row = db.get(ArchitectureDiagram, diagram_id)
    return None if row is None else _diagram_summaries([row])[0]


def _list_diagrams(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    # query-order-ok: the summaries are sorted by label below
    rows = db.scalars(select(ArchitectureDiagram).where(
        ArchitectureDiagram.project_id == project_id, live_flat(DIAGRAM_ARTEFACT_TYPE, ArchitectureDiagram.status),
    )).all()
    return sorted(_diagram_summaries(rows), key=lambda s: s.label)


def _get_many_diagrams(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    # query-order-ok: the caller keys the summaries by id
    return _diagram_summaries(db.scalars(select(ArchitectureDiagram).where(
        ArchitectureDiagram.id.in_(ids), ArchitectureDiagram.project_id == project_id,
    )).all())


DIAGRAM_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_diagram, list_for_project=_list_diagrams, get_many_in_project=_get_many_diagrams, browse_levels=BROWSE_LEVELS,
)


def _readable_machines(db: Session, project_id: UUID, rows: Sequence[ArchitectureStateMachineDiagram]) -> list[ArchitectureStateMachineDiagram]:
    """The diagrams whose element the project may read, so a summary never names a diagram of a hidden element."""
    readable = visible_element_ids(db, _viewer(db, project_id), {r.element_id for r in rows})
    return [r for r in rows if r.element_id in readable]


def _machine_summaries(rows: Sequence[ArchitectureStateMachineDiagram]) -> list[ArtefactSummary]:
    return [
        ArtefactSummary(
            id=d.id, project_id=d.project_id, label=f"{d.unique_code} {d.name}", status=d.status,
            facets=_facets(d.status),
        )
        for d in rows
    ]


def _get_machine(db: Session, machine_id: UUID) -> ArtefactSummary | None:
    row = db.get(ArchitectureStateMachineDiagram, machine_id)
    if row is None or not _readable_machines(db, row.project_id, [row]):
        return None
    return _machine_summaries([row])[0]


def _list_machines(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    # query-order-ok: the summaries are sorted by label below
    rows = db.scalars(select(ArchitectureStateMachineDiagram).where(
        ArchitectureStateMachineDiagram.project_id == project_id, live_flat(STATE_MACHINE_ARTEFACT_TYPE, ArchitectureStateMachineDiagram.status),
    )).all()
    return sorted(_machine_summaries(_readable_machines(db, project_id, rows)), key=lambda s: s.label)


def _get_many_machines(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    # query-order-ok: the caller keys the summaries by id
    rows = db.scalars(select(ArchitectureStateMachineDiagram).where(
        ArchitectureStateMachineDiagram.id.in_(ids), ArchitectureStateMachineDiagram.project_id == project_id,
    )).all()
    return _machine_summaries(_readable_machines(db, project_id, rows))


STATE_MACHINE_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_machine, list_for_project=_list_machines, get_many_in_project=_get_many_machines, browse_levels=BROWSE_LEVELS,
)


def _state_summaries(db: Session, project_id: UUID, rows: Sequence[ArchitectureState]) -> list[ArtefactSummary]:
    """A state follows its diagram: it is named only when the diagram's element is readable, and carries its status."""
    diagram_ids = {r.state_machine_diagram_id for r in rows}
    if not diagram_ids:
        return []
    machines = {
        # query-order-ok: fills a dict keyed by diagram id
        d.id: d for d in _readable_machines(db, project_id, db.scalars(
            select(ArchitectureStateMachineDiagram).where(ArchitectureStateMachineDiagram.id.in_(diagram_ids))
        ).all())
    }
    return [
        ArtefactSummary(
            id=s.id, project_id=s.project_id, label=f"{s.unique_code} {s.name}", status=machines[s.state_machine_diagram_id].status,
            facets=_facets(machines[s.state_machine_diagram_id].status),
        )
        for s in rows if s.state_machine_diagram_id in machines
    ]


def _get_state(db: Session, state_id: UUID) -> ArtefactSummary | None:
    row = db.get(ArchitectureState, state_id)
    found = [] if row is None else _state_summaries(db, row.project_id, [row])
    return found[0] if found else None


def _list_states(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    # query-order-ok: the summaries are sorted by label below
    rows = db.scalars(select(ArchitectureState).where(ArchitectureState.project_id == project_id)).all()
    return sorted((s for s in _state_summaries(db, project_id, rows) if not summary_is_dropped("architecture_state_machine_diagram", s)),
        key=lambda s: s.label)


def _get_many_states(db: Session, project_id: UUID, ids: Sequence[UUID]) -> list[ArtefactSummary]:
    # query-order-ok: the caller keys the summaries by id
    rows = db.scalars(select(ArchitectureState).where(ArchitectureState.id.in_(ids), ArchitectureState.project_id == project_id)).all()
    return _state_summaries(db, project_id, rows)


STATE_SUMMARY_PROVIDER = ArtefactSummaryProvider(
    get=_get_state, list_for_project=_list_states, get_many_in_project=_get_many_states, browse_levels=BROWSE_LEVELS,
)
