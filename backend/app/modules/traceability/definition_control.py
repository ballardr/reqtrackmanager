"""
Module: modules.traceability.definition_control

The organisation's control over which kinds of policy its projects define for themselves, with named project
exemptions, and the answer core's `GovernanceSeam.PROJECT_DEFINITION` reads.

Responsibilities:
- Read and replace the whole control (settings and exemptions together), writing one audit event with the values before
  and after.
- Decide, per project and kind, whether the project may define it and whether it inherits a parent's (`resolve_policy`),
  and name the parts the control keeps switched on (`held_parts`, `organization_held_parts`).
- Work out what a proposed control would change before it is saved (`preview`).
- Register the module's own kinds of project policy (`DEFINITION_KINDS`) and carry the control in the organisation
  bundle.

Design decisions:
- The general rule (`GENERAL_KIND`) decides every kind with no rule of its own, and allows them all until it is set. It
  reaches kinds of both halves, so changing it needs the permission of every kind. A kind's own rule is kept even when it
  says what the general rule says, so a later change to the general rule does not move it.
- Each exemption stores whether it allows or disallows, so
  changing the setting never reverses its meaning. The nearest one decides: the project's own, then an ancestor's that
  includes nested projects, then the setting.
- Only the organisation's switches decide whether a kind's control is in effect, never a project's: the control keeps
  the kind's part (and the module) on in each project it restricts, so a project cannot lift it.
- Nothing a project has stored is changed or deleted by the control; core reads rows only from the projects whose rows
  take effect.

Dependencies: `modules.traceability.models`, `services.project_definitions` (the chain rule and core kinds),
`services.project_hierarchy`, `services.managed_grants` (the access preview), `modules.registry`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules import registry
from app.modules.seams import DefinitionPolicy, DefinitionRestriction, ProjectDefinitionKind
from app.modules.traceability._shared import (
    APPROVAL_DEFINITION_KIND,
    APPROVAL_POLICIES,
    BASELINE_DEFINITION_KIND,
    BASELINE_POLICIES,
    CONFIGURATION_DEFINITION_KIND,
    DEFINITION_CONTROL_ENTITY_TYPE,
    LIFECYCLE_POLICIES,
    LINK_REVIEW_DEFINITION_KIND,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_ORG_TRACEABILITY,
    MANAGE_PROJECT_GOVERNANCE,
    MANAGE_PROJECT_TRACEABILITY,
    MATRIX_DEFINITION_KIND,
    PROFILE_DEFINITION_KIND,
    REVIEW_DEFINITION_KIND,
    REVIEW_POLICIES,
    RULE_DEFINITION_KIND,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.models import (
    EXEMPTION_REASON_MAX_LENGTH,
    GovernanceApprovalPolicy,
    GovernanceBaselinePolicy,
    GovernanceConfigurationRequirement,
    GovernanceDefinitionExemption,
    GovernanceDefinitionRestriction,
    GovernanceLinkReviewPolicy,
    GovernanceProfile,
    GovernanceReviewPolicy,
    GovernanceTraceabilityMatrix,
    GovernanceTraceabilityRule,
)
from app.services import managed_grants, module_use, project_definitions
from app.services.audit import change_detail, log_event
from app.services.bundle_common import BundleImportWarnings
from app.services.project_definitions import LIFECYCLE_KIND, STAGE_WORKFLOW_KIND, WHOLE
from app.services.project_hierarchy import get_project_chain_ids

MAX_EXEMPTIONS = 200
BUNDLE_KEY = "governance_definition_control"
_SETTING_SOURCE = "the organisation setting"
_ANCESTOR_WALK_CAP = 50


@dataclass(frozen=True)
class ControlledKind:
    """How the organisation controls one kind of project policy.

    Attributes:
        key: The registered definition kind.
        sub_component: The module's part that holds the control of the kind: with it off for the organisation, the
            kind is not restricted. `None` for a kind no part holds (a project's profiles), which is restricted while the
            module is on and keeps no part switched on.
        permission: The organisation permission that changes the kind's setting and exemptions.
    """

    key: str
    sub_component: str | None
    permission: str


#: Every kind the organisation can control, in display order.
CONTROLLED_KINDS = (
    ControlledKind(LIFECYCLE_KIND, LIFECYCLE_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(STAGE_WORKFLOW_KIND, LIFECYCLE_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(APPROVAL_DEFINITION_KIND, APPROVAL_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(REVIEW_DEFINITION_KIND, REVIEW_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(LINK_REVIEW_DEFINITION_KIND, REVIEW_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(BASELINE_DEFINITION_KIND, BASELINE_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(CONFIGURATION_DEFINITION_KIND, BASELINE_POLICIES, MANAGE_ORG_GOVERNANCE),
    ControlledKind(RULE_DEFINITION_KIND, TRACEABILITY_RULES, MANAGE_ORG_TRACEABILITY),
    ControlledKind(MATRIX_DEFINITION_KIND, TRACEABILITY_MATRICES, MANAGE_ORG_TRACEABILITY),
    ControlledKind(PROFILE_DEFINITION_KIND, None, MANAGE_ORG_GOVERNANCE),
)
_BY_KEY = {kind.key: kind for kind in CONTROLLED_KINDS}
#: Kinds that reach child projects by their own targets, so "inherit" means nothing for them.
NOT_INHERITABLE = frozenset({PROFILE_DEFINITION_KIND})
#: The stored `kind` of the general rule.
GENERAL_KIND = "*"


@dataclass(frozen=True)
class KindRule:
    """Whether projects may define a kind of policy.

    Attributes:
        allowed: Whether they may define their own.
        inherit: When not allowed, whether such a project still takes a parent project's rows.
    """

    allowed: bool = True
    inherit: bool = False

    @property
    def stored(self) -> KindRule:
        """The rule with `inherit` cleared where it means nothing."""
        return KindRule(self.allowed, self.inherit and not self.allowed)


@dataclass(frozen=True)
class ExemptionSpec:
    """One exemption as stored and sent.

    Attributes:
        project_id: The project.
        allows: Whether it allows (rather than disallows) the kinds.
        include_children: Whether nested child projects are covered.
        inherit: For a disallowing exemption, whether the project still takes a parent project's rows.
        kinds: The kinds it covers.
        reason: Why.
    """

    project_id: uuid.UUID
    allows: bool
    include_children: bool
    inherit: bool
    kinds: frozenset[str]
    reason: str


@dataclass(frozen=True)
class Control:
    """An organisation's whole control.

    Attributes:
        general: The rule of every kind not in `rules`.
        rules: The kinds with a rule of their own.
        exemptions: The named project exemptions.
    """

    general: KindRule = KindRule()
    rules: Mapping[str, KindRule] = field(default_factory=dict)
    exemptions: tuple[ExemptionSpec, ...] = ()

    @cached_property
    def restricted(self) -> dict[str, bool]:
        """`{kind not allowed: whether such a project inherits a parent's rows}` once the general rule is applied."""
        return {
            kind: rule.inherit and kind not in NOT_INHERITABLE
            for kind in _BY_KEY if not (rule := self.rules.get(kind, self.general)).allowed
        }

    @property
    def is_empty(self) -> bool:
        """Whether nothing is set: every kind allowed by default and no exemption."""
        return self.general == KindRule() and not self.rules and not self.exemptions

    @property
    def limits(self) -> bool:
        """Whether any project can be refused anything."""
        return bool(self.restricted) or any(not e.allows for e in self.exemptions)


def read(db: Session, organization_id: uuid.UUID) -> Control:
    """The organisation's stored control, in two reads."""
    rules = {
        row.kind: KindRule(row.allowed, row.inherit) for row in db.scalars(
            select(GovernanceDefinitionRestriction)
            .where(GovernanceDefinitionRestriction.organization_id == organization_id)
            .order_by(GovernanceDefinitionRestriction.kind)
        )
    }
    general = rules.pop(GENERAL_KIND, KindRule())
    exemptions = tuple(
        ExemptionSpec(
            project_id=row.project_id, allows=row.allows, include_children=row.include_children, inherit=row.inherit,
            kinds=frozenset(row.kinds or ()), reason=row.reason,
        )
        for row in db.scalars(
            select(GovernanceDefinitionExemption).where(GovernanceDefinitionExemption.organization_id == organization_id)
            .order_by(GovernanceDefinitionExemption.created_at, GovernanceDefinitionExemption.id)
        )
    )
    return Control(general, rules, exemptions)


@registry.scoped_memo
def _limiting_definition_control(db: Session, organization_id: uuid.UUID) -> Control | None:
    """The organisation's control, or `None` when it refuses nothing."""
    control = read(db, organization_id)
    return control if control.limits else None


def kinds_in_effect(db: Session, organization_id: uuid.UUID) -> frozenset[str]:
    """The kinds whose part the organisation has switched on. Never asks about a project, so the hold can use it."""
    return frozenset(
        kind.key for kind in CONTROLLED_KINDS
        if kind.sub_component is None
        or registry.is_org_module_subcomponent_enabled(db, organization_id, TRACEABILITY_MODULE_KEY, kind.sub_component)
    )


def _decide(
    control: Control, kind: str, chain: Sequence[uuid.UUID], names: Mapping[uuid.UUID, str],
) -> DefinitionRestriction | None:
    """Whether the first project of `chain` is refused the kind: its own exemption, else the nearest ancestor's that
    includes nested projects, else the organisation setting."""
    for depth, owner in enumerate(chain):
        for exemption in control.exemptions:
            if exemption.project_id != owner or kind not in exemption.kinds or (depth and not exemption.include_children):
                continue
            if exemption.allows:
                return None
            source = "an exemption of this project" if depth == 0 else f"an exemption of project {names.get(owner, '')}"
            return DefinitionRestriction(decided_by=source, inherit=exemption.inherit)
    if kind in control.restricted:
        return DefinitionRestriction(decided_by=_SETTING_SOURCE, inherit=control.restricted[kind])
    return None


def build_policy(
    control: Control, in_effect: Collection[str], chains: Mapping[uuid.UUID, Sequence[uuid.UUID]],
    chain: Sequence[uuid.UUID], names: Mapping[uuid.UUID, str],
) -> DefinitionPolicy:
    """What a control means for one project.

    Args:
        control: The control.
        in_effect: The kinds whose control applies.
        chains: Each member of the project's chain with its own chain (itself first).
        chain: The project's chain, itself first.
        names: Project names, for what decided.
    """
    restricted: dict[str, DefinitionRestriction] = {}
    excluded: dict[str, set[uuid.UUID]] = {}
    for kind in in_effect:
        for depth, member in enumerate(chain):
            found = _decide(control, kind, chains[member], names)
            if found is None:
                continue
            excluded.setdefault(kind, set()).add(member)
            if depth == 0:
                restricted[kind] = found
    return DefinitionPolicy(restricted, {kind: frozenset(members) for kind, members in excluded.items()})


def _chains_of(chain: Sequence[uuid.UUID]) -> dict[uuid.UUID, Sequence[uuid.UUID]]:
    """Each member of a chain with the rest of the chain above it."""
    return {member: chain[depth:] for depth, member in enumerate(chain)}


def project_names(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The names of the given projects in one read."""
    if not project_ids:
        return {}
    return dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids))).tuples().all())


def resolve_policy(db: Session, project_id: uuid.UUID) -> DefinitionPolicy | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.PROJECT_DEFINITION`.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        What the project and its parents may define, or `None` when the organisation refuses nothing.
    """
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    if organization_id is None:
        return None
    control = _limiting_definition_control(db, organization_id)
    if control is None:
        return None
    chain = get_project_chain_ids(db, project_id)
    names = project_names(db, [e.project_id for e in control.exemptions])
    return build_policy(control, kinds_in_effect(db, organization_id), _chains_of(chain), chain, names)


def _parts(control: Control, in_effect: Collection[str], chain: Sequence[uuid.UUID]) -> frozenset[str]:
    """The parts that hold the kinds the first project of `chain` is refused."""
    return frozenset(
        part for kind in in_effect
        if (part := _BY_KEY[kind].sub_component) is not None and _decide(control, kind, chain, {}) is not None
    )


def held_parts(db: Session, project_id: uuid.UUID) -> frozenset[str]:
    """The parts of this module the control keeps switched on in the project (those of the kinds it is refused). Never
    asks whether the module is on for the project, so the module's hold can use it."""
    organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
    if organization_id is None:
        return frozenset()
    control = _limiting_definition_control(db, organization_id)
    if control is None:
        return frozenset()
    return _parts(control, kinds_in_effect(db, organization_id), get_project_chain_ids(db, project_id))


def blocked_profile_owners(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    """For each project of the organisation, the members of its chain that may not define profiles (whose own profiles
    reach nothing). A project with none is absent; an organisation that refuses nothing returns `{}` after one read."""
    control = _limiting_definition_control(db, organization_id)
    if control is None or PROFILE_DEFINITION_KIND not in kinds_in_effect(db, organization_id):
        return {}
    names, chains = _project_tree(db, organization_id)
    out: dict[uuid.UUID, frozenset[uuid.UUID]] = {}
    for project_id, chain in chains.items():
        policy = build_policy(control, {PROFILE_DEFINITION_KIND}, _chains_of(chain), chain, names)
        if found := policy.excluded.get(PROFILE_DEFINITION_KIND):
            out[project_id] = found
    return out


def _project_tree(db: Session, organization_id: uuid.UUID) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, list[uuid.UUID]]]:
    """Every project of the organisation with its name and its chain (itself first), from one read (cycle-safe)."""
    rows = db.execute(
        select(Project.id, Project.name, Project.parent_project_id).where(Project.organization_id == organization_id)
    ).tuples().all()
    names = {project_id: name for project_id, name, _ in rows}
    parents = {project_id: parent for project_id, _, parent in rows}
    chains: dict[uuid.UUID, list[uuid.UUID]] = {}
    for project_id in names:
        chain = [project_id]
        parent = parents[project_id]
        while parent is not None and parent in names and parent not in chain and len(chain) < _ANCESTOR_WALK_CAP:
            chain.append(parent)
            parent = parents[parent]
        chains[project_id] = chain
    return names, chains


def organization_held_parts(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, frozenset[str]]:
    """`held_parts` for every held project of the organisation, in a fixed number of reads."""
    control = _limiting_definition_control(db, organization_id)
    if control is None:
        return {}
    in_effect = kinds_in_effect(db, organization_id)
    _names_, chains = _project_tree(db, organization_id)
    return {project_id: parts for project_id, chain in chains.items() if (parts := _parts(control, in_effect, chain))}


# --- writing ---------------------------------------------------------------------------------------


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def validated(db: Session, organization_id: uuid.UUID, control: Control) -> Control:
    """The control in its stored form.

    Raises:
        HTTPException: 422 for an unknown kind, a project of another organisation, an exemption with no kind or no
            reason, a project given the same effect twice, a kind both allowed and disallowed for one project, or too
            many exemptions.
    """
    for kind in control.rules:
        if kind not in _BY_KEY:
            raise _unprocessable("Unknown kind of project policy.")
    rules = {
        kind: (KindRule(rule.allowed) if kind in NOT_INHERITABLE else rule.stored) for kind, rule in control.rules.items()
    }
    if len(control.exemptions) > MAX_EXEMPTIONS:
        raise _unprocessable(f"At most {MAX_EXEMPTIONS} exemptions can be held.")
    ids = {e.project_id for e in control.exemptions}
    known = set(db.scalars(
        select(Project.id).where(Project.organization_id == organization_id, Project.id.in_(ids))
    )) if ids else set()
    if ids - known:
        raise _unprocessable("An exemption names a project that is not in this organisation.")
    effects: set[tuple[uuid.UUID, bool]] = set()
    covered: set[tuple[uuid.UUID, str]] = set()
    cleaned = []
    for exemption in control.exemptions:
        reason = exemption.reason.strip()
        if not exemption.kinds or exemption.kinds - set(_BY_KEY):
            raise _unprocessable("An exemption names at least one known kind of project policy.")
        if not reason or len(reason) > EXEMPTION_REASON_MAX_LENGTH:
            raise _unprocessable(f"An exemption needs a reason of at most {EXEMPTION_REASON_MAX_LENGTH} characters.")
        if (exemption.project_id, exemption.allows) in effects:
            raise _unprocessable("A project has one exemption that allows and one that disallows at most.")
        effects.add((exemption.project_id, exemption.allows))
        for kind in exemption.kinds:
            if (exemption.project_id, kind) in covered:
                raise _unprocessable("A project cannot be both allowed and not allowed to define one kind.")
            covered.add((exemption.project_id, kind))
        cleaned.append(ExemptionSpec(
            exemption.project_id, exemption.allows, exemption.include_children,
            exemption.inherit and not exemption.allows, exemption.kinds, reason,
        ))
    return Control(control.general.stored, rules, tuple(cleaned))


def _kind_view(control: Control, kind: str) -> tuple[Any, ...]:
    """Everything a control says about one kind, for comparison."""
    exemptions = sorted(
        (str(e.project_id), e.allows, e.include_children, e.inherit, e.reason) for e in control.exemptions if kind in e.kinds
    )
    return control.rules.get(kind), kind in control.restricted, control.restricted.get(kind, False), tuple(exemptions)


def changed_kinds(before: Control, after: Control) -> list[str]:
    """The kinds whose rule or exemptions differ, in display order: every kind when the general rule differs, because it
    also decides a kind whose own rule is removed later."""
    if before.general != after.general:
        return [k.key for k in CONTROLLED_KINDS]
    return [k.key for k in CONTROLLED_KINDS if _kind_view(before, k.key) != _kind_view(after, k.key)]


def require_authority(held: set[str], before: Control, after: Control) -> None:
    """Refuses a change to a kind the caller does not control.

    Raises:
        HTTPException: 403 naming the kinds.
    """
    refused = [key for key in changed_kinds(before, after) if _BY_KEY[key].permission not in held]
    if refused:
        labels = project_definitions.labels()
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"You do not have permission to change what projects define for: {', '.join(labels[k] for k in refused)}.",
        )


