"""
Module: services.project_configuration

How a project is configured, as one read: which sections exist for a caller, which the caller may read and their effective
values.

Responsibilities:
- `available_sections`: the core and module sections that apply to a project (a module's only while it and the section's
  sub-component are in effect), each with whether the caller may read it.
- `build_configuration`: reads the requested sections; a section the caller may not read is named in `withheld` with its
  reason, never silently missing.
- `section_reader`/`vocabulary_values`: small helpers a section's `read` uses.

Design decisions:
- A section repeats the permission of the existing screen or route read it summarises (`ConfigurationSection.access`),
  so this read never shows more than the matching route would; `tests/test_project_configuration.py` compares the two.
- A module adds sections only through `ModuleDefinition.configuration_sections`; core never names a module's table.
- Values are effective ones (inheritance resolved, hidden organisation defaults left out). A section lists named fields,
  never a settings row, so no secret, credential or integration setting can leak through a column added later.
- Read only; nothing here writes or audits.

Dependencies: `app.modules.registry`, `app.services.rbac`, the core sections in `app.routers.project_configuration_sections`.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_configuration_sections, get_module_registry, is_module_enabled_for_project
from app.modules.seams import ConfigurationAccess, ConfigurationScope, ConfigurationSection
from app.services.rbac import can_manage_project_settings, get_effective_project_roles
from app.services.type_vocabulary import TypeVocabulary

#: Why a section is withheld, by the access it needs.
_WITHHELD_REASON: dict[str, str] = {
    "view": "Reading this needs a role in the project.",
    "view_or_manage": "Reading this needs a role in the project or the right to manage its settings.",
    "manage": "Reading this needs the right to manage the project's settings.",
}


def to_json(value: Any) -> Any:
    """Turns a response model, a list or a mapping of them into plain JSON values (UUIDs and dates as text, enums as their value).

    Args:
        value: A pydantic model, a list, a mapping or a plain value.

    Returns:
        The same structure with every model dumped in JSON mode.
    """
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list | tuple):
        return [to_json(v) for v in value]
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    return value


def vocabulary_values(db: Session, project: Project, vocabulary: TypeVocabulary) -> list[dict[str, Any]]:
    """A typed list as the project sees it: the organisation's entries with overrides applied and hidden ones left out,
    plus the project's own (or the nearest ancestor's).

    Args:
        db: The session.
        project: The project.
        vocabulary: The list.

    Returns:
        One mapping per entry (`name`, `enabled`, `source`, `order`) in picker order. The list's extra columns are left
        out: an extra column may be a link template, which is integration configuration.
    """
    return [
        {"name": e.name, "enabled": e.is_enabled, "source": e.source, "order": e.display_order}
        for e in vocabulary.resolve_effective(db, project.id, project.organization_id)
    ]


def may_read(scope: ConfigurationScope, access: ConfigurationAccess) -> bool:
    """Whether the caller holds the permission a section needs.

    Args:
        scope: The project and the caller.
        access: The access the section declares.

    Returns:
        True when the caller has a project role (`view`), a role or the right to manage settings (`view_or_manage`) or the
        right to manage settings (`manage`).
    """
    user: User = scope.user
    if access == "manage":
        return can_manage_project_settings(scope.db, user, scope.project)
    if get_effective_project_roles(scope.db, user.id, scope.project.id):
        return True
    return access == "view_or_manage" and can_manage_project_settings(scope.db, user, scope.project)


def _core_sections() -> list[tuple[str | None, ConfigurationSection]]:
    """The core sections, imported when first needed (they read through the route modules)."""
    from app.routers.project_configuration_sections import CORE_SECTIONS

    return [(None, s) for s in CORE_SECTIONS]


def _section_id(module_key: str | None, section: ConfigurationSection) -> str:
    """The address of a section: its key, prefixed `<module key>.` for a module's."""
    return section.key if module_key is None else f"{module_key}.{section.key}"


def available_sections(scope: ConfigurationScope) -> list[tuple[str, ConfigurationSection]]:
    """The sections that apply to the project, in a stable order: core first, then each module's in registry order.

    A module's section is left out while the module (or the section's sub-component) is not in effect for the project, as
    the module's own screens are.

    Args:
        scope: The project and the caller.

    Returns:
        `(address, section)` pairs.
    """
    from app.modules.registry import is_module_subcomponent_enabled

    found = [(_section_id(None, s), s) for _, s in _core_sections()]
    registry = get_module_registry()
    for module_key, section in get_configuration_sections():
        if module_key not in registry or not is_module_enabled_for_project(scope.db, scope.project.id, module_key):
            continue
        if section.sub_component is not None and not is_module_subcomponent_enabled(
            scope.db,
            scope.project.id,
            module_key,
            section.sub_component,
        ):
            continue
        found.append((_section_id(module_key, section), section))
    return found


def build_configuration(db: Session, user: User, project: Project, requested: list[str] | None) -> dict[str, Any]:
    """Reads a project's configuration.

    Args:
        db: The session (read only).
        user: The caller.
        project: The project.
        requested: The section addresses to read, or `None` for every section the caller may read.

    Returns:
        `{"project", "sections", "withheld", "available"}`: the values of each readable requested section; each requested
        section the caller may not read with its reason; and every section of the project with its name, description and
        whether the caller may read it.

    Raises:
        ValueError: When a requested address is not a section of the project; the message lists the valid ones.
    """
    scope = ConfigurationScope(db=db, user=user, project=project)
    sections = available_sections(scope)
    by_id = dict(sections)
    if requested is not None:
        unknown = [r for r in requested if r not in by_id]
        if unknown:
            raise ValueError(f"Unknown section {', '.join(sorted(unknown))}. Sections: {', '.join(by_id)}.")
    wanted = [(i, by_id[i]) for i in dict.fromkeys(requested)] if requested is not None else sections
    allowed = {i: may_read(scope, s.access) for i, s in sections}
    values: dict[str, Any] = {}
    withheld: list[dict[str, str]] = []
    for address, section in wanted:
        if allowed[address]:
            values[address] = to_json(section.read(scope))
        else:
            withheld.append({"section": address, "reason": _WITHHELD_REASON[section.access]})
    return {
        "project": {"id": str(project.id), "code": project.code, "name": project.name},
        "sections": values,
        "withheld": withheld,
        "available": [{"section": i, "name": s.name, "description": s.description, "readable": allowed[i]} for i, s in sections],
    }
