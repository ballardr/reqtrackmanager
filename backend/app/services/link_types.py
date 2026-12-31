"""
Module: services.link_types

The rules that decide which links may be created: link types (an organisation-managed vocabulary) and the two
optional restrictions around them.

Responsibilities:
- Create an organisation's link types from registered seeds (core defaults and
  `ModuleDefinition.link_type_seeds`), lazily and only when absent (`ensure_org_link_type`, `ensure_org_seeds`).
- Validate a link at creation (`validate_link_allowed`): the type's own source/target restriction and each
  end's artefact-type rule (the closed list of link types that type may use). Either side can veto and the
  message names the rule.
- Work out the link types usable from an artefact (`list_usable_link_types`) and read and write artefact-type
  rules (`get_artefact_rules`, `set_artefact_rule`, `clear_artefact_rule`).

Design decisions:
- Any two registered artefact types can be linked by default; a restriction only narrows. Checks run at
  creation only, so editing a restriction never deletes or invalidates existing links.
- Restrictions are plain strings checked against the registry-merged artefact types on write and tolerated on
  read, so uninstalling a module never breaks a stored restriction.
- A seed is used only when the organisation has no type with that forward name, so admin edits are kept.
- Functions here work on the organisation-wide scope (`project_id IS NULL`); a project's view (local types,
  hiding, the lock) is resolved in `services.link_type_scope`.

Dependencies: `modules.registry`, `services.link_type_scope`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.models.requirement_link_type import (
    ArtefactTypeLinkRule,
    ArtefactTypeLinkRuleEntry,
    RequirementLinkTypeDefinition,
)
from app.modules.registry import (
    get_all_link_type_seeds,
    get_artefact_type_label,
    get_link_type_seed_owners,
    get_linkable_artefact_types,
    is_module_enabled,
    resolve_retired_type_name,
)
from app.services import reading_terms
from app.services.link_type_scope import (
    LinkRuleError,
    assert_link_type_usable,
    resolve_artefact_rules,
    resolve_effective_link_types,
    usable_type_ids,
)
from app.services.project_hierarchy import get_project_chain_ids


def normalise_artefact_types(
    types: Iterable[str] | None, *, field_name: str, stored: Collection[str] | None = None,
) -> list[str] | None:
    """Validates a restriction list for writing.

    Args:
        types: Artefact types, or `None`/empty for "any".
        field_name: Name used in the error message.
        stored: The restriction the link type holds, whose names are accepted even when no module registers them (a
            seed may reserve a type name), so an edit of something else on the type is not refused.

    Returns:
        The de-duplicated list in the given order, or `None` for any.

    Raises:
        ValueError: If a value is neither a registered artefact type nor in `stored`.
    """
    if not types:
        return None
    valid = get_linkable_artefact_types() | set(stored or ())
    cleaned = list(dict.fromkeys(resolve_retired_type_name(t) for t in types))
    unknown = [t for t in cleaned if t not in valid]
    if unknown:
        raise ValueError(f"{field_name} contains unknown artefact type(s): {', '.join(sorted(unknown))}.")
    return cleaned


def get_org_link_type(db: Session, organization_id: uuid.UUID, forward_name: str) -> RequirementLinkTypeDefinition | None:
    """The organisation-wide link type with this forward name, or `None`
    (a project's local type of the same name is never returned)."""
    return db.scalar(
        select(RequirementLinkTypeDefinition).where(
            RequirementLinkTypeDefinition.organization_id == organization_id,
            RequirementLinkTypeDefinition.project_id.is_(None),
            RequirementLinkTypeDefinition.forward_name == forward_name,
        )
    )


def ensure_org_link_type(
    db: Session, organization_id: uuid.UUID, forward_name: str, reverse_name: str | None = None
) -> RequirementLinkTypeDefinition:
    """The organisation's link type named `forward_name`, created from the
    registered seed (or, for an unregistered name, from `reverse_name`) on first
    use. An existing type is returned untouched.

    Args:
        db: Active session; the new row is flushed, not committed.
        organization_id: The owning organisation.
        forward_name: The forward phrase identifying the type.
        reverse_name: Reverse phrase when no seed declares one; defaults to the
            forward phrase (a symmetric type).

    Returns:
        The existing or newly created link type.
    """
    existing = get_org_link_type(db, organization_id, forward_name)
    if existing is not None:
        return existing
    # One transaction at a time creates an organisation's link types, until it ends: two that insert the same names in
    # different orders deadlock on the unique index.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"link-types:{organization_id}", 0))))
    existing = get_org_link_type(db, organization_id, forward_name)
    if existing is not None:
        return existing
    seed = get_all_link_type_seeds().get(forward_name)
    count = db.scalar(
        select(func.count()).select_from(RequirementLinkTypeDefinition)
        .where(
            RequirementLinkTypeDefinition.organization_id == organization_id,
            RequirementLinkTypeDefinition.project_id.is_(None),
        )
    ) or 0
    link_type = RequirementLinkTypeDefinition(
        organization_id=organization_id, forward_name=forward_name,
        reverse_name=seed.reverse_name if seed is not None else (reverse_name or forward_name),
        sort_order=count,
    )
    if seed is not None:
        link_type.flow = seed.flow
        link_type.allowed_source_types = list(seed.allowed_source_types) if seed.allowed_source_types else None
        link_type.allowed_target_types = list(seed.allowed_target_types) if seed.allowed_target_types else None
        link_type.dedicated_endpoint = seed.dedicated_endpoint
        link_type.nesting_scope = seed.nesting_scope
    try:
        with db.begin_nested():
            db.add(link_type)
            db.flush()
    except IntegrityError:
        # A writer that takes no lock (an administrator's own create) added the same name; use theirs.
        existing = get_org_link_type(db, organization_id, forward_name)
        if existing is None:
            raise
        return existing
    return link_type


def ensure_org_seeds(db: Session, organization_id: uuid.UUID) -> bool:
    """Creates every module-seeded link type the organisation lacks, for the
    modules enabled in it, so the pickers can offer them before first use.

    Types an admin deleted are recreated here, as they already were on first
    use by the module that needs them; restrict a type rather than deleting it
    to keep it out of the pickers.

    Returns:
        Whether a type was created, which the caller commits. A read that created nothing leaves its transaction open: a
        commit expires what the request has loaded, so everything after it is read again.
    """
    enabled: dict[str, bool] = {}
    present = set(db.scalars(
        select(RequirementLinkTypeDefinition.forward_name).where(
            RequirementLinkTypeDefinition.organization_id == organization_id,
            RequirementLinkTypeDefinition.project_id.is_(None),
        )
    ))
    wanted: list[str] = []
    for forward_name, owners in get_link_type_seed_owners().items():
        if forward_name in present:
            continue  # one statement for the whole set, not one per seed
        for key in owners:
            if key not in enabled:
                enabled[key] = is_module_enabled(db, organization_id, key)
        if any(enabled[key] for key in owners):
            wanted.append(forward_name)
    if not wanted:
        if not present:
            db.expire_all()  # as below: a deleted organisation has no link types, and its modules read as disabled
        return False
    # Holds the organisation against deletion until the commit (the lock the inserts' foreign key takes anyway), so a
    # request that outlives its organisation seeds nothing.
    held = db.scalar(
        select(Organization.id).where(Organization.id == organization_id).with_for_update(read=True, key_share=True)
    )
    if held is None:
        db.expire_all()  # what the request loaded is read again, so a deleted project answers 404 and not an empty list
        return False
    for forward_name in wanted:
        ensure_org_link_type(db, organization_id, forward_name)
    return True


def list_org_artefact_types(db: Session, organization_id: uuid.UUID) -> list[str]:
    """The artefact types that exist in the organisation: the core types plus
    those of every module enabled in it, sorted by display label. Types that take no links are left out."""
    from app.models.enums import CORE_ARTEFACT_TYPES
    from app.modules.registry import get_module_registry, get_not_linkable_types

    types = set(CORE_ARTEFACT_TYPES)
    for definition in get_module_registry().values():
        if definition.artefact_types and is_module_enabled(db, organization_id, definition.key):
            types.update(definition.artefact_types)
    return sorted(types - set(get_not_linkable_types()), key=lambda t: get_artefact_type_label(t).lower())


def get_artefact_rules(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None = None
) -> dict[str, set[uuid.UUID]]:
    """`{artefact_type: permitted link type ids}` in force: the organisation's
    rules, or, with `project_id`, the nearest rule per artefact type up the
    project chain (`services.link_type_scope.resolve_artefact_rules`)."""
    return resolve_artefact_rules(db, organization_id, project_id)


def validate_link_allowed(
    db: Session,
    *,
    link_type: RequirementLinkTypeDefinition,
    source_type: str,
    target_type: str,
    rules: dict[str, set[uuid.UUID]] | None = None,
    project_id: uuid.UUID | None = None,
    enforce_offered: bool = False,
    source_project_id: uuid.UUID | None = None,
    target_project_id: uuid.UUID | None = None,
) -> None:
    """Checks a link of `link_type` from `source_type` to `target_type` against
    the link type's own restriction and both ends' artefact-type rules, and,
    when `project_id` is given, that the project may use the type at all.

    For a link between a project and its ancestor/descendant
    (`source_project_id` != `target_project_id`) it also checks the type's nesting
    scope (`services.link_nesting.check_nesting`), that the type is usable in the
    ancestor-side project too, and resolves each end's artefact-type rules in that
    end's own project.

    Args:
        db: Active session.
        link_type: The link type being used.
        source_type: The link's source artefact type.
        target_type: The link's target artefact type.
        rules: Pre-loaded `get_artefact_rules` result, to avoid a query per call
            (applied to both ends).
        project_id: The project the link is created in. Scopes the usability
            check (`services.link_type_scope.assert_link_type_usable`) and the
            rules (project and ancestor rules replace the organisation's).
            `None` checks the organisation-level rules only.
        enforce_offered: Also reject a type the project hides or that a
            same-named type shadows. Left false for fixed-semantic actions.
        source_project_id / target_project_id: The projects the two ends belong
            to, given only for a cross-level link. Omitted means both are
            `project_id`.

    Raises:
        LinkRuleError: If the type is not usable in the project, the projects are
            not in one ancestry line or the type's nesting scope forbids the pair,
            or any of the three rules forbids it; the message says which.
    """
    from app.services.link_nesting import ancestor_side_project_id, check_nesting

    cross_ends = (
        (source_project_id, target_project_id)
        if source_project_id is not None and target_project_id is not None and source_project_id != target_project_id
        else None
    )
    cross = cross_ends is not None
    if cross_ends is not None:
        check_nesting(db, link_type, cross_ends[0], cross_ends[1])
    if project_id is not None:
        project = db.get(Project, project_id)
        if project is None:
            raise LinkRuleError("Project not found.")
        assert_link_type_usable(db, project, link_type, enforce_offered=enforce_offered)
        if cross_ends is not None:
            # The type must also be in scope for the ancestor side (types are inherited
            # downwards), so a descendant's local type can never join a link whose other
            # end is above it.
            higher_id = ancestor_side_project_id(db, cross_ends[0], cross_ends[1])
            higher = db.get(Project, higher_id) if higher_id is not None else None
            if higher is None:
                raise LinkRuleError("Project not found.")
            if higher.id != project.id:
                assert_link_type_usable(db, higher, link_type)
    name = link_type.forward_name
    if link_type.allowed_source_types is not None and source_type not in link_type.allowed_source_types:
        raise LinkRuleError(
            f'"{name}" links cannot start from {reading_terms.a_type_noun(get_artefact_type_label(source_type))} '
            f"(allowed: {_labels(link_type.allowed_source_types)})."
        )
    if link_type.allowed_target_types is not None and target_type not in link_type.allowed_target_types:
        raise LinkRuleError(
            f'"{name}" links cannot point at {reading_terms.a_type_noun(get_artefact_type_label(target_type))} '
            f"(allowed: {_labels(link_type.allowed_target_types)})."
        )
    source_rules = rules if rules is not None else get_artefact_rules(
        db, link_type.organization_id, source_project_id if cross else project_id
    )
    target_rules = rules if rules is not None else (
        get_artefact_rules(db, link_type.organization_id, target_project_id) if cross else source_rules
    )
    ends = [(source_type, source_rules)]
    if target_type != source_type or target_rules is not source_rules:
        ends.append((target_type, target_rules))
    for artefact_type, held in ends:
        permitted = held.get(artefact_type)
        if permitted is not None and link_type.id not in permitted:
            raise LinkRuleError(
                f"{get_artefact_type_label(artefact_type)} links are limited to specific link types, "
                f'and "{name}" is not one of them.'
            )


def _labels(types: Iterable[str]) -> str:
    """Comma-separated display labels of artefact types, for error messages."""
    return ", ".join(get_artefact_type_label(t) for t in types)


@dataclass(frozen=True)
class LinkTypeOption:
    """One way to use a link type from an artefact's page.

    Attributes:
        link_type: The link type.
        outgoing: True when the page's artefact is the link's source (read with
            the forward phrase), false when it is the target (reverse phrase).
        phrase: The phrase to show for this orientation.
        other_types: Artefact types that may sit at the other end, after the link
            type's restriction and both ends' rules.
    """

    link_type: RequirementLinkTypeDefinition
    outgoing: bool
    phrase: str
    other_types: tuple[str, ...]


def list_usable_link_types(
    db: Session,
    project: Project,
    artefact_type: str,
    *,
    candidate_types: Collection[str],
    other_type: str | None = None,
    other_project: Project | None = None,
) -> list[LinkTypeOption]:
    """The link types usable from an artefact of `artefact_type` in `project`,
    with the orientation and the artefact types they can reach.

    Starts from the project's offered link types
    (`services.link_type_scope.resolve_effective_link_types`: organisation-wide
    plus its own and ancestors' local types, minus hidden and shadowed ones), then
    applies each type's restriction and both ends' artefact-type rules (project and
    ancestor rules replace the organisation's). Dedicated types (fixed meaning, own
    action) are never offered. A symmetric type is offered once, from the source
    side, unless only the other orientation can reach some type.

    Args:
        db: Active session.
        project: The project whose link types and rules apply.
        artefact_type: The page's artefact type.
        candidate_types: Artefact types that can exist at the other end (those
            whose module is enabled for the project).
        other_type: Narrow to options that can reach this type.
        other_project: The project of the other end when it is an ancestor or
            descendant of `project`; `None` for the same project. Narrows the
            options to types in scope on the ancestor side whose nesting scope
            permits each orientation, and applies the far end's artefact-type rules
            from this project. `candidate_types` should then be the types enabled
            there. An unrelated project yields no options.

    Returns:
        Options in precedence order (organisation-wide first, then local).
    """
    from app.services.link_nesting import ProjectRelation, nesting_violation, project_relation

    rules = resolve_artefact_rules(db, project.organization_id, project.id)
    cross = other_project is not None and other_project.id != project.id
    relation: ProjectRelation | None = None
    higher_chain: set[uuid.UUID] = set()
    other_rules = rules
    if cross:
        assert other_project is not None
        relation = project_relation(db, project.id, other_project.id)
        if relation is None or other_project.organization_id != project.organization_id:
            return []
        higher = other_project if relation is ProjectRelation.ANCESTOR else project
        higher_chain = set(get_project_chain_ids(db, higher.id))
        other_rules = resolve_artefact_rules(db, project.organization_id, other_project.id)

    def permits(side_rules: dict[str, set[uuid.UUID]], side_type: str, link_type: RequirementLinkTypeDefinition) -> bool:
        """Whether `side_type`'s rule (if any) lets it use `link_type`."""
        permitted = side_rules.get(side_type)
        return permitted is None or link_type.id in permitted

    link_types = resolve_effective_link_types(db, project)
    options: list[LinkTypeOption] = []
    for link_type in link_types:
        if link_type.dedicated_endpoint or not permits(rules, artefact_type, link_type):
            continue
        if cross and link_type.project_id is not None and link_type.project_id not in higher_chain:
            continue  # a descendant's local type is not in scope on the ancestor side
        reach: dict[bool, tuple[str, ...]] = {}
        for outgoing in (True, False):
            near = link_type.allowed_source_types if outgoing else link_type.allowed_target_types
            far = link_type.allowed_target_types if outgoing else link_type.allowed_source_types
            if near is not None and artefact_type not in near:
                continue
            if cross and nesting_violation(
                link_type, source_is_above=(relation is ProjectRelation.DESCENDANT) if outgoing
                else (relation is ProjectRelation.ANCESTOR),
            ) is not None:
                continue
            reach[outgoing] = tuple(
                t for t in sorted(candidate_types) if (far is None or t in far) and permits(other_rules, t, link_type)
            )
        for outgoing, others in reach.items():
            if not others or (other_type is not None and other_type not in others):
                continue
            if (
                not outgoing
                and link_type.forward_name == link_type.reverse_name
                and reach.get(True)
                and set(others) <= set(reach[True])
            ):
                continue
            options.append(
                LinkTypeOption(
                    link_type=link_type, outgoing=outgoing,
                    phrase=link_type.forward_name if outgoing else link_type.reverse_name, other_types=others,
                )
            )
    return options


def set_artefact_rule(
    db: Session,
    organization_id: uuid.UUID,
    artefact_type: str,
    link_type_ids: Collection[uuid.UUID],
    project: Project | None = None,
) -> ArtefactTypeLinkRule:
    """Creates or replaces the rule for `artefact_type` at one scope.

    Args:
        db: Active session; flushed, not committed.
        organization_id: The owning organisation.
        artefact_type: A registered artefact type.
        link_type_ids: The permitted link types; a non-empty set. An organisation
            rule may name organisation-wide types only; a project rule any type
            usable in that project (organisation-wide, or local to it or an ancestor).
        project: The project the rule is for, or `None` for the organisation's.

    Returns:
        The rule.

    Raises:
        ValueError: If the type is unregistered, the list is empty, or an id is not
            a link type that scope can name.
    """
    if artefact_type not in get_linkable_artefact_types():
        raise ValueError(f"Unknown artefact type: {artefact_type}.")
    wanted = set(link_type_ids)
    if not wanted:
        raise ValueError("A rule must allow at least one link type; remove the rule to allow any.")
    if project is None:
        nameable = set(
            db.scalars(
                select(RequirementLinkTypeDefinition.id).where(
                    RequirementLinkTypeDefinition.organization_id == organization_id,
                    RequirementLinkTypeDefinition.project_id.is_(None),
                    RequirementLinkTypeDefinition.id.in_(wanted),
                )
            ).all()
        )
    else:
        nameable = wanted & usable_type_ids(db, project)
    if nameable != wanted:
        raise ValueError(
            "Every link type must be an organisation-wide link type of this organisation."
            if project is None
            else "Every link type must be a link type usable in this project."
        )
    rule = _get_rule(db, organization_id, artefact_type, project)
    if rule is None:
        rule = ArtefactTypeLinkRule(
            organization_id=organization_id, artefact_type=artefact_type,
            project_id=project.id if project is not None else None,
        )
        db.add(rule)
    rule.allowed_link_types = [ArtefactTypeLinkRuleEntry(link_type_id=i) for i in sorted(wanted, key=str)]
    db.flush()
    return rule


def _get_rule(
    db: Session, organization_id: uuid.UUID, artefact_type: str, project: Project | None
) -> ArtefactTypeLinkRule | None:
    """The rule for `artefact_type` held at exactly this scope (no inheritance), or `None`."""
    return db.scalar(
        select(ArtefactTypeLinkRule).where(
            ArtefactTypeLinkRule.organization_id == organization_id,
            ArtefactTypeLinkRule.artefact_type == artefact_type,
            ArtefactTypeLinkRule.project_id.is_(None) if project is None else ArtefactTypeLinkRule.project_id == project.id,
        )
    )


def clear_artefact_rule(
    db: Session, organization_id: uuid.UUID, artefact_type: str, project: Project | None = None
) -> bool:
    """Removes the rule for `artefact_type` held at this scope (the next scope
    up applies again, or any link type is allowed when none does).

    Returns:
        Whether a rule existed.
    """
    rule = _get_rule(db, organization_id, artefact_type, project)
    if rule is None:
        return False
    db.delete(rule)
    db.flush()
    return True
