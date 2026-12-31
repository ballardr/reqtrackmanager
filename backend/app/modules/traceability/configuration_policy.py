"""
Module: modules.traceability.configuration_policy

The configuration requirements of governance: the modules (or parts of modules) a project must have on, the project
configuration checks it must pass, the sub-types of a record type it must offer and the values of project settings it must
hold, set by a governance profile (settings) or by a profile or a project (everything else), and the modules and sub-types
the traceability rules in effect name. Registered as the
`GovernanceSeam.CONFIGURATION_REQUIREMENTS` resolver, a profile contributor, a project bundle entry and the module's
demand on other modules (`ModuleDefinition.module_demands`).

Responsibilities:
- Replace a profile's or a project's rows (`set_profile_rows`, `set_project_rows`), validating the modules, parts, checks
  and levels and recording one audit event each (keys and levels, never record content).
- Answer the core seam for a project (`resolve_project_policy`): one requirement per kind, key and part with the strictest
  level of its sources.
- Describe a profile's rows and a project's effective policy with where each row came from (`profile_rows`,
  `project_policy`) and what a row may name (`options`), for the screens.
- Combine the sources of one requirement so none relaxes another: the strictest level and enforcement, and for a
  setting the value its type's rule gives (`services.configuration_setting_values`).
- Say which modules the sources ask to be on (`project_demands`, `organization_demands`): kept on for an Enforced profile,
  a `lock` row and a Blocking rule, reported for every other source.
- List what the rules of a profile or a project ask for (`profile_rule_demands`, `project_rule_demands`), and say why a
  sub-type a policy locks cannot be renamed, removed or disabled (`type_lock_message`).
- Count, export and import a profile's rows (`count_rows`, `export_rows`, `import_rows`) and a project's own rows.

Design decisions:
- A setting row belongs to a profile only: a project sets its own settings directly, and a row a project could set and
  lift itself would lock nothing. A setting named as check only (`ProjectConfigurationSetting.check_only_reason`) takes no
  `apply` or `lock`, whatever the profile.
- Only an Enforced profile, or a module row set to `lock`, keeps a module on. A Default or opted-in profile, a project's own rows and the module of a
  required check report that the module is not enabled when it is off, and a requirement at the `required` level then
  refuses a stage or manual baseline, so a project cannot lock a module on for itself.
- A policy only tightens: the rows of every applicable profile and of the project's policy are all kept and the strictest
  level of each requirement applies. A project's own rows replace its nearest ancestor's as a whole (the effective-set
  rule Action Types use); which profiles apply is `profile_resolution`'s decision.
- A row names a module or check by its registry key, so a module needs no edit here for a check of its own.
- What a Blocking rule cannot be met without (`rule_needs`) applies as a `lock` row would, named by the rule, so a rule
  never waits on a module that is off or a sub-type nobody added. It is worked out from the rules each time and never
  stored, so it ends with the rule. What a rule only recommends is listed for a person to add and changes nothing.
- A project may lock a module or a sub-type for itself and the projects nested in it: the rule or row that locks it can be
  changed by the same people, so nothing is taken out of the project's hands.
- The stored rows follow the Baseline policies part and the rules' needs the Traceability rules part.
- Import writes a project's rows without per-row audit events: the import itself is the recorded act.

Dependencies: `profile_resolution`, `services.project_definitions`, `services.project_hierarchy`,
`services.configuration_setting_values`, `services.configuration_enforcement`, `services.record_subtypes`, `rules`,
`rule_needs`, `hold`, `modules.registry`, `models`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.registry import lookup_memo
from app.modules.seams import (
    CONFIGURATION_LEVELS,
    ENFORCEMENTS,
    ConfigurationKind,
    ConfigurationRequirement,
    ConfigurationRequirementPolicy,
    ModuleDemand,
    ModuleDemandProvider,
    ModuleHold,
    ProjectConfigurationSetting,
    SettingValueType,
    configuration_level,
    enforcement_of,
)
from app.modules.traceability import hold as module_hold
from app.modules.traceability import rules
from app.modules.traceability._shared import (
    BASELINE_POLICIES,
    CONFIGURATION_DEFINITION_KIND,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_RULES,
    removal_actor_id,
)
from app.modules.traceability.enums import ProfileMode, ProfileOutcome, RuleLevel
from app.modules.traceability.models import (
    GovernanceConfigurationRequirement,
    GovernanceProfile,
    GovernanceTraceabilityRule,
)
from app.modules.traceability.profile_resolution import (
    ancestors_by_project,
    applicable_profiles,
    blocked_owners_by_project,
    display_name,
    outcome_for,
    project_names,
    rows_for_all_profiles,
)
from app.modules.traceability.rule_needs import RuleDemand, demands_of
from app.services import configuration_setting_values as setting_values
from app.services import definition_suppression, project_definitions, record_subtypes
from app.services.audit import change_detail, log_event
from app.services.configuration_enforcement import setting_context
from app.services.configuration_requirements import level_rank, type_home
from app.services.configuration_settings_core import CORE_MODULE_KEY
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids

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
RULE_HOLD_LABEL = "Blocking traceability rule"
#: What binding sources are called when they are of several sorts, or a project's own.
MIXED_HOLD_LABEL = "governance requirement"


@dataclass(frozen=True)
class SourcedRequirement:
    """A row of the effective policy with where it came from.

    Attributes:
        requirement: The row.
        source: The name of a profile, `"project"` or `"parent_project"`; for a rule's need, the rule's name.
        enforced: Whether the row belongs to an Enforced profile (a module row then keeps the module on).
        from_rule: Whether a Blocking traceability rule needs it, rather than a stored row.
    """

    requirement: ConfigurationRequirement
    source: str
    enforced: bool = False
    from_rule: bool = False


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
        kind=_kind_of(row.kind), key=row.key, level=configuration_level(row.level) or "required",
        sub_component=row.sub_component, value=row.value, enforcement=enforcement_of(row.enforcement) or "check",
    )


_KINDS: dict[str, ConfigurationKind] = {"module": "module", "check": "check", "setting": "setting", "type": "type"}


def _kind_of(kind: str) -> ConfigurationKind:
    """A stored kind as one of the four; an unknown one reads as a module."""
    return _KINDS.get(kind, "module")


def requirement_key(row: ConfigurationRequirement) -> tuple[str, str, str]:
    """What identifies a row: its kind, key and part; a sub-type's name is compared without case."""
    part = row.sub_component or ""
    return (row.kind, row.key, part.casefold() if row.kind == "type" else part)