def _rule_lists(control: Control) -> dict[str, Any]:
    """The kinds with a rule of their own, as the audit event and the organisation bundle hold them."""
    return {
        "allowed": sorted(kind for kind, rule in control.rules.items() if rule.allowed),
        "not_allowed": [
            {"kind": kind, "inherit": rule.inherit} for kind, rule in sorted(control.rules.items()) if not rule.allowed
        ],
    }


def _values(control: Control) -> dict[str, Any]:
    """A control as an audit event records it."""
    return {
        "general": {"allowed": control.general.allowed, "inherit": control.general.inherit},
        **_rule_lists(control),
        "exemptions": sorted(
            (
                {
                    "project_id": str(e.project_id), "allows": e.allows, "include_children": e.include_children,
                    "inherit": e.inherit, "kinds": sorted(e.kinds), "reason": e.reason,
                }
                for e in control.exemptions
            ),
            key=lambda entry: (entry["project_id"], entry["allows"]),
        ),
    }


def _store(db: Session, organization_id: uuid.UUID, control: Control) -> None:
    """Replaces the stored rows (flushed, not audited)."""
    db.execute(delete(GovernanceDefinitionRestriction).where(
        GovernanceDefinitionRestriction.organization_id == organization_id
    ))
    db.execute(delete(GovernanceDefinitionExemption).where(
        GovernanceDefinitionExemption.organization_id == organization_id
    ))
    general = {} if control.general == KindRule() else {GENERAL_KIND: control.general}
    for kind, rule in (general | dict(control.rules)).items():
        db.add(GovernanceDefinitionRestriction(
            organization_id=organization_id, kind=kind, allowed=rule.allowed, inherit=rule.inherit,
        ))
    for e in control.exemptions:
        db.add(GovernanceDefinitionExemption(
            organization_id=organization_id, project_id=e.project_id, allows=e.allows,
            include_children=e.include_children, inherit=e.inherit, kinds=sorted(e.kinds), reason=e.reason,
        ))
    db.flush()


