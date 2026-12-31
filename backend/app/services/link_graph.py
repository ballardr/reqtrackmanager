"""
Module: services.link_graph

Builds the artefact link graph: the records connected to one artefact by `ArtefactLink` rows, out to a few
hops, with each edge's direction (upstream / downstream / related) resolved from the link type's `flow`.

Responsibilities: breadth-first traversal with one batched link query per level; resolve and authorise every
node (the authorisation point for traversal, since `services.relationships` does none); resolve each edge's
`flow` relative to the direction of travel.

Design decisions:
- A node is shown only if it is in the requesting project (or an organisation record its module makes visible
  there) or an ancestor/descendant project the caller can open, its module is enabled for that project, and the
  caller holds the type's `view` permission in that project. A failing node is counted in `hidden_count` and
  never traversed, so paths cannot reveal it. Siblings reached through a shared parent count as hidden.
- A cross-level link whose projects are not in one ancestry line (after a reparent or detach) is dormant:
  counted in `unavailable_count`, not traversed, and shown again if the chain is restored.
- Core types (`requirement`, `requirement_action`) are resolved here; every other type goes through its
  module's `artefact_summary_providers` entry, so core never imports a module. A type no installed module can
  display counts as unavailable, not hidden: it is a display gap, not an access one.
- `MAX_NODES` bounds work and response size; hitting it sets `truncated`.

Dependencies: `services.relationships`, `services.rbac`, `services.link_nesting`, `modules.registry`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import CORE_ARTEFACT_TYPES, ArtefactType, LinkFlow, ProjectRole
from app.models.organization import Organization
from app.models.project import Project
from app.models.record_outcome import RecordOutcome
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement, RequirementVersion
from app.models.requirement_action import RequirementAction
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.registry import (
    ArtefactSummary,
    get_artefact_summaries_in_project,
    get_artefact_type_label,
    get_link_detail_providers,
    get_linkable_artefact_types,
    module_state_memo,
    prefetch_project_module_state,
    summary_is_dropped,
)
from app.schemas.link_graph import (
    LinkGraphDirection,
    LinkGraphEdge,
    LinkGraphFlow,
    LinkGraphNode,
    LinkGraphOut,
    LinkReviewMark,
)
from app.services import link_review
from app.services.change_request_summary import change_request_summaries
from app.services.link_nesting import RelatedProject, is_link_live, nesting_violation, related_projects
from app.services.permissions import encode_permission
from app.services.rbac import get_effective_permissions, get_effective_project_roles, permission_satisfied
from app.services.relationships import get_links_touching_many

MAX_DEPTH = 3
MAX_NODES = 150

_REQUIREMENT = ArtefactType.REQUIREMENT.value
_ACTION = ArtefactType.REQUIREMENT_ACTION.value
_CHANGE_REQUEST = ArtefactType.CHANGE_REQUEST.value

#: Project roles that may link a record of a core type that is not approved, without holding
#: `link` or `manage` (the roles that could edit requirements before links had their own
#: permission: `routers.requirements.core.CAN_EDIT_ROLES`).
DEFAULT_LINK_ROLES = frozenset({ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER})
#: The core types the default roles cover; a module's types need `link` or `manage`.
DEFAULT_LINK_ROLE_TYPES = frozenset({_REQUIREMENT, _ACTION})

_Key = tuple[str, uuid.UUID]


@dataclass
class _Walk:
    """Mutable state of one traversal."""

    nodes: dict[_Key, LinkGraphNode] = field(default_factory=dict)
    edges: dict[uuid.UUID, LinkGraphEdge] = field(default_factory=dict)
    hidden: set[_Key] = field(default_factory=set)
    unavailable: set[_Key] = field(default_factory=set)
    hidden_review: int = 0
    truncated: bool = False


def core_summaries(
    db: Session, project_ids: list[uuid.UUID], artefact_type: str, ids: list[uuid.UUID]
) -> dict[uuid.UUID, ArtefactSummary]:
    """Summaries of the core-type records (requirements, actions, change requests) among `ids` that
    belong to any of `project_ids`, in one query per type.

    Inside `memoize_module_state()` a record found once is not read again: a view over nested projects resolves the
    same far records once per project it walks from. An id not found is asked again, since the next caller may name
    more projects."""
    memo = module_state_memo()
    if memo is None:
        return _read_core_summaries(db, project_ids, artefact_type, ids)
    known: dict[uuid.UUID, ArtefactSummary] = memo.setdefault(("core_summaries", artefact_type), {})
    missing = [i for i in dict.fromkeys(ids) if i not in known]
    if missing:
        known.update(_read_core_summaries(db, project_ids, artefact_type, missing))
    allowed = set(project_ids)
    return {i: known[i] for i in ids if i in known and known[i].project_id in allowed}


def _read_core_summaries(
    db: Session, project_ids: list[uuid.UUID], artefact_type: str, ids: list[uuid.UUID]
) -> dict[uuid.UUID, ArtefactSummary]:
    """The read behind `core_summaries`."""
    if artefact_type == _CHANGE_REQUEST:
        return change_request_summaries(db, project_ids, ids)
    # Columns only: a summary needs a code, a name, a status, and a project-wide read (coverage, a
    # matrix, a rule) would otherwise build every record with its long text.
    if artefact_type == _REQUIREMENT:
        rows = db.execute(
            select(
                Requirement.id, Requirement.project_id, Requirement.unique_code, RequirementVersion.name,
                RequirementVersion.status,
            )
            .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
            .where(
                Requirement.id.in_(ids), Requirement.project_id.in_(project_ids), RequirementVersion.valid_to.is_(None)
            )
        ).all()
        return {
            i: ArtefactSummary(id=i, project_id=project_id, label=f"{code} {name}", status=status.value)
            for i, project_id, code, name, status in rows
        }
    actions = db.execute(
        select(
            RequirementAction.id, RequirementAction.project_id, RequirementAction.unique_code, RequirementAction.title,
            RequirementAction.status,
        ).where(RequirementAction.id.in_(ids), RequirementAction.project_id.in_(project_ids))
    ).all()
    return {
        i: ArtefactSummary(id=i, project_id=project_id, label=f"{code} {title}", status=status)
        for i, project_id, code, title, status in actions
    }


def _nesting_permitted(
    link: ArtefactLink, link_type: RequirementLinkTypeDefinition, chain_cache: dict[uuid.UUID, list[uuid.UUID]]
) -> bool:
    """Whether a cross-level link still satisfies its type's nesting scope (it was valid when made;
    the scope or flow may have been narrowed since)."""
    assert link.source_project_id is not None and link.target_project_id is not None
    source_is_above = link.source_project_id in chain_cache.get(link.target_project_id, [])
    return nesting_violation(link_type, source_is_above=source_is_above) is None


def _hop_flow(flow: LinkFlow, outgoing: bool) -> LinkGraphFlow:
    """Where the neighbour sits relative to the node a hop starts from.

    `forward_is_upstream` means the link's target is upstream of its source, so
    walking source->target (`outgoing`) reaches an upstream neighbour and
    walking target->source reaches a downstream one; `forward_is_downstream`
    is the mirror; `none` is always `related`."""
    if flow is LinkFlow.NONE:
        return LinkGraphFlow.RELATED
    neighbour_upstream = (flow is LinkFlow.FORWARD_IS_UPSTREAM) == outgoing
    return LinkGraphFlow.UPSTREAM if neighbour_upstream else LinkGraphFlow.DOWNSTREAM


class ArtefactResolver:
    """Resolves and authorises `(type, id)` pairs as visible records, with caching.

    Shared by the link graph and link authoring so both apply the same
    visibility rule: in the project (or an org record the owning module makes
    visible there), module enabled, and the artefact type's `view` permission held.

    With `include_related` the scope widens to the project's ancestors and
    descendants that the user can open (`services.link_nesting.related_projects`):
    a record there is visible only when *its own* project has the module enabled
    and the user holds `view` on the type *in that project*. Organisation-owned
    records are resolved from the request project only, so a related project can
    never be used to reach one the request project hides."""

    _UNAVAILABLE = "unavailable"

    def __init__(self, db: Session, project: Project, user_id: uuid.UUID, *, include_related: bool = False) -> None:
        self._db = db
        self._project = project
        self._user_id = user_id
        self._held = get_effective_permissions(db, user_id, project_id=project.id)
        self._roles: set[ProjectRole] | None = None
        self._held_by_project: dict[uuid.UUID, set[str]] = {project.id: self._held}
        self._known: dict[_Key, ArtefactSummary | None | str] = {}
        self.related: list[RelatedProject] = []
        self.related_truncated = False
        if include_related:
            self.related, self.related_truncated = related_projects(db, project, user_id)
        self._scope: list[Project] = [project] + [r.project for r in self.related if r.project.id != project.id]
        self._names: dict[uuid.UUID, str] = {r.project.id: r.project.name for r in self.related}
        self._names.setdefault(project.id, project.name)
        self._codes: dict[uuid.UUID, str] = {r.project.id: r.project.code for r in self.related}
        self._codes.setdefault(project.id, project.code)
        self._organization_code: str | None = db.scalar(
            select(Organization.code).where(Organization.id == project.organization_id)
        )

    def _held_in(self, project_id: uuid.UUID) -> set[str]:
        """The user's effective permissions in one scope project (cached)."""
        if project_id not in self._held_by_project:
            self._held_by_project[project_id] = get_effective_permissions(self._db, self._user_id, project_id=project_id)
        return self._held_by_project[project_id]

    def project_name(self, project_id: uuid.UUID | None) -> str | None:
        """The name of a scope project (every one is a project the user can open), else `None`."""
        return None if project_id is None else self._names.get(project_id)

    def project_code(self, project_id: uuid.UUID | None) -> str | None:
        """The code of a scope project, else `None`; qualifies the record codes shown for it."""
        return None if project_id is None else self._codes.get(project_id)

    def organization_code(self, summary: ArtefactSummary) -> str | None:
        """The request project's organisation's code for an organisation-owned record
        (resolved only from the request project), else `None`; qualifies its record code."""
        return self._organization_code if summary.organization_id is not None else None

    def resolve(self, wanted: dict[str, set[uuid.UUID]], homes: Mapping[_Key, uuid.UUID] | None = None) -> None:
        """Looks up every not-yet-known id in `wanted` (grouped by type), one query per type
        for the core types and one per scope project for a module's.

        Args:
            wanted: The ids by record type.
            homes: The project a link says each record is in. Those projects are asked first, so a view over many nested
                projects does not ask each of them in turn (nor resolve the person's rights in each); a record not found
                there is looked for across the whole scope as without the hint. It never widens what is shown: each
                project asked must be in scope and the type viewable there."""
        for artefact_type, ids in wanted.items():
            todo = [i for i in ids if (artefact_type, i) not in self._known]
            if not todo:
                continue
            view = encode_permission(artefact_type, "view")
            found: dict[uuid.UUID, ArtefactSummary] | None = {}
            if homes:
                found = self._find_at_home(artefact_type, todo, view, homes)
            if found is not None and (remaining := [i for i in todo if i not in found]):
                more = self._find_in_scope(artefact_type, remaining, view)
                found = None if more is None else {**found, **more}
            for i in todo:
                if found is None:
                    self._known[(artefact_type, i)] = self._UNAVAILABLE
                else:
                    self._known[(artefact_type, i)] = found.get(i)

    def _viewable(self, project_id: uuid.UUID, view: str) -> bool:
        """Whether the person may view the type in a scope project."""
        return permission_satisfied(self._held_in(project_id), view)

    def _find_at_home(
        self, artefact_type: str, ids: list[uuid.UUID], view: str, homes: Mapping[_Key, uuid.UUID],
    ) -> dict[uuid.UUID, ArtefactSummary] | None:
        """The records found in the project each one's link names; `None` when the type cannot be shown at all."""
        in_scope = {p.id for p in self._scope}
        by_home: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        for i in ids:
            home = homes.get((artefact_type, i))
            if home is not None and home in in_scope:
                by_home[home].append(i)
        asked = {home: held for home, held in by_home.items() if self._viewable(home, view)}
        if not asked:
            return {}
        if artefact_type in CORE_ARTEFACT_TYPES:
            return core_summaries(self._db, list(asked), artefact_type, [i for held in asked.values() for i in held])
        prefetch_project_module_state(self._db, asked)
        found: dict[uuid.UUID, ArtefactSummary] = {}
        for home, held in asked.items():
            summaries = get_artefact_summaries_in_project(self._db, home, artefact_type, held)
            if summaries is None:
                return None
            found.update(self._owned_here(home, summaries))
        return found

    def _find_in_scope(self, artefact_type: str, ids: list[uuid.UUID], view: str) -> dict[uuid.UUID, ArtefactSummary] | None:
        """The records found anywhere in scope; `None` when no installed module can show the type."""
        viewable = [p for p in self._scope if self._viewable(p.id, view)]
        if not viewable:
            return {}
        if artefact_type in CORE_ARTEFACT_TYPES:
            return core_summaries(self._db, [p.id for p in viewable], artefact_type, ids)
        found: dict[uuid.UUID, ArtefactSummary] = {}
        remaining = list(ids)
        for scope_project in viewable:
            summaries = get_artefact_summaries_in_project(self._db, scope_project.id, artefact_type, remaining)
            if summaries is None:
                return None
            found.update(self._owned_here(scope_project.id, summaries))
            remaining = [i for i in remaining if i not in found]
            if not remaining:
                break
        return found

    def _owned_here(
        self, project_id: uuid.UUID, summaries: Mapping[uuid.UUID, ArtefactSummary],
    ) -> dict[uuid.UUID, ArtefactSummary]:
        """What a project's answer may contribute: an organisation-owned record (no project) is only ever taken from the
        request project; elsewhere it must belong to the project that returned it."""
        if project_id == self._project.id:
            return dict(summaries)
        return {i: s for i, s in summaries.items() if s.project_id == project_id}

    def visible(self, key: _Key) -> ArtefactSummary | None:
        """The summary if `key` is a visible node, else `None`."""
        known = self._known.get(key)
        return known if isinstance(known, ArtefactSummary) else None

    def holds(self, artefact_type: str, level: str) -> bool:
        """Whether the user holds `level` (e.g. `"manage"`) on `artefact_type` in the request project."""
        return permission_satisfied(self._held, encode_permission(artefact_type, level))

    def link_authority(self, artefact_type: str) -> str | None:
        """The permission that lets the user set links on `artefact_type` in the request
        project: `"manage"` if held, else `"link"`, else `None`. `manage` is reported
        first so a `"link"` result means the dedicated level alone authorised it."""
        for level in ("manage", "link"):
            if self.holds(artefact_type, level):
                return level
        return None

    def can_link(self, artefact_type: str) -> bool:
        """Whether the user holds `link` or `manage` on `artefact_type`: the permission that
        allows linking a record in any state, approved included."""
        return self.link_authority(artefact_type) is not None

    def has_default_link_role(self, artefact_type: str) -> bool:
        """Whether the user's project role (stakeholder, project administrator or manager)
        lets them link records of a core type while the record is not approved."""
        if artefact_type not in DEFAULT_LINK_ROLE_TYPES:
            return False
        if self._roles is None:
            self._roles = get_effective_project_roles(self._db, self._user_id, self._project.id)
        return bool(self._roles & DEFAULT_LINK_ROLES)

    def can_propose_link(self, artefact_type: str) -> bool:
        """Whether the user may link `artefact_type` records at all, directly while they are
        not approved or by proposing a link on a change request: `link`/`manage`, or a default
        role on a core type. Whether an approved record can be linked directly is separate
        (`can_link`), and the project's change-request rule applies to everyone."""
        return self.can_link(artefact_type) or self.has_default_link_role(artefact_type)

    def is_unavailable(self, key: _Key) -> bool:
        """Whether `key`'s type cannot be displayed by any installed module."""
        return self._known.get(key) == self._UNAVAILABLE


