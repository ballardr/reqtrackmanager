"""
Module: modules.traceability.record_expectations

What the module tells whoever creates a record: the links its traceability rules ask for and the fields the baseline policy
requires, registered as `RecordExpectationProvider`s.

Responsibilities:
- `RULES`: each active rule of the record's type as a tree of expected links, with the link types that make each link.
- `REQUIRED_FIELDS`: the fields the project's baseline policy requires of the type.

Design decisions:
- For one record only what is unmet is returned, from the evaluation the Traceability card uses (`status.record_statuses`),
  so the two never disagree: a rule that is met, excepted or does not apply to the record is left out, and so is a part of
  an "all" group that is already met. A rule met only by carried-over links is still outstanding, as it is for a check.
- For a type every active rule is returned, whatever condition it has, with that condition in words: the record does not
  exist, so nothing can be judged.
- The link types of a requirement are the ones a person could use from the record (`link_authoring.usable_options`),
  narrowed to the rule's direction, link types and record types, so each can be passed to a link as it is. A requirement
  that only a dedicated action can meet has none.
- Required fields are at the Blocking level: the policy refuses the baselines, approvals or moves it covers.

Dependencies: `rules`, `status`, `baseline_policy`, `baseline_checks`, `services.link_authoring`, `services.link_nesting`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import (
    ExpectationGroup,
    ExpectationLevel,
    ExpectationNeed,
    ExpectedField,
    ExpectedLink,
    ExpectedLinkType,
    ExpectedRecord,
    RecordExpectation,
    RecordExpectationProvider,
    RecordExpectations,
)
from app.modules.traceability import (
    baseline_checks,
    baseline_policy,
    cross_project,
    policy_wording,
    rule_evaluation,
    rule_references,
    rule_tree,
    rules,
    status,
)
from app.modules.traceability._shared import BASELINE_POLICIES, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES
from app.modules.traceability.enums import EnforcementPoint, RuleLevel, TraceabilityState
from app.modules.traceability.rules_router import move_labels
from app.services import link_authoring, link_nesting
from app.services.link_types import LinkTypeOption

_LEVEL = {
    RuleLevel.REQUIRED: ExpectationLevel.BLOCKING, RuleLevel.WARNING: ExpectationLevel.WARNING,
    RuleLevel.INFORMATIONAL: ExpectationLevel.NOTE,
}
_POINT_WORDS = {
    EnforcementPoint.STAGE_BASELINE: "a stage baseline", EnforcementPoint.MANUAL_BASELINE: "a manual baseline",
    EnforcementPoint.MANUAL_APPROVAL: "approval of the record",
    EnforcementPoint.AUTOMATED_APPROVAL: "automatic approval at the review deadline",
}
_OWNER_WORDS = {"organisation": "owned by the organisation", "project": "owned by a project"}
_APPROVAL_WORDS = {"approved": "approved", "not_approved": "not approved"}

#: The most link types one requirement lists; a rule that accepts any link could otherwise list the whole vocabulary.
MAX_LINK_TYPES = 5


class _Links:
    """The link types usable from a record of one type, read once per kind of project the other record may be in.

    Args:
        db: Active session (read only).
        project: The project.
        artefact_type: The record's type.
        viewer: The person asking, whose access decides which related project stands for the parent or the child.
    """

    def __init__(self, db: Session, project: Project, artefact_type: str, viewer: User) -> None:
        self._db = db
        self._project = project
        self._type = artefact_type
        self._viewer = viewer
        self._options: dict[str, list[LinkTypeOption]] = {}

    def _reached(self, option: LinkTypeOption, leaf: rule_tree.LinkLeaf) -> tuple[str, ...]:
        """The record types of the leaf that the option reaches in the leaf's direction, empty when it cannot be used."""
        reached = tuple(t for t in option.other_types if any(t == target.artefact_type for target in leaf.targets))
        if option.outgoing == (leaf.direction == "outgoing"):
            return reached
        link_type = option.link_type
        if link_type.forward_name != link_type.reverse_name:
            return ()
        # A link type that reads the same both ways is offered from one side only, though either direction can be made.
        near, far = link_type.allowed_source_types, link_type.allowed_target_types
        if leaf.direction == "incoming":
            near, far = far, near
        return tuple(t for t in reached if far is None or t in far) if near is None or self._type in near else ()

    def _usable(self, where: str) -> list[LinkTypeOption]:
        """The options with the other record in this project, or in the nearest parent or child the viewer can open."""
        if where not in self._options:
            other: Project | None = None
            if where != rule_tree.THIS_PROJECT:
                wanted = (
                    link_nesting.ProjectRelation.ANCESTOR if where == rule_tree.PARENT_PROJECT
                    else link_nesting.ProjectRelation.DESCENDANT
                )
                related, _ = link_nesting.related_projects(self._db, self._project, self._viewer.id)
                other = next((r.project for r in related if r.relation is wanted), None)
                if other is None:
                    self._options[where] = []
                    return []
            self._options[where] = link_authoring.usable_options(self._db, self._project, self._type, None, other)
        return self._options[where]

    def for_leaf(self, leaf: rule_tree.LinkLeaf) -> list[ExpectedLinkType]:
        """Every way to make a link the leaf counts, none for a leaf that forbids links.

        A link type that reaches few record types says more about the relation than one that reaches any, so those come
        first; the vocabulary's order decides among equals.
        """
        if leaf.link_types.mode == "untyped" or leaf.maximum == 0:
            return []
        found: dict[tuple[uuid.UUID, str], tuple[int, ExpectedLinkType]] = {}
        for where in leaf.projects or (rule_tree.THIS_PROJECT,):
            for option in self._usable(where):
                reached = self._reached(option, leaf)
                if reached and (leaf.link_types.mode == "any" or option.link_type.id in leaf.link_types.ids):
                    found.setdefault((option.link_type.id, leaf.direction), (
                        len(option.other_types), ExpectedLinkType(option.link_type.id, leaf.direction, option.phrase, reached),
                    ))
        return [way for _, way in sorted(found.values(), key=lambda item: item[0])]


