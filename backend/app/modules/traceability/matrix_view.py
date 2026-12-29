"""
Module: modules.traceability.matrix_view

Generates a matrix from the relationship graph: the records of the first column, the records each further column reaches
from the column before it, and from them a chain table, a rows-against-columns grid or per-column reach counts.

Responsibilities:
- Read the first column's records (`row_records`) and walk the links one column at a time (`walk`), for a person
  (`NamingScope`: only records they can open) or for a count (`CountingScope`: what a rule would count).
- Lay the walk out as chain rows with paging (`Walk.chain_rows`, `Walk.chain_total`), as a grid (`grid`) or as reach
  counts (`Walk.reach`).

Design decisions:
- Nothing is stored: every read generates from the links as they are.
- One statement reads the links of a column's records per record type, and one per far type and project reads the
  records, so the cost grows with the columns and types and never with the records.
- A chain row is one path through the columns; a record with no further record ends its row with empty cells. Paths are
  counted without being built, so a page of a very large matrix costs the same as a small one's.
- A record a person may not be shown is never named. Where it is the only thing a column holds for a record, the cell
  says that records are not shown, so it does not read as a gap.
- A hop reached only through carried-over links (a link with a `note`) is marked inherited, as rule status marks it.
- Links into parent and child projects are followed only while `cross_project_traceability` is in effect. A count
  follows the viewer's access or the organisation's choice, exactly as rule status does (`cross_project.view_for`).
- Archived records are not part of a matrix.

Dependencies: `matrix_definition`, `rule_tree`, `cross_project`, `services.link_ends`, `services.record_summaries`,
`services.link_graph`, `modules.registry`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.organization import Organization
from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules import registry
from app.modules.registry import ArtefactSummary, summary_is_dropped
from app.modules.traceability import cross_project, rule_tree
from app.modules.traceability.matrix_definition import Level, Matrix, Rows
from app.modules.traceability.record_lists import link_types, record_text
from app.services import record_summaries
from app.services.link_ends import LinkEnd, link_ends
from app.services.link_graph import ArtefactResolver
from app.services.list_sort import natural_key

UNTYPED_PHRASE = "Linked"


@dataclass(frozen=True)
class Node:
    """A record in a matrix."""

    artefact_type: str
    record_id: uuid.UUID


@dataclass(frozen=True)
class Record:
    """What a matrix shows of a record.

    Attributes:
        node: The record.
        code: Its code as the project shows it, or its name for a type with no code.
        title: Its title, empty for a type with no code.
        status: Its lifecycle status, or `None`.
        project_id: Its project, `None` for an organisation-owned record.
    """

    node: Node
    code: str
    title: str
    status: str | None
    project_id: uuid.UUID | None


@dataclass(frozen=True)
class Hop:
    """A link step to a record of the next column.

    Attributes:
        node: The record reached.
        authored: Whether at least one of the links was authored or confirmed (carries no note).
        phrases: How the links read from the record before.
    """

    node: Node
    authored: bool
    phrases: tuple[str, ...]


@dataclass
class Step:
    """The hops from one column's records to the next.

    Attributes:
        hops: `{record: hops}` in code order; a record with none is absent.
        hidden: `{record: how many linked records of the next column may not be shown}`.
    """

    hops: dict[Node, list[Hop]] = field(default_factory=dict)
    hidden: dict[Node, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ChainCell:
    """One cell of a chain row.

    Attributes:
        node: The record, or `None` for a gap.
        inherited: The record is reached only through carried-over links.
        phrases: How its links read from the cell before; empty for the first column.
        not_shown: Records linked from the cell before that may not be shown; set on the first empty cell of a row.
    """

    node: Node | None
    inherited: bool = False
    phrases: tuple[str, ...] = ()
    not_shown: int = 0


class Scope(Protocol):
    """Which records at the far end of links a walk takes."""

    def admit(
        self, db: Session, artefact_type: str, project_id: uuid.UUID, ids: set[uuid.UUID],
    ) -> tuple[dict[uuid.UUID, ArtefactSummary], set[uuid.UUID]]:
        """`(admitted summaries, ids that exist for the walk but may not be shown)` for records of one type linked to
        in one project; an id in neither is not there."""
        ...


class NamingScope:
    """Takes the records a person can open and may read: the Links panel's rule."""

    def __init__(self, db: Session, project: Project, user_id: uuid.UUID) -> None:
        """
        Args:
            db: Active session (read only).
            project: The project the matrix is for.
            user_id: The viewer.
        """
        self.resolver = ArtefactResolver(db, project, user_id, include_related=True)

    def admit(
        self, db: Session, artefact_type: str, project_id: uuid.UUID, ids: set[uuid.UUID],
    ) -> tuple[dict[uuid.UUID, ArtefactSummary], set[uuid.UUID]]:
        self.resolver.resolve({artefact_type: ids}, {(artefact_type, i): project_id for i in ids})
        shown: dict[uuid.UUID, ArtefactSummary] = {}
        hidden: set[uuid.UUID] = set()
        for record_id in ids:
            summary = self.resolver.visible((artefact_type, record_id))
            if summary is None:
                hidden.add(record_id)
            elif not summary_is_dropped(artefact_type, summary):
                shown[record_id] = summary
        return shown, hidden