def replace(db: Session, *, organization_id: uuid.UUID, control: Control, actor_id: uuid.UUID) -> bool:
    """Saves the whole control, validated, with one audit event (flushed, not committed).

    Returns:
        Whether anything changed; saving what is stored records nothing.
    """
    after = validated(db, organization_id, control)
    before = read(db, organization_id)
    if _values(before) == _values(after):
        return False
    _store(db, organization_id, after)
    log_event(
        db, entity_type=DEFINITION_CONTROL_ENTITY_TYPE, entity_id=organization_id, action="updated", actor_id=actor_id,
        organization_id=organization_id, detail=change_detail(_values(before), _values(after)),
    )
    return True


# --- preview ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EffectChange:
    """Rows of one kind that would start or stop taking effect in one project.

    Attributes:
        project_id: The project.
        project_name: Its name.
        kind: The kind.
        items: The names of what changes; empty for a kind inherited as a whole.
        was_from: The project whose rows apply today, or `None` when no project's do.
        now_from: The project whose rows would apply, or `None` when none would.
    """

    project_id: uuid.UUID
    project_name: str
    kind: str
    items: tuple[str, ...]
    was_from: str | None
    now_from: str | None


@dataclass(frozen=True)
class Preview:
    """What saving a control would do.

    Attributes:
        changes: Rows that would start or stop taking effect.
        switched_on: `(project id, project name, part name)` for each part the control would switch on.
        access: Changes to project access through required groups that follow.
    """

    changes: list[EffectChange]
    switched_on: list[tuple[uuid.UUID, str, str]]
    access: list[managed_grants.ProjectAccessChange]


