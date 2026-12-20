"""
Module: modules.traceability.configuration_policy

The configuration requirements of governance: the modules (or parts of modules) a project must have on and the project
configuration checks it must pass, set by a governance profile or by a project. Registered as the
`GovernanceSeam.CONFIGURATION_REQUIREMENTS` resolver, a profile contributor, a project bundle entry and the module's
demand on other modules (`ModuleDefinition.module_demands`).

Responsibilities:
- Replace a profile's or a project's rows (`set_profile_rows`, `set_project_rows`), validating the modules, parts, checks
  and levels and recording one audit event each (keys and levels, never record content).
- Answer the core seam for a project (`resolve_project_policy`): one requirement per kind, key and part with the strictest
  level of its sources.
- Describe a profile's rows and a project's effective policy with where each row came from (`profile_rows`,
  `project_policy`) and what a row may name (`options`), for the screens.
- Say which modules the sources ask to be on (`project_demands`, `organization_demands`): kept on for an Enforced profile,
  reported for every other source.
- Count, export and import a profile's rows (`count_rows`, `export_rows`, `import_rows`) and a project's own rows.

Design decisions:
- Only an Enforced profile keeps a module on. A Default or opted-in profile, a project's own rows and the module of a
  required check report that the module is not enabled when it is off, and a requirement at the `required` level then
  refuses a stage or manual baseline, so a project cannot lock a module on for itself.
- A policy only tightens: the rows of every applicable profile and of the project's policy are all kept and the strictest
  level of each requirement applies. A project's own rows replace its nearest ancestor's as a whole (the effective-set
  rule Action Types use); which profiles apply is `profile_resolution`'s decision.
- A row names a module or check by its registry key, so a module needs no edit here for a check of its own.
- Import writes a project's rows without per-row audit events: the import itself is the recorded act.

Dependencies: `profile_resolution`, `services.project_definitions`, `services.project_hierarchy`, `modules.registry`,
`models`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.seams import (
    CONFIGURATION_LEVELS,
    ConfigurationRequirement,
    ConfigurationRequirementPolicy,
    ModuleDemand,
    ModuleDemandProvider,
    configuration_level,
)
from app.modules.traceability._shared import CONFIGURATION_DEFINITION_KIND, removal_actor_id
from app.modules.traceability.enums import ProfileOutcome
from app.modules.traceability.models import GovernanceConfigurationRequirement, GovernanceProfile
from app.modules.traceability.profile_resolution import (
    ancestors_by_project,
    applicable_profiles,
    blocked_owners_by_project,
    display_name,
    outcome_for,
    project_names,
    rows_for_all_profiles,
)
from app.services import project_definitions
from app.services.audit import change_detail, log_event
from app.services.configuration_requirements import level_rank
from app.services.project_hierarchy import get_project_chain_ids

PROFILE_AUDIT_ENTITY_TYPE = "governance_profile"
PROJECT_AUDIT_ENTITY_TYPE = "governance_configuration_requirement"
KIND_CONFIGURATION = "configuration_requirements"
PROJECT_ROWS_KEY = "governance_configuration_requirements"
#: The most rows one owner holds.
MAX_ROWS = 100
#: What a project's own rows are called where sources are named.
PROJECT_SOURCE = "Project configuration requirements"
PARENT_PROJECT_SOURCE = "Parent project configuration requirements"
#: What the sources of a demand that only reports are called; an Enforced profile's holds are named by `hold.PROVIDER`.
SOURCE_LABEL = "governance policy"
HOLD_SOURCE_LABEL = "Enforced governance profile"


@dataclass(frozen=True)
class SourcedRequirement:
    """A row of the effective policy with where it came from.

    Attributes:
        requirement: The row.
        source: The name of a profile, `"project"` or `"parent_project"`.
        enforced: Whether the row belongs to an Enforced profile (a module row then keeps the module on).
    """

    requirement: ConfigurationRequirement
    source: str
    enforced: bool = False


@dataclass(frozen=True)
class ProjectConfigurationPolicy:
    """A project's configuration requirements.

    Attributes:
        own: The project's own rows, `None` when it has none (it follows the nearest ancestor's).
        inherited_from: Name of the ancestor project whose rows apply, `None` otherwise.
        effective: Every row that applies, with its source.
    """

    own: list[ConfigurationRequirement] | None
    inherited_from: str | None
    effective: list[SourcedRequirement]


def _requirement(row: GovernanceConfigurationRequirement) -> ConfigurationRequirement:
    return ConfigurationRequirement(
        kind="check" if row.kind == "check" else "module", key=row.key, level=configuration_level(row.level) or "required",
        sub_component=row.sub_component,
    )


def _order_key(row: ConfigurationRequirement) -> tuple[str, str, str]:
    return (row.kind, row.key, row.sub_component or "")


def _values(rows: Sequence[ConfigurationRequirement] | None) -> list[dict[str, Any]] | None:
    """Rows as the audit trail records them (keys and levels only)."""
    if rows is None:
        return None
    return [
        {"kind": r.kind, "key": r.key, "sub_component": r.sub_component, "level": r.level}
        for r in sorted(rows, key=_order_key)
    ]


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _offered(db: Session, organization_id: uuid.UUID, module_key: str, sub_component: str | None) -> bool:
    """Whether the organisation has the module (and the part) entitled and on, so a requirement on it can be met."""
    if not registry.is_module_enabled(db, organization_id, module_key):
        return False
    return sub_component is None or registry.is_org_module_subcomponent_enabled(db, organization_id, module_key, sub_component)


def _validated(db: Session, rows: Sequence[ConfigurationRequirement], *, organization_id: uuid.UUID) -> list[ConfigurationRequirement]:
    """`rows` after checking the kinds, keys, parts and levels and that no row repeats.

    Raises:
        HTTPException: 404 for a module, part or check the organisation does not have; 422 for an unknown level, a part on
            a check row, a repeated row or too many rows.
    """
    if len(rows) > MAX_ROWS:
        raise _unprocessable(f"A policy has at most {MAX_ROWS} rows.")
    checks = registry.get_configuration_checks()
    seen: set[tuple[str, str, str]] = set()
    for row in rows:
        if row.level not in CONFIGURATION_LEVELS:
            raise _unprocessable("A requirement's level is informational, warning or required.")
        if row.kind == "module":
            definition = registry.get_module(row.key)
            if definition is None or not _offered(db, organization_id, row.key, None):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That module is not available to this organisation.")
            if row.sub_component is not None and not any(s.key == row.sub_component for s in definition.sub_components):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That part of the module does not exist.")
            if row.sub_component is not None and not _offered(db, organization_id, row.key, row.sub_component):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That part of the module is not available to this organisation.")
        else:
            entry = checks.get(row.key)
            if entry is None or not _offered(db, organization_id, entry[0], entry[1].sub_component):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That check is not available to this organisation.")
            if row.sub_component is not None:
                raise _unprocessable("A check names no part of a module.")
        key = _order_key(row)
        if key in seen:
            raise _unprocessable("A module, part or check appears once.")
        seen.add(key)
    return list(rows)


def _replace(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, rows: Sequence[ConfigurationRequirement] | None,
) -> None:
    """Makes the owner's rows exactly `rows` (`None` removes them all; flushed, not audited)."""
    column = GovernanceConfigurationRequirement.profile_id if profile_id is not None else GovernanceConfigurationRequirement.project_id
    db.execute(delete(GovernanceConfigurationRequirement).where(column == (profile_id if profile_id is not None else project_id)))
    db.flush()
    for row in sorted(rows or (), key=_order_key):
        db.add(GovernanceConfigurationRequirement(
            profile_id=profile_id, project_id=project_id, kind=row.kind, key=row.key, sub_component=row.sub_component,
            level=row.level,
        ))
    db.flush()


