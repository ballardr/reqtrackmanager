"""
Module: schemas.module_role_links

Request and response models for the role link settings (`routers.module_role_links`).
"""

from __future__ import annotations

from pydantic import BaseModel

from app.services.role_links import LinkSource


class LinkedRoleOut(BaseModel):
    """One pair of a link.

    Attributes:
        role_key: The role that is also carried.
        role_name: Its display name.
        source_role_key: The role that carries it.
        source_role_name: Its display name.
    """

    role_key: str
    role_name: str
    source_role_key: str
    source_role_name: str


class OrgModuleRoleLinkOut(BaseModel):
    """A role link and the organisation's setting of it.

    Attributes:
        module_key: The module that declares the link.
        link_key: The link's key in that module.
        name: The setting's name.
        description: What it does.
        source_module_key: The module of the source roles.
        source_label: What the source roles are called together.
        roles: The pairs in use.
        enabled: The value that projects follow unless they or an ancestor chose their own.
        source: `organization` when the organisation chose it, else `default`.
    """

    module_key: str
    link_key: str
    name: str
    description: str
    source_module_key: str
    source_label: str
    roles: list[LinkedRoleOut]
    enabled: bool
    source: LinkSource


class ProjectModuleRoleLinkOut(OrgModuleRoleLinkOut):
    """A role link and its setting in a project.

    Attributes:
        enabled: The value in effect in the project.
        source: The tier that set it: `project`, `parent_project`, `organization` or `default`.
        own_enabled: The project's own choice; `None` follows the nearest ancestor project, then the organisation.
        organization_enabled: The organisation's value.
    """

    own_enabled: bool | None = None
    organization_enabled: bool


class OrgModuleRoleLinkSet(BaseModel):
    """Sets the organisation's value of a role link."""

    enabled: bool


class ProjectModuleRoleLinkSet(BaseModel):
    """Sets the project's own value of a role link; `None` follows the nearest ancestor project, then the organisation."""

    enabled: bool | None