class CountingScope:
    """Takes the records a rule would count: those that exist, and across projects those the counting choice allows."""

    def __init__(self, project: Project, view: cross_project.CrossProjectView | None) -> None:
        """
        Args:
            project: The project being counted.
            view: `cross_project.view_for` the viewer.
        """
        self._project = project
        self._view = view
        #: Whether a record was left out because the viewer may not open it.
        self.left_out = False

    def admit(
        self, db: Session, artefact_type: str, project_id: uuid.UUID, ids: set[uuid.UUID],
    ) -> tuple[dict[uuid.UUID, ArtefactSummary], set[uuid.UUID]]:
        if project_id != self._project.id:
            if self._view is None:
                return {}, set()
            if not self._view.counts(project_id, artefact_type):
                self.left_out = True
                return {}, set()
        found = record_summaries.read_summaries(db, project_id, artefact_type, sorted(ids))
        return {i: s for i, s in found.items() if not summary_is_dropped(artefact_type, s)}, set()


def row_records(db: Session, project: Project, rows: Rows) -> list[ArtefactSummary]:
    """The records of the first column: the project's live records of the type, narrowed by sub-type and scope tree."""
    summaries = [
        s for s in record_summaries.list_summaries(db, project.id, rows.artefact_type) if not summary_is_dropped(rows.artefact_type, s)
    ]
    ids = [s.id for s in summaries]
    if rows.subtype is not None and ids:
        names = registry.resolve_record_subtypes(db, project.id, rows.artefact_type, ids)
        ids = [i for i in ids if (names.get(i) or "").casefold() == rows.subtype.casefold()]
    if rows.applies_when is not None and ids:
        fields = {key: f for key, (_module, f) in registry.get_rule_condition_fields().items()}
        held: dict[str, Mapping[uuid.UUID, Sequence[str | int]]] = {
            key: fields[key].values(db, project.id, rows.artefact_type, ids) if key in fields else {}
            for key in {c.field for c in rule_tree.conditions(rows.applies_when)}
        }
        scope_tree = rows.applies_when

        def in_scope(record_id: uuid.UUID) -> bool:
            return rule_tree.holds(scope_tree, lambda key: held.get(key, {}).get(record_id, ()))

        ids = [i for i in ids if in_scope(i)]
    wanted = set(ids)
    return sorted((s for s in summaries if s.id in wanted), key=lambda s: natural_key(s.label))


