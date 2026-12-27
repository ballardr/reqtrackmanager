"""
Module: modules.traceability.rule_needs

What a traceability rule needs a project to have: the record types it names, and the sub-types, worked out from the rule
alone.

Responsibilities:
- `needs_of`: the record types and sub-types a rule cannot be met without, and the others it names.
- `RuleDemand` and `demands_of`: the same as configuration requirements (a module or part switched on, a sub-type offered),
  each with the rules that name it and whether the organisation has it.

Design decisions:
- A Blocking rule requires what it cannot be met without: the record type it covers, and every type and sub-type all of its
  branches need. A type that is one of several alternatives (an `any` group, a link that accepts several types) is
  recommended, since the rule can be met without it. A Warning or Note rule recommends everything it names.
- A link that may only end at a record the organisation owns, or in another project, needs nothing of this project: its type
  is recommended.
- A sub-type counts only for a record type with a list of sub-types (`services.record_subtypes`).
- A module the organisation does not have is never required of a project, since the project could not meet it; the demand is
  listed as unavailable so the rule's owner sees it.
- Nothing here asks whether a project has a module on, because the answer feeds that question.

Dependencies: `rule_tree`, `rule_fields` (the sub-type condition's key), `modules.registry`, `services.record_subtypes`,
`services.configuration_requirements`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.orm import Session

from app.modules import registry
from app.modules.seams import ConfigurationRequirement
from app.modules.traceability import rule_tree
from app.modules.traceability.enums import RuleLevel
from app.modules.traceability.models import GovernanceTraceabilityRule
from app.modules.traceability.rule_fields import SUBTYPE
from app.modules.traceability.rule_tree import Condition, Group, LinkLeaf, Negation, Node, RuleTreeError
from app.services import record_subtypes
from app.services.configuration_requirements import type_home

#: A record type, and one of its sub-types or `None` for the type itself.
Named = tuple[str, str | None]
DemandLevel = Literal["required", "recommended"]


@dataclass(frozen=True)
class RuleNeeds:
    """What one rule names.

    Attributes:
        required: What the rule cannot be met without.
        named: Everything the rule names, `required` included.
    """

    required: frozenset[Named]
    named: frozenset[Named]


@dataclass
class RuleDemand:
    """One module, part or sub-type the rules ask a project to have.

    Attributes:
        requirement: The requirement as a configuration row of kind `module` or `type`; its level and enforcement are what a
            row added for it would hold.
        level: `required` when a Blocking rule cannot be met without it, else `recommended`.
        rules: The names of the rules at that level that name it, in order.
        name: What it is, as a person reads it.
        available: Whether the organisation has the module (and the part) it needs.
    """

    requirement: ConfigurationRequirement
    level: DemandLevel
    name: str
    available: bool
    rules: list[str] = field(default_factory=list)


def _of_target(artefact_type: str, subtype: str | None) -> frozenset[Named]:
    """A record type and, when one is given, its sub-type."""
    return frozenset({(artefact_type, None), (artefact_type, subtype)} if subtype else {(artefact_type, None)})


def _of_conditions(target: rule_tree.Target) -> frozenset[Named]:
    """The record types a target's conditions name records of; people and groups are no record type."""
    registered = registry.get_linkable_artefact_types()
    return frozenset((r.type, None) for c in target.conditions for r in c.references if r.type in registered)


def _of_condition(node: Condition, source_type: str) -> RuleNeeds:
    """A condition on the sub-type names the source type's sub-types; one that equals a single value requires it."""
    if node.field != SUBTYPE:
        return RuleNeeds(frozenset(), frozenset())
    values = node.value if isinstance(node.value, tuple | list) else (node.value,)
    named = frozenset((source_type, str(value)) for value in values if value)
    return RuleNeeds(named if node.operator == "equals" else frozenset(), named)


def _of_leaf(leaf: LinkLeaf) -> RuleNeeds:
    """A link requires what every type it accepts needs, unless it needs no link or may only end outside the project."""
    ends = [_of_target(t.artefact_type, t.subtype) | _of_conditions(t) for t in leaf.targets]
    named = frozenset().union(*ends)
    elsewhere = bool(leaf.projects) and rule_tree.THIS_PROJECT not in leaf.projects
    if leaf.minimum < 1 or elsewhere or not ends or any(t.owner_scope == "organisation" for t in leaf.targets):
        return RuleNeeds(frozenset(), named)
    return RuleNeeds(frozenset.intersection(*ends), named)


