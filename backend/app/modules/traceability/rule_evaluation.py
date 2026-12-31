"""
Module: modules.traceability.rule_evaluation

Evaluates one traceability rule for the records of one project: which records are in scope and, for each, how many links
each requirement leaf finds and whether the rule holds.

Responsibilities:
- Read the project's records of the rule's source type, narrow them by the rule's sub-type and `applies_when` tree, and count
  for each record the distinct records at the other end of the links each `requires` leaf names (`evaluate_rule`).
- Name each leaf for a status view (`leaf_label`) so a result can show a checkmark per requirement.

Design decisions:
- The statement count grows with the rule's leaves and the record types it names, never with the records: the links of the
  in-scope records are read in one query (and, within a memoised read, once for every rule), and the records at the other
  ends are read once per record type and project.
- A leaf counts distinct records at the other end, so two links of different types to one record count once.
- A record at the other end that the project cannot see is not counted (`get_artefact_summaries_in_project`), so a link to a
  removed record never satisfies a rule. A record that left force (withdrawn, rejected, cancelled or archived) has its link
  marked for review (`services.link_review`); the link counts like any other unless the project's link review policy says a
  marked link is not valid, and the records it sets aside are reported on the leaf.
- A target may require who owns the record at the other end (`owner_scope`: a record with no project is the organisation's)
  and whether it has passed its approval (`approval`, read from the state kinds of its type, `lifecycles.approved_states_in`).
  A record of a type with no approval concept is neither approved nor not approved, so an `approval` condition never
  counts it. A caller approving a set of records at once names them (`assume_approved`), and they count as approved.
- Links that cross into a parent or child project are counted only through a `CrossProjectView`, which is absent while
  cross-project traceability is off. The view drops a link whose two projects are no longer in one nesting chain and,
  for a person's screen, a link into a project they cannot open. A leaf may further limit where the other record is.
- A rule that can only be satisfied by links into another project is reported as a problem without a view, so switching
  the part off never fails a record for links that were not looked at.
- A condition a module registers for its own record type (`registry.get_rule_target_conditions`) is judged by that module, once
  per condition, record type and project for every record at the other end.
- A link carrying a `note` was not authored directly (a link a requirement copied when made independent), so a leaf or
  rule met only by counting such links is `inherited`, not met, until a person confirms or replaces them. Each leaf counts
  both ways from one read of the links, and the status comes from the generic link field, never from a record type.
- Evaluation only computes. It never changes a record, never blocks a transition and reports what it cannot evaluate (a record
  type or field that is no longer registered) as `problems` instead of guessing.

Dependencies: `modules.registry`, `services.record_summaries`, `services.relationships`, `modules.traceability.rule_tree`,
`rule_references`, `cross_project`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace

from sqlalchemy.orm import Session

from app.modules import registry
from app.modules.seams import BlockingRecord
from app.modules.traceability import rule_references, rule_tree
from app.modules.traceability.cross_project import CrossProjectView
from app.modules.traceability.enums import TraceabilityState
from app.modules.traceability.rule_fields import STATUS
from app.modules.traceability.rule_tree import LinkLeaf, Node, TargetCondition
from app.services import link_review, record_summaries, relationships
from app.services.lifecycles import approved_states_in


@dataclass(frozen=True)
class LeafResult:
    """How one requirement leaf fared for one record.

    Attributes:
        path: The leaf's position in the `requires` tree (`rule_tree.leaves`).
        label: The leaf's name in a status view.
        count: Distinct records found at the other end.
        confirmed: Distinct records reached by at least one link a person authored or confirmed (no `note`).
        minimum: The leaf's minimum.
        maximum: The leaf's maximum, or `None`.
        state: `unmet` when `count` is outside the limits, `inherited` when only `count` is inside them, else `met`.
        set_aside: Distinct records at the other end that are not counted because the link is marked for review (the
            record left force) and the link review policy says a marked link is not valid.
        blocking: For a leaf that is not met, the linked records that stand in the way (at most `MAX_BLOCKING`, ordered by
            type and id): the records the leaf does not count and why, the records only a carried-over link reaches, or,
            past the maximum, the records counted against it. Empty for a met leaf and when no linked record is involved.
    """

    path: str
    label: str
    count: int
    confirmed: int
    minimum: int
    maximum: int | None
    state: TraceabilityState
    set_aside: int = 0
    blocking: tuple[BlockingRecord, ...] = ()

    @property
    def met(self) -> bool:
        """Whether the leaf is met by links a person authored or confirmed."""
        return self.state == TraceabilityState.MET


@dataclass(frozen=True)
class RecordResult:
    """A record in a rule's scope and whether the rule holds for it.

    Attributes:
        record_id: The record.
        state: `unmet` when the `requires` tree is not satisfied by every link, `inherited` when it is satisfied only
            by counting carried-over links, else `met`.
        leaves: One result per link leaf, in tree order.
    """

    record_id: uuid.UUID
    state: TraceabilityState
    leaves: tuple[LeafResult, ...]


@dataclass(frozen=True)
class RuleEvaluation:
    """The outcome of evaluating a rule in a project.

    Attributes:
        source_total: The project's records of the source type (after the sub-type narrowing) before `applies_when`.
        in_scope: A result for each record the rule applies to, ordered by record id.
        problems: Why the rule could not be evaluated (a type or field that is not registered, or a requirement of another
            project while cross-project traceability is off); `in_scope` is empty then.
        links_left_out: A link into a parent or child project was not counted because the viewer may not open the record it
            leads to.
    """

    source_total: int
    in_scope: tuple[RecordResult, ...] = ()
    problems: tuple[str, ...] = field(default=())
    links_left_out: bool = False

    def count(self, state: TraceabilityState) -> int:
        """In-scope records in `state`."""
        return sum(1 for r in self.in_scope if r.state == state)


_PROJECT_PHRASES = {
    rule_tree.THIS_PROJECT: "this project",
    rule_tree.PARENT_PROJECT: "a parent project",
    rule_tree.CHILD_PROJECT: "a child project",
}
_APPROVAL_PHRASES = {"approved": "approved", "not_approved": "not approved"}
_OWNER_PHRASES = {"organisation": "organisation", "project": "project"}
CROSS_PROJECT_OFF_PROBLEM = "The rule needs links to a parent or child project, and cross-project traceability is off."


def leaf_label(leaf: LinkLeaf, names: rule_references.Names | None = None) -> str:
    """The leaf's own label, or a generated one: `Links to Requirement (Stakeholder Requirement)`.

    Args:
        leaf: The requirement.
        names: The current names of what its target conditions name (`rule_references.names_of`).
    """
    if leaf.label:
        return leaf.label
    named = []
    for target in leaf.targets:
        label = registry.get_artefact_type_label(target.artefact_type)
        conditions = " and ".join(rule_references.condition_words(c, names or {}) for c in target.conditions)
        named.append(" ".join(part for part in (
            _APPROVAL_PHRASES.get(target.approval), _OWNER_PHRASES.get(target.owner_scope),
            f"{label} ({target.subtype})" if target.subtype else label, f"that {conditions}" if conditions else "",
        ) if part))
    verb = "Links to" if leaf.direction == "outgoing" else "Linked from"
    where = f" in {' or '.join(_PROJECT_PHRASES[p] for p in leaf.projects)}" if leaf.projects else ""
    return f"{verb} {' or '.join(named)}{where}"


@dataclass(frozen=True)
class _Far:
    """A record at the far end of a link that the project can see.

    Attributes:
        subtype: Its sub-type, read only when a target names one.
        status: Its state key, or `None` for a type with no states.
        organisation_owned: The organisation owns it (it has no project).
    """

    subtype: str | None
    status: str | None
    organisation_owned: bool


class OtherEnds:
    """The summaries, sub-types and states of records at the far end of links, read once per record type and project. One
    instance serves every rule evaluated in the same read, so rules that count the same records read them once.

    Args:
        db: Active session (read only).
        assume_approved: Records, by type, that count as approved whatever their state: the set an approval or a baseline
            is about to approve.
    """

    def __init__(self, db: Session, assume_approved: Mapping[str, Collection[uuid.UUID]] | None = None) -> None:
        self._db = db
        # Sets: `approved` asks about every link, and the ids may come as a list of the whole project.
        self._assumed = {artefact_type: frozenset(ids) for artefact_type, ids in (assume_approved or {}).items()}
        self._summaries: dict[tuple[str, uuid.UUID], dict[uuid.UUID, _Far]] = {}
        self._asked: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
        self._typed: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
        self._approved_states: dict[tuple[str, uuid.UUID], frozenset[str] | None] = {}
        self._judged: dict[tuple[TargetCondition, str, uuid.UUID], tuple[set[uuid.UUID], set[uuid.UUID]]] = {}

    def judge(self, condition: TargetCondition, artefact_type: str, project_id: uuid.UUID, ids: set[uuid.UUID]) -> None:
        """Reads which of the visible records of `ids` meet a registered condition, those not judged yet in one call. A
        condition that is not registered is met by none."""
        asked, met = self._judged.setdefault((condition, artefact_type, project_id), (set(), set()))
        fresh = {i for i in ids if i in self._summaries.get((artefact_type, project_id), {})} - asked
        registered = registry.get_rule_target_conditions().get(condition.key)
        asked |= fresh
        if fresh and registered is not None:
            met |= set(registered.matches(
                self._db, project_id, artefact_type, fresh, [(r.type, r.id) for r in condition.references],
            ))

    def unmet(
        self, target: rule_tree.Target, project_id: uuid.UUID, record_id: uuid.UUID,
    ) -> TargetCondition | None:
        """The first registered condition of `target` the record does not meet, or `None`; `judge` has read them."""
        return next(
            (c for c in target.conditions if record_id not in self._judged[(c, target.artefact_type, project_id)][1]), None,
        )

    def load(self, artefact_type: str, project_id: uuid.UUID, ids: set[uuid.UUID], *, want_subtype: bool) -> None:
        """Reads the records `ids` of one type in one project that have not been read yet, and their sub-types when
        `want_subtype` and they have not been read with them."""
        key = (artefact_type, project_id)
        fresh = ids - self._asked[key]
        self._asked[key] |= fresh
        known = self._summaries.setdefault(key, {})
        if fresh:
            found = record_summaries.read_summaries(self._db, project_id, artefact_type, sorted(fresh))
            known.update({i: _Far(None, s.status, s.project_id is None) for i, s in found.items()})
        if want_subtype:
            untyped = sorted(i for i in ids if i in known and i not in self._typed[key])
            self._typed[key] |= set(untyped)
            if untyped:
                subtypes = registry.resolve_record_subtypes(self._db, project_id, artefact_type, untyped)
                known.update({i: replace(known[i], subtype=subtypes.get(i)) for i in untyped})

    def far(self, artefact_type: str, project_id: uuid.UUID, record_id: uuid.UUID) -> _Far | None:
        """The record if it is visible, else `None` (it is not counted)."""
        return self._summaries.get((artefact_type, project_id), {}).get(record_id)

    def approved(self, artefact_type: str, project_id: uuid.UUID, record_id: uuid.UUID, record: _Far) -> bool | None:
        """Whether the record has passed its approval as its own project counts it, or `None` for a type with no approval
        concept."""
        key = (artefact_type, project_id)
        if key not in self._approved_states:
            self._approved_states[key] = approved_states_in(self._db, project_id, artefact_type)
        states = self._approved_states[key]
        if states is None:
            return None
        return record_id in self._assumed.get(artefact_type, ()) or record.status in states


#: The most blocking records one leaf names.
MAX_BLOCKING = 10


def _mismatch(
    targets: Sequence[rule_tree.Target], record: _Far, approved: bool | None, unmet: TargetCondition | None, names: rule_references.Names,
) -> str:
    """Why a record of a wanted type is not counted: the phrase for the first target of its type, which it fails.

    Args:
        targets: The leaf's targets of the record's type.
        record: The record at the other end.
        approved: Whether it has passed approval, `None` when its type has no approval concept.
        unmet: The first registered condition of that target it does not meet.
        names: The names of what the conditions name.
    """
    target = targets[0]
    if target.subtype is not None and (record.subtype is None or record.subtype.casefold() != target.subtype.casefold()):
        return f"is not of the sub-type {target.subtype}"
    if target.owner_scope != "any" and record.organisation_owned != (target.owner_scope == "organisation"):
        return "is owned by the organisation" if record.organisation_owned else "is not owned by the organisation"
    if target.approval == "approved" and approved is not True:
        return "is not approved"
    if target.approval == "not_approved" and approved is not False:
        return "is approved"
    return "is not counted" if unmet is None else rule_references.condition_words(unmet, names, met=False)


def _target_matches(target: rule_tree.Target, record: _Far, approved: bool | None) -> bool:
    """Whether a record of the target's type meets the target's sub-type, owner and approval.

    Args:
        target: The target.
        record: The record at the other end.
        approved: Whether it has passed approval, `None` when its type has no approval concept.
    """
    if target.subtype is not None and (record.subtype is None or record.subtype.casefold() != target.subtype.casefold()):
        return False
    if target.owner_scope != "any" and record.organisation_owned != (target.owner_scope == "organisation"):
        return False
    if target.approval == "approved":
        return approved is True
    if target.approval == "not_approved":
        return approved is False
    return True


@dataclass(frozen=True)
class _Found:
    """What one leaf found for one source record.

    Attributes:
        matched: The records counted, as `(type, id)`.
        confirmed: How many of them a link without a `note` reaches.
        set_aside: How many a marked link the policy calls not valid sets aside.
        refused: Records of a wanted type the leaf does not count, with the reason (`_mismatch`, or a set-aside link).
        carried: The counted records that only a link with a `note` reaches.
    """

    matched: frozenset[tuple[str, uuid.UUID]] = frozenset()
    confirmed: int = 0
    set_aside: int = 0
    refused: tuple[BlockingRecord, ...] = ()
    carried: tuple[tuple[str, uuid.UUID], ...] = ()


def _leaf_counts(
    db: Session, project_id: uuid.UUID, source_type: str, source_ids: Sequence[uuid.UUID], leaf: LinkLeaf, ends: OtherEnds,
    *, cross_project: CrossProjectView | None, names: rule_references.Names,
) -> tuple[dict[uuid.UUID, _Found], bool]:
    """For each source record and one leaf: the distinct matching records at the other end of its links, how many of
    them a link without a `note` reaches, how many a marked link the policy calls not valid sets aside, and the linked
    records of a wanted type the leaf does not count. The second value says whether a link the leaf asks for was left out
    because the viewer may not open the record at its other end."""
    left_out = False
    crossing = cross_project is not None
    outgoing = leaf.direction == "outgoing"
    rows = [
        link
        for entries in relationships.link_rows_by_record(db, source_type, source_ids).values()
        for from_source, link in entries
        if from_source is outgoing and (crossing or link.source_project_id is None)
    ]
    wanted_types = {t.artefact_type for t in leaf.targets}
    candidates: list[tuple[uuid.UUID, str, uuid.UUID, uuid.UUID, bool, bool]] = []
    policy = link_review.policy_for(db, project_id) if any(link.review_end is not None for link in rows) else None
    for link in rows:
        if leaf.link_types.mode == "untyped" and link.link_type_id is not None:
            continue
        if leaf.link_types.mode == "types" and link.link_type_id not in leaf.link_types.ids:
            continue
        if leaf.direction == "outgoing":
            own, other_type, other_id, other_project = link.source_id, link.target_type, link.target_id, link.target_project_id
        else:
            own, other_type, other_id, other_project = link.target_id, link.source_type, link.source_id, link.source_project_id
        if other_type not in wanted_types:
            continue
        where: str | None = rule_tree.THIS_PROJECT
        if other_project is not None:
            where = None if cross_project is None else cross_project.relation(other_project)
            if where is None:
                continue
        if leaf.projects and where not in leaf.projects:
            continue
        if other_project is not None and cross_project is not None and not cross_project.counts(other_project, other_type):
            left_out = True
            continue
        invalid = (
            link.review_end is not None and policy is not None
            and policy.effect(source_type, link.link_type_id).not_valid
        )
        candidates.append((own, other_type, other_id, other_project or project_id, link.note is None, invalid))
    grouped: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
    for _own, other_type, other_id, other_project, _authored, _invalid in candidates:
        grouped[(other_type, other_project)].add(other_id)
    needs_subtype = any(t.subtype for t in leaf.targets)
    for (other_type, other_project), ids in grouped.items():
        ends.load(other_type, other_project, ids, want_subtype=needs_subtype)
        for condition in {c for t in leaf.targets if t.artefact_type == other_type for c in t.conditions}:
            ends.judge(condition, other_type, other_project, ids)
    matched: dict[uuid.UUID, set[tuple[str, uuid.UUID]]] = defaultdict(set)
    confirmed: dict[uuid.UUID, set[tuple[str, uuid.UUID]]] = defaultdict(set)
    set_aside: dict[uuid.UUID, set[tuple[str, uuid.UUID]]] = defaultdict(set)
    refused: dict[uuid.UUID, dict[tuple[str, uuid.UUID], str]] = defaultdict(dict)
    for own, other_type, other_id, other_project, authored, invalid in candidates:
        record = ends.far(other_type, other_project, other_id)
        if record is None:
            continue
        approved = ends.approved(other_type, other_project, other_id, record)
        of_type = [t for t in leaf.targets if t.artefact_type == other_type]
        for target in of_type:
            if _target_matches(target, record, approved) and ends.unmet(target, other_project, other_id) is None:
                if invalid:
                    set_aside[own].add((other_type, other_id))
                    refused[own][(other_type, other_id)] = "has left force and its link is not valid"
                    break
                matched[own].add((other_type, other_id))
                if authored:
                    confirmed[own].add((other_type, other_id))
                break
        else:
            refused[own].setdefault((other_type, other_id), _mismatch(
                of_type, record, approved, ends.unmet(of_type[0], other_project, other_id), names,
            ))
    found = {
        own: _Found(
            frozenset(matched.get(own, ())), len(confirmed.get(own, ())), len(set_aside.get(own, ())),
            tuple(
                BlockingRecord(t, i, reason)
                for (t, i), reason in sorted(refused.get(own, {}).items(), key=lambda e: (e[0][0], str(e[0][1])))
                if (t, i) not in matched.get(own, ())
            ),
            tuple(sorted(matched.get(own, set()) - confirmed.get(own, set()), key=lambda k: (k[0], str(k[1])))),
        )
        for own in matched.keys() | set_aside.keys() | refused.keys()
    }
    return found, left_out


_COUNTED_PHRASES = {
    ("approval", "approved"): "is approved", ("approval", "not_approved"): "is not approved",
    ("owner_scope", "organisation"): "is owned by the organisation", ("owner_scope", "project"): "is owned by a project",
}


def _counted_reason(leaf: LinkLeaf, artefact_type: str, names: rule_references.Names) -> str:
    """Why a record counted past a leaf's maximum is named: the conditions it meets, else the limit it counts towards."""
    target = next(t for t in leaf.targets if t.artefact_type == artefact_type)
    parts = [
        phrase for phrase in (
            _COUNTED_PHRASES.get(("approval", target.approval)), _COUNTED_PHRASES.get(("owner_scope", target.owner_scope)),
        ) if phrase
    ] + [rule_references.condition_words(c, names) for c in target.conditions]
    return ", ".join(parts) if parts else f"counts towards the limit of {leaf.maximum}"


