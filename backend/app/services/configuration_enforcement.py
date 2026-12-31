"""
Module: services.configuration_enforcement

Puts a project's configuration requirements into effect: writes the value of a setting a governance profile applies or
locks, switches on a module a policy applies, makes the project offer a sub-type a policy names, and refuses the project's
own change that would break a lock.

Responsibilities:
- `reconcile_project` / `reconcile_organization`: make each project meet its `apply` and `lock` requirements, writing
  only what is missing, through the setting's own audited writer.
- `sync_project` / `sync_organization`: the form the routes call after a change that can alter what a project requires.
- `require_locked_values_held`: after a project's own write, refuse (409) when the value no longer meets a lock.
- `locked_settings`: which settings of a project are locked and by whom, for the screens that edit them.

Design decisions:
- `apply` writes a value once. A marker (`ConfigurationApplication`) records the required value last applied, so the
  project's later change is kept and shown as drift by the requirement's check; a different required value, or an explicit
  re-apply, writes again. `lock` writes whenever the value does not meet the requirement and refuses the project's change.
- A requirement is met by a value at least as strict (an ordered choice), a superset (a set) or a mapping holding the
  required entries (`configuration_setting_values`), so writing never weakens a project and a project may do more.
- The right to apply is the right to manage the project's settings: a person without it applies nothing by attaching a
  profile, and the scheduled reconciliation (no actor) applies later. A module is switched on only on a person's request.
- One failing write (a value the organisation's own lock refuses, a setting whose module is off) never stops the others or
  the caller's transaction: each runs in a savepoint and is reported.
- A setting marked check only (`ProjectConfigurationSetting.check_only_reason`) is never written or locked.
- Nothing here names a module: settings come from the registry and the requirements from the governance seam.

Dependencies: `modules.registry`, `modules.seams`, `services.governance_seams`, `services.configuration_setting_values`,
`services.module_switches`, `services.rbac`, `services.audit`, `models.configuration_application`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.configuration_application import ConfigurationApplication
from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.seams import (
    ConfigurationRequirement,
    ConfigurationRequirementPolicy,
    GovernanceSeam,
    ProjectConfigurationSetting,
)
from app.services import configuration_setting_values as values
from app.services import governance_seams, record_subtypes
from app.services.audit import log_event
from app.services.configuration_requirements import module_on, type_home
from app.services.project_hierarchy import get_descendant_project_ids
from app.services.rbac import can_manage_project_settings

Outcome = Literal["applied", "unchanged", "skipped", "failed"]
#: A marker key for a module requirement, which has no setting key of its own.
_MODULE_MARKER = "module:{key}:{part}"
#: A marker key for a sub-type requirement.
_TYPE_MARKER = "type:{key}:{name}"
#: The order requirements are put into effect: a module first, since a sub-type or a setting may be of that module.
_KIND_ORDER = {"module": 0, "type": 1}


@dataclass(frozen=True)
class EnforcementResult:
    """What reconciling one requirement of one project did.

    Attributes:
        project_id: The project.
        key: The setting key, or the module key of a module requirement.
        outcome: `applied` (a value was written or a module switched on), `unchanged` (the project already met it, or it
            was applied before), `skipped` (nothing can be written: no right, the setting is check only or its module is
            off) or `failed` (the writer refused).
        message: A formal sentence for `skipped` and `failed`, empty otherwise.
    """

    project_id: uuid.UUID
    key: str
    outcome: Outcome
    message: str = ""


@dataclass(frozen=True)
class LockedSetting:
    """A setting a profile locks in a project.

    Attributes:
        key: The setting's registry key.
        name: Its display name.
        sources: The profiles that lock it.
        required: The value that must be held, in words.
        value: The value that must be held, as the setting stores it (a mapping names the entries locked).
    """

    key: str
    name: str
    sources: tuple[str, ...]
    required: str
    value: Any


def requirements_of(db: Session, project_id: uuid.UUID) -> tuple[ConfigurationRequirement, ...]:
    """Every configuration requirement that applies to the project (empty when no module states any)."""
    policy = governance_seams.resolve_project_policy(db, project_id, GovernanceSeam.CONFIGURATION_REQUIREMENTS)
    return policy.requirements if isinstance(policy, ConfigurationRequirementPolicy) else ()


def setting_context(
    db: Session, organization_id: uuid.UUID, setting: ProjectConfigurationSetting,
) -> tuple[list[str], dict[str, str]]:
    """What a setting accepts: its values weakest first, and the display names of those values and of a mapping's entries."""
    order: list[str] = []
    labels: dict[str, str] = {}
    if setting.choices is not None:
        for choice in setting.choices(db, organization_id):
            order.append(choice.value)
            labels[choice.value] = choice.label
    if setting.keys is not None:
        for entry in setting.keys(db, organization_id):
            labels[entry.key] = entry.label
            for choice in entry.choices:
                labels.setdefault(choice.value, choice.label)
    return order, labels