def _stored(db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None) -> list[ConfigurationRequirement] | None:
    """The owner's stored rows, `None` when it has none."""
    column = GovernanceConfigurationRequirement.profile_id if profile_id is not None else GovernanceConfigurationRequirement.project_id
    rows = list(db.scalars(
        select(GovernanceConfigurationRequirement).where(column == (profile_id if profile_id is not None else project_id))
        .order_by(
            GovernanceConfigurationRequirement.kind, GovernanceConfigurationRequirement.key,
            GovernanceConfigurationRequirement.sub_component, GovernanceConfigurationRequirement.id,
        )
    ))
    return [_requirement(row) for row in rows] if rows else None


def set_profile_rows(
    db: Session, *, profile: GovernanceProfile, rows: Sequence[ConfigurationRequirement], actor_id: uuid.UUID,
) -> None:
    """Replaces the rows a profile gives.

    Args:
        db: Active session (not committed).
        profile: The profile.
        rows: The rows; none removes the profile's policy.
        actor_id: The acting user.

    Raises:
        HTTPException: as `_validated`.
    """
    valid = _validated(db, rows, organization_id=profile.organization_id)
    before = _stored(db, profile_id=profile.id, project_id=None)
    _replace(db, profile_id=profile.id, project_id=None, rows=valid)
    log_event(
        db, entity_type=PROFILE_AUDIT_ENTITY_TYPE, entity_id=profile.id, action="configuration_requirements_updated",
        actor_id=actor_id, organization_id=profile.organization_id,
        detail=change_detail({"rows": _values(before)}, {"rows": _values(valid or None)}, name=profile.name),
    )