def _record_words(target: rule_tree.Target, names: rule_references.Names) -> ExpectedRecord:
    """A target of a requirement as the kind of record that satisfies it."""
    words = [w for w in (_APPROVAL_WORDS.get(target.approval), _OWNER_WORDS.get(target.owner_scope)) if w]
    words.extend(rule_references.condition_words(condition, names) for condition in target.conditions)
    return ExpectedRecord(target.artefact_type, target.subtype, tuple(words))


def _needs(
    node: rule_tree.Node, links: _Links, names: rule_references.Names, results: Iterator[rule_evaluation.LeafResult] | None,
) -> ExpectationNeed | None:
    """What a requirement tree still asks for.

    Args:
        node: The tree.
        links: The link types usable from the record.
        names: The names of what target conditions name.
        results: One result per leaf in tree order, or `None` when no record is judged, which returns the whole tree.

    Returns:
        The need, or `None` when the record meets it.
    """
    if isinstance(node, rule_tree.Group):
        # Every child is visited before the group is judged: `results` is read in tree order.
        children = [_needs(child, links, names, results) for child in node.children]
        left = tuple(child for child in children if child is not None)
        if not left or (node.op == "any" and len(left) < len(children)):
            return None
        return left[0] if len(left) == 1 else ExpectationGroup(node.op, left)
    if not isinstance(node, rule_tree.LinkLeaf):
        return None
    result = None if results is None else next(results)
    if result is not None and result.met:
        return None
    ways = links.for_leaf(node)
    return ExpectedLink(
        label=rule_evaluation.leaf_label(node, names), link_types=tuple(ways[:MAX_LINK_TYPES]),
        records=tuple(_record_words(target, names) for target in node.targets), minimum=node.minimum, maximum=node.maximum,
        found=None if result is None else result.count, projects=node.projects, more_link_types=max(0, len(ways) - MAX_LINK_TYPES),
    )


def _enforced_at(context: status.EnforcementContext, entry: rules.EffectiveRule) -> tuple[str, ...]:
    """What the project refuses while the rule is unmet, in words."""
    enforcement = context.for_rule(entry)
    if enforcement is None:
        return ()
    words = [_POINT_WORDS[point] for point in enforcement.points]
    if enforcement.moves:
        states = move_labels(entry.rule.source_type, entry.rule.refuse_move_states)
        words.append("a forward change of status" if states is None else f"a change of status to {' or '.join(states)}")
    return tuple(words)