def _setting_available(db: Session, project: Project, module_key: str, setting: ProjectConfigurationSetting) -> bool:
    """Whether the setting exists in the project: a core setting always does, a module's while the module (and its part) is on."""
    return module_key == "core" or module_on(db, project.id, module_key, setting.sub_component)


def _marker(db: Session, project_id: uuid.UUID, key: str) -> ConfigurationApplication | None:
    """The marker of what was last applied for `key`, if any."""
    return db.scalar(select(ConfigurationApplication).where(
        ConfigurationApplication.project_id == project_id, ConfigurationApplication.setting_key == key,
    ))


def _remember(db: Session, project_id: uuid.UUID, key: str, value: Any) -> None:
    """Records `value` as the last one applied for `key`."""
    marker = _marker(db, project_id, key)
    if marker is None:
        db.add(ConfigurationApplication(project_id=project_id, setting_key=key, value=value))
    else:
        marker.value = value
    db.flush()


def _applied_already(db: Session, project_id: uuid.UUID, key: str, value: Any) -> bool:
    """Whether `value` is the one last applied for `key`."""
    marker = _marker(db, project_id, key)
    return marker is not None and marker.value == value


def _record(
    db: Session, project: Project, actor: User | None, requirement: ConfigurationRequirement, **detail: str,
) -> None:
    """Writes the audit event of an application: the requirement's key, enforcement and sources and any `detail` given,
    never a setting's value."""
    log_event(
        db, entity_type="project", entity_id=project.id, action="configuration_applied",
        actor_id=None if actor is None else actor.id, organization_id=project.organization_id, project_id=project.id,
        detail={"key": requirement.key, "enforcement": requirement.enforcement, "sources": list(requirement.sources), **detail},
    )


def _enforce_setting(
    db: Session, project: Project, actor: User | None, requirement: ConfigurationRequirement, *, reapply: bool,
) -> EnforcementResult:
    """Applies or locks one setting requirement."""
    entry = registry.get_configuration_settings().get(requirement.key)
    if entry is None:
        return EnforcementResult(project.id, requirement.key, "skipped", "No module provides this setting.")
    module_key, setting = entry
    if setting.check_only_reason is not None:
        return EnforcementResult(project.id, requirement.key, "skipped", setting.check_only_reason)
    if not _setting_available(db, project, module_key, setting):
        return EnforcementResult(project.id, requirement.key, "skipped", f"{setting.name} is not enabled in this project.")
    order, _ = setting_context(db, project.organization_id, setting)
    wanted = requirement.value
    if requirement.enforcement == "apply" and not reapply and _applied_already(db, project.id, requirement.key, wanted):
        return EnforcementResult(project.id, requirement.key, "unchanged")
    current = setting.read(db, project)
    changed = not values.satisfies(setting, current, wanted, order)
    if changed:
        try:
            with db.begin_nested():
                setting.write(db, project, values.value_to_write(setting, current, wanted, order), None if actor is None else actor.id)
        except HTTPException as error:
            return EnforcementResult(project.id, requirement.key, "failed", str(error.detail))
    if requirement.enforcement == "apply":
        _remember(db, project.id, requirement.key, wanted)
    if changed:
        _record(db, project, actor, requirement)
    return EnforcementResult(project.id, requirement.key, "applied" if changed else "unchanged")