def _values(rows: Sequence[ConfigurationRequirement] | None) -> list[dict[str, Any]] | None:
    """Rows as the audit trail records them (keys and levels only)."""
    if rows is None:
        return None
    return [
        {
            "kind": r.kind, "key": r.key, "sub_component": r.sub_component, "level": r.level, "enforcement": r.enforcement,
            **({"value": r.value} if r.kind == "setting" else {}),
        }
        for r in sorted(rows, key=requirement_key)
    ]


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _offered(db: Session, organization_id: uuid.UUID, module_key: str, sub_component: str | None) -> bool:
    """Whether the organisation has the module (and the part) entitled and on, so a requirement on it can be met."""
    if not registry.is_module_enabled(db, organization_id, module_key):
        return False
    return sub_component is None or registry.is_org_module_subcomponent_enabled(db, organization_id, module_key, sub_component)


def _validated(
    db: Session, rows: Sequence[ConfigurationRequirement], *, organization_id: uuid.UUID, owned_by_profile: bool,
) -> list[ConfigurationRequirement]:
    """`rows` after checking the kinds, keys, parts, levels, enforcements and values and that no row repeats; a setting's
    value is returned in its canonical form.

    Raises:
        HTTPException: 404 for a module, part, check or setting the organisation does not have; 422 for an unknown level or
            enforcement, a part on a check or setting row, a setting row on a project, a value the setting does not accept,
            `apply` or `lock` on a check or a check-only setting, a sub-type of a record type without a list of them, a
            repeated row or too many rows.
    """
    if len(rows) > MAX_ROWS:
        raise _unprocessable(f"A policy has at most {MAX_ROWS} rows.")
    checks = registry.get_configuration_checks()
    available = registry.get_configuration_settings()
    seen: set[tuple[str, str, str]] = set()
    valid: list[ConfigurationRequirement] = []
    for row in rows:
        if row.level not in CONFIGURATION_LEVELS:
            raise _unprocessable("A requirement's level is informational, warning or required.")
        if row.enforcement not in ENFORCEMENTS:
            raise _unprocessable("A requirement is checked, applied or locked.")
        if row.kind == "module":
            definition = registry.get_module(row.key)
            if definition is None or not _offered(db, organization_id, row.key, None):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That module is not available to this organisation.")
            if row.sub_component is not None and not any(s.key == row.sub_component for s in definition.sub_components):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That part of the module does not exist.")
            if row.sub_component is not None and not _offered(db, organization_id, row.key, row.sub_component):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That part of the module is not available to this organisation.")
        elif row.kind == "check":
            entry = checks.get(row.key)
            if entry is None or not _offered(db, organization_id, entry[0], entry[1].sub_component):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "That check is not available to this organisation.")
            if row.sub_component is not None:
                raise _unprocessable("A check names no part of a module.")
            if row.enforcement != "check":
                raise _unprocessable("A check is only reported; it is not applied or locked.")
        elif row.kind == "type":
            row = _validated_type(db, row, organization_id=organization_id)
        else:
            row = _validated_setting(db, row, organization_id=organization_id, owned_by_profile=owned_by_profile, available=available)
        key = requirement_key(row)
        if key in seen:
            raise _unprocessable("A module, part, check, setting or type appears once.")
        seen.add(key)
        valid.append(row)
    return valid