def _node(resolver: ArtefactResolver, summary: ArtefactSummary, artefact_type: str, depth: int) -> LinkGraphNode:
    return LinkGraphNode(
        type=artefact_type, id=summary.id, type_label=get_artefact_type_label(artefact_type), label=summary.label,
        status=summary.status, is_ended=summary_is_dropped(artefact_type, summary), depth=depth, project_id=summary.project_id,
        project_name=resolver.project_name(summary.project_id),
        project_code=resolver.project_code(summary.project_id),
        organization_code=resolver.organization_code(summary),
    )


def is_locked_requirement(db: Session, artefact_type: str, artefact_id: uuid.UUID) -> bool:
    """Whether `(artefact_type, artefact_id)` is an approved (locked) requirement."""
    if artefact_type != _REQUIREMENT:
        return False
    from app.services.requirements import get_current_version, is_locked

    version = get_current_version(db, artefact_id)
    return version is not None and is_locked(version)


def _link_access(
    db: Session, resolver: ArtefactResolver, artefact_type: str, artefact_id: uuid.UUID,
) -> tuple[bool, Literal["approved", "permission"] | None]:
    """Whether the user may add and remove links on this record now, and when not, why: `link`/`manage` always, a
    default role only while the record is not an approved requirement. The reason is `"approved"` for a default role
    stopped by an approved requirement and `"permission"` for a person with no right to link the type."""
    if resolver.can_link(artefact_type):
        return True, None
    if not resolver.has_default_link_role(artefact_type):
        return False, "permission"
    if is_locked_requirement(db, artefact_type, artefact_id):
        return False, "approved"
    return True, None


