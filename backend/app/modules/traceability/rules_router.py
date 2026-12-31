"""
Module: modules.traceability.rules_router

API of traceability rules, in two route groups the module's organisation and project routers include: `org_routes` (a
governance profile's rules) and `project_routes` (a project's rules in effect, its own rules, hiding and restoring a
profile's rule, the editor's options, a rule's evaluation counts, records' traceability status and the derived hierarchy).

Design decisions:
- Every route needs the `traceability_rules` part to be in effect. Changing a profile's rules needs `manage_org_traceability`
  and a project's own rules `manage_project_traceability`, with no server-administrator bypass: the rules are the customer's
  process. Reading a project's rules is open to every member, because a person asking why a record is flagged needs the rule.
- A profile of another organisation is a 404, and so is a rule that is not the project's own where only its own may change.
- Hiding and restoring a profile's rule is a project decision (`manage_project_traceability`); an Enforced profile's rule is
  refused (409).
- An evaluation returns counts only and needs the `view` permission on the rule's source type, so a number never reveals
  records the caller cannot open.
- Links into parent and child projects are counted when `cross_project_traceability` is in effect, as the viewer's access
  and the organisation's counting choice allow (`cross_project.view_for`); the response names the choice that applied.
- Status and evaluation take `?project_scope=` (`services.project_scope`): another project is included only if the caller
  can open it, the rules part is in effect there and they may read the record type there, and each project is judged by
  its own rules.
- A rule or record covered by an approved exception is counted and shown as `excepted`, never as met; the exception is
  named only to a caller who may read exceptions.
- A record's status needs the `view` permission on its type and the record to be one the project holds; the list of a
  type's statuses gives each record's id and counts, never another record's code or title. Neither changes anything.
- A Blocking rule is returned with where it is enforced, or the reason it is not, so no screen reads it as blocking when
  nothing blocks.

Dependencies: `modules.traceability.rules` (service), `services.rbac` (gates).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules import registry
from app.modules.seams import RuleConditionChoice
from app.modules.traceability import (
    cross_project,
    exception_cover,
    rule_evaluation,
    rule_fields,
    rule_references,
    rule_tree,
    rules,
    status_list,
)
from app.modules.traceability import status as traceability_status
from app.modules.traceability._shared import (
    EXCEPTION_ARTEFACT_TYPE,
    MANAGE_ORG_TRACEABILITY,
    MANAGE_PROJECT_TRACEABILITY,
    RULE_DEFINITION_KIND,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
)
from app.modules.traceability.enums import EnforcementPoint, RecordTraceabilityStatus, RuleLevel, TraceabilityState
from app.modules.traceability.models import GovernanceProfile, GovernanceTraceabilityRule
from app.modules.traceability.profile_access import announce, profile_manager, require_may_write
from app.modules.traceability.rule_schemas import (
    BlockingRecordOut,
    EffectiveRuleOut,
    HierarchyEdgeOut,
    HierarchyNodeOut,
    HierarchyOut,
    LeafStatusOut,
    ProjectRulesOut,
    RecordStatusOut,
    RecordStatusSummaryOut,
    RuleChoiceOut,
    RuleCreate,
    RuleEvaluationOut,
    RuleExceptionOut,
    RuleFieldOptionOut,
    RuleLeafCountOut,
    RuleLinkTypeOptionOut,
    RuleOptionsOut,
    RuleOut,
    RuleProjectCountsOut,
    RuleReferenceChoiceOut,
    RuleRestoreSet,
    RuleStatusOut,
    RuleTargetConditionOptionOut,
    RuleTypeOptionOut,
    RuleUpdate,
    TypeStatusOut,
)
from app.services import configuration_enforcement, project_definitions, record_summaries
from app.services.lookups import project_or_404
from app.services.permissions import encode_permission
from app.services.project_scope import ProjectScope
from app.services.rbac import (
    get_effective_permissions,
    permission_satisfied,
    require_org_module_enabled,
    require_org_subcomponent_enabled,
    require_permission,
    require_project_module_enabled,
    require_project_subcomponent_enabled,
)
from app.services.refusal_detail import RecordNamer

org_routes = APIRouter()
project_routes = APIRouter()

_org_guards = [
    Depends(require_org_module_enabled(TRACEABILITY_MODULE_KEY)),
    Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES)),
]
_org_manage = profile_manager(MANAGE_ORG_TRACEABILITY, MANAGE_PROJECT_TRACEABILITY)
_project_view = require_project_module_enabled(TRACEABILITY_MODULE_KEY)
_project_part = require_project_subcomponent_enabled(TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES)
_project_manage = require_permission(MANAGE_PROJECT_TRACEABILITY)


def _changes(payload: RuleUpdate) -> dict[str, Any]:
    """The fields a rule update names, as plain values and documents.

    Raises:
        HTTPException: 422 for a field that cannot be removed.
    """
    changes: dict[str, Any] = {}
    for key in payload.model_fields_set:
        value = getattr(payload, key)
        if key == "applies_when":
            changes[key] = None if value is None else value.document()
        elif key in ("source_subtype", "enforce_at", "refuse_move_states"):
            changes[key] = value
        elif value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"The rule's {key.replace('_', ' ')} cannot be removed.")
        else:
            changes[key] = value.document() if key == "requires" else value.value if key == "level" else value
    return changes


def _reference_names(db: Session, rows: Sequence[GovernanceTraceabilityRule]) -> rule_references.Names:
    """The current names of everything the rules' target conditions name, read once for all of them."""
    return rule_references.names_of(db, rule_references.stored_references(r.requires for r in rows))


