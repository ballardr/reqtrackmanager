"""
Module: services.project_module_listing

How modules and their parts read from one project, and how they would read for a project that does not exist yet.

Responsibilities:
- `project_module_out` / `project_subcomponent_out`: one module's or part's effective state, the organisation's default,
  the project's own override, what keeps it on and what asks for it (the rows of the Modules administration screen).
- `creation_modules`: the same rows for a project about to be created (the Modules step of New project), with
  whether the caller may choose.

Design decisions:
- A project that does not exist has no hold, requirement or profile to read, so `creation_modules` builds a stand-in
  project (organisation, parent, the template's module switches, the organisation's defaults) inside a savepoint, reads
  the rows through the same functions as an existing project and rolls the savepoint back: one rule set, nothing stored.
- The stand-in carries no template content, so a hold that only a template's own records would create is not shown; the
  create request applies the choices to the real project and refuses one it holds on.

Dependencies: `modules.registry`, `services.module_use`, `services.module_switches`, `services.template_content`,
`services.rbac`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import OrgRole
from app.models.module import ProjectModuleEnablement, ProjectModuleSubComponentEnablement
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import (
    get_module_registry,
    is_module_enabled,
    is_module_enabled_for_project,
    is_module_subcomponent_enabled,
    project_module_hold,
    resolve_default_project_enabled,
    resolve_org_subcomponent_state,
    snapshot_project_module_state,
    unmet_subcomponent_requirements,
)
from app.schemas.org import ProjectModuleEnablementOut, ProjectModuleSubComponentOut
from app.schemas.project import ProjectCreationModuleOut, ProjectCreationModulesOut
from app.services import module_switches, module_use
from app.services.definitions import get_default_project_status_id
from app.services.rbac import get_effective_org_roles, get_effective_project_managers
from app.services.template_content import copy_module_enablement


def project_module_out(
    db: Session, project: Project, definition, project_row: ProjectModuleEnablement | None,
) -> ProjectModuleEnablementOut:
    """Builds one `ProjectModuleEnablementOut`. `effective_enabled` and `org_default_enabled` come from the real
    resolution functions, not the raw rows, so a read matches what `require_project_module_enabled` enforces
    (entitlement is a ceiling both `is_module_enabled_for_project` and `is_module_enabled` apply; a stale override
    row would misreport "enabled" for a de-entitled module).

    Args:
        db: An active database session.
        project: The project being viewed.
        definition: The registered `ModuleDefinition`.
        project_row: This project's own row for the module, if any.

    Returns:
        The response model.
    """
    org_hard_enabled = is_module_enabled(db, project.organization_id, definition.key)
    hold = project_module_hold(db, project.id, definition.key) if org_hard_enabled else None
    required_by, required_label = module_use.project_required_by(db, project.id, definition.key) if org_hard_enabled else ([], None)
    return ProjectModuleEnablementOut(
        module_key=definition.key, name=definition.name,
        effective_enabled=is_module_enabled_for_project(db, project.id, definition.key),
        org_default_enabled=resolve_default_project_enabled(db, project.organization_id, definition.key),
        org_hard_enabled=org_hard_enabled,
        has_project_override=project_row is not None,
        project_override_enabled=project_row.enabled if project_row is not None else None,
        kept_on_by=list(hold.sources) if hold is not None else [],
        kept_on_label=module_use.kept_on_label(definition.key, hold) if hold is not None else None,
        required_by=required_by, required_by_label=required_label,
    )


def project_subcomponent_out(
    db: Session, project: Project, module_key: str, sub, project_row: ProjectModuleSubComponentEnablement | None,
) -> ProjectModuleSubComponentOut:
    """Builds one `ProjectModuleSubComponentOut`. `effective_enabled` comes
    from `is_module_subcomponent_enabled` itself so this read can't drift
    from what `require_project_subcomponent_enabled` enforces.

    Args:
        db: An active database session.
        project: The project being viewed.
        module_key: The declaring module's registry key.
        sub: The `ModuleSubComponentDefinition`.
        project_row: This project's own row for `sub`, if any.

    Returns:
        The response model.
    """
    org_enabled, org_default_project_enabled = resolve_org_subcomponent_state(
        db, project.organization_id, module_key, sub.key,
    ) or (False, False)
    hold_sources, hold_label = module_switches.subcomponent_hold(db, project, module_key, sub.key)
    required_by, required_label = module_use.project_required_by(db, project.id, module_key, sub.key)
    return ProjectModuleSubComponentOut(
        module_key=module_key, subcomponent_key=sub.key, name=sub.name,
        effective_enabled=is_module_subcomponent_enabled(db, project.id, module_key, sub.key),
        org_default_enabled=org_default_project_enabled,
        org_hard_enabled=org_enabled and is_module_enabled(db, project.organization_id, module_key),
        has_project_override=project_row is not None,
        project_override_enabled=project_row.enabled if project_row is not None else None,
        blocked_by=[needed.name for needed in unmet_subcomponent_requirements(db, project.id, module_key, sub.key)],
        kept_on_by=hold_sources, kept_on_label=hold_label, required_by=required_by, required_by_label=required_label,
    )


def listed_subcomponents(
    db: Session, project: Project, definition, rows: dict[str, ProjectModuleSubComponentEnablement],
) -> list[ProjectModuleSubComponentOut]:
    """The parts of `definition` a project can use: not organisation-only and on at the organisation tier.

    Args:
        db: An active database session.
        project: The project being viewed.
        definition: The registered `ModuleDefinition`.
        rows: The project's own part rows of the module, by part key.
    """
    return [
        out for sub in definition.sub_components
        if not sub.organization_only
        if (out := project_subcomponent_out(db, project, definition.key, sub, rows.get(sub.key))).org_hard_enabled
    ]


def may_choose_modules(db: Session, user: User, organization_id: uuid.UUID, template: Project | None) -> bool:
    """Whether `user` will be able to switch the modules of the project they are creating.

    An organisation administrator can; so can anyone who ends up managing the project: a blank project's creator, or the
    creator of a template project that has no manager or that they manage (the template's managers are copied).

    Args:
        db: An active database session.
        user: The creator.
        organization_id: The organisation the project is created in.
        template: The template project the new one is copied from, if any.
    """
    if OrgRole.ORG_ADMIN in get_effective_org_roles(db, user.id, organization_id):
        return True
    if template is None:
        return True
    managers = get_effective_project_managers(db, template.id)
    return not managers or user.id in managers


def creation_modules(
    db: Session, user: User, org: Organization, template: Project | None, parent_project_id: uuid.UUID | None,
) -> ProjectCreationModulesOut:
    """The modules, and their parts, a new project would start with, and whether `user` may choose.

    Nothing is stored: the rows are read from a stand-in project that a savepoint discards.

    Args:
        db: An active database session.
        user: The creator.
        org: The organisation the project is created in.
        template: The template project it is copied from, if any (its module switches are the starting state).
        parent_project_id: The parent, which the Enforced profiles of a parent can reach through.

    Returns:
        The rows in registry order, for the modules the organisation has on.
    """
    can_choose = may_choose_modules(db, user, org.id, template)
    if not can_choose:
        return ProjectCreationModulesOut(can_choose=False, modules=[])
    savepoint = db.begin_nested()
    try:
        stand_in = Project(
            organization_id=org.id, name="Module preview", code=f"PV{uuid.uuid4().hex[:8].upper()}",
            status_id=get_default_project_status_id(db, org.id), parent_project_id=parent_project_id,
        )
        db.add(stand_in)
        db.flush()
        if template is not None:
            copy_module_enablement(db, template, stand_in)
        snapshot_project_module_state(db, stand_in.id, org.id)
        db.flush()
        module_rows = {
            row.module_key: row for row in db.scalars(
                select(ProjectModuleEnablement).where(ProjectModuleEnablement.project_id == stand_in.id)
            )
        }
        sub_rows: dict[str, dict[str, ProjectModuleSubComponentEnablement]] = {}
        for sub_row in db.scalars(  # query-order-ok: grouped into a dict
            select(ProjectModuleSubComponentEnablement).where(ProjectModuleSubComponentEnablement.project_id == stand_in.id)
        ):
            sub_rows.setdefault(sub_row.module_key, {})[sub_row.subcomponent_key] = sub_row
        modules = [
            ProjectCreationModuleOut(
                **project_module_out(db, stand_in, definition, module_rows.get(definition.key)).model_dump(),
                sub_components=listed_subcomponents(db, stand_in, definition, sub_rows.get(definition.key, {})),
            )
            for definition in get_module_registry().values()
            if is_module_enabled(db, org.id, definition.key)
        ]
    finally:
        savepoint.rollback()
    return ProjectCreationModulesOut(can_choose=True, modules=modules)