@dataclass
class Walk:
    """A generated matrix.

    Attributes:
        roots: The first column's records, in code order.
        steps: One per further column.
        summaries: Every record reached or listed, with the project it is in.
    """

    roots: list[Node]
    steps: list[Step]
    summaries: dict[Node, ArtefactSummary]
    _totals: dict[tuple[int, Node, bool], int] = field(default_factory=dict)

    @property
    def columns(self) -> int:
        """How many columns a chain row has."""
        return len(self.steps) + 1

    def _count(self, level: int, node: Node, gaps_only: bool) -> int:
        """How many chain rows start at `node` in column `level` (only those with a gap when `gaps_only`)."""
        if level == len(self.steps):
            return 0 if gaps_only else 1
        key = (level, node, gaps_only)
        if key not in self._totals:
            hops = self.steps[level].hops.get(node)
            if hops:
                self._totals[key] = sum(self._count(level + 1, h.node, gaps_only) for h in hops)
            elif gaps_only and self.steps[level].hidden.get(node):
                self._totals[key] = 0  # linked to records that are not shown, which is not a missing link
            else:
                self._totals[key] = 1
        return self._totals[key]

    def chain_total(self, *, gaps_only: bool = False) -> int:
        """The number of chain rows."""
        return sum(self._count(0, root, gaps_only) for root in self.roots)

    def chain_rows(self, *, offset: int = 0, limit: int | None = None, gaps_only: bool = False) -> list[list[ChainCell]]:
        """The chain rows from `offset`, at most `limit` of them (all when `None`)."""
        rows: list[list[ChainCell]] = []
        skipped = offset

        def visit(level: int, cell: ChainCell, node: Node, prefix: list[ChainCell]) -> Iterator[None]:
            nonlocal skipped
            size = self._count(level, node, gaps_only)
            if skipped >= size:
                skipped -= size
                return
            path = [*prefix, cell]
            hops = self.steps[level].hops.get(node) if level < len(self.steps) else None
            if hops:
                for hop in hops:
                    yield from visit(level + 1, ChainCell(hop.node, not hop.authored, hop.phrases), hop.node, path)
                return
            hidden = self.steps[level].hidden.get(node, 0) if level < len(self.steps) else 0
            gap = self.columns - len(path)
            tail = [ChainCell(None, not_shown=hidden if position == 0 else 0) for position in range(gap)]
            rows.append([*path, *tail])
            yield

        if limit == 0:
            return rows
        for root in self.roots:
            for _ in visit(0, ChainCell(root), root, []):
                if limit is not None and len(rows) >= limit:
                    return rows
        return rows

    def reach(self, depth: int) -> tuple[set[Node], set[Node]]:
        """`(first-column records with a path to column depth, those with such a path of authored links only)`."""
        any_path: set[Node] = {h.node for hops in self.steps[depth - 1].hops.values() for h in hops}
        authored: set[Node] = {h.node for hops in self.steps[depth - 1].hops.values() for h in hops if h.authored}
        # Walk back column by column; the last column's set is every record reached there.
        for level in range(depth - 1, -1, -1):
            hops_here = self.steps[level].hops
            any_path = {n for n, hops in hops_here.items() if any(h.node in any_path for h in hops)}
            authored = {n for n, hops in hops_here.items() if any(h.authored and h.node in authored for h in hops)}
        return any_path & set(self.roots), authored & set(self.roots)


def _link_phrase(end: LinkEnd, types: Mapping[uuid.UUID, RequirementLinkTypeDefinition]) -> str:
    link_type = None if end.link.link_type_id is None else types.get(end.link.link_type_id)
    if link_type is None:
        return UNTYPED_PHRASE
    return link_type.forward_name if end.outgoing else link_type.reverse_name


def _follows(level: Level, end: LinkEnd) -> bool:
    """Whether a link is one the column follows, by direction, link type and the type at its far end."""
    if level.direction != "either" and end.outgoing != (level.direction == "outgoing"):
        return False
    if level.link_types.mode == "untyped" and end.link.link_type_id is not None:
        return False
    if level.link_types.mode == "types" and end.link.link_type_id not in level.link_types.ids:
        return False
    return any(t.artefact_type == end.other_type for t in level.targets)


@dataclass
class Expanded:
    """What the walks of the projects of one widened scope share, so a record they all reach is expanded once.

    A record is recorded here only when its expansion cannot differ from one walk to another: every link the column
    follows stays inside the record's own project and the column names no project limit, so no walk's own position in
    the project tree decides anything. The walks must take far records through one `Scope`.

    Attributes:
        summaries: Every record any of the walks reached or listed.
        children: Per column step, `{record: the records its links reach}` for the records recorded.
        sort_keys: The cell order of records already sorted.
    """

    summaries: dict[Node, ArtefactSummary] = field(default_factory=dict)
    children: dict[int, dict[Node, list[Node]]] = field(default_factory=dict)
    sort_keys: dict[Node, tuple[Any, ...]] = field(default_factory=dict)


