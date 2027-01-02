"""
Module: schemas.record_rights

Response model of `GET .../artefacts/{artefact_type}/{artefact_id}/rights`, in a project and in an organisation.

Responsibilities:
- Carry what the caller may do to one record (`services.record_rights`).

External dependencies: pydantic.
"""

from __future__ import annotations

from pydantic import BaseModel


class RecordRightsOut(BaseModel):
    """What the caller may do to the record, such as `edit` or `approve`, whatever state it is in."""

    rights: list[str]