def _review_mark(link: ArtefactLink, from_key: _Key) -> LinkReviewMark | None:
    """The link's review mark as the edge shows it, `None` for a link with none."""
    if link.review_end is None or link.review_kind is None or link.review_marked_at is None:
        return None
    return LinkReviewMark(
        kind=link.review_kind, state=link.review_state, marked_at=link.review_marked_at,
        ended_side="from" if link_review.ended_of(link) == from_key else "to",
    )


def _add_review_successors(db: Session, resolver: ArtefactResolver, walk: _Walk) -> None:
    """Names the successor of each record that left force beside its marked edge, when the viewer may open it."""
    ended: dict[str, set[uuid.UUID]] = defaultdict(set)
    for edge in walk.edges.values():
        if edge.review is not None:
            ended[edge.from_type if edge.review.ended_side == "from" else edge.to_type].add(
                edge.from_id if edge.review.ended_side == "from" else edge.to_id
            )
    if not ended:
        return
    successors: dict[_Key, _Key] = {}
    for artefact_type, ids in sorted(ended.items()):
        for outcome in db.scalars(
            select(RecordOutcome).where(
                RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id.in_(ids),
                RecordOutcome.successor_id.is_not(None),
            ).order_by(RecordOutcome.id)
        ):
            if outcome.successor_type is not None and outcome.successor_id is not None:
                successors[(artefact_type, outcome.artefact_id)] = (outcome.successor_type, outcome.successor_id)
    if not successors:
        return
    wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
    for kind, record in successors.values():
        wanted[kind].add(record)
    resolver.resolve(wanted)
    for edge in walk.edges.values():
        mark = edge.review
        if mark is None:
            continue
        ended_key = (edge.from_type, edge.from_id) if mark.ended_side == "from" else (edge.to_type, edge.to_id)
        found = successors.get(ended_key)
        summary = None if found is None else resolver.visible(found)
        if found is not None and summary is not None:
            mark.successor_type, mark.successor_id, mark.successor_label = found[0], found[1], summary.label


