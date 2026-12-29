"""
Module: schemas.type_vocabulary

Response/request schemas for a project's view of a two-tier type vocabulary
(`services.type_vocabulary.TypeVocabulary`), shared by every typed module
artefact's routers (Persona, Stakeholder, Risk): the org-level type CRUD, and a
project's merged effective list, creating a project-local type and overriding
an org type there.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel

from app.models.requirement_type import RequirementTypeDefinition
from app.schemas.names import name_of

#: Every type list's name columns, at both tiers, have one length, so one list's column bounds them all.
TypeName = Annotated[str, name_of(RequirementTypeDefinition.name)]


class OrgTypeCreate(BaseModel):
    """Create payload for an org type."""
    name: TypeName


class OrgTypeUpdate(BaseModel):
    """Partial update of an org type: rename and/or (de)activate."""
    name: TypeName | None = None
    is_active: bool | None = None


class OrgTypeOut(BaseModel):
    """An org-scoped org type definition (e.g. `PersonaTypeDefinition`) row."""

    model_config = {"from_attributes": True}

    id: UUID
    organization_id: UUID
    name: str
    sort_order: int
    is_active: bool


class EffectiveTypeOut(BaseModel):
    """One row of a project's merged type list (`type_vocabulary.EffectiveType`)."""

    model_config = {"from_attributes": True}

    id: UUID
    name: str
    display_order: int
    is_enabled: bool
    source: str


class ProjectTypeCreate(BaseModel):
    """Create payload for a project-local type."""
    name: TypeName
    display_order: int | None = None


class ProjectTypeOverrideUpdate(BaseModel):
    """Partial override of a type in one project: rename, reorder and/or enable/disable."""
    name: TypeName | None = None
    display_order: int | None = None
    is_enabled: bool | None = None


class ProjectTypeOut(BaseModel):
    """A raw project type row (override or project-local)."""

    model_config = {"from_attributes": True}

    id: UUID
    project_id: UUID
    org_type_id: UUID | None
    name_override: str | None
    display_order_override: int | None
    is_enabled: bool


class HiddenTypeOut(BaseModel):
    """An organisation type a project has hidden (can be restored)."""

    model_config = {"from_attributes": True}

    id: UUID
    name: str


class RestoreTypesRequest(BaseModel):
    """Which hidden organisation types to show again; `None` restores every one."""
    org_type_ids: list[UUID] | None = None


class RestoreTypesOut(BaseModel):
    """The organisation types shown again by a restore."""
    restored: list[HiddenTypeOut]