def _of_node(node: Node | None, source_type: str) -> RuleNeeds:
    """What a tree names, and what all of its branches need."""
    if node is None:
        return RuleNeeds(frozenset(), frozenset())
    if isinstance(node, Condition):
        return _of_condition(node, source_type)
    if isinstance(node, LinkLeaf):
        return _of_leaf(node)
    if isinstance(node, Negation):
        return RuleNeeds(frozenset(), _of_node(node.child, source_type).named)
    assert isinstance(node, Group)
    parts = [_of_node(child, source_type) for child in node.children]
    named = frozenset().union(*(p.named for p in parts))
    if not parts:
        return RuleNeeds(frozenset(), named)
    required = (
        frozenset().union(*(p.required for p in parts)) if node.op == "all" else frozenset.intersection(*(p.required for p in parts))
    )
    return RuleNeeds(required, named)


def needs_of(rule: GovernanceTraceabilityRule) -> RuleNeeds:
    """What the rule names and what it cannot be met without; nothing for a stored rule that no longer parses.

    Args:
        rule: The stored rule, whatever its level.
    """
    try:
        scope, requirement = rule_tree.parse_applies_when(rule.applies_when), rule_tree.parse_requires(rule.requires)
    except RuleTreeError:
        return RuleNeeds(frozenset(), frozenset())
    source = _of_target(rule.source_type, rule.source_subtype)
    parts = [_of_node(scope, rule.source_type), _of_node(requirement, rule.source_type)]
    return RuleNeeds(source.union(*(p.required for p in parts)), source.union(*(p.named for p in parts)))


def _requirement(named: Named, *, required: bool) -> tuple[ConfigurationRequirement, str] | None:
    """The configuration row of one named type or sub-type with its display name; `None` for a core record type, or a
    sub-type of a type without a list, which need nothing."""
    artefact_type, subtype = named
    level: Literal["required", "warning"] = "required" if required else "warning"
    enforcement: Literal["lock", "check"] = "lock" if required else "check"
    if subtype is not None:
        if not record_subtypes.has_list(artefact_type):
            return None
        row = ConfigurationRequirement("type", artefact_type, level, subtype, enforcement=enforcement)
        return row, f"{registry.get_artefact_type_label(artefact_type)}: {subtype}"
    home = type_home(artefact_type)
    definition = registry.get_module(home[0]) if home is not None else None
    if home is None or definition is None:
        return None
    part = next((s.name for s in definition.sub_components if s.key == home[1]), None)
    row = ConfigurationRequirement("module", home[0], level, home[1], enforcement=enforcement)
    return row, definition.name if part is None else f"{definition.name}: {part}"


def demands_of(
    db: Session, organization_id: uuid.UUID, rules: Sequence[tuple[GovernanceTraceabilityRule, str]],
    offered: Callable[[Session, uuid.UUID, str, str | None], bool],
) -> list[RuleDemand]:
    """What the rules ask a project to have, one entry per module, part or sub-type.

    Args:
        db: Active session (read only; never asks what a project has on).
        organization_id: The organisation.
        rules: Each rule in effect with the name it is shown by.
        offered: Whether the organisation has a module, or a part of it, on.

    Returns:
        The required ones first, then the recommended ones, each by kind and name. One that some rule requires names only
        the rules that require it.
    """
    found: dict[tuple[str, str, str], RuleDemand] = {}
    for rule, label in rules:
        needs = needs_of(rule)
        blocking = rule.level == RuleLevel.REQUIRED.value
        for named in sorted(needs.named, key=lambda n: (n[0], n[1] or "")):
            required = blocking and named in needs.required
            made = _requirement(named, required=required)
            if made is None:
                continue
            row, name = made
            key = (row.kind, row.key, (row.sub_component or "").casefold())
            level: DemandLevel = "required" if required else "recommended"
            present = found.get(key)
            if present is None or (required and present.level == "recommended"):
                home = type_home(named[0])
                available = home is None or offered(db, organization_id, *home)
                present = found[key] = RuleDemand(row, level, name, available)
            if present.level == level and label not in present.rules:
                present.rules.append(label)
    return sorted(found.values(), key=lambda d: (d.level != "required", d.requirement.kind, d.name.casefold()))