def set_project_rows(
    db: Session, *, project: Project, rows: Sequence[ConfigurationRequirement] | None, actor_id: uuid.UUID,
) -> None:
    """Replaces the rows a project gives.

    Args:
        db: Active session (not committed).
        project: The project.
        rows: The rows; `None` or an empty list removes them so the project follows its nearest ancestor's.
        actor_id: The acting user.

    Raises:
        HTTPException: 409 for a project that may not define its own policy of the kind; otherwise as `_validated`.
    """
    if rows:
        project_definitions.require_may_define(db, project, CONFIGURATION_DEFINITION_KIND)
    valid = _validated(db, rows or (), organization_id=project.organization_id)
    before = _stored(db, profile_id=None, project_id=project.id)
    _replace(db, profile_id=None, project_id=project.id, rows=valid)
    log_event(
        db, entity_type=PROJECT_AUDIT_ENTITY_TYPE, entity_id=project.id, action="updated", actor_id=actor_id,
        organization_id=project.organization_id, project_id=project.id,
        detail=change_detail({"rows": _values(before)}, {"rows": _values(valid or None)}),
    )


# --- reading -------------------------------------------------------------------------------------


def profile_rows(db: Session, profile: GovernanceProfile) -> list[ConfigurationRequirement]:
    """The rows a profile gives, ordered by kind, key and part."""
    return _stored(db, profile_id=profile.id, project_id=None) or []


def _rows_of_owners(
    db: Session, profile_ids: Sequence[uuid.UUID], project_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, list[ConfigurationRequirement]]:
    """The stored rows of the given profiles and projects in one read, by owner id."""
    if not profile_ids and not project_ids:
        return {}
    model = GovernanceConfigurationRequirement
    rows = db.scalars(
        select(model).where(or_(model.profile_id.in_(profile_ids), model.project_id.in_(project_ids)))
        .order_by(model.kind, model.key, model.sub_component, model.id)
    )
    by_owner: dict[uuid.UUID, list[ConfigurationRequirement]] = defaultdict(list)
    for row in rows:
        owner = row.profile_id if row.profile_id is not None else row.project_id
        if owner is not None:
            by_owner[owner].append(_requirement(row))
    return by_owner


def _merge(
    db: Session, project_id: uuid.UUID, chain: Sequence[uuid.UUID],
) -> tuple[list[SourcedRequirement], list[ConfigurationRequirement] | None, uuid.UUID | None]:
    """The rows that apply to the project with their sources, the project's own rows, and the ancestor whose rows apply.
    `chain` is the project's chain, nearest first, starting with the project itself."""
    applied = applicable_profiles(db, project_id)
    effective_projects = project_definitions.effective_chain(db, project_id, CONFIGURATION_DEFINITION_KIND)
    by_owner = _rows_of_owners(db, [a.profile_id for a in applied], list(chain))
    sourced: list[SourcedRequirement] = []
    for profile in applied:
        sourced.extend(
            SourcedRequirement(row, profile.name, profile.outcome is ProfileOutcome.ENFORCED)
            for row in by_owner.get(profile.profile_id, ())
        )
    own = by_owner.get(project_id)
    ancestor: uuid.UUID | None = None
    for owner in effective_projects:
        if owner in by_owner:
            if owner != project_id:
                ancestor = owner
            sourced.extend(SourcedRequirement(row, "project" if owner == project_id else "parent_project") for row in by_owner[owner])
            break
    return sourced, own, ancestor