def _type_available(db: Session, organization_id: uuid.UUID, artefact_type: str) -> bool:
    """Whether the record type has a list of sub-types and the organisation has the module it belongs to."""
    home = type_home(artefact_type)
    return record_subtypes.has_list(artefact_type) and (home is None or _offered(db, organization_id, *home))


def _validated_type(db: Session, row: ConfigurationRequirement, *, organization_id: uuid.UUID) -> ConfigurationRequirement:
    """A sub-type row with its name trimmed. The name need not exist yet: `apply` and `lock` add it.

    Raises:
        HTTPException: 404 for a record type without a list of sub-types or of a module the organisation does not have;
            422 for a missing or over-long name.
    """
    if not _type_available(db, organization_id, row.key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That record type has no types this organisation can require.")
    name = " ".join((row.sub_component or "").split())
    if not name or len(name) > record_subtypes.NAME_MAX_LENGTH:
        raise _unprocessable(f"A type name is 1 to {record_subtypes.NAME_MAX_LENGTH} characters.")
    return ConfigurationRequirement(row.kind, row.key, row.level, name, row.sources, None, row.enforcement)


def _validated_setting(
    db: Session, row: ConfigurationRequirement, *, organization_id: uuid.UUID, owned_by_profile: bool,
    available: Mapping[str, tuple[str, ProjectConfigurationSetting]],
) -> ConfigurationRequirement:
    """A setting row with its value in canonical form.

    Raises:
        HTTPException: as `_validated`, for a setting row.
    """
    entry = available.get(row.key)
    if entry is None or (entry[0] != CORE_MODULE_KEY and not _offered(db, organization_id, entry[0], entry[1].sub_component)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That setting is not available to this organisation.")
    setting = entry[1]
    if not owned_by_profile:
        raise _unprocessable("A project sets its own settings directly; only a profile requires a value.")
    if row.sub_component is not None:
        raise _unprocessable("A setting names no part of a module.")
    if row.enforcement != "check" and setting.check_only_reason is not None:
        raise _unprocessable(f"{setting.name} can only be checked: {setting.check_only_reason}")
    order, _ = setting_context(db, organization_id, setting)
    keys = setting.keys(db, organization_id) if setting.keys is not None else ()
    try:
        value = setting_values.normalise(setting, row.value, order, keys)
    except setting_values.InvalidSettingValue as error:
        raise _unprocessable(str(error)) from error
    return ConfigurationRequirement(row.kind, row.key, row.level, None, row.sources, value, row.enforcement)


def _replace(
    db: Session, *, profile_id: uuid.UUID | None, project_id: uuid.UUID | None, rows: Sequence[ConfigurationRequirement] | None,
) -> None:
    """Makes the owner's rows exactly `rows` (`None` removes them all; flushed, not audited)."""
    column = GovernanceConfigurationRequirement.profile_id if profile_id is not None else GovernanceConfigurationRequirement.project_id
    db.execute(delete(GovernanceConfigurationRequirement).where(column == (profile_id if profile_id is not None else project_id)))
    db.flush()
    for row in sorted(rows or (), key=requirement_key):
        db.add(GovernanceConfigurationRequirement(
            profile_id=profile_id, project_id=project_id, kind=row.kind, key=row.key, sub_component=row.sub_component,
            level=row.level, value=row.value if row.kind == "setting" else None, enforcement=row.enforcement,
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
    valid = _validated(db, rows, organization_id=profile.organization_id, owned_by_profile=True)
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
    valid = _validated(db, rows or (), organization_id=project.organization_id, owned_by_profile=False)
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


def _combined_value(db: Session, project_id: uuid.UUID, key: str, found: Sequence[Any]) -> Any:
    """The value the sources of a setting give together (`setting_values.combine`); the first source's when the setting is
    no longer registered or a stored value no longer fits it."""
    from app.services.rbac import _project_organization_id

    entry = registry.get_configuration_settings().get(key)
    organization_id = _project_organization_id(db, project_id)
    if entry is None or organization_id is None:
        return found[0]
    order, _ = setting_context(db, organization_id, entry[1])
    try:
        return setting_values.combine(entry[1], found, order)
    except (TypeError, AttributeError):
        return found[0]


def combined_requirements(
    db: Session, project_id: uuid.UUID, sourced: Sequence[SourcedRequirement],
) -> tuple[ConfigurationRequirement, ...]:
    """One requirement per kind, key and part, so no source relaxes another: the strictest level, the strongest enforcement
    and, for a setting, the value its type's rule gives over the sources (strongest source first). Sources are listed in the
    order met, with the project's own rows named `PROJECT_SOURCE` or `PARENT_PROJECT_SOURCE`."""
    names = {"project": PROJECT_SOURCE, "parent_project": PARENT_PROJECT_SOURCE}
    grouped: dict[tuple[str, str, str], list[tuple[ConfigurationRequirement, str]]] = defaultdict(list)
    for item in sourced:
        name = f"{RULE_HOLD_LABEL}: {item.source}" if item.from_rule else names.get(item.source, item.source)
        grouped[requirement_key(item.requirement)].append((item.requirement, name))
    combined: list[ConfigurationRequirement] = []
    for key in sorted(grouped):
        rows = [row for row, _ in grouped[key]]
        first = rows[0]
        level = max((row.level for row in rows), key=level_rank)
        enforcement = max((row.enforcement for row in rows), key=ENFORCEMENTS.index)
        value = _combined_value(db, project_id, first.key, [row.value for row in rows]) if first.kind == "setting" else None
        combined.append(ConfigurationRequirement(
            first.kind, first.key, level, first.sub_component, tuple(dict.fromkeys(name for _, name in grouped[key])),
            value, enforcement,
        ))
    return tuple(combined)


def resolve_project_policy(db: Session, project_id: uuid.UUID) -> ConfigurationRequirementPolicy | None:
    """`PolicyResolver.resolve_project` for `GovernanceSeam.CONFIGURATION_REQUIREMENTS`: every requirement that applies.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The requirements of the profiles that apply and of the project's own policy (else the nearest ancestor's), while
        the Baseline policies part is on, and what the Blocking rules in effect need, one per kind, key and part; `None`
        when there are none.
    """
    sourced: list[SourcedRequirement] = []
    if registry.is_module_subcomponent_enabled(db, project_id, TRACEABILITY_MODULE_KEY, BASELINE_POLICIES):
        sourced, _, _ = _merge(db, project_id, get_project_chain_ids(db, project_id))
    if registry.is_module_subcomponent_enabled(db, project_id, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES):
        sourced = [*sourced, *_from_rules(_project_rule_demands(db, project_id))]
    if not sourced:
        return None
    return ConfigurationRequirementPolicy(requirements=combined_requirements(db, project_id, sourced))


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


@dataclass(frozen=True)
class SettingOption:
    """A project setting a row may name.

    Attributes:
        key: The namespaced setting key.
        name: The setting's display name.
        description: What it changes.
        module_name: The module that provides it, or `Core`.
        value_type: `choice`, `set` or `mapping`.
        ordered: Whether the stricter choice wins.
        choices: `(value, label)` of each accepted value of a choice or set, weakest first when ordered.
        entries: `(key, label, choices)` of each entry of a mapping; no choices means free text.
        check_only_reason: Why the setting can only be checked, or `None` when it can be applied and locked.
    """

    key: str
    name: str
    description: str
    module_name: str
    value_type: SettingValueType
    ordered: bool
    choices: tuple[tuple[str, str], ...]
    entries: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...]
    check_only_reason: str | None


@dataclass(frozen=True)
class TypeOption:
    """A record type whose sub-types a row may name.

    Attributes:
        key: The record type.
        name: Its display name.
        names: The sub-types the organisation or the project has now; a row may name another.
    """

    key: str
    name: str
    names: tuple[str, ...]


def type_options(db: Session, organization_id: uuid.UUID, project: Project | None = None) -> list[TypeOption]:
    """The record types whose sub-types a row may name, ordered by name, each with the sub-types there are now: the
    project's, or the organisation's when no project is given (none for a type whose list only projects hold)."""
    found = [
        TypeOption(
            key, registry.get_artefact_type_label(key),
            tuple(record_subtypes.offered(db, project, key) if project is not None else registry.get_subtypes(db, organization_id, key)),
        )
        for key in record_subtypes.artefact_types() if _type_available(db, organization_id, key)
    ]
    return sorted(found, key=lambda o: o.name.casefold())


def options(db: Session, organization_id: uuid.UUID) -> tuple[list[ModuleOption], list[CheckOption], list[SettingOption]]:
    """What a row may name, except sub-types (`type_options`): the modules the organisation has (ordered by name, each with
    its parts), the checks of those modules and the settings of those modules and of the core (each ordered by name). A
    module the organisation has no entitlement for or has off is not offered."""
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
    settings: list[SettingOption] = []
    for key, (module_key, setting) in registry.get_configuration_settings().items():
        if module_key != CORE_MODULE_KEY and (
            module_key not in offered or (setting.sub_component is not None and not _offered(db, organization_id, module_key, setting.sub_component))
        ):
            continue
        order, labels = setting_context(db, organization_id, setting)
        entries = tuple(
            (entry.key, entry.label, tuple((choice.value, choice.label) for choice in entry.choices))
            for entry in (setting.keys(db, organization_id) if setting.keys is not None else ())
        )
        module = registry.get_module(module_key)
        settings.append(SettingOption(
            key, setting.name, setting.description, module.name if module is not None else "Core", setting.value_type,
            setting.ordered, tuple((value, labels[value]) for value in order), entries, setting.check_only_reason,
        ))
    settings.sort(key=lambda o: (o.module_name.casefold(), o.name.casefold()))
    return modules, checks, settings


# --- what the traceability rules need --------------------------------------------------------------


def _from_rules(demands: Sequence[RuleDemand]) -> list[SourcedRequirement]:
    """The demands a project must meet as requirements, one per rule: those a Blocking rule requires and the organisation
    has the module for."""
    return [
        SourcedRequirement(demand.requirement, rule, from_rule=True)
        for demand in demands if demand.level == "required" and demand.available for rule in demand.rules
    ]


def _rule_label(entry: rules.EffectiveRule) -> str:
    """A rule's name with where it comes from, as a project's sources are named."""
    return f"{entry.rule.name} ({entry.source_name})" if entry.source_name else entry.rule.name


@lookup_memo
def _organization_has_blocking_rules(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether any profile or project of the organisation has an enabled Blocking rule, so a project of an organisation
    without one pays a single read."""
    model = GovernanceTraceabilityRule
    return db.scalar(
        select(model.id).outerjoin(GovernanceProfile, GovernanceProfile.id == model.profile_id)
        .outerjoin(Project, Project.id == model.project_id)
        .where(
            or_(GovernanceProfile.organization_id == organization_id, Project.organization_id == organization_id),
            model.level == RuleLevel.REQUIRED.value, model.enabled.is_(True),
        ).limit(1)
    ) is not None


@lookup_memo
def _project_rule_demands(db: Session, project_id: uuid.UUID) -> tuple[RuleDemand, ...]:
    """What the Blocking rules in effect in the project need, whether or not the rules part is on there."""
    project = db.get(Project, project_id)
    if project is None or not _organization_has_blocking_rules(db, project.organization_id):
        return ()
    active = [
        (e.rule, _rule_label(e)) for e in rules.effective_rules(db, project)
        if e.active and e.rule.level == RuleLevel.REQUIRED.value
    ]
    return tuple(demands_of(db, project.organization_id, active, _offered))


def project_rule_demands(db: Session, project: Project) -> list[RuleDemand]:
    """What every rule in effect in the project asks for, required and recommended, for the screens; empty while the
    Traceability rules part is off."""
    if not registry.is_module_subcomponent_enabled(db, project.id, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES):
        return []
    active = [(e.rule, _rule_label(e)) for e in rules.effective_rules(db, project) if e.active]
    return demands_of(db, project.organization_id, active, _offered)


def profile_rule_demands(db: Session, profile: GovernanceProfile) -> list[RuleDemand]:
    """What the profile's own enabled rules ask of the projects it applies to, required and recommended."""
    if not _offered(db, profile.organization_id, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES):
        return []
    enabled = [(rule, rule.name) for rule in rules.profile_rules(db, profile.id) if rule.enabled]
    return demands_of(db, profile.organization_id, enabled, _offered)


def _rules_part_on(
    db: Session, project_id: uuid.UUID, hold: ModuleHold | None, sourced: Sequence[SourcedRequirement],
) -> bool:
    """Whether the Traceability rules part is on in the project, given this module's own hold and the stored rows that
    keep it on. It never asks for a demand, since the answer decides one."""
    parts = set(hold.sub_components) if hold is not None else set()
    held = hold is not None
    for item in sourced:
        row = item.requirement
        if row.kind == "module" and row.key == TRACEABILITY_MODULE_KEY and (item.enforced or row.enforcement == "lock"):
            held = True
            parts.update({row.sub_component} if row.sub_component else ())
    return registry.is_on_with_hold(
        db, project_id, TRACEABILITY_MODULE_KEY, TRACEABILITY_RULES, ModuleHold((), frozenset(parts)) if held else None,
    )


def type_lock_message(
    db: Session, artefact_type: str, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: str,
) -> str | None:
    """`ModuleDefinition.validate_subtype_disabling`, and part of `validate_subtype_removal`: why a sub-type a project
    must offer cannot be renamed, removed or disabled.

    Args:
        db: Active session (read only).
        artefact_type: The record type the sub-type belongs to.
        organization_id: The organisation.
        project_id: The project whose own list changes: it and the projects nested in it are asked. `None` for the
            organisation's list: every project is.
        name: The sub-type.

    Returns:
        The reason, naming a project and what locks the sub-type there, or `None` when nothing does.
    """
    def locks(items: Sequence[SourcedRequirement]) -> bool:
        return any(
            i.requirement.kind == "type" and i.requirement.enforcement == "lock" and i.requirement.key == artefact_type
            and record_subtypes.same_name(i.requirement.sub_component or "", name)
            for i in items
        )

    asked = None if project_id is None else {project_id, *get_descendant_project_ids(db, project_id)}
    candidates = [
        found for found, items in _organization_sourced(db, organization_id).items()
        if (asked is None or found in asked) and locks(items)
    ]
    # The organisation-wide read does not ask what a project may define, so each candidate is confirmed on its own.
    for found in sorted(candidates, key=lambda c: (c != project_id, str(c))):
        policy = resolve_project_policy(db, found)
        for row in policy.requirements if policy is not None else ():
            if (
                row.kind == "type" and row.enforcement == "lock" and row.key == artefact_type
                and record_subtypes.same_name(row.sub_component or "", name)
            ):
                where = "This project" if found == project_id else f"The project {db.scalar(select(Project.name).where(Project.id == found))}"
                return (
                    f"{where} must offer the type {name}, so it cannot be renamed, removed or disabled. "
                    f"Required by {', '.join(row.sources)}."
                )
    return None


# --- demands on other modules ---------------------------------------------------------------------


def _demands_from(sourced: Sequence[SourcedRequirement], source_names: Mapping[str, str]) -> dict[str, ModuleDemand]:
    """The modules a project's sources ask for: a module row asks for the module (and part), a check or setting row asks for
    the module that provides it and a sub-type row for the module of its record type. Only an Enforced profile's module
    row, a module or sub-type row set to `lock` and a Blocking rule are binding; a module with a binding source names only
    the binding sources, since they decide."""
    checks = registry.get_configuration_checks()
    settings = registry.get_configuration_settings()
    asked: dict[str, list[tuple[str, frozenset[str], bool, str]]] = defaultdict(list)
    for item in sourced:
        row = item.requirement
        name = item.source if item.from_rule else source_names.get(item.source, item.source)
        label = RULE_HOLD_LABEL if item.from_rule else MIXED_HOLD_LABEL if item.source in source_names else HOLD_SOURCE_LABEL
        if row.kind == "module":
            parts = frozenset({row.sub_component} if row.sub_component else ())
            asked[row.key].append((name, parts, item.enforced or row.enforcement == "lock", label))
        elif row.kind == "type":
            home = type_home(row.key)
            if home is not None:
                asked[home[0]].append((name, frozenset({home[1]} if home[1] else ()), row.enforcement == "lock", label))
        else:
            entry = checks.get(row.key) if row.kind == "check" else settings.get(row.key)
            if entry is not None and entry[0] != CORE_MODULE_KEY:
                asked[entry[0]].append((name, frozenset({entry[1].sub_component} if entry[1].sub_component else ()), False, label))
    found: dict[str, ModuleDemand] = {}
    for module_key, items in asked.items():
        binding = any(enforced for _, _, enforced, _ in items)
        chosen = [(name, parts) for name, parts, enforced, _ in items if enforced or not binding]
        labels = {label for _, _, enforced, label in items if enforced}
        found[module_key] = ModuleDemand(
            tuple(dict.fromkeys(name for name, _ in chosen)), frozenset().union(*(parts for _, parts in chosen)), binding,
            SOURCE_LABEL if not binding else labels.pop() if len(labels) == 1 else MIXED_HOLD_LABEL,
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
    if organization_id is None:
        return {}
    sourced: list[SourcedRequirement] = []
    if _organization_has_requirements(db, organization_id):
        sourced, _, _ = _merge(db, project_id, get_project_chain_ids(db, project_id))
    needed = _from_rules(_project_rule_demands(db, project_id))
    if needed and _rules_part_on(db, project_id, module_hold.project_hold(db, project_id), sourced):
        sourced = [*sourced, *needed]
    return _demands_from(sourced, _SOURCE_NAMES)


def organization_demands(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, dict[str, ModuleDemand]]:
    """`ModuleDemandProvider.for_organization`: every project's demands, from one read of the profiles, the rows and the
    project tree. A project's own rows are the nearest of its chain that has any; whether the organisation lets the project
    define them is not asked, so a refused project's rows are named here and are not applied by the policy."""
    return {
        project_id: demands
        for project_id, sourced in _organization_sourced(db, organization_id).items()
        if (demands := _demands_from(sourced, _SOURCE_NAMES))
    }


def _organization_sourced(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, list[SourcedRequirement]]:
    """Every project's stored rows and what its Blocking rules need, with their sources, in a fixed number of reads.
    Whether the organisation lets a project define rows or rules of its own is not asked. A project with none is absent."""
    with_rules = _organization_has_blocking_rules(db, organization_id)
    if not with_rules and not _organization_has_requirements(db, organization_id):
        return {}
    with registry.memoize_module_state():
        return _sourced_by_project(db, organization_id, with_rules=with_rules)


def _sourced_by_project(
    db: Session, organization_id: uuid.UUID, *, with_rules: bool,
) -> dict[uuid.UUID, list[SourcedRequirement]]:
    """The reading behind `_organization_sourced`, with every project's module state read at once when rules are asked."""
    rows = rows_for_all_profiles(db, organization_id)
    projects, ancestors = ancestors_by_project(db, organization_id)
    blocked = blocked_owners_by_project(db, organization_id)
    owner_names = project_names(db, {p.project_id for p in rows.profiles if p.project_id is not None})
    by_owner = _rows_of_owners(db, [p.id for p in rows.profiles], list(projects))
    if with_rules:
        registry.prefetch_project_module_state(db, list(projects))
    needs = _OrganizationRuleNeeds(db, organization_id, [p.id for p in rows.profiles], list(projects)) if with_rules else None
    result: dict[uuid.UUID, list[SourcedRequirement]] = {}
    for project_id in projects:
        applied: list[tuple[GovernanceProfile, str]] = []
        sourced: list[SourcedRequirement] = []
        for profile in rows.profiles:
            outcome = outcome_for(rows, profile, project_id, ancestors[project_id], blocked.get(project_id, ()))
            if outcome.applies:
                name = display_name(profile, owner_names)
                applied.append((profile, name))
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
        if needs is not None:
            needed = needs.of(project_id, applied, projects)
            if needed and _rules_part_on(db, project_id, needs.holds.get(project_id), sourced):
                sourced.extend(needed)
        if sourced:
            result[project_id] = sourced
    return result


class _OrganizationRuleNeeds:
    """The Blocking rules of an organisation's profiles and projects, read once, to work out each project's needs from."""

    def __init__(
        self, db: Session, organization_id: uuid.UUID, profile_ids: Sequence[uuid.UUID], project_ids: Sequence[uuid.UUID],
    ) -> None:
        self._db = db
        self._organization_id = organization_id
        self.holds = module_hold.organization_holds(db, organization_id)
        self._by_owner: dict[uuid.UUID, list[GovernanceTraceabilityRule]] = defaultdict(list)
        model = GovernanceTraceabilityRule
        for rule in db.scalars(
            select(model).where(or_(model.profile_id.in_(profile_ids), model.project_id.in_(project_ids)))
            .order_by(model.sort_order, func.lower(model.name), model.id)
        ):
            owner = rule.profile_id if rule.profile_id is not None else rule.project_id
            if owner is not None:
                self._by_owner[owner].append(rule)
        self._hidden = definition_suppression.get_suppressed_ids_by_project(db, project_ids, rules.RULE_KIND)

    def of(
        self, project_id: uuid.UUID, applied: Sequence[tuple[GovernanceProfile, str]], projects: Mapping[uuid.UUID, Project],
    ) -> list[SourcedRequirement]:
        """What the project's Blocking rules need: those of the profiles that apply (`(profile, shown name)`), except one
        the project has hidden, and its own or its nearest ancestor's."""
        found: list[tuple[GovernanceTraceabilityRule, str]] = []
        hidden = self._hidden.get(project_id, frozenset())
        for profile, name in applied:
            optional = profile.mode != ProfileMode.ENFORCED.value
            found.extend(
                (rule, f"{rule.name} ({name})") for rule in self._by_owner.get(profile.id, ()) if not (optional and rule.id in hidden)
            )
        owner: uuid.UUID | None = project_id
        walked: set[uuid.UUID] = set()
        while owner is not None and owner in projects and owner not in walked:
            walked.add(owner)
            if owner in self._by_owner:
                suffix = "" if owner == project_id else f" ({projects[owner].name})"
                found.extend((rule, f"{rule.name}{suffix}") for rule in self._by_owner[owner])
                break
            owner = projects[owner].parent_project_id
        blocking = [(rule, label) for rule, label in found if rule.enabled and rule.level == RuleLevel.REQUIRED.value]
        return _from_rules(demands_of(self._db, self._organization_id, blocking, _offered)) if blocking else []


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
        {
            "kind": KIND_CONFIGURATION, "requirement": row.kind, "key": row.key, "sub_component": row.sub_component,
            "level": row.level, "enforcement": row.enforcement, **({"value": row.value} if row.kind == "setting" else {}),
        }
        for row in sorted(rows, key=requirement_key)
    ]


def export_rows(db: Session, profile_id: uuid.UUID) -> list[dict[str, Any]]:
    """`ProfileContributor.export_rows`: one `configuration_requirements` entry per row of the profile."""
    profile = db.get(GovernanceProfile, profile_id)
    return [] if profile is None else _export(profile_rows(db, profile))


def _import_rows(
    db: Session, entries: Sequence[Mapping[str, Any]], organization_id: uuid.UUID, warn: Callable[[str], None], *,
    owned_by_profile: bool,
) -> list[ConfigurationRequirement]:
    """Bundle entries as rows. A module, part, check or setting the organisation does not have, an unknown level or
    enforcement, a value a setting does not accept, a setting row of a project and a repeated row are reported through
    `warn` and left out."""
    checks = registry.get_configuration_checks()
    rows: list[ConfigurationRequirement] = []
    seen: set[tuple[str, str, str]] = set()
    for entry in entries:
        kind = _kind_of(str(entry.get("requirement") or "module"))
        key = str(entry.get("key") or "")
        part = entry.get("sub_component")
        part = str(part) if part else None
        stated = str(entry.get("level") or "required")
        level = configuration_level(stated)
        if level is None:
            warn(f"A configuration requirement for {key} was not imported: {stated} is not a level.")
            continue
        mode = enforcement_of(str(entry.get("enforcement") or "check"))
        if mode is None:
            warn(f"A configuration requirement for {key} was not imported: {entry.get('enforcement')} is not an enforcement.")
            continue
        if kind == "module":
            definition = registry.get_module(key)
            available = (
                definition is not None and _offered(db, organization_id, key, None)
                and (part is None or (any(s.key == part for s in definition.sub_components) and _offered(db, organization_id, key, part)))
            )
        elif kind == "check":
            check = checks.get(key)
            part = None
            mode = "check"
            available = check is not None and _offered(db, organization_id, check[0], check[1].sub_component)
        elif kind == "type":
            available = part is not None and len(part) <= record_subtypes.NAME_MAX_LENGTH and _type_available(db, organization_id, key)
        else:
            part = None
            available = key in registry.get_configuration_settings()
        if not available:
            warn(f"A configuration requirement for {key} was not imported: the organisation does not have it.")
            continue
        row = ConfigurationRequirement(kind, key, level, part, (), entry.get("value") if kind == "setting" else None, mode)
        if kind == "setting":
            try:
                row = _validated_setting(
                    db, row, organization_id=organization_id, owned_by_profile=owned_by_profile,
                    available=registry.get_configuration_settings(),
                )
            except HTTPException as error:
                warn(f"A configuration requirement for {key} was not imported: {error.detail}")
                continue
        if requirement_key(row) in seen:
            warn("A repeated configuration requirement was not imported.")
            continue
        seen.add(requirement_key(row))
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
    incoming = _import_rows(db, entries, profile.organization_id, warn, owned_by_profile=True)
    given = {requirement_key(r) for r in incoming}
    kept = [r for r in profile_rows(db, profile) if requirement_key(r) not in given]
    _replace(db, profile_id=profile_id, project_id=None, rows=[*kept, *incoming])


def export_project_rows(db: Session, project: Project) -> list[dict[str, Any]]:
    """The project's own rows as bundle entries."""
    return _export(_stored(db, profile_id=None, project_id=project.id) or [])


def import_project_rows(db: Session, project: Project, rows: Sequence[dict[str, Any]], warn: Callable[[str], None]) -> None:
    """Writes the bundle's entries as the project's own rows."""
    if rows:
        _replace(
            db, profile_id=None, project_id=project.id,
            rows=_import_rows(db, rows, project.organization_id, warn, owned_by_profile=False),
        )


def row_key(row: Mapping[str, Any]) -> str:
    """`ProfileContributor.row_key`: a row is identified by its kind, key and part (a sub-type's name without case)."""
    part = str(row.get("sub_component") or "*")
    kind = row.get("requirement") or "module"
    return f"{kind}|{row.get('key')}|{part.casefold() if kind == 'type' else part}"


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
