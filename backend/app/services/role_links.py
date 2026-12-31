"""
Module: services.role_links

Role links: roles of one module that may also carry roles of another, each link under a setting.

Responsibilities:
- `resolve`: the setting in effect in a project (its own, else the nearest ancestor project's, else the organisation's,
  else the link's default).
- `sources_of` / `carried_by`: which roles also carry a role in a project, and which roles a role carries. `services.rbac`
  reads these wherever it decides who holds a module role.
- `links_of_organization`, `links_of_project`: the links whose modules are in use there; the others are not shown.
- `set_project_link`, `set_organization_link`: validated, audited writes.
- `export_*`, `import_*`, `copy_project_links`: the bundle and template-project forms.

Design decisions:
- A link is resolved on every request and nothing is copied into the grant tables, so switching it off takes effect on
  the next request and leaves no grant behind.
- One direction and one step: a role held through a link carries nothing further, so a person never gains a right two
  modules away that nobody chose.
- A link counts only while both of its roles are in effect in the project (`registry.module_role_in_effect`): switching
  off the module or sub-component of the source role leaves the directly granted roles.
- The settings are sparse overrides, so a nested project follows its nearest ancestor with a choice of its own.
- Links exist only between project-scoped roles.

Dependencies: `modules.registry` (the declarations), `models.module_role`, `services.project_hierarchy`, `services.audit`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.module_role import OrganizationModuleRoleLink, ProjectModuleRoleLink
from app.models.project import Project
from app.modules.registry import (
    ModuleRoleLinkDefinition,
    get_module,
    get_module_registry,
    lookup_memo,
    module_role_in_effect,
    module_role_offered,
)
from app.services.audit import log_event
from app.services.project_hierarchy import get_project_chain_ids

LinkSource = Literal["project", "parent_project", "organization", "default"]

#: Bundle key of a project's or an organisation's own choices.
BUNDLE_KEY = "module_role_links"
_ENTITY_TYPE = "module_role_link_settings"

RoleKey = tuple[str, str]


@dataclass(frozen=True)
class LinkState:
    """The setting of one link as it applies somewhere.

    Attributes:
        enabled: Whether the source roles also carry the linked roles.
        source: The tier that decided it.
    """

    enabled: bool
    source: LinkSource


def link_or_404(
    links: Collection[tuple[str, ModuleRoleLinkDefinition]], module_key: str, link_key: str,
) -> ModuleRoleLinkDefinition:
    """The link of `links` with these keys.

    Args:
        links: The links the caller's organisation or project can use.
        module_key: The declaring module.
        link_key: The link's key in that module.

    Raises:
        HTTPException: 404 when there is none.
    """
    found = next((link for key, link in links if key == module_key and link.key == link_key), None)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role link not found.")
    return found


def declared_links() -> list[tuple[str, ModuleRoleLinkDefinition]]:
    """Every registered link as `(declaring module key, link)`, in registry order."""
    return [(key, link) for key, definition in get_module_registry().items() for link in definition.role_links]


@lookup_memo
def _organization_choices(db: Session, organization_id: uuid.UUID) -> Mapping[RoleKey, bool]:
    """The organisation's own choices, by `(module key, link key)`."""
    return {
        (row.module_key, row.link_key): row.enabled
        for row in db.scalars(  # query-order-ok: a mapping by key
            select(OrganizationModuleRoleLink).where(OrganizationModuleRoleLink.organization_id == organization_id)
        )
    }


@lookup_memo
def _project_choices(db: Session, project_id: uuid.UUID) -> Mapping[RoleKey, bool]:
    """The project's own choices, by `(module key, link key)`."""
    return {
        (row.module_key, row.link_key): row.enabled
        for row in db.scalars(  # query-order-ok: a mapping by key
            select(ProjectModuleRoleLink).where(ProjectModuleRoleLink.project_id == project_id)
        )
    }


def resolve_organization(
    db: Session, organization_id: uuid.UUID, module_key: str, link: ModuleRoleLinkDefinition,
) -> LinkState:
    """The setting a project with no choice of its own or of an ancestor follows."""
    own = _organization_choices(db, organization_id).get((module_key, link.key))
    return LinkState(link.default_enabled, "default") if own is None else LinkState(own, "organization")


def own_project_choice(db: Session, project_id: uuid.UUID, module_key: str, link_key: str) -> bool | None:
    """The project's own choice, or `None` when it follows its ancestors and the organisation."""
    return _project_choices(db, project_id).get((module_key, link_key))