def combined_requirements(sourced: Sequence[SourcedRequirement]) -> tuple[ConfigurationRequirement, ...]:
    """One requirement per kind, key and part: the strictest level of its sources, listing them in the order met, with the
    project's own rows named `PROJECT_SOURCE` or `PARENT_PROJECT_SOURCE`."""
    names = {"project": PROJECT_SOURCE, "parent_project": PARENT_PROJECT_SOURCE}
    merged: dict[tuple[str, str, str], ConfigurationRequirement] = {}
    for item in sourced:
        row = item.requirement
        key = _order_key(row)
        source = names.get(item.source, item.source)
        existing = merged.get(key)
        if existing is None:
            merged[key] = ConfigurationRequirement(row.kind, row.key, row.level, row.sub_component, (source,))
        else:
            level = row.level if level_rank(row.level) > level_rank(existing.level) else existing.level
            merged[key] = ConfigurationRequirement(
                row.kind, row.key, level, row.sub_component, tuple(dict.fromkeys((*existing.sources, source))),
            )
    return tuple(merged[key] for key in sorted(merged))


def resolve_project_policy(db: Session, project_id: uuid.UUID) -> ConfigurationRequirementPolicy | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.CONFIGURATION_REQUIREMENTS`: every requirement that applies.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The requirements of the profiles that apply and of the project's own policy (else the nearest ancestor's), one per
        kind, key and part; `None` when there are none.
    """
    sourced, _, _ = _merge(db, project_id, get_project_chain_ids(db, project_id))
    if not sourced:
        return None
    return ConfigurationRequirementPolicy(requirements=combined_requirements(sourced))


def project_policy(db: Session, project: Project) -> ProjectConfigurationPolicy:
    """A project's configuration requirements for the screen: its own rows, the ancestor it follows and every row in effect."""
    chain = get_project_chain_ids(db, project.id)
    sourced, own, ancestor = _merge(db, project.id, chain)
    name = db.scalar(select(Project.name).where(Project.id == ancestor)) if ancestor is not None else None
    return ProjectConfigurationPolicy(own=own, inherited_from=name, effective=sourced)


@dataclass(frozen=True)
class CheckOption:
    """A configuration check a row may name.

    Attributes:
        key: The namespaced check key.
        name: The check's display name.
        description: What it looks at and when it passes.
        module_name: The module that provides it.
    """

    key: str
    name: str
    description: str
    module_name: str


@dataclass(frozen=True)
class ModuleOption:
    """A module a row may name, with its parts.

    Attributes:
        key: The module's registry key.
        name: Its display name.
        parts: `(key, name)` of each part the organisation has on.
    """

    key: str
    name: str
    parts: tuple[tuple[str, str], ...]


def options(db: Session, organization_id: uuid.UUID) -> tuple[list[ModuleOption], list[CheckOption]]:
    """What a row may name: the modules the organisation has (ordered by name, each with its parts) and the checks of those
    modules (ordered by name). A module the organisation has no entitlement for or has off is not offered."""
    modules: list[ModuleOption] = []
    offered: set[str] = set()
    for key, definition in registry.get_module_registry().items():
        if not _offered(db, organization_id, key, None):
            continue
        offered.add(key)
        parts = tuple(
            (sub.key, sub.name) for sub in definition.sub_components
            if not sub.organization_only and _offered(db, organization_id, key, sub.key)
        )
        modules.append(ModuleOption(key, definition.name, parts))
    modules.sort(key=lambda m: m.name.casefold())
    checks = [
        CheckOption(key, check.name, check.description, registry.get_module_registry()[module_key].name)
        for key, (module_key, check) in registry.get_configuration_checks().items()
        if module_key in offered and (check.sub_component is None or _offered(db, organization_id, module_key, check.sub_component))
    ]
    checks.sort(key=lambda c: c.name.casefold())
    return modules, checks


# --- demands on other modules ---------------------------------------------------------------------


def _demands_from(sourced: Sequence[SourcedRequirement], source_names: Mapping[str, str]) -> dict[str, ModuleDemand]:
    """The modules a project's sources ask for: a module row asks for the module (and part), a check row asks for the
    module that provides it. Only an Enforced profile's module row is binding; a module with a binding source names only
    the binding sources, since they decide."""
    checks = registry.get_configuration_checks()
    asked: dict[str, list[tuple[str, frozenset[str], bool]]] = defaultdict(list)
    for item in sourced:
        row = item.requirement
        name = source_names.get(item.source, item.source)
        if row.kind == "module":
            asked[row.key].append((name, frozenset({row.sub_component} if row.sub_component else ()), item.enforced))
        else:
            entry = checks.get(row.key)
            if entry is not None:
                asked[entry[0]].append((name, frozenset({entry[1].sub_component} if entry[1].sub_component else ()), False))
    found: dict[str, ModuleDemand] = {}
    for module_key, items in asked.items():
        binding = any(enforced for _, _, enforced in items)
        chosen = [(name, parts) for name, parts, enforced in items if enforced or not binding]
        found[module_key] = ModuleDemand(
            tuple(dict.fromkeys(name for name, _ in chosen)), frozenset().union(*(parts for _, parts in chosen)), binding,
            HOLD_SOURCE_LABEL if binding else SOURCE_LABEL,
        )
    return found


_SOURCE_NAMES = {"project": PROJECT_SOURCE, "parent_project": PARENT_PROJECT_SOURCE}


def _organization_has_requirements(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether any profile of the organisation holds a requirement, or any project of it holds its own. Read once for the
    organisation so a project with the module off pays nothing when none does."""
    model = GovernanceConfigurationRequirement
    return db.scalar(
        select(model.id).outerjoin(GovernanceProfile, GovernanceProfile.id == model.profile_id)
        .outerjoin(Project, Project.id == model.project_id)
        .where(or_(GovernanceProfile.organization_id == organization_id, Project.organization_id == organization_id)).limit(1)
    ) is not None


def project_demands(db: Session, project_id: uuid.UUID) -> dict[str, ModuleDemand]:
    """`ModuleDemandProvider.for_project`: the modules the project's requirement sources ask for.

    Args:
        db: Active session (read only; the question never asks whether a module is enabled).
        project_id: The project.
    """
    from app.services.rbac import _project_organization_id

    organization_id = _project_organization_id(db, project_id)
    if organization_id is None or not _organization_has_requirements(db, organization_id):
        return {}
    sourced, _, _ = _merge(db, project_id, get_project_chain_ids(db, project_id))
    return _demands_from(sourced, _SOURCE_NAMES)


def organization_demands(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, dict[str, ModuleDemand]]:
    """`ModuleDemandProvider.for_organization`: every project's demands, from one read of the profiles, the rows and the
    project tree. A project's own rows are the nearest of its chain that has any; whether the organisation lets the project
    define them is not asked, so a refused project's rows are named here and are not applied by the policy."""
    if not _organization_has_requirements(db, organization_id):
        return {}
    rows = rows_for_all_profiles(db, organization_id)
    projects, ancestors = ancestors_by_project(db, organization_id)
    blocked = blocked_owners_by_project(db, organization_id)
    owner_names = project_names(db, {p.project_id for p in rows.profiles if p.project_id is not None})
    by_owner = _rows_of_owners(db, [p.id for p in rows.profiles], list(projects))
    result: dict[uuid.UUID, dict[str, ModuleDemand]] = {}
    for project_id in projects:
        sourced: list[SourcedRequirement] = []
        for profile in rows.profiles:
            outcome = outcome_for(rows, profile, project_id, ancestors[project_id], blocked.get(project_id, ()))
            if outcome.applies:
                name = display_name(profile, owner_names)
                sourced.extend(
                    SourcedRequirement(row, name, outcome is ProfileOutcome.ENFORCED) for row in by_owner.get(profile.id, ())
                )
        owner: uuid.UUID | None = project_id
        walked: set[uuid.UUID] = set()
        while owner is not None and owner in projects and owner not in walked:
            walked.add(owner)
            if owner in by_owner:
                label = "project" if owner == project_id else "parent_project"
                sourced.extend(SourcedRequirement(row, label) for row in by_owner[owner])
                break
            owner = projects[owner].parent_project_id
        demands = _demands_from(sourced, _SOURCE_NAMES)
        if demands:
            result[project_id] = demands
    return result


DEMANDS = ModuleDemandProvider(source_label=SOURCE_LABEL, for_project=project_demands, for_organization=organization_demands)


# --- the profile contributor ---------------------------------------------------------------------


def count_rows(db: Session, profile_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """`ProfileContributor.count_rows`: per profile, the rows it gives."""
    return {
        profile_id: count
        for profile_id, count in db.execute(
            select(GovernanceConfigurationRequirement.profile_id, func.count())
            .where(GovernanceConfigurationRequirement.profile_id.in_(profile_ids))
            .group_by(GovernanceConfigurationRequirement.profile_id)
        ).tuples()
        if profile_id is not None
    }


def _export(rows: Sequence[ConfigurationRequirement]) -> list[dict[str, Any]]:
    """The rows as bundle entries ordered by kind, key and part."""
    return [
        {"kind": KIND_CONFIGURATION, "requirement": row.kind, "key": row.key, "sub_component": row.sub_component, "level": row.level}
        for row in sorted(rows, key=_order_key)
    ]


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one `configuration_requirements` entry per row of the profile."""
    profile = db.get(GovernanceProfile, profile_id)
    return [] if profile is None else _export(profile_rows(db, profile))


def _import_rows(
    db: Session, entries: Sequence[Mapping[str, Any]], organization_id: uuid.UUID, warn: Callable[[str], None],
) -> list[ConfigurationRequirement]:
    """Bundle entries as rows. A module, part or check the organisation does not have, an unknown level and a repeated
    row are reported through `warn` and left out."""
    checks = registry.get_configuration_checks()
    rows: list[ConfigurationRequirement] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in entries:
        kind: Literal["module", "check"] = "check" if entry.get("requirement") == "check" else "module"
        key = str(entry.get("key") or "")
        part = entry.get("sub_component")
        part = str(part) if part else None
        stated = str(entry.get("level") or "required")
        level = configuration_level(stated)
        if level is None:
            warn(f"A configuration requirement for {key} was not imported: {stated} is not a level.")
            continue
        if kind == "module":
            definition = registry.get_module(key)
            available = (
                definition is not None and _offered(db, organization_id, key, None)
                and (part is None or (any(s.key == part for s in definition.sub_components) and _offered(db, organization_id, key, part)))
            )
        else:
            check = checks.get(key)
            part = None
            available = check is not None and _offered(db, organization_id, check[0], check[1].sub_component)
        if not available:
            warn(f"A configuration requirement for {key} was not imported: the organisation does not have it.")
            continue
        row = ConfigurationRequirement(kind, key, level, part)
        if _order_key(row) in seen:
            warn("A repeated configuration requirement was not imported.")
            continue
        seen.add(_order_key(row))
        rows.append(row)
    return rows


def import_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.import_rows`: writes the bundle's entries into the profile, keeping the rows it already has for
    other modules, parts and checks."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    entries = [e for e in rows if e.get("kind") == KIND_CONFIGURATION]
    if len(entries) != len(rows):
        warn("A configuration requirement entry of an unknown kind was not imported.")
    incoming = _import_rows(db, entries, profile.organization_id, warn)
    given = {_order_key(r) for r in incoming}
    kept = [r for r in profile_rows(db, profile) if _order_key(r) not in given]
    _replace(db, profile_id=profile_id, project_id=None, rows=[*kept, *incoming])