def _enforce_module(
    db: Session, project: Project, actor: User | None, requirement: ConfigurationRequirement, *, reapply: bool,
) -> EnforcementResult:
    """Switches on the module (or part) an `apply` requirement names. A `lock` keeps the module on through its hold and
    writes nothing."""
    from app.services import module_switches

    if requirement.enforcement != "apply":
        return EnforcementResult(project.id, requirement.key, "unchanged")
    marker_key = _MODULE_MARKER.format(key=requirement.key, part=requirement.sub_component or "")
    if actor is None:
        return EnforcementResult(project.id, requirement.key, "skipped", "A module is switched on only at a person's request.")
    if not reapply and _applied_already(db, project.id, marker_key, True):
        return EnforcementResult(project.id, requirement.key, "unchanged")
    changed = not module_on(db, project.id, requirement.key, requirement.sub_component)
    if changed:
        try:
            with db.begin_nested():
                if requirement.sub_component is None:
                    module_switches.set_project_module(db, project, requirement.key, enabled=True, actor_id=actor.id)
                else:
                    module_switches.set_project_subcomponent(
                        db, project, requirement.key, requirement.sub_component, enabled=True, actor_id=actor.id,
                    )
        except HTTPException as error:
            return EnforcementResult(project.id, requirement.key, "failed", str(error.detail))
    _remember(db, project.id, marker_key, True)
    if changed:
        _record(db, project, actor, requirement)
    return EnforcementResult(project.id, requirement.key, "applied" if changed else "unchanged")


def _enforce_type(
    db: Session, project: Project, actor: User | None, requirement: ConfigurationRequirement, *, reapply: bool,
) -> EnforcementResult:
    """Makes the project offer the sub-type a requirement names: once for `apply`, whenever it does not for `lock`."""
    name = requirement.sub_component or ""
    home = type_home(requirement.key)
    if not record_subtypes.has_list(requirement.key):
        return EnforcementResult(project.id, requirement.key, "skipped", "No module provides this record type's types.")
    if home is not None and not module_on(db, project.id, *home):
        label = registry.get_artefact_type_label(requirement.key)
        return EnforcementResult(project.id, requirement.key, "skipped", f"{label} is not enabled in this project.")
    marker_key = _TYPE_MARKER.format(key=requirement.key, name=name.casefold())
    if requirement.enforcement == "apply" and not reapply and _applied_already(db, project.id, marker_key, True):
        return EnforcementResult(project.id, requirement.key, "unchanged")
    try:
        with db.begin_nested():
            outcome = record_subtypes.ensure(db, project, requirement.key, name)
    except ValueError as error:
        return EnforcementResult(project.id, requirement.key, "failed", str(error))
    if requirement.enforcement == "apply":
        _remember(db, project.id, marker_key, True)
    if outcome == "unchanged":
        return EnforcementResult(project.id, requirement.key, "unchanged")
    _record(db, project, actor, requirement, type=name, change=outcome)
    return EnforcementResult(project.id, requirement.key, "applied")


def reconcile_project(
    db: Session, project: Project, *, actor: User | None, reapply: Collection[str] | Literal["all"] | None = None,
) -> list[EnforcementResult]:
    """Makes the project meet every `apply` and `lock` requirement that applies to it. Flushed, not committed.

    Args:
        db: Active session.
        project: The project.
        actor: The person whose change led here, or `None` for the system. Without the right to manage the project's
            settings the actor applies nothing.
        reapply: Sources (profile names) whose `apply` requirements are written again even if applied before, `"all"` for
            every source, `None` to honour the markers.

    Returns:
        One result per requirement acted on, modules first, then sub-types, then settings by key; empty when nothing is to be enforced.
    """
    pending = [r for r in requirements_of(db, project.id) if r.enforcement in ("apply", "lock")]
    if not pending:
        return []
    if actor is not None and not can_manage_project_settings(db, actor, project):
        return [
            EnforcementResult(project.id, r.key, "skipped", "Applying this needs the right to manage the project's settings.")
            for r in pending
        ]
    results: list[EnforcementResult] = []
    for requirement in sorted(pending, key=lambda r: (_KIND_ORDER.get(r.kind, 2), r.key, r.sub_component or "")):
        again = reapply == "all" or (reapply is not None and bool(set(requirement.sources) & set(reapply)))
        if requirement.kind == "module":
            results.append(_enforce_module(db, project, actor, requirement, reapply=again))
        elif requirement.kind == "type":
            results.append(_enforce_type(db, project, actor, requirement, reapply=again))
        elif requirement.kind == "setting":
            results.append(_enforce_setting(db, project, actor, requirement, reapply=again))
    return results