def _owners(
    control: Control, in_effect: Collection[str], names: Mapping[uuid.UUID, str],
    chains: Mapping[uuid.UUID, Sequence[uuid.UUID]], owned: Mapping[str, Mapping[uuid.UUID, frozenset[str]]],
    withheld: Mapping[str, set[uuid.UUID]],
) -> dict[tuple[uuid.UUID, str, str], uuid.UUID]:
    """`{(project, kind, item): the project whose rows of the item apply}` under a control."""
    found: dict[tuple[uuid.UUID, str, str], uuid.UUID] = {}
    for project_id, chain in chains.items():
        members = {member: chains[member] for member in chain}
        policy = build_policy(control, in_effect, members, chain, names)
        for kind, by_project in owned.items():
            if kind in NOT_INHERITABLE:
                owners = [member for member in chain if member not in policy.excluded.get(kind, frozenset())]
            else:
                owners = project_definitions.chain_in_effect(chain, project_id, policy, kind, withheld.get(kind, set()))
            for owner in owners:
                for item in by_project.get(owner, ()):
                    found.setdefault((project_id, kind, item), owner)
    return found


def _effect_changes(db: Session, organization_id: uuid.UUID, before: Control, after: Control) -> list[EffectChange]:
    """The rows that start or stop taking effect, per project and kind."""
    names, chains = _project_tree(db, organization_id)
    registered = project_definitions.kinds()
    in_effect = kinds_in_effect(db, organization_id)
    owned = {key: registered[key].owned(db, list(names)) for key in _BY_KEY}
    withheld = project_definitions.withheld_by_kind(db, list(names))
    was = _owners(before, in_effect, names, chains, owned, withheld)
    now = _owners(after, in_effect, names, chains, owned, withheld)
    grouped: dict[tuple[uuid.UUID, str, uuid.UUID | None, uuid.UUID | None], list[str]] = {}
    for key in was.keys() | now.keys():
        old, new = was.get(key), now.get(key)
        if old != new:
            project_id, kind, item = key
            label = "" if item == WHOLE else registered[kind].item_label(item)
            grouped.setdefault((project_id, kind, old, new), []).append(label)
    order = {kind.key: position for position, kind in enumerate(CONTROLLED_KINDS)}
    changes = [
        EffectChange(
            project_id, names[project_id], kind, tuple(sorted(item for item in items if item)),
            None if old is None else names.get(old), None if new is None else names.get(new),
        )
        for (project_id, kind, old, new), items in grouped.items()
    ]
    return sorted(changes, key=lambda c: (c.project_name.casefold(), str(c.project_id), order[c.kind], c.items))