def _rule_out(rule: GovernanceTraceabilityRule, problems: list[str], names: rule_references.Names) -> dict[str, Any]:
    return {
        "id": rule.id, "name": rule.name, "description": rule.description, "source_type": rule.source_type,
        "source_type_label": registry.get_artefact_type_label(rule.source_type), "source_subtype": rule.source_subtype,
        "level": RuleLevel(rule.level), "enabled": rule.enabled, "sort_order": rule.sort_order,
        "applies_when": rule.applies_when, "requires": rule_references.with_labels(rule.requires, names), "problems": problems,
        "enforce_at": None if rule.enforce_at is None else [EnforcementPoint(p) for p in rule.enforce_at],
        "refuse_link": rule.refuse_link, "refuse_move": rule.refuse_move, "refuse_move_states": rule.refuse_move_states,
        "created_at": rule.created_at, "updated_at": rule.updated_at,
    }


def _plain_outs(db: Session, rows: list[GovernanceTraceabilityRule], organization_id: UUID, project: Project | None) -> list[RuleOut]:
    problems = rules.problems_for_rules(db, rows, organization_id, project)
    names = _reference_names(db, rows)
    return [RuleOut(**_rule_out(r, problems.get(r.id, []), names)) for r in rows]


def _project_rules_out(db: Session, project: Project, user: User) -> ProjectRulesOut:
    """The project's rules in effect with their sources and the caller's rights."""
    can_manage = permission_satisfied(get_effective_permissions(db, user.id, project_id=project.id), MANAGE_PROJECT_TRACEABILITY)
    entries = rules.effective_rules(db, project)
    problems = rules.problems_for_rules(db, [e.rule for e in entries if e.source != "profile"], project.organization_id, project)
    from_profiles = [e.rule for e in entries if e.source == "profile"]
    if from_profiles:
        problems.update(rules.problems_for_rules(db, from_profiles, project.organization_id, None))
    context = traceability_status.enforcement_for(db, project)
    if not context.cross_project_on:
        for e in entries:
            if rules.needs_cross_project(e.rule):
                problems.setdefault(e.rule.id, []).append(rule_evaluation.CROSS_PROJECT_OFF_PROBLEM)
    names = _reference_names(db, [e.rule for e in entries])
    outs = []
    for e in entries:
        enforcement = context.for_rule(e) or traceability_status.Enforcement()
        outs.append(EffectiveRuleOut(
            **_rule_out(e.rule, problems.get(e.rule.id, []), names), source=e.source, source_name=e.source_name,
            enforced=e.enforced, hidden=e.hidden, can_edit=can_manage and e.source == "project",
            can_hide=can_manage and e.source == "profile" and not e.enforced,
            enforced_at=list(enforcement.points), not_enforced_reason=enforcement.reason, refuses_moves=enforcement.moves,
        ))
    if not project_definitions.may_define(db, project.id, RULE_DEFINITION_KIND):
        kept = rules.own_rules(db, project.id)
        kept_problems = rules.problems_for_rules(db, kept, project.organization_id, project)
        kept_names = _reference_names(db, kept)
        outs.extend(
            EffectiveRuleOut(
                **_rule_out(r, kept_problems.get(r.id, []), kept_names), source="project", source_name=None, enforced=False,
                hidden=False, can_edit=False, can_hide=False, enforced_at=[], not_enforced_reason=None, in_effect=False,
            )
            for r in kept
        )
    return ProjectRulesOut(can_manage=can_manage, rules=outs)