def reconcile_organization(
    db: Session, organization_id: uuid.UUID, *, actor: User | None, reapply: Collection[str] | Literal["all"] | None = None,
) -> list[EnforcementResult]:
    """`reconcile_project` for every project of the organisation, archived ones included, a parent before the
    projects nested in it, so a nested project that follows its parent's list of sub-types is served by the parent's."""
    db.flush()
    projects = _parents_first(db.scalars(
        select(Project).where(Project.organization_id == organization_id).order_by(Project.id)
    ).all())
    results: list[EnforcementResult] = []
    for project in projects:
        results.extend(reconcile_project(db, project, actor=actor, reapply=reapply))
    return results


def sync_project(db: Session, project: Project, *, actor: User | None) -> None:
    """Reconciles one project after a change to it, in the caller's transaction."""
    reconcile_project(db, project, actor=actor)


def _parents_first(projects: Sequence[Project]) -> list[Project]:
    """`projects` ordered by how deep each is nested, in the order given within a depth (cycle-safe)."""
    parents = {p.id: p.parent_project_id for p in projects}

    def depth(project: Project) -> int:
        seen = {project.id}
        parent = project.parent_project_id
        while parent is not None and parent in parents and parent not in seen:
            seen.add(parent)
            parent = parents[parent]
        return len(seen)

    return sorted(projects, key=depth)


def sync_project_tree(db: Session, project: Project, *, actor: User | None) -> None:
    """`sync_project` for the project and then every project nested in it, for a change its nested projects follow."""
    db.flush()
    nested = get_descendant_project_ids(db, project.id)
    below = db.scalars(select(Project).where(Project.id.in_(nested)).order_by(Project.id)).all() if nested else []
    for each in [project, *_parents_first(below)]:
        sync_project(db, each, actor=actor)


def sync_organization(db: Session, organization_id: uuid.UUID, *, actor: User | None) -> None:
    """`sync_project` for every project of the organisation."""
    reconcile_organization(db, organization_id, actor=actor)


def forget_applications(db: Session, project_id: uuid.UUID) -> None:
    """Removes the markers of a project, so its `apply` requirements are written again at the next reconciliation."""
    db.execute(delete(ConfigurationApplication).where(ConfigurationApplication.project_id == project_id))
    db.flush()


def locked_settings(db: Session, project_id: uuid.UUID) -> dict[str, LockedSetting]:
    """The settings a profile locks in the project, by registry key.

    Args:
        db: Active session (read only).
        project_id: The project.
    """
    project = db.get(Project, project_id)
    if project is None:
        return {}
    found: dict[str, LockedSetting] = {}
    for requirement in requirements_of(db, project_id):
        entry = registry.get_configuration_settings().get(requirement.key) if requirement.kind == "setting" else None
        if entry is None or requirement.enforcement != "lock" or entry[1].check_only_reason is not None:
            continue
        _, labels = setting_context(db, project.organization_id, entry[1])
        found[requirement.key] = LockedSetting(
            requirement.key, entry[1].name, requirement.sources, values.describe(entry[1], requirement.value, labels), requirement.value,
        )
    return found


def require_locked_values_held(db: Session, project: Project, setting_key: str) -> None:
    """Refuses a project's own change that leaves a locked setting short of the required value.

    Call it after the write, before the commit: the value in effect is then judged whatever way the write reached it
    (a choice, a cleared choice that falls back to a weaker default, an entry removed from a mapping).

    Args:
        db: Active session.
        project: The project that was changed.
        setting_key: The registry key of the setting the write changed (`<module>:<key>`).

    Raises:
        HTTPException: 409 naming the profile and the value required, when a lock is not met; the caller must not commit.
    """
    requirement = next(
        (r for r in requirements_of(db, project.id) if r.kind == "setting" and r.key == setting_key and r.enforcement == "lock"),
        None,
    )
    entry = registry.get_configuration_settings().get(setting_key)
    if requirement is None or entry is None or entry[1].check_only_reason is not None:
        return
    setting = entry[1]
    order, labels = setting_context(db, project.organization_id, setting)
    if values.satisfies(setting, setting.read(db, project), requirement.value, order):
        return
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"{setting.name} is locked by {_names(requirement.sources)}, which requires "
        f"{values.describe(setting, requirement.value, labels)}.",
    )


def _names(sources: Sequence[str]) -> str:
    """Profile names in a sentence."""
    return ", ".join(f"“{name}”" for name in sources) if sources else "a governance profile"