def walk(
    db: Session, project: Project, matrix: Matrix, roots: Sequence[ArtefactSummary], scope: Scope,
    shared: Expanded | None = None,
) -> Walk:
    """Walks the links of `matrix` from its first column's records.

    Args:
        db: Active session (read only).
        project: The project the matrix is for.
        matrix: The definition.
        roots: The first column's records (`row_records`, already narrowed by any list filter).
        scope: Which far records are taken.
        shared: What the earlier walks of a widened scope expanded; their records are not expanded again and their hops
            are left to the walk that made them (`merge` keeps the first). `None` for a walk on its own.

    Returns:
        The walk.
    """
    types = {t.id: t for t in link_types(db, project.organization_id)}
    relations = (
        cross_project.CrossProjectView(db, project, None) if cross_project.part_in_effect(db, project.id) else None
    )
    root_nodes = [Node(matrix.rows.artefact_type, s.id) for s in roots]
    known = shared if shared is not None else Expanded()
    summaries = known.summaries
    for s in roots:
        summaries.setdefault(Node(matrix.rows.artefact_type, s.id), s)
    frontier = list(root_nodes)
    steps: list[Step] = []

    def sort_key(node: Node) -> tuple[Any, ...]:
        found_key = known.sort_keys.get(node)
        if found_key is None:
            found_key = known.sort_keys[node] = natural_key(summaries[node].label)
        return found_key

    for depth, level in enumerate(matrix.levels):
        step = Step()
        steps.append(step)
        done = known.children.setdefault(depth, {})
        expanding = [node for node in frontier if node not in done]
        carried = [child for node in frontier for child in done.get(node, ())]
        # A record whose expansion could differ in another walk is expanded by each of them.
        own_position = bool(level.projects) or shared is None
        differs: set[Node] = set()
        by_type: dict[str, list[uuid.UUID]] = defaultdict(list)
        for node in expanding:
            by_type[node.artefact_type].append(node.record_id)
        candidates: list[tuple[Node, LinkEnd, uuid.UUID]] = []
        for artefact_type, record_ids in by_type.items():
            for end in link_ends(db, artefact_type, record_ids):
                if not _follows(level, end):
                    continue
                parent = Node(artefact_type, end.record_id)
                if end.other_project_id is not None or summaries[parent].project_id is None:
                    differs.add(parent)
                far_project = end.other_project_id or summaries[parent].project_id or project.id
                if far_project == project.id:
                    where: str | None = rule_tree.THIS_PROJECT
                else:
                    where = None if relations is None else relations.relation(far_project)
                if where is None or (level.projects and where not in level.projects):
                    continue
                candidates.append((parent, end, far_project))

        wanted: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
        for _parent, end, far_project in candidates:
            wanted[(end.other_type, far_project)].add(end.other_id)
        shown: dict[tuple[str, uuid.UUID], ArtefactSummary] = {}
        unseen: set[tuple[str, uuid.UUID]] = set()
        subtypes: dict[tuple[str, uuid.UUID], str | None] = {}
        needs_subtype = {t.artefact_type for t in level.targets if t.subtype}
        for (artefact_type, far_project), ids in wanted.items():
            admitted, hidden = scope.admit(db, artefact_type, far_project, ids)
            shown.update({(artefact_type, i): s for i, s in admitted.items()})
            unseen.update((artefact_type, i) for i in hidden)
            if admitted and artefact_type in needs_subtype:
                names = registry.resolve_record_subtypes(db, far_project, artefact_type, sorted(admitted))
                subtypes.update({(artefact_type, i): names.get(i) for i in admitted})

        found: dict[Node, dict[Node, tuple[bool, set[str]]]] = defaultdict(dict)
        not_shown: dict[Node, set[Node]] = defaultdict(set)
        for parent, end, _far_project in candidates:
            key = (end.other_type, end.other_id)
            child = Node(end.other_type, end.other_id)
            if key in unseen:
                not_shown[parent].add(child)
                continue
            summary = shown.get(key)
            if summary is None or not _matches_target(level, end.other_type, subtypes.get(key)):
                continue
            summaries.setdefault(child, summary)
            authored, phrases = found[parent].get(child, (False, set()))
            phrases.add(_link_phrase(end, types))
            found[parent][child] = (authored or end.link.note is None, phrases)

        step.hidden = {node: len(children) for node, children in not_shown.items()}
        for parent, children in found.items():
            step.hops[parent] = [
                Hop(child, authored, tuple(sorted(phrases)))
                for child, (authored, phrases) in sorted(children.items(), key=lambda c: sort_key(c[0]))
            ]
        if not own_position:
            done.update({
                node: [h.node for h in step.hops.get(node, ())] for node in expanding if node not in differs
            })
        frontier = list(dict.fromkeys([*(h.node for hops in step.hops.values() for h in hops), *carried]))
    return Walk(root_nodes, steps, summaries)