# --- editor options --------------------------------------------------------------------------------


def _choices(offered: Sequence[str | RuleConditionChoice]) -> list[RuleChoiceOut]:
    """A property's offered values as value and label (a plain string is both)."""
    return [
        RuleChoiceOut(value=c.value, label=c.label) if isinstance(c, RuleConditionChoice) else RuleChoiceOut(value=c, label=c)
        for c in offered
    ]


def _move_choices(artefact_type: str) -> list[RuleChoiceOut]:
    """The statuses a record of a type moves forward into, with their labels."""
    labels = {c.value: c.label for c in rule_fields.lifecycle_states(artefact_type)}
    return [RuleChoiceOut(value=s, label=labels.get(s, s)) for s in rules.forward_states(artefact_type)]


def move_labels(artefact_type: str, states: Sequence[str] | None) -> list[str] | None:
    """The labels of the statuses a rule checks on entry, or `None` for every forward change of status."""
    return None if states is None else [c.label for c in _move_choices(artefact_type) if c.value in states]


def _target_condition_options(db: Session, organization_id: UUID, project_id: UUID | None) -> list[RuleTargetConditionOptionOut]:
    """The registered conditions on a linked record, each with the records this owner's rule may name."""
    options = []
    for key, condition in registry.get_rule_target_conditions().items():
        source = condition.references
        options.append(RuleTargetConditionOptionOut(
            key=key, label=condition.label, help=condition.help, phrase=condition.phrase,
            artefact_types=list(condition.artefact_types), reference_types=list(rule_references.reference_types(condition)),
            choices=None if source is None else [
                RuleReferenceChoiceOut(type=source.artefact_type, id=r.id, label=r.name)
                for r in source.offered(db, organization_id, project_id) if not r.ended
            ],
        ))
    return options


def options_for(db: Session, organization_id: UUID, project: Project | None) -> RuleOptionsOut:
    """What the editor may offer a rule of this owner."""
    registered = registry.get_linkable_artefact_types()
    project_id = None if project is None else project.id

    with registry.memoize_module_state():
        available = {
            t: registry.artefact_type_enabled_for_org(db, t, organization_id) if project is None
            else registry.artefact_type_enabled_for_project(db, t, project.id)
            for t in registered
        }
    types = [
        RuleTypeOptionOut(
            artefact_type=t, label=registry.get_artefact_type_label(t),
            subtypes=rule_fields.subtype_options(db, organization_id, t, project_id),
            can_be_source=record_summaries.has_summaries(t), available=available[t], move_states=_move_choices(t),
        )
        for t in sorted(registered, key=lambda t: registry.get_artefact_type_label(t).casefold())
    ]
    fields = []
    for key, (_module, f) in sorted(registry.get_rule_condition_fields().items()):
        operators = rule_tree.NUMBER_OPERATORS if f.value_kind == "number" else rule_tree.TEXT_OPERATORS
        choices: list[RuleChoiceOut] | None = None
        by_type: dict[str, list[RuleChoiceOut]] = {}
        if f.options is not None and key != rule_fields.SUBTYPE:
            if f.options_per_type:
                for t in sorted(registered):
                    offered = _choices(f.options(db, project_id, t))
                    if offered:
                        by_type[t] = offered
            elif project_id is not None:
                choices = _choices(f.options(db, project_id, ""))
        fields.append(RuleFieldOptionOut(
            key=key, label=f.label, value_kind=f.value_kind, operators=list(operators), artefact_types=list(f.artefact_types),
            options=choices, options_by_type=by_type,
        ))
    link_type_ids = rules.link_type_ids_for(db, organization_id, project)
    link_types = (
        db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.id.in_(link_type_ids))
            .order_by(RequirementLinkTypeDefinition.sort_order, RequirementLinkTypeDefinition.forward_name)
        ).all()
        if link_type_ids else []
    )
    return RuleOptionsOut(
        organization_id=organization_id, project_id=project_id, types=types, fields=fields,
        target_conditions=_target_condition_options(db, organization_id, project_id),
        link_types=[RuleLinkTypeOptionOut(id=t.id, forward_name=t.forward_name, reverse_name=t.reverse_name) for t in link_types],
        levels=list(RuleLevel),
        max_depth=rule_tree.MAX_DEPTH, max_nodes=rule_tree.MAX_NODES,
    )