def resolve(
    db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, module_key: str, link: ModuleRoleLinkDefinition,
) -> LinkState:
    """The setting in effect in a project.

    Args:
        db: Active session (read only).
        project_id: The project.
        organization_id: The project's organisation.
        module_key: The module that declares the link.
        link: The link.

    Returns:
        The value and the tier that set it.
    """
    for index, chain_id in enumerate(get_project_chain_ids(db, project_id)):
        own = own_project_choice(db, chain_id, module_key, link.key)
        if own is not None:
            return LinkState(own, "project" if index == 0 else "parent_project")
    return resolve_organization(db, organization_id, module_key, link)


def _applies(
    db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, module_key: str, link: ModuleRoleLinkDefinition,
    role_key: str, source_role_key: str,
) -> bool:
    """Whether one pair of a link counts in the project: both roles are in effect there and the setting is on."""
    return (
        module_role_in_effect(db, project_id, link.source_module_key, source_role_key)
        and module_role_in_effect(db, project_id, module_key, role_key)
        and resolve(db, project_id, organization_id, module_key, link).enabled
    )


def sources_of(
    db: Session, module_key: str, role_key: str, *, organization_id: uuid.UUID, project_id: uuid.UUID,
) -> list[RoleKey]:
    """The roles whose holders also hold `(module_key, role_key)` in the project.

    Args:
        db: Active session (read only).
        module_key: The module that declares the role.
        role_key: The role.
        organization_id: The project's organisation.
        project_id: The project.

    Returns:
        `(module key, role key)` of each source role; empty when no link in effect names the role.
    """
    definition = get_module(module_key)
    if definition is None:
        return []
    return [
        (link.source_module_key, source_role_key)
        for link in definition.role_links
        for linked_role_key, source_role_key in link.roles
        if linked_role_key == role_key
        and _applies(db, project_id, organization_id, module_key, link, role_key, source_role_key)
    ]


def carried_by(
    db: Session, held: Collection[RoleKey], *, organization_id: uuid.UUID, project_id: uuid.UUID,
) -> dict[RoleKey, str]:
    """The roles that the roles in `held` also carry in the project.

    Args:
        db: Active session (read only).
        held: `(module key, role key)` of the roles a person or group was granted.
        organization_id: The project's organisation.
        project_id: The project.

    Returns:
        `(module key, role key)` of each carried role that is not itself in `held`, with what its source roles are
        called (`ModuleRoleLinkDefinition.source_label`).
    """
    granted = set(held)
    carried: dict[RoleKey, str] = {}
    for module_key, link in declared_links():
        for role_key, source_role_key in link.roles:
            role = (module_key, role_key)
            if (link.source_module_key, source_role_key) not in granted or role in granted or role in carried:
                continue
            if _applies(db, project_id, organization_id, module_key, link, role_key, source_role_key):
                carried[role] = link.source_label
    return carried


def links_of_organization(db: Session, organization_id: uuid.UUID) -> list[tuple[str, ModuleRoleLinkDefinition]]:
    """The links an organisation can use: those with at least one pair whose two roles are both offered to it."""
    return [
        (module_key, link) for module_key, link in declared_links()
        if any(
            module_role_offered(db, organization_id, module_key, role_key)
            and module_role_offered(db, organization_id, link.source_module_key, source_role_key)
            for role_key, source_role_key in link.roles
        )
    ]


def links_of_project(db: Session, project_id: uuid.UUID) -> list[tuple[str, ModuleRoleLinkDefinition]]:
    """The links that can apply in a project: those with at least one pair whose two roles are both in effect there."""
    return [
        (module_key, link) for module_key, link in declared_links()
        if any(
            module_role_in_effect(db, project_id, module_key, role_key)
            and module_role_in_effect(db, project_id, link.source_module_key, source_role_key)
            for role_key, source_role_key in link.roles
        )
    ]


def set_project_link(
    db: Session, project: Project, module_key: str, link: ModuleRoleLinkDefinition, enabled: bool | None,
    *, actor_id: uuid.UUID,
) -> None:
    """Sets the project's own choice; `None` follows the nearest ancestor project, then the organisation. Flushed, not
    committed; an unchanged value writes nothing.

    Args:
        db: Active session.
        project: The project.
        module_key: The module that declares the link.
        link: The link.
        enabled: The choice, or `None`.
        actor_id: Who sets it.
    """
    row = db.scalar(select(ProjectModuleRoleLink).where(
        ProjectModuleRoleLink.project_id == project.id, ProjectModuleRoleLink.module_key == module_key,
        ProjectModuleRoleLink.link_key == link.key,
    ))
    before = None if row is None else row.enabled
    if before == enabled:
        return
    if enabled is None:
        db.delete(row)
    elif row is None:
        db.add(ProjectModuleRoleLink(
            project_id=project.id, module_key=module_key, link_key=link.key, enabled=enabled, updated_by=actor_id,
        ))
    else:
        row.enabled, row.updated_by = enabled, actor_id
    _log(db, project.id, module_key, link.key, before, enabled, actor_id, project.organization_id, project.id)
    db.flush()