def rule_expectations(
    db: Session, project: Project, artefact_type: str, record_id: uuid.UUID | None, viewer: User,
) -> RecordExpectations:
    """`RecordExpectationProvider.expectations` for the traceability rules."""
    applying = [e for e in rules.effective_rules(db, project) if e.active and e.rule.source_type == artefact_type]
    if not applying:
        return RecordExpectations()
    outstanding: list[tuple[rules.EffectiveRule, Sequence[rule_evaluation.LeafResult] | None]] = []
    unevaluated: list[str] = []
    if record_id is None:
        view = cross_project.view_for(db, project, viewer.id)
        for entry in applying:
            if rules.evaluate(db, project, entry.rule, view=view, record_ids=()).problems:
                unevaluated.append(entry.rule.name)
            else:
                outstanding.append((entry, None))
    else:
        found = status.record_statuses(db, project, artefact_type, [record_id], viewer_id=viewer.id)
        unevaluated.extend(found.unevaluated)
        record = found.records.get(record_id)
        outstanding.extend(
            (r.entry, r.leaves) for r in (record.rules if record is not None else ())
            if r.state in (TraceabilityState.UNMET, TraceabilityState.INHERITED)
        )
    if not outstanding:
        return RecordExpectations(unevaluated=tuple(unevaluated))
    links = _Links(db, project, artefact_type, viewer)
    names = rule_references.names_of(db, rule_references.stored_references(e.rule.requires for e, _ in outstanding))
    context = status.enforcement_for(db, project)
    entries = []
    for entry, results in outstanding:
        trees = rules.parsed(entry.rule)
        needs = None if trees is None else _needs(trees[1], links, names, None if results is None else iter(results))
        if trees is None or needs is None:
            continue
        entries.append(RecordExpectation(
            source="rule", name=entry.rule.name, level=_LEVEL[RuleLevel(entry.rule.level)], needs=needs,
            subtype=entry.rule.source_subtype,
            applies_when="" if trees[0] is None else policy_wording.requirement_words(rule_tree.to_json(trees[0])),
            enforced_at=_enforced_at(context, entry),
        ))
    return RecordExpectations(tuple(entries), tuple(unevaluated))


def _field_enforcement(field: baseline_policy.EffectiveField) -> tuple[str, ...]:
    """What the project refuses while a required field is blank, in words."""
    return tuple(words for applies, words in (
        (field.stage, _POINT_WORDS[EnforcementPoint.STAGE_BASELINE]),
        (field.manual, _POINT_WORDS[EnforcementPoint.MANUAL_BASELINE]),
        (field.manual_approval, _POINT_WORDS[EnforcementPoint.MANUAL_APPROVAL]),
        (field.automated_approval, _POINT_WORDS[EnforcementPoint.AUTOMATED_APPROVAL]),
        (field.move, "a forward change of status"),
    ) if applies)


def field_expectations(
    db: Session, project: Project, artefact_type: str, record_id: uuid.UUID | None, viewer: User,
) -> RecordExpectations:
    """`RecordExpectationProvider.expectations` for the fields the baseline policy requires."""
    policy = baseline_policy.project_policy(db, project)
    key = f"{TRACEABILITY_MODULE_KEY}:{baseline_checks.REQUIRED_FIELDS_KEY}"
    provider = registry.get_record_table_providers().get(artefact_type)
    wanted = [f for f in policy.required_fields if f.field.artefact_type == artefact_type]
    if provider is None or not wanted or not any(check.key == key and check.available for check in policy.checks):
        return RecordExpectations()
    labels: Mapping[str, str] = {c.key: c.label for c in provider.columns(db, project)}
    if record_id is not None:
        blank = baseline_checks.blank_fields(
            db, project, viewer, artefact_type, record_id, [(f.field.field_key, f.field.subtype) for f in wanted],
        )
        wanted = [f for f in wanted if (f.field.field_key, f.field.subtype) in blank]
    groups: dict[tuple[str | None, tuple[str, ...]], dict[str, ExpectedField]] = defaultdict(dict)
    for item in wanted:
        if item.field.field_key in labels:
            field = ExpectedField(item.field.field_key, labels[item.field.field_key])
            groups[(item.field.subtype, _field_enforcement(item))][field.key] = field
    entries = []
    for (subtype, enforced_at), by_key in groups.items():
        fields = tuple(by_key.values())
        entries.append(RecordExpectation(
            source="policy", name="Required fields", level=ExpectationLevel.BLOCKING,
            needs=fields[0] if len(fields) == 1 else ExpectationGroup("all", fields), subtype=subtype, enforced_at=enforced_at,
        ))
    return RecordExpectations(tuple(entries))


PROVIDERS = (
    RecordExpectationProvider("traceability_rules", rule_expectations, TRACEABILITY_RULES),
    RecordExpectationProvider("required_fields", field_expectations, BASELINE_POLICIES),
)