def _blocking(
    leaf: LinkLeaf, found: _Found, state: TraceabilityState, names: rule_references.Names,
) -> tuple[BlockingRecord, ...]:
    """The linked records that stand in the way of a leaf that is not met, ordered by type and id and limited to `MAX_BLOCKING`.

    Args:
        leaf: The requirement.
        found: What it found for the record.
        state: The leaf's state.
        names: The names of what its target conditions name.

    Returns:
        The records counted past the maximum, else the records the leaf does not count, else the records only a
        carried-over link reaches; empty for a met leaf.
    """
    if state == TraceabilityState.MET:
        return ()
    if leaf.maximum is not None and len(found.matched) > leaf.maximum:
        counted = sorted(found.matched, key=lambda k: (k[0], str(k[1])))
        return tuple(BlockingRecord(t, i, _counted_reason(leaf, t, names)) for t, i in counted[:MAX_BLOCKING])
    if state == TraceabilityState.INHERITED:
        return tuple(
            BlockingRecord(t, i, "is reached only by a carried-over link that is not confirmed") for t, i in found.carried[:MAX_BLOCKING]
        )
    return found.refused[:MAX_BLOCKING]


def _state(holds_with_all: bool, holds_confirmed: bool) -> TraceabilityState:
    """The state of a leaf or a rule from whether it holds counting every link and counting only confirmed ones."""
    if not holds_with_all:
        return TraceabilityState.UNMET
    return TraceabilityState.MET if holds_confirmed else TraceabilityState.INHERITED