def _add_link_details(db: Session, walk: _Walk) -> None:
    """Sets `detail` on every dedicated edge whose source type has a `link_detail_providers` entry."""
    providers = get_link_detail_providers()
    asked: dict[str, list[tuple[uuid.UUID, uuid.UUID, str, uuid.UUID]]] = defaultdict(list)
    for edge in walk.edges.values():
        if not edge.dedicated:
            continue
        stored_source = (edge.from_type, edge.from_id)
        stored_target = (edge.to_type, edge.to_id)
        if not edge.outgoing:
            stored_source, stored_target = stored_target, stored_source
        if stored_source[0] in providers:
            asked[stored_source[0]].append((edge.id, stored_source[1], *stored_target))
    for source_type, links in asked.items():
        for link_id, detail in providers[source_type](db, links).items():
            walk.edges[link_id].detail = detail


def build_link_graph(
    db: Session,
    *,
    project: Project,
    user_id: uuid.UUID,
    root_type: str,
    root_id: uuid.UUID,
    depth: int = 2,
    direction: LinkGraphDirection = LinkGraphDirection.BOTH,
) -> LinkGraphOut | None:
    """The link graph around one artefact.

    The caller must already have authorised the user as a member of `project`;
    this function authorises every record in the graph, root included.

    Args:
        db: An active database session (read-only use).
        project: The project the request is scoped to.
        user_id: The requesting user, for artefact-type view permissions.
        root_type: The root's artefact type.
        root_id: The root's id.
        depth: Hops to follow, clamped to `1..MAX_DEPTH`.
        direction: Which stored link orientations to follow at every hop.

    Returns:
        The graph, or `None` when the root's type is unregistered or the root is
        not a visible record of `project` (callers answer 404 either way).
    """
    if root_type not in get_linkable_artefact_types():
        return None
    depth = max(1, min(depth, MAX_DEPTH))
    resolver = ArtefactResolver(db, project, user_id, include_related=True)
    resolver.resolve({root_type: {root_id}})
    root_summary = resolver.visible((root_type, root_id))
    if root_summary is None:
        return None
    chain_cache: dict[uuid.UUID, list[uuid.UUID]] = {}

    # Resolved by the ids the links reference, never "all the organisation's types": a
    # link keeps displaying its phrase even when its type is no longer usable here
    # (hidden, locked out, reparented), and no unrelated project's type is loaded.
    link_types: dict[uuid.UUID, RequirementLinkTypeDefinition] = {}
    root = _node(resolver, root_summary, root_type, 0)
    root_key: _Key = (root_type, root_id)
    walk = _Walk(nodes={(root_type, root_id): root})
    frontier: set[_Key] = {(root_type, root_id)}
    follow_out = direction in (LinkGraphDirection.OUTGOING, LinkGraphDirection.BOTH)
    follow_in = direction in (LinkGraphDirection.INCOMING, LinkGraphDirection.BOTH)

    for level in range(1, depth + 1):
        if not frontier:
            break
        by_type: dict[str, list[uuid.UUID]] = defaultdict(list)
        for artefact_type, artefact_id in frontier:
            by_type[artefact_type].append(artefact_id)
        links = get_links_touching_many(db, by_type, outgoing=follow_out, incoming=follow_in)

        hops: list[tuple[ArtefactLink, _Key, _Key, bool]] = []
        for link in links:
            source, target = (link.source_type, link.source_id), (link.target_type, link.target_id)
            if follow_out and source in frontier:
                hops.append((link, source, target, True))
            if follow_in and target in frontier:
                hops.append((link, target, source, False))

        missing_types = {link.link_type_id for link, *_ in hops if link.link_type_id is not None} - link_types.keys()
        if missing_types:
            link_types.update(
                (t.id, t) for t in db.scalars(  # query-order-ok: fills a dict keyed by id
                    select(RequirementLinkTypeDefinition).where(
                        RequirementLinkTypeDefinition.organization_id == project.organization_id,
                        RequirementLinkTypeDefinition.id.in_(missing_types),
                    )
                ).all()
            )

        wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
        for _link, _from, neighbour, _out in hops:
            wanted[neighbour[0]].add(neighbour[1])
        resolver.resolve(wanted)

        next_frontier: set[_Key] = set()
        for link, from_key, to_key, outgoing in hops:
            if link.id in walk.edges:
                continue
            if not is_link_live(db, link, chain_cache):
                walk.unavailable.add(to_key)
                continue
            summary = resolver.visible(to_key)
            if summary is None:
                (walk.unavailable if resolver.is_unavailable(to_key) else walk.hidden).add(to_key)
                if from_key == root_key and link.review_end is not None and link_review.dependant_of(link) == from_key:
                    walk.hidden_review += 1
                continue
            if to_key not in walk.nodes:
                if len(walk.nodes) >= MAX_NODES:
                    walk.truncated = True
                    continue
                walk.nodes[to_key] = _node(resolver, summary, to_key[0], level)
                next_frontier.add(to_key)
            link_type = link_types.get(link.link_type_id) if link.link_type_id is not None else None
            phrase = None if link_type is None else (link_type.forward_name if outgoing else link_type.reverse_name)
            cross = link.source_project_id is not None
            walk.edges[link.id] = LinkGraphEdge(
                id=link.id, from_type=from_key[0], from_id=from_key[1], to_type=to_key[0], to_id=to_key[1],
                link_type_id=link.link_type_id, phrase=phrase, outgoing=outgoing,
                flow=LinkGraphFlow.RELATED if link_type is None else _hop_flow(link_type.flow, outgoing),
                cross_project=cross,
                nesting_permitted=not cross or link_type is None or _nesting_permitted(link, link_type, chain_cache),
                dedicated=link_type is None or link_type.dedicated_endpoint, note=link.note,
                review=_review_mark(link, from_key),
            )
        frontier = next_frontier

    _add_link_details(db, walk)
    _add_review_successors(db, resolver, walk)
    root_review = sum(
        1 for edge in walk.edges.values()
        if edge.review is not None and (edge.from_type, edge.from_id) == root_key and edge.review.ended_side == "to"
    )
    can_link, blocked_by = _link_access(db, resolver, root_type, root_id)
    return LinkGraphOut(
        root=root, nodes=list(walk.nodes.values()), edges=list(walk.edges.values()),
        truncated=walk.truncated or resolver.related_truncated,
        hidden_count=len(walk.hidden), unavailable_count=len(walk.unavailable),
        can_link=can_link, link_blocked_by=blocked_by,
        can_propose=resolver.can_propose_link(root_type),
        review_count=root_review + walk.hidden_review, hidden_review_count=walk.hidden_review,
    )