def set_organization_link(
    db: Session, organization_id: uuid.UUID, module_key: str, link: ModuleRoleLinkDefinition, enabled: bool,
    *, actor_id: uuid.UUID,
) -> None:
    """Sets the organisation's choice, which every project without one of its own or of an ancestor follows. Flushed, not
    committed; an unchanged value writes nothing.

    Args:
        db: Active session.
        organization_id: The organisation.
        module_key: The module that declares the link.
        link: The link.
        enabled: The choice.
        actor_id: Who sets it.
    """
    row = db.scalar(select(OrganizationModuleRoleLink).where(
        OrganizationModuleRoleLink.organization_id == organization_id,
        OrganizationModuleRoleLink.module_key == module_key, OrganizationModuleRoleLink.link_key == link.key,
    ))
    before = None if row is None else row.enabled
    if before == enabled:
        return
    if row is None:
        db.add(OrganizationModuleRoleLink(
            organization_id=organization_id, module_key=module_key, link_key=link.key, enabled=enabled, updated_by=actor_id,
        ))
    else:
        row.enabled, row.updated_by = enabled, actor_id
    _log(db, organization_id, module_key, link.key, before, enabled, actor_id, organization_id, None)
    db.flush()


def _log(
    db: Session, entity_id: uuid.UUID, module_key: str, link_key: str, before: bool | None, after: bool | None,
    actor_id: uuid.UUID, organization_id: uuid.UUID, project_id: uuid.UUID | None,
) -> None:
    """Records a change of a link's setting: `None` stands for following the tier above."""
    log_event(
        db, entity_type=_ENTITY_TYPE, entity_id=entity_id, action="updated", actor_id=actor_id,
        organization_id=organization_id, project_id=project_id,
        detail={"module_key": module_key, "link_key": link_key, "before": before, "after": after},
    )


def _exported(choices: Mapping[RoleKey, bool]) -> dict[str, Any]:
    """A tier's own choices in their bundle form."""
    return {BUNDLE_KEY: [
        {"module_key": module_key, "link_key": link_key, "enabled": enabled}
        for (module_key, link_key), enabled in sorted(choices.items())
    ]}


def export_project(db: Session, project: Project) -> dict[str, Any]:
    """The project's own choices, for its bundle."""
    return _exported(_project_choices(db, project.id))


def export_organization(db: Session, organization_id: uuid.UUID) -> dict[str, Any]:
    """The organisation's own choices, for its bundle."""
    return _exported(_organization_choices(db, organization_id))


def _imported(data: dict[str, Any]) -> dict[RoleKey, bool]:
    """The choices a bundle carries for links registered here; anything else is ignored."""
    known = {(module_key, link.key) for module_key, link in declared_links()}
    rows = data.get(BUNDLE_KEY)
    choices: dict[RoleKey, bool] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("enabled"), bool):
            continue
        key = (str(row.get("module_key")), str(row.get("link_key")))
        if key in known:
            choices[key] = row["enabled"]
    return choices


def import_project(db: Session, project: Project, data: dict[str, Any], *, actor_id: uuid.UUID | None) -> None:
    """Adds a new project's own choices from its bundle; flushed by the caller."""
    for (module_key, link_key), enabled in _imported(data).items():
        db.add(ProjectModuleRoleLink(
            project_id=project.id, module_key=module_key, link_key=link_key, enabled=enabled, updated_by=actor_id,
        ))


def import_organization(db: Session, organization_id: uuid.UUID, data: dict[str, Any], *, actor_id: uuid.UUID | None) -> None:
    """Adds a new organisation's own choices from its bundle; flushed by the caller."""
    for (module_key, link_key), enabled in _imported(data).items():
        db.add(OrganizationModuleRoleLink(
            organization_id=organization_id, module_key=module_key, link_key=link_key, enabled=enabled, updated_by=actor_id,
        ))


def copy_project_links(db: Session, source: Project, target: Project, *, actor_id: uuid.UUID | None) -> None:
    """Gives the new project `target` the own choices of the template project `source`; flushed by the caller."""
    for (module_key, link_key), enabled in _project_choices(db, source.id).items():
        db.add(ProjectModuleRoleLink(
            project_id=target.id, module_key=module_key, link_key=link_key, enabled=enabled, updated_by=actor_id,
        ))