# --- organisation: a profile's rules ---------------------------------------------------------------


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _profile_or_404(db: Session, organization_id: UUID, profile_id: UUID) -> GovernanceProfile:
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None or profile.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found.")
    return profile


def _profile_rule_or_404(db: Session, profile: GovernanceProfile, rule_id: UUID) -> GovernanceTraceabilityRule:
    rule = rules.get_profile_rule(db, profile.id, rule_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    return rule


@org_routes.get("/rules/options", response_model=RuleOptionsOut, dependencies=_org_guards)
def get_org_rule_options(organization_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db)) -> RuleOptionsOut:
    """What the editor may offer a profile's rule: record types, condition fields, the organisation-wide link types and levels."""
    return options_for(db, _org_or_404(db, organization_id).id, None)


@org_routes.get("/profiles/{profile_id}/rules", response_model=list[RuleOut], dependencies=_org_guards)
def list_profile_rules(
    organization_id: UUID, profile_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> list[RuleOut]:
    """A profile's traceability rules in display order."""
    profile = _profile_or_404(db, organization_id, profile_id)
    return _plain_outs(db, rules.profile_rules(db, profile.id), organization_id, None)


@org_routes.post("/profiles/{profile_id}/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED, dependencies=_org_guards)
def create_profile_rule(
    organization_id: UUID, profile_id: UUID, payload: RuleCreate, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> RuleOut:
    """Creates a rule owned by a profile."""
    profile = _profile_or_404(db, organization_id, profile_id)
    require_may_write(db, profile, RULE_DEFINITION_KIND)
    rule = rules.create_rule(
        db, profile=profile, actor_id=current_user.id, name=payload.name, description=payload.description,
        source_type=payload.source_type, source_subtype=payload.source_subtype, level=payload.level.value, enabled=payload.enabled,
        applies_when=None if payload.applies_when is None else payload.applies_when.document(), requires=payload.requires.document(),
        enforce_at=payload.enforce_at, refuse_link=payload.refuse_link, refuse_move=payload.refuse_move,
        refuse_move_states=payload.refuse_move_states,
    )
    announce(db, profile, current_user, "has a new traceability rule")
    configuration_enforcement.sync_organization(db, organization_id, actor=current_user)
    db.commit()
    return _plain_outs(db, [rule], organization_id, None)[0]


@org_routes.get("/profiles/{profile_id}/rules/{rule_id}", response_model=RuleOut, dependencies=_org_guards)
def get_profile_rule(
    organization_id: UUID, profile_id: UUID, rule_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> RuleOut:
    """One of a profile's rules."""
    rule = _profile_rule_or_404(db, _profile_or_404(db, organization_id, profile_id), rule_id)
    return _plain_outs(db, [rule], organization_id, None)[0]


@org_routes.patch("/profiles/{profile_id}/rules/{rule_id}", response_model=RuleOut, dependencies=_org_guards)
def update_profile_rule(
    organization_id: UUID, profile_id: UUID, rule_id: UUID, payload: RuleUpdate,
    current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> RuleOut:
    """Changes a profile's rule."""
    profile = _profile_or_404(db, organization_id, profile_id)
    rule = _profile_rule_or_404(db, profile, rule_id)
    require_may_write(db, profile, RULE_DEFINITION_KIND)
    rules.update_rule(db, rule=rule, actor_id=current_user.id, changes=_changes(payload))
    announce(db, profile, current_user, "has a changed traceability rule")
    configuration_enforcement.sync_organization(db, organization_id, actor=current_user)
    db.commit()
    return _plain_outs(db, [rule], organization_id, None)[0]


@org_routes.delete("/profiles/{profile_id}/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_org_guards)
def delete_profile_rule(
    organization_id: UUID, profile_id: UUID, rule_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> None:
    """Deletes a profile's rule; every project that hid it shows nothing for it."""
    profile = _profile_or_404(db, organization_id, profile_id)
    rule = _profile_rule_or_404(db, profile, rule_id)
    rules.delete_rule(db, rule=rule, actor_id=current_user.id)
    announce(db, profile, current_user, "no longer has a traceability rule")
    configuration_enforcement.sync_organization(db, organization_id, actor=current_user)
    db.commit()


# --- project: rules in effect and its own ----------------------------------------------------------


def _own_rule_or_404(db: Session, project: Project, rule_id: UUID) -> GovernanceTraceabilityRule:
    rule = rules.get_own_rule(db, project.id, rule_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    return rule


@project_routes.get("/rules", response_model=ProjectRulesOut, dependencies=[Depends(_project_part)])
def get_project_rules(project_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db)) -> ProjectRulesOut:
    """The traceability rules in effect for the project, with where each comes from."""
    return _project_rules_out(db, project_or_404(db, project_id), current_user)


@project_routes.get("/rules/options", response_model=RuleOptionsOut, dependencies=[Depends(_project_part)])
def get_project_rule_options(project_id: UUID, current_user: User = Depends(_project_manage), db: Session = Depends(get_db)) -> RuleOptionsOut:
    """What the editor may offer a rule of the project: record types with the project's sub-types, condition fields, the usable
    link types and levels."""
    project = project_or_404(db, project_id)
    return options_for(db, project.organization_id, project)


@project_routes.get("/rules/hierarchy", response_model=HierarchyOut, dependencies=[Depends(_project_part)])
def get_project_rule_hierarchy(project_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db)) -> HierarchyOut:
    """The requirement hierarchy the project's active rules describe: each kind of record linked to, and the required links between them."""
    project = project_or_404(db, project_id)
    found = rules.hierarchy(db, project)

    def node(n: rules.HierarchyNode) -> HierarchyNodeOut:
        return HierarchyNodeOut(
            artefact_type=n.artefact_type, label=registry.get_artefact_type_label(n.artefact_type), subtype=n.subtype, rank=n.rank,
        )

    return HierarchyOut(
        nodes=[node(n) for n in found.nodes], roots=[node(n) for n in found.roots],
        edges=[
            HierarchyEdgeOut(
                child=node(e.child), parent=node(e.parent), rule_id=e.rule_id, rule_name=e.rule_name, level=RuleLevel(e.level),
                minimum=e.minimum, optional=e.optional, rank_conflict=e.rank_conflict, projects=list(e.projects),
            )
            for e in found.edges
        ],
    )


@project_routes.post("/rules/restore", response_model=ProjectRulesOut, dependencies=[Depends(_project_part)])
def restore_project_rules(
    project_id: UUID, payload: RuleRestoreSet, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> ProjectRulesOut:
    """Shows hidden profile rules in the project again (every hidden rule when none is named)."""
    project = project_or_404(db, project_id)
    rules.restore_rules(db, project=project, rule_ids=None if payload.rule_ids is None else set(payload.rule_ids), actor_id=current_user.id)
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _project_rules_out(db, project, current_user)


@project_routes.post("/rules/preview", response_model=RuleProjectCountsOut, dependencies=[Depends(_project_part)])
def preview_project_rule(
    project_id: UUID, payload: RuleCreate, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> RuleProjectCountsOut:
    """What a rule would find in the project if it were created now, without storing it.

    The rule is validated and counted as `POST /rules` would create it (switched on) inside a savepoint that is always rolled
    back, so the answer cannot differ from the saved rule's evaluation and nothing is written. Counts only, as for a saved rule.

    Raises:
        HTTPException: 409 where the organisation does not allow the project its own rules, a duplicate name or the rule limit;
            422 for a rule that is not valid; 403 when the caller may not read records of the rule's source type.
    """
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, RULE_DEFINITION_KIND)
    held = get_effective_permissions(db, current_user.id, project_id=project.id)
    if payload.source_type in registry.get_all_registered_artefact_types() and not permission_satisfied(
        held, encode_permission(payload.source_type, "view"),
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may not read records of this type.")
    savepoint = db.begin_nested()
    try:
        rule = rules.create_rule(
            db, project=project, actor_id=current_user.id, name=payload.name, description=payload.description,
            source_type=payload.source_type, source_subtype=payload.source_subtype, level=payload.level.value, enabled=True,
            applies_when=None if payload.applies_when is None else payload.applies_when.document(),
            requires=payload.requires.document(), enforce_at=payload.enforce_at, refuse_link=payload.refuse_link,
            refuse_move=payload.refuse_move, refuse_move_states=payload.refuse_move_states, audited=False,
        )
        entry = rules.EffectiveRule(rule=rule, source="project", source_name=None, enforced=False, hidden=False)
        return _rule_counts(db, project, entry, current_user)
    finally:
        savepoint.rollback()


@project_routes.post("/rules", response_model=EffectiveRuleOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(_project_part)])
def create_project_rule(
    project_id: UUID, payload: RuleCreate, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> EffectiveRuleOut:
    """Creates a rule the project owns. Once the project has any rule of its own it no longer follows its ancestor's.
    409 where the organisation does not allow the project its own rules."""
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, RULE_DEFINITION_KIND)
    rule = rules.create_rule(
        db, project=project, actor_id=current_user.id, name=payload.name, description=payload.description,
        source_type=payload.source_type, source_subtype=payload.source_subtype, level=payload.level.value, enabled=payload.enabled,
        applies_when=None if payload.applies_when is None else payload.applies_when.document(), requires=payload.requires.document(),
        enforce_at=payload.enforce_at, refuse_link=payload.refuse_link, refuse_move=payload.refuse_move,
        refuse_move_states=payload.refuse_move_states,
    )
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _one(db, project, current_user, rule.id)


def _one(db: Session, project: Project, user: User, rule_id: UUID) -> EffectiveRuleOut:
    found = next((r for r in _project_rules_out(db, project, user).rules if r.id == rule_id), None)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    return found


@project_routes.get("/rules/{rule_id}", response_model=EffectiveRuleOut, dependencies=[Depends(_project_part)])
def get_project_rule(
    project_id: UUID, rule_id: UUID, current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> EffectiveRuleOut:
    """One rule in effect for the project."""
    return _one(db, project_or_404(db, project_id), current_user, rule_id)


@project_routes.patch("/rules/{rule_id}", response_model=EffectiveRuleOut, dependencies=[Depends(_project_part)])
def update_project_rule(
    project_id: UUID, rule_id: UUID, payload: RuleUpdate, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> EffectiveRuleOut:
    """Changes a rule the project owns. 409 where the organisation does not allow the project its own rules."""
    project = project_or_404(db, project_id)
    project_definitions.require_may_define(db, project, RULE_DEFINITION_KIND)
    rule = _own_rule_or_404(db, project, rule_id)
    rules.update_rule(db, rule=rule, actor_id=current_user.id, changes=_changes(payload))
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _one(db, project, current_user, rule_id)


@project_routes.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_project_part)])
def delete_project_rule(
    project_id: UUID, rule_id: UUID, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> None:
    """Deletes a rule the project owns."""
    project = project_or_404(db, project_id)
    rules.delete_rule(db, rule=_own_rule_or_404(db, project, rule_id), actor_id=current_user.id)
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()


@project_routes.post("/rules/{rule_id}/hide", response_model=EffectiveRuleOut, dependencies=[Depends(_project_part)])
def hide_project_rule(
    project_id: UUID, rule_id: UUID, current_user: User = Depends(_project_manage), db: Session = Depends(get_db),
) -> EffectiveRuleOut:
    """Hides a rule a Default or Opt-in profile gives the project (a rule of an Enforced profile cannot be hidden)."""
    project = project_or_404(db, project_id)
    rules.hide_rule(db, project=project, rule_id=rule_id, actor_id=current_user.id)
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _one(db, project, current_user, rule_id)


def _rule_counts(db: Session, project: Project, entry: rules.EffectiveRule, user: User) -> RuleProjectCountsOut:
    """What one rule finds in one project, counted as the caller may see it."""
    result = rules.evaluate(db, project, entry.rule, view=cross_project.view_for(db, project, user.id))
    leaves: dict[str, dict[TraceabilityState, int]] = {}
    labels: dict[str, str] = {}
    for record in result.in_scope:
        for leaf in record.leaves:
            counts = leaves.setdefault(leaf.path, dict.fromkeys(TraceabilityState, 0))
            counts[leaf.state] += 1
            labels[leaf.path] = leaf.label
    covers = exception_cover.covers_for(
        db, project.id, entry.rule.source_type, [r.record_id for r in result.in_scope], {entry.rule.id: entry},
    )
    states = [
        TraceabilityState.EXCEPTED
        if r.state != TraceabilityState.MET and (r.record_id, entry.rule.id) in covers else r.state
        for r in result.in_scope
    ]
    return RuleProjectCountsOut(
        project_id=project.id, source_total=result.source_total, in_scope=len(result.in_scope),
        satisfied=states.count(TraceabilityState.MET), inherited=states.count(TraceabilityState.INHERITED),
        excepted=states.count(TraceabilityState.EXCEPTED), unsatisfied=states.count(TraceabilityState.UNMET),
        leaves=[
            RuleLeafCountOut(
                path=path, label=labels[path], met=c[TraceabilityState.MET], inherited=c[TraceabilityState.INHERITED],
                unmet=c[TraceabilityState.UNMET],
            )
            for path, c in sorted(leaves.items())
        ],
        problems=list(result.problems), links_left_out=result.links_left_out,
    )


def _summed_leaves(rows: list[RuleProjectCountsOut]) -> list[RuleLeafCountOut]:
    """The per-requirement counts of every project added up, in tree order."""
    totals: dict[str, RuleLeafCountOut] = {}
    for leaf in (leaf for row in rows for leaf in row.leaves):
        held = totals.get(leaf.path)
        totals[leaf.path] = leaf.model_copy() if held is None else RuleLeafCountOut(
            path=leaf.path, label=held.label, met=held.met + leaf.met, inherited=held.inherited + leaf.inherited,
            unmet=held.unmet + leaf.unmet,
        )
    return [totals[path] for path in sorted(totals)]


@project_routes.get("/rules/{rule_id}/evaluation", response_model=RuleEvaluationOut, dependencies=[Depends(_project_part)])
def get_project_rule_evaluation(
    project_id: UUID, rule_id: UUID, project_scope: ProjectScope = Depends(),
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> RuleEvaluationOut:
    """What a rule finds in the project: how many records it applies to, how many meet it and, per requirement, how many are
    met. `project_scope` adds the parent or child projects that hold the rule too, each counted separately and in the totals.

    Raises:
        HTTPException: 404 for a rule not in effect; 403 when the caller may not read records of the rule's source type.
    """
    project = project_or_404(db, project_id)
    entry = rules.get_rule_in_project(db, project, rule_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    held = get_effective_permissions(db, current_user.id, project_id=project.id)
    registered = entry.rule.source_type in registry.get_all_registered_artefact_types()
    if registered and not permission_satisfied(held, encode_permission(entry.rule.source_type, "view")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may not read records of this type.")

    def rows_for(pid: UUID) -> list[RuleProjectCountsOut]:
        """The counts of one project of the scope; a project that does not hold the rule has none."""
        if pid == project.id:
            return [_rule_counts(db, project, entry, current_user)]
        other = project_or_404(db, pid)
        theirs = rules.get_rule_in_project(db, other, rule_id)
        if theirs is None or not theirs.active:
            return []
        return [_rule_counts(db, other, theirs, current_user)]

    rows = project_scope.collect(
        db, project, current_user.id, entry.rule.source_type, rows_for,
        gate=(TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES), id_of=lambda row: row.project_id,
    )
    return RuleEvaluationOut(
        source_total=sum(r.source_total for r in rows), in_scope=sum(r.in_scope for r in rows),
        satisfied=sum(r.satisfied for r in rows), inherited=sum(r.inherited for r in rows),
        excepted=sum(r.excepted for r in rows), unsatisfied=sum(r.unsatisfied for r in rows),
        leaves=_summed_leaves(rows), problems=sorted({p for r in rows for p in r.problems}),
        links_left_out=any(r.links_left_out for r in rows),
        cross_project_counting=cross_project.screen_counting(db, project), projects=rows,
    )


# --- project: records' traceability status ---------------------------------------------------------


def _require_type_view(db: Session, user: User, project: Project, artefact_type: str) -> None:
    """Raises 404 for a type that is not registered and 403 when the caller may not read its records."""
    if artefact_type not in registry.get_all_registered_artefact_types() or not record_summaries.has_summaries(artefact_type):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record type not found.")
    held = get_effective_permissions(db, user.id, project_id=project.id)
    if not permission_satisfied(held, encode_permission(artefact_type, "view")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You may not read records of this type.")


@project_routes.get("/status/{artefact_type}", response_model=TypeStatusOut, dependencies=[Depends(_project_part)])
def get_type_traceability_status(
    project_id: UUID, artefact_type: str, record_id: list[UUID] | None = Query(None, max_length=500),
    status_filter: RecordTraceabilityStatus | None = Query(None, alias="status", description="Only records with this status."),
    sort: status_list.StatusSort = Query("code", description="The order of the records."),
    order: Literal["asc", "desc"] = Query("asc", description="Ascending or descending."),
    limit: int | None = Query(None, ge=1, le=500, description="Return at most this many records; omitted, all of them."),
    offset: int = Query(0, ge=0, description="Records to skip."),
    project_scope: ProjectScope = Depends(), current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> TypeStatusOut:
    """The traceability status of the project's records of one type, or of the records named by `record_id`.
    `project_scope` adds the records of parent or child projects, each judged by its own project's rules and labelled
    with that project.

    A page (`limit`) ordered by code or title judges only its own records; a status filter or any other order judges
    every record first, which takes in proportion to how many there are.

    Raises:
        HTTPException: 404 for a type that is not registered; 403 when the caller may not read records of it.
    """
    project = project_or_404(db, project_id)
    _require_type_view(db, current_user, project, artefact_type)
    page = status_list.status_page(
        db, project, current_user.id, artefact_type, project_scope, record_ids=record_id, status=status_filter,
        sort=sort, descending=order == "desc", limit=limit, offset=offset,
    )
    records = []
    for entry in page.entries:
        assert entry.found is not None  # a page holds evaluated records only
        records.append(RecordStatusSummaryOut(
            record_id=entry.record_id, code=entry.code, title=entry.title, status=entry.found.status,
            highest_level=entry.found.highest_level, applicable=len(entry.found.rules),
            unmet=entry.count(TraceabilityState.UNMET), inherited=entry.count(TraceabilityState.INHERITED),
            excepted=entry.count(TraceabilityState.EXCEPTED), from_project_id=entry.from_project_id,
            from_project_name=entry.from_project_name, from_project_code=entry.from_project_code,
        ))
    return TypeStatusOut(
        artefact_type=artefact_type, records=records, total=page.total, unevaluated_rules=page.unevaluated,
        cross_project_counting=cross_project.screen_counting(db, project), links_left_out=page.links_left_out,
    )


def _leaf_status(leaf: rule_evaluation.LeafResult, namer: RecordNamer) -> LeafStatusOut:
    """One requirement's result, with the linked records in the way that the caller may open."""
    named, hidden = namer.blockers(leaf.blocking)
    return LeafStatusOut(
        path=leaf.path, label=leaf.label, count=leaf.count, confirmed=leaf.confirmed, minimum=leaf.minimum,
        maximum=leaf.maximum, state=leaf.state, set_aside=leaf.set_aside, blocking=[BlockingRecordOut(**n) for n in named],
        hidden_blocking=hidden,
    )


@project_routes.get("/status/{artefact_type}/{record_id}", response_model=RecordStatusOut, dependencies=[Depends(_project_part)])
def get_record_traceability_status(
    project_id: UUID, artefact_type: str, record_id: UUID,
    current_user: User = Depends(_project_view), db: Session = Depends(get_db),
) -> RecordStatusOut:
    """Every rule that applies to one record, whether it meets each requirement, and where Blocking rules are enforced.

    Raises:
        HTTPException: 404 for a type or record the project does not hold (an archived record has no status); 403 when
            the caller may not read records of the type.
    """
    project = project_or_404(db, project_id)
    _require_type_view(db, current_user, project, artefact_type)
    found = traceability_status.record_statuses(db, project, artefact_type, [record_id], viewer_id=current_user.id)
    record = found.records.get(record_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found.")
    context = traceability_status.enforcement_for(db, project)
    held = get_effective_permissions(db, current_user.id, project_id=project.id)
    names_exceptions = permission_satisfied(held, encode_permission(EXCEPTION_ARTEFACT_TYPE, "view"))
    namer = RecordNamer(db, project, [(b.artefact_type, b.artefact_id) for rule in record.rules for leaf in rule.leaves for b in leaf.blocking])
    outs = []
    for rule in record.rules:
        enforcement = context.for_rule(rule.entry) or traceability_status.Enforcement()
        outs.append(RuleStatusOut(
            rule_id=rule.entry.rule.id, name=rule.entry.rule.name, level=rule.level, source=rule.entry.source,
            source_name=rule.entry.source_name, state=rule.state, enforced_at=list(enforcement.points),
            not_enforced_reason=enforcement.reason,
            refuses_links=rule.level == RuleLevel.REQUIRED and rule.entry.rule.refuse_link, refuses_moves=enforcement.moves,
            refuse_move_states=move_labels(artefact_type, rule.entry.rule.refuse_move_states) if enforcement.moves else None,
            excepted_by=None if rule.exception is None or not names_exceptions else RuleExceptionOut(
                id=rule.exception.exception_id, unique_code=rule.exception.unique_code, title=rule.exception.title,
                expires_on=rule.exception.expires_on, rule_changed=rule.exception.rule_changed,
            ),
            leaves=[_leaf_status(leaf, namer) for leaf in rule.leaves],
        ))
    return RecordStatusOut(
        record_id=record_id, status=record.status, highest_level=record.highest_level, rules=outs,
        unevaluated_rules=list(found.unevaluated), cross_project_counting=cross_project.screen_counting(db, project),
        links_left_out=found.links_left_out,
    )