def merge(walks: Sequence[Walk]) -> Walk:
    """One matrix from the walks of several projects of a widened scope: their first-column records in the walks' order.
    A record reached by more than one walk keeps what the first, the request project's, found for it."""
    first = walks[0]
    listed = set(first.roots)
    for other in walks[1:]:
        added = [r for r in other.roots if r not in listed]
        first.roots.extend(added)
        listed.update(added)
        for step, more in zip(first.steps, other.steps, strict=True):
            for node, hops in more.hops.items():
                step.hops.setdefault(node, hops)
            for node, count in more.hidden.items():
                step.hidden.setdefault(node, count)
        for node, summary in other.summaries.items():
            first.summaries.setdefault(node, summary)
    return first


def _matches_target(level: Level, artefact_type: str, subtype: str | None) -> bool:
    return any(
        t.artefact_type == artefact_type
        and (t.subtype is None or (subtype is not None and subtype.casefold() == t.subtype.casefold()))
        for t in level.targets
    )


def records(
    db: Session, project: Project, found: Walk, scope: NamingScope, nodes: Sequence[Node],
) -> dict[Node, Record]:
    """What the matrix shows of `nodes`, which the walk reached."""
    organization = db.get(Organization, project.organization_id)
    assert organization is not None  # the project's own organisation
    out: dict[Node, Record] = {}
    for node in set(nodes):
        summary = found.summaries[node]
        code = record_text(scope.resolver, project, organization, summary)
        raw = leading_code(summary.label)
        title = "" if raw is None else summary.label[len(raw):].strip()
        out[node] = Record(node, code, title, summary.status, summary.project_id)
    return out


@dataclass(frozen=True)
class Grid:
    """A one-column matrix as rows against columns.

    Attributes:
        rows: The first column's records.
        columns: Every record the second column could hold: the project's live records of its types, and any other
            record linked to.
        cells: `{(row, column): hop}` for each linked pair.
        not_shown: `{row: linked records that may not be shown}`.
        unreadable_types: Types of the second column the viewer may not read at all.
    """

    rows: tuple[Node, ...]
    columns: tuple[Node, ...]
    cells: dict[tuple[Node, Node], Hop]
    not_shown: dict[Node, int]
    unreadable_types: tuple[str, ...]


def grid(
    db: Session, projects: Sequence[Project], matrix: Matrix, found: Walk,
    holds: Callable[[str], bool],
) -> Grid:
    """The grid of a matrix with one further column.

    Args:
        db: Active session (read only).
        projects: The projects whose records can be columns, the request project first.
        matrix: The definition, with exactly one level.
        found: Its walk by a `NamingScope`.
        holds: Whether the viewer may read a record type in the request project.
    """
    level = matrix.levels[0]
    columns: dict[Node, None] = {}
    unreadable: list[str] = []
    for artefact_type in dict.fromkeys(t.artefact_type for t in level.targets):
        if not holds(artefact_type):
            unreadable.append(artefact_type)
            continue
        if level.projects and rule_tree.THIS_PROJECT not in level.projects:
            continue
        for project in projects:
            summaries = [s for s in record_summaries.list_summaries(db, project.id, artefact_type) if not summary_is_dropped(artefact_type, s)]
            names = (
                registry.resolve_record_subtypes(db, project.id, artefact_type, [s.id for s in summaries])
                if summaries and any(t.subtype for t in level.targets if t.artefact_type == artefact_type) else {}
            )
            for summary in summaries:
                if _matches_target(level, artefact_type, names.get(summary.id)):
                    node = Node(artefact_type, summary.id)
                    columns[node] = None
                    found.summaries.setdefault(node, summary)
    step = found.steps[0]
    cells = {(row, hop.node): hop for row, hops in step.hops.items() for hop in hops}
    columns.update({node: None for _row, node in cells})
    ordered = sorted(columns, key=lambda n: (n.artefact_type, natural_key(found.summaries[n].label)))
    return Grid(tuple(found.roots), tuple(ordered), cells, dict(step.hidden), tuple(unreadable))
