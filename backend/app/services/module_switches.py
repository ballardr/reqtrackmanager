"""
Module: services.module_switches

The write side of the module and sub-component switches at both levels, shared by the settings endpoints and by the
setup-file import (`services.setup_module_switches`) so a switch is checked and audited the same way wherever it is set.

Responsibilities:
- Organisation level: a module's `enabled` and `default_project_enabled` (entitlement required) and a sub-component's
  `enabled` and `default_project_enabled`; a changed default first freezes the projects that read it live.
- Project level: a project's own override of a module and of a sub-component, refused upward past what the organisation
  allows and downward past what keeps it on (`registry.project_module_hold`).
- `apply_creation_choices`: the switches chosen when a project is created, applied with the project-level rules.
- Audit one event per switch, with the same entity types and actions the endpoints always wrote.

Design decisions:
- Nothing here commits or reconciles managed grants: the caller commits and calls `managed_grants.sync_*` once after a
  batch of switches.
- A refusal is an `HTTPException` with the status the endpoint answers (404 unknown key, 403 not entitled, 400 above the
  organisation's floor, 409 kept on), so both callers surface the same message.

Dependencies: `modules.registry`, `models.module`, `services.audit`, `services.module_use`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.module import (
    OrganizationModuleEnablement,
    OrganizationModuleSubComponentDefault,
    ProjectModuleEnablement,
    ProjectModuleSubComponentEnablement,
)
from app.models.project import Project
from app.modules.registry import (
    ModuleDefinition,
    ModuleSubComponentDefinition,
    freeze_projects_module_default,
    freeze_projects_subcomponent_default,
    get_module_registry,
    is_module_enabled,
    is_module_entitled,
    project_module_hold,
    resolve_default_project_enabled,
    resolve_org_subcomponent_state,
)
from app.schemas.project import ProjectCreateModuleChoice
from app.services import module_use
from app.services.audit import log_event


def module_definition(module_key: str) -> ModuleDefinition:
    """The registered module.

    Raises:
        HTTPException: 404 when no module has this key.
    """
    definition = get_module_registry().get(module_key)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module not found.")
    return definition


def sub_component_definition(definition: ModuleDefinition, subcomponent_key: str) -> ModuleSubComponentDefinition:
    """The module's sub-component.

    Raises:
        HTTPException: 404 when the module does not declare it.
    """
    found = next((s for s in definition.sub_components if s.key == subcomponent_key), None)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sub-component not found.")
    return found


def subcomponent_hold(db: Session, project: Project, module_key: str, subcomponent_key: str) -> tuple[list[str], str | None]:
    """What keeps one sub-component on in the project, and what those are called; `([], None)` when nothing does or the
    organisation has the module or the sub-component off (a hold never crosses that floor)."""
    org_state = resolve_org_subcomponent_state(db, project.organization_id, module_key, subcomponent_key)
    if org_state is None or not org_state[0] or not is_module_enabled(db, project.organization_id, module_key):
        return [], None
    hold = project_module_hold(db, project.id, module_key)
    if hold is None or subcomponent_key not in hold.sub_components:
        return [], None
    return list(hold.sources), module_use.kept_on_label(module_key, hold)


def set_org_module(
    db: Session, organization_id: uuid.UUID, module_key: str, *, enabled: bool, default_project_enabled: bool | None,
    actor_id: uuid.UUID,
) -> OrganizationModuleEnablement:
    """Sets the organisation's own choices for one module: the hard floor (`enabled`) and the default a project gets.

    Changing `default_project_enabled` never alters an existing project: projects without their own row are frozen at
    the current value first. `None` leaves an existing row's default untouched, or on a new row starts it at `enabled`.

    Args:
        db: Active session; flushed, not committed.
        organization_id: The organisation.
        module_key: A registered module.
        enabled: The organisation-tier switch.
        default_project_enabled: The default for projects without their own choice, or `None`.
        actor_id: The acting user.

    Returns:
        The organisation's row.

    Raises:
        HTTPException: 404 for an unregistered module; 403 when the organisation is not entitled to it.
    """
    module_definition(module_key)
    if not is_module_entitled(db, organization_id, module_key):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This module is not entitled for this organisation.")
    row = db.scalar(
        select(OrganizationModuleEnablement).where(
            OrganizationModuleEnablement.organization_id == organization_id,
            OrganizationModuleEnablement.module_key == module_key,
        )
    )
    new_default = (
        default_project_enabled if default_project_enabled is not None else enabled if row is None else row.default_project_enabled
    )
    if new_default != resolve_default_project_enabled(db, organization_id, module_key):
        freeze_projects_module_default(db, organization_id, module_key)
    if row is None:
        row = OrganizationModuleEnablement(organization_id=organization_id, module_key=module_key)
        db.add(row)
    row.enabled = enabled
    row.default_project_enabled = new_default
    row.updated_by = actor_id
    log_event(
        db, entity_type="organization_module", entity_id=f"{organization_id}:{module_key}",
        action="module.enablement_updated", actor_id=actor_id, organization_id=organization_id,
        detail={"module_key": module_key, "enabled": enabled, "default_project_enabled": row.default_project_enabled},
    )
    db.flush()
    return row


def set_org_subcomponent(
    db: Session, organization_id: uuid.UUID, module_key: str, subcomponent_key: str, *, enabled: bool,
    default_project_enabled: bool | None, actor_id: uuid.UUID,
) -> OrganizationModuleSubComponentDefault:
    """Sets the organisation's own levers for one sub-component: `enabled` (the floor) and `default_project_enabled`.

    A changed default first freezes the projects that read it live. Flushed, not committed.

    Raises:
        HTTPException: 404 for an unregistered module or a sub-component the module does not declare.
    """
    sub_component_definition(module_definition(module_key), subcomponent_key)
    row = db.scalar(
        select(OrganizationModuleSubComponentDefault).where(
            OrganizationModuleSubComponentDefault.organization_id == organization_id,
            OrganizationModuleSubComponentDefault.module_key == module_key,
            OrganizationModuleSubComponentDefault.subcomponent_key == subcomponent_key,
        )
    )
    new_default = (
        default_project_enabled if default_project_enabled is not None else enabled if row is None else row.default_project_enabled
    )
    state = resolve_org_subcomponent_state(db, organization_id, module_key, subcomponent_key)
    if state is not None and new_default != state[1]:
        freeze_projects_subcomponent_default(db, organization_id, module_key, subcomponent_key)
    if row is None:
        row = OrganizationModuleSubComponentDefault(
            organization_id=organization_id, module_key=module_key, subcomponent_key=subcomponent_key,
        )
        db.add(row)
    row.enabled = enabled
    row.default_project_enabled = new_default
    row.updated_by = actor_id
    log_event(
        db, entity_type="organization_module_subcomponent", entity_id=f"{module_key}:{subcomponent_key}",
        action="module.subcomponent_default_updated", actor_id=actor_id, organization_id=organization_id,
        detail={
            "module_key": module_key, "subcomponent_key": subcomponent_key, "enabled": enabled,
            "default_project_enabled": row.default_project_enabled,
        },
    )
    db.flush()
    return row


def set_project_module(db: Session, project: Project, module_key: str, *, enabled: bool, actor_id: uuid.UUID) -> ProjectModuleEnablement:
    """Sets the project's own override of whole-module enablement. Flushed, not committed.

    Raises:
        HTTPException: 404 for an unregistered module; 400 when switching on a module the organisation has off; 409 when
            something keeps the module on for the project.
    """
    definition = module_definition(module_key)
    org_on = is_module_enabled(db, project.organization_id, module_key)
    if enabled and not org_on:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This module is disabled for your organisation — ask an organisation admin to enable it before "
            "setting a project override.",
        )
    if not enabled and org_on:
        hold = project_module_hold(db, project.id, module_key)
        if hold is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, module_use.kept_on_message(definition.name, module_key, hold.sources, hold.source_label),
            )
    row = db.scalar(
        select(ProjectModuleEnablement).where(
            ProjectModuleEnablement.project_id == project.id, ProjectModuleEnablement.module_key == module_key,
        )
    )
    if row is None:
        row = ProjectModuleEnablement(project_id=project.id, module_key=module_key)
        db.add(row)
    row.enabled = enabled
    row.updated_by = actor_id
    log_event(
        db, entity_type="project_module", entity_id=module_key, action="module.enablement_updated", actor_id=actor_id,
        project_id=project.id, detail={"module_key": module_key, "enabled": enabled},
    )
    db.flush()
    return row


def set_project_subcomponent(
    db: Session, project: Project, module_key: str, subcomponent_key: str, *, enabled: bool, actor_id: uuid.UUID,
) -> ProjectModuleSubComponentEnablement:
    """Sets the project's own override of one sub-component. Flushed, not committed.

    Raises:
        HTTPException: 404 for an unknown or organisation-only sub-component; 400 when switching on what the organisation
            has off; 409 when something keeps it on for the project.
    """
    subcomponent = sub_component_definition(module_definition(module_key), subcomponent_key)
    if subcomponent.organization_only:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sub-component not found.")
    org_state = resolve_org_subcomponent_state(db, project.organization_id, module_key, subcomponent_key)
    if enabled and not (is_module_enabled(db, project.organization_id, module_key) and org_state and org_state[0]):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This sub-component is turned off for your organisation — ask an organisation admin to enable it first.",
        )
    if not enabled:
        sources, label = subcomponent_hold(db, project, module_key, subcomponent_key)
        if sources:
            raise HTTPException(status.HTTP_409_CONFLICT, module_use.kept_on_message(subcomponent.name, module_key, sources, label))
    row = db.scalar(
        select(ProjectModuleSubComponentEnablement).where(
            ProjectModuleSubComponentEnablement.project_id == project.id,
            ProjectModuleSubComponentEnablement.module_key == module_key,
            ProjectModuleSubComponentEnablement.subcomponent_key == subcomponent_key,
        )
    )
    if row is None:
        row = ProjectModuleSubComponentEnablement(
            project_id=project.id, module_key=module_key, subcomponent_key=subcomponent_key,
        )
        db.add(row)
    row.enabled = enabled
    row.updated_by = actor_id
    log_event(
        db, entity_type="project_module_subcomponent", entity_id=f"{module_key}:{subcomponent_key}",
        action="module.subcomponent_enablement_updated", actor_id=actor_id, project_id=project.id,
        detail={"module_key": module_key, "subcomponent_key": subcomponent_key, "enabled": enabled},
    )
    db.flush()
    return row


def apply_creation_choices(
    db: Session, project: Project, choices: Mapping[str, ProjectCreateModuleChoice], *, actor_id: uuid.UUID,
) -> int:
    """Applies the module and part switches chosen while creating `project`, through the project-level setters.

    A choice equal to the project's current state is skipped, so it stores no override and writes no audit event.
    Modules are switched before their parts.

    Args:
        db: Active session; flushed, not committed, so a refusal leaves the whole create to roll back.
        project: The new project, flushed, with its template copy and organisation defaults in place.
        choices: `{module key: choice}`.
        actor_id: The creator.

    Returns:
        How many switches were applied.

    Raises:
        HTTPException: As `set_project_module` and `set_project_subcomponent`: 404 for an unknown module or part,
            400 above the organisation's floor, 409 for a switch-off a hold refuses.
    """
    applied = 0
    for module_key, choice in choices.items():
        module_definition(module_key)
        current = db.scalar(
            select(ProjectModuleEnablement.enabled).where(
                ProjectModuleEnablement.project_id == project.id, ProjectModuleEnablement.module_key == module_key,
            )
        )
        if choice.enabled is not None and choice.enabled != bool(current):
            set_project_module(db, project, module_key, enabled=choice.enabled, actor_id=actor_id)
            applied += 1
    for module_key, choice in choices.items():
        for subcomponent_key, enabled in choice.sub_components.items():
            sub_component_definition(module_definition(module_key), subcomponent_key)
            current = db.scalar(
                select(ProjectModuleSubComponentEnablement.enabled).where(
                    ProjectModuleSubComponentEnablement.project_id == project.id,
                    ProjectModuleSubComponentEnablement.module_key == module_key,
                    ProjectModuleSubComponentEnablement.subcomponent_key == subcomponent_key,
                )
            )
            if enabled != bool(current):
                set_project_subcomponent(db, project, module_key, subcomponent_key, enabled=enabled, actor_id=actor_id)
                applied += 1
    return applied
