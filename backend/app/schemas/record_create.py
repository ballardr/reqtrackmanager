"""
Module: schemas.record_create

Request and response of `POST /projects/{project_id}/artefacts/{artefact_type}`: a record created with its links.

Design decisions:
- `fields` is the body of the record type's own create route, which validates it; this schema does not repeat it.

External dependencies: Pydantic, `schemas.artefact_links`.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.artefact_links import MAX_BULK_LINKS, ArtefactLinkCreate, ArtefactLinkOut


class RecordWithLinksCreate(BaseModel):
    """A record to create and the links to make from it, stored together or not at all."""

    fields: dict[str, Any]
    links: list[ArtefactLinkCreate] = Field(default_factory=list, max_length=MAX_BULK_LINKS)


class RecordWithLinksOut(BaseModel):
    """The new record, as its type's own create returns it, and its links."""

    record: dict[str, Any]
    links: list[ArtefactLinkOut]