def _parts_on(db: Session, project_ids: Collection[uuid.UUID]) -> set[tuple[uuid.UUID, str]]:
    """The parts the control covers that are in effect in each project."""
    parts = sorted({kind.sub_component for kind in CONTROLLED_KINDS if kind.sub_component is not None})
    with registry.memoize_module_state():
        registry.prefetch_project_module_state(db, project_ids)
        return {
            (project_id, part) for project_id in project_ids for part in parts
            if module_use.in_effect(db, project_id, TRACEABILITY_MODULE_KEY, part)
        }


def preview(db: Session, organization: Organization, control: Control) -> Preview:
    """What saving `control` would do, without saving it.

    Args:
        db: Active session; every write happens inside a savepoint that is rolled back.
        organization: The organisation.
        control: The proposed control.

    Raises:
        HTTPException: As `validated`.
    """
    after = validated(db, organization.id, control)
    before = read(db, organization.id)
    changes = _effect_changes(db, organization.id, before, after)
    # Only a project the proposed control refuses something can have a part switched on by it.
    in_effect = kinds_in_effect(db, organization.id)
    names, chains = _project_tree(db, organization.id)
    held = [project_id for project_id, chain in chains.items() if _parts(after, in_effect, chain)]
    was_on = _parts_on(db, held)
    now_on: set[tuple[uuid.UUID, str]] = set()

    def apply() -> None:
        _store(db, organization.id, after)
        now_on.update(_parts_on(db, held))

    access = managed_grants.preview(db, organization.id, apply)
    definition = registry.get_module(TRACEABILITY_MODULE_KEY)
    part_names = {} if definition is None else {s.key: s.name for s in definition.sub_components}
    switched = sorted(
        ((project_id, names[project_id], part_names.get(part, part)) for project_id, part in now_on - was_on),
        key=lambda entry: (entry[1].casefold(), str(entry[0]), entry[2]),
    )
    return Preview(changes, switched, access)