def export_project_rows(db: Session, project: Project) -> list[dict[str, Any]]:
    """The project's own rows as bundle entries."""
    return _export(_stored(db, profile_id=None, project_id=project.id) or [])


def import_project_rows(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Writes the bundle's entries as the project's own rows."""
    if rows:
        _replace(db, profile_id=None, project_id=project.id, rows=_import_rows(db, rows, project.organization_id, warn))


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a row is identified by its kind, key and part."""
    return f"{row.get('requirement') or 'module'}|{row.get('key')}|{row.get('sub_component') or '*'}"


def export_project(db: Session, project: Project) -> list[dict[str, Any]]:
    """`ProfileContributor.export_project`: the project's own rows in the profile row shape."""
    return export_project_rows(db, project)


def _remaining(own: Sequence[ConfigurationRequirement], rows: Sequence[dict[str, Any]]) -> list[ConfigurationRequirement]:
    """`own` without the rows `rows` name."""
    gone = {row_key(r) for r in rows}
    return [
        r for r in own
        if row_key({"requirement": r.kind, "key": r.key, "sub_component": r.sub_component}) not in gone
    ]


def remove_rows(db: Session, profile_id: uuid.UUID, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_rows`: removes the profile's rows named by `rows` through `set_profile_rows`, so the
    removal is audited as on the screen."""
    profile = db.get(GovernanceProfile, profile_id)
    if profile is None:
        return
    try:
        set_profile_rows(db, profile=profile, rows=_remaining(profile_rows(db, profile), rows), actor_id=removal_actor_id())
    except HTTPException as error:
        warn(f"The configuration requirements were not changed: {error.detail}")


def remove_project(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """`ProfileContributor.remove_project`: removes the project's own rows named by `rows` through `set_project_rows`."""
    own = _stored(db, profile_id=None, project_id=project.id) or []
    try:
        set_project_rows(db, project=project, rows=_remaining(own, rows) or None, actor_id=removal_actor_id())
    except HTTPException as error:
        warn(f"The configuration requirements were not changed: {error.detail}")
