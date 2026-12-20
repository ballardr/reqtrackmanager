"""
Module: services.module_use

Answers who actively uses a module, for the warnings shown before it is switched off and for the project list's module
filter, and describes what keeps a module on in a project.

Responsibilities:
- `projects_using`: the active projects of an organisation in which a module, or one of its parts, is in effect.
- `kept_on_by`: what holds it on in some of those projects (`ModuleDefinition.hold_provider` and the binding
  `ModuleDefinition.module_demands`).
- `required_by`: what asks for it to be on in some of those projects without holding it on (the non-binding demands).
- `organisations_losing`: which organisations a change would switch a module off for, worked out inside a savepoint that
  is rolled back.
- `kept_on_message`: the refusal text for a switch a hold locks.

Design decisions:
- An archived project is not active use.
- The preview runs the change itself rather than restating the rules that decide a module's state, so it cannot disagree
  with them.
- Core names no module: holds and demands are read from the registry.

Dependencies: `modules.registry`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.seams import ModuleDemand, ModuleHold


def projects_using(db: Session, organization_id: uuid.UUID, module_key: str, subcomponent_key: str | None = None) -> list[uuid.UUID]:
    """The organisation's active (not archived) projects in which the module, or the part, is in effect.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        module_key: The module's registry key.
        subcomponent_key: A part of the module, or `None` for the module itself.

    Returns:
        The project ids.
    """
    ids = list(db.scalars(
        select(Project.id).where(Project.organization_id == organization_id, Project.is_archived.is_(False)).order_by(Project.id)
    ))
    with registry.memoize_module_state():
        registry.prefetch_project_module_state(db, ids)
        return [project_id for project_id in ids if in_effect(db, project_id, module_key, subcomponent_key)]


def in_effect(db: Session, project_id: uuid.UUID, module_key: str, subcomponent_key: str | None = None) -> bool:
    """Whether the module, or the part, is in effect in the project."""
    if subcomponent_key is None:
        return registry.is_module_enabled_for_project(db, project_id, module_key)
    return registry.is_module_subcomponent_enabled(db, project_id, module_key, subcomponent_key)


def _organization_demands(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, dict[str, ModuleDemand]]:
    """Every project's merged demands on modules, from each provider's one organisation-wide read."""
    merged: dict[uuid.UUID, dict[str, ModuleDemand]] = {}
    for definition in registry.get_module_registry().values():
        for provider in definition.module_demands:
            for project_id, demands in provider.for_organization(db, organization_id).items():
                into = merged.setdefault(project_id, {})
                for module_key, demand in demands.items():
                    into[module_key] = registry.merged_demand(into.get(module_key), demand, provider.source_label)
    return merged


def _asked_for(demand: ModuleDemand, definition: registry.ModuleDefinition, subcomponent_key: str | None) -> bool:
    """Whether `demand` asks for the module (`subcomponent_key` is `None`) or for that part of it."""
    return subcomponent_key is None or subcomponent_key in registry.with_required_sub_components(definition, demand.sub_components)


def kept_on_by(
    db: Session, organization_id: uuid.UUID, module_key: str, project_ids: Collection[uuid.UUID],
    subcomponent_key: str | None = None,
) -> tuple[list[str], str | None]:
    """The names of everything that keeps the module, or the part, on in any of the projects, in name order, and what
    those names are called (`None` when nothing does)."""
    definition = registry.get_module(module_key)
    if definition is None or not project_ids:
        return [], None
    wanted = set(project_ids)
    names: set[str] = set()
    own_label: str | None = None
    if definition.hold_provider is not None:
        for project_id, hold in definition.hold_provider.for_organization(db, organization_id).items():
            if project_id not in wanted:
                continue
            if subcomponent_key is None or subcomponent_key in registry.with_required_sub_components(definition, hold.sub_components):
                names.update(hold.sources)
                own_label = own_label or hold.source_label
    for project_id, demands in _organization_demands(db, organization_id).items():
        demand = demands.get(module_key)
        if project_id in wanted and demand is not None and demand.binding and _asked_for(demand, definition, subcomponent_key):
            names.update(demand.sources)
            own_label = own_label or demand.source_label
    if not names:
        return [], None
    return sorted(names, key=str.casefold), own_label or kept_on_label(module_key)


def required_by(
    db: Session, organization_id: uuid.UUID, module_key: str, project_ids: Collection[uuid.UUID],
    subcomponent_key: str | None = None,
) -> tuple[list[str], str | None]:
    """The names of everything that asks for the module, or the part, to be on in any of the projects without keeping it
    on (a profile that is not Enforced, a project's own requirement, a required check of the module), in name order, and
    what those names are called (`None` when nothing does).

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        module_key: The module's registry key.
        project_ids: The projects to look at.
        subcomponent_key: A part of the module, or `None` for the module itself.
    """
    definition = registry.get_module(module_key)
    if definition is None or not project_ids:
        return [], None
    wanted = set(project_ids)
    names: set[str] = set()
    label: str | None = None
    for project_id, demands in _organization_demands(db, organization_id).items():
        demand = demands.get(module_key)
        if project_id in wanted and demand is not None and not demand.binding and _asked_for(demand, definition, subcomponent_key):
            names.update(demand.sources)
            label = label or demand.source_label
    return sorted(names, key=str.casefold), label


def project_required_by(
    db: Session, project_id: uuid.UUID, module_key: str, subcomponent_key: str | None = None,
) -> tuple[list[str], str | None]:
    """What asks for the module, or the part, to be on in one project without keeping it on, and what those names are
    called (`None` when nothing does). A module or part that something keeps on lists nothing: the hold decides.

    Args:
        db: Active session (read only).
        project_id: The project.
        module_key: The module's registry key.
        subcomponent_key: A part of the module, or `None` for the module itself.
    """
    definition = registry.get_module(module_key)
    demand = registry.project_module_demands(db, project_id).get(module_key)
    if definition is None or demand is None or demand.binding or not _asked_for(demand, definition, subcomponent_key):
        return [], None
    return sorted(demand.sources, key=str.casefold), demand.source_label


def kept_on_label(module_key: str, hold: ModuleHold | None = None) -> str | None:
    """What one source of a hold on the module is called, or `None` for a module that holds nothing.

    Args:
        module_key: The holding module.
        hold: A particular hold, which may name its sources differently from the module's usual ones.
    """
    if hold is not None and hold.source_label is not None:
        return hold.source_label
    definition = registry.get_module(module_key)
    return None if definition is None or definition.hold_provider is None else definition.hold_provider.source_label


def kept_on_message(what: str, module_key: str, sources: Sequence[str], label: str | None = None) -> str:
    """The reason a switch that a hold locks cannot be turned off.

    Args:
        what: The module's or part's display name.
        module_key: The holding module.
        sources: What holds it, by name.
        label: What the sources are called, when not the module's usual name for them.
    """
    label = label or kept_on_label(module_key) or "requirement"
    plural = label if len(sources) == 1 else f"{label}s"
    return f"{what} is kept on for this project by the {plural} {', '.join(sources)} and cannot be switched off here."


def organisations_losing(
    db: Session, organization_ids: Sequence[uuid.UUID], module_keys: Sequence[str], change: Callable[[], None],
) -> list[tuple[uuid.UUID, str]]:
    """The `(organisation, module)` pairs that have the module now and would not after a change.

    Args:
        db: Active session.
        organization_ids: The organisations the change could reach.
        module_keys: The modules it could reach.
        change: Makes the change without committing. It runs inside a savepoint that is always rolled back.

    Returns:
        The pairs, in the order of the arguments.

    Raises:
        HTTPException: Whatever `change` raises for an invalid change.
    """
    db.flush()
    with registry.memoize_module_state():
        have = [(o, m) for o in organization_ids for m in module_keys if registry.is_module_enabled(db, o, m)]
    savepoint = db.begin_nested()
    try:
        change()
        db.flush()
        return [(o, m) for o, m in have if not registry.is_module_enabled(db, o, m)]
    finally:
        savepoint.rollback()