# --- the module's kinds of project policy ----------------------------------------------------------


def _by_type(model: Any) -> Callable[[Session, Collection[uuid.UUID]], dict[uuid.UUID, frozenset[str]]]:
    """`ProjectDefinitionKind.owned` for a table with one row per project and record type."""

    def owned(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
        found: dict[uuid.UUID, set[str]] = {}
        for project_id, artefact_type in db.execute(  # query-order-ok: fills sets keyed by project
            select(model.project_id, model.artefact_type).where(model.project_id.in_(project_ids))
        ).tuples():
            found.setdefault(project_id, set()).add(artefact_type)
        return {project_id: frozenset(items) for project_id, items in found.items()}

    return owned


def _as_whole(model: Any) -> Callable[[Session, Collection[uuid.UUID]], dict[uuid.UUID, frozenset[str]]]:
    """`ProjectDefinitionKind.owned` for a kind inherited as a whole."""

    def owned(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
        ids = db.scalars(select(model.project_id).where(model.project_id.in_(project_ids)).distinct())  # query-order-ok: dict keys
        return {project_id: frozenset({WHOLE}) for project_id in ids}

    return owned


def _profiles_owned(db: Session, project_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
    """`ProjectDefinitionKind.owned` for a project's profiles: one item per profile, by name."""
    found: dict[uuid.UUID, set[str]] = {}
    for project_id, name in db.execute(  # query-order-ok: fills sets keyed by project
        select(GovernanceProfile.project_id, GovernanceProfile.name).where(GovernanceProfile.project_id.in_(project_ids))
    ).tuples():
        if project_id is not None:
            found.setdefault(project_id, set()).add(name)
    return {project_id: frozenset(items) for project_id, items in found.items()}


def _profile_label(item: str) -> str:
    """The profile's own name is its item key."""
    return item


DEFINITION_KINDS = (
    ProjectDefinitionKind(
        key=APPROVAL_DEFINITION_KIND, label="approval policy", share_permission=MANAGE_PROJECT_GOVERNANCE,
        owned=_by_type(GovernanceApprovalPolicy), item_label=registry.get_artefact_type_label,
    ),
    ProjectDefinitionKind(
        key=REVIEW_DEFINITION_KIND, label="review policy", share_permission=MANAGE_PROJECT_GOVERNANCE,
        owned=_by_type(GovernanceReviewPolicy), item_label=registry.get_artefact_type_label,
    ),
    ProjectDefinitionKind(
        key=LINK_REVIEW_DEFINITION_KIND, label="link review policy", share_permission=MANAGE_PROJECT_GOVERNANCE,
        owned=_as_whole(GovernanceLinkReviewPolicy), item_label=project_definitions.whole_label,
    ),
    ProjectDefinitionKind(
        key=CONFIGURATION_DEFINITION_KIND, label="configuration requirement", share_permission=MANAGE_PROJECT_GOVERNANCE,
        owned=_as_whole(GovernanceConfigurationRequirement), item_label=project_definitions.whole_label,
    ),
    ProjectDefinitionKind(
        key=BASELINE_DEFINITION_KIND, label="baseline policy", share_permission=MANAGE_PROJECT_GOVERNANCE,
        owned=_as_whole(GovernanceBaselinePolicy), item_label=project_definitions.whole_label,
    ),
    ProjectDefinitionKind(
        key=RULE_DEFINITION_KIND, label="traceability rules", share_permission=MANAGE_PROJECT_TRACEABILITY,
        owned=_as_whole(GovernanceTraceabilityRule), item_label=project_definitions.whole_label,
    ),
    ProjectDefinitionKind(
        key=MATRIX_DEFINITION_KIND, label="traceability matrices", share_permission=MANAGE_PROJECT_TRACEABILITY,
        owned=_as_whole(GovernanceTraceabilityMatrix), item_label=project_definitions.whole_label,
    ),
    ProjectDefinitionKind(
        key=PROFILE_DEFINITION_KIND, label="governance profiles", share_permission=None,
        owned=_profiles_owned, item_label=_profile_label, inheritable=False,
    ),
)


# --- organisation bundle ---------------------------------------------------------------------------


def export_org(db: Session, organization_id: uuid.UUID, project_ref_by_id: Mapping[uuid.UUID, str]) -> dict[str, Any] | None:
    """The control as a bundle section, naming projects by bundle reference; `None` when nothing is set. An exemption
    of a project outside the bundle is left out."""
    control = read(db, organization_id)
    if control.is_empty:
        return None
    return {
        "general": {"allowed": control.general.allowed, "inherit": control.general.inherit},
        **_rule_lists(control),
        "exemptions": sorted(
            (
                {
                    "project_ref": project_ref_by_id[e.project_id], "allows": e.allows,
                    "include_children": e.include_children, "inherit": e.inherit, "kinds": sorted(e.kinds),
                    "reason": e.reason,
                }
                for e in control.exemptions if e.project_id in project_ref_by_id
            ),
            key=lambda entry: (entry["project_ref"], entry["allows"]),
        ),
    }


def import_org(
    db: Session, organization_id: uuid.UUID, entry: Any, project_id_by_ref: Mapping[str, uuid.UUID],
    actor_id: uuid.UUID, warnings: BundleImportWarnings,
) -> None:
    """Applies a bundle's control to an organisation that has none; an organisation that already set one keeps it. A
    kind not known here and an exemption of a project that was not imported are reported and left out. A bundle with no
    general rule allows every kind it does not name."""
    if not isinstance(entry, Mapping):
        return
    current = read(db, organization_id)
    if not current.is_empty:
        warnings.add("The organisation already controls what its projects define; its control was kept unchanged.")
        return
    stated = entry.get("general")
    general = KindRule(bool(stated.get("allowed", True)), bool(stated.get("inherit"))) if isinstance(stated, Mapping) else KindRule()
    rules = {str(kind): KindRule() for kind in entry.get("allowed") or [] if str(kind) in _BY_KEY}
    rules |= {
        str(item.get("kind")): KindRule(False, bool(item.get("inherit")))
        for item in entry.get("not_allowed") or [] if isinstance(item, Mapping) and str(item.get("kind")) in _BY_KEY
    }
    exemptions = []
    for item in entry.get("exemptions") or []:
        if not isinstance(item, Mapping):
            continue
        project_id = project_id_by_ref.get(str(item.get("project_ref", "")))
        kinds = frozenset(str(k) for k in item.get("kinds") or [] if str(k) in _BY_KEY)
        if project_id is None or not kinds:
            warnings.add("An exemption from the control of project policy was not imported: its project or kinds are missing.")
            continue
        exemptions.append(ExemptionSpec(
            project_id, bool(item.get("allows")), bool(item.get("include_children")), bool(item.get("inherit")), kinds,
            str(item.get("reason") or "Imported"),
        ))
    try:
        if replace(db, organization_id=organization_id, control=Control(general, rules, tuple(exemptions)), actor_id=actor_id):
            warnings.add("The bundle's control of what projects define now applies in this organisation.")
    except HTTPException as error:
        warnings.add(f"The control of what projects define was not imported: {error.detail}")