def _problems(
    source_type: str, applies_when: Node | None, requires: Node, fields: Mapping[str, registry.RuleConditionField],
    *, crossing: bool,
) -> list[str]:
    """What stops the rule being evaluated: a record type or condition field that is not registered, or a requirement of
    another project when links into other projects are not counted."""
    problems: list[str] = []
    registered = registry.get_linkable_artefact_types()
    if source_type not in registered:
        problems.append(f"The record type {source_type!r} is not available.")
    for _path, leaf in rule_tree.leaves(requires):
        for target in leaf.targets:
            if target.artefact_type not in registered:
                problems.append(f"The record type {target.artefact_type!r} is not available.")
            problems.extend(
                f"The condition {c.key!r} on the linked record is not available." for c in target.conditions
                if c.key not in registry.get_rule_target_conditions()
            )
    for condition in rule_tree.conditions(applies_when):
        if condition.field not in fields:
            problems.append(f"The condition field {condition.field!r} is not available.")
    if not crossing and rule_tree.needs_cross_project(requires):
        problems.append(CROSS_PROJECT_OFF_PROBLEM)
    return sorted(set(problems))


def evaluate_rule(
    db: Session, project_id: uuid.UUID, *, source_type: str, source_subtype: str | None, applies_when: Node | None, requires: Node,
    cross_project: CrossProjectView | None = None, record_ids: Collection[uuid.UUID] | None = None,
    assume_approved: Mapping[str, Collection[uuid.UUID]] | None = None, assume_status: str | None = None,
    ends: OtherEnds | None = None,
) -> RuleEvaluation:
    """Evaluates a rule for the records of a project.

    Args:
        db: Active session (read only).
        project_id: The project whose records are evaluated.
        source_type: The record type the rule applies to.
        source_subtype: A sub-type to limit the rule to, or `None`.
        applies_when: The scope tree, or `None` for every record.
        requires: The requirement tree.
        cross_project: Which links into parent and child projects are counted; `None` counts the project's own links only.
        record_ids: Evaluate only these records (and read only these); `None` for every record of the type.
        assume_approved: Records, by type, that count as approved wherever a target asks about approval (the set an
            approval or a baseline is approving); `None` for none.
        assume_status: The state every evaluated record counts as holding wherever `applies_when` asks for its status (the
            state a move is taking it to); `None` for the state it holds.
        ends: The far-end records already read for other rules of the same read, created with the same `assume_approved`;
            `None` reads them for this rule alone.

    Returns:
        The evaluation: every in-scope record with a result per leaf, or `problems` when the rule names something that is not
        registered.
    """
    fields = {key: f for key, (_module, f) in registry.get_rule_condition_fields().items()}
    problems = _problems(source_type, applies_when, requires, fields, crossing=cross_project is not None)
    if problems:
        return RuleEvaluation(source_total=0, problems=tuple(problems))
    summaries = (
        record_summaries.list_summaries(db, project_id, source_type) if record_ids is None
        else list(record_summaries.read_summaries(db, project_id, source_type, sorted(record_ids)).values())
    )
    ids = sorted(s.id for s in registry.without_dropped(source_type, summaries))
    if source_subtype is not None and ids:
        names = registry.resolve_record_subtypes(db, project_id, source_type, ids)
        ids = [i for i in ids if (names.get(i) or "").casefold() == source_subtype.casefold()]
    total = len(ids)
    held: dict[str, Mapping[uuid.UUID, Sequence[str | int]]] = {}
    for condition in rule_tree.conditions(applies_when):
        if condition.field not in held:
            held[condition.field] = fields[condition.field].values(db, project_id, source_type, ids) if ids else {}
    if assume_status is not None and STATUS in held:
        held[STATUS] = {i: [assume_status] for i in ids}

    def in_scope_of(record_id: uuid.UUID) -> bool:
        return rule_tree.holds(applies_when, lambda key: held.get(key, {}).get(record_id, ()))

    in_scope = [i for i in ids if in_scope_of(i)]
    if not in_scope:
        return RuleEvaluation(source_total=total)
    ends = ends or OtherEnds(db, assume_approved)
    leaves = rule_tree.leaves(requires)
    reference_names = rule_references.names_of(db, rule_references.references_in(requires))
    per_leaf: dict[str, dict[uuid.UUID, _Found]] = {}
    links_left_out = False
    for path, leaf in leaves:
        per_leaf[path], left_out = _leaf_counts(
            db, project_id, source_type, in_scope, leaf, ends, cross_project=cross_project, names=reference_names,
        )
        links_left_out = links_left_out or left_out
    results = []
    for record_id in in_scope:
        counts = {path: found.get(record_id, _Found()) for path, found in per_leaf.items()}
        every = {path: len(c.matched) for path, c in counts.items()}
        authored = {path: c.confirmed for path, c in counts.items()}
        leaf_results = []
        for path, leaf in leaves:
            state = _state(rule_tree.leaf_met(leaf, every[path]), rule_tree.leaf_met(leaf, authored[path]))
            leaf_results.append(LeafResult(
                path, leaf_label(leaf, reference_names), every[path], authored[path], leaf.minimum, leaf.maximum, state,
                counts[path].set_aside, _blocking(leaf, counts[path], state, reference_names),
            ))
        results.append(RecordResult(
            record_id=record_id,
            state=_state(rule_tree.satisfied(requires, every), rule_tree.satisfied(requires, authored)),
            leaves=tuple(leaf_results),
        ))
    return RuleEvaluation(source_total=total, in_scope=tuple(results), links_left_out=links_left_out)
