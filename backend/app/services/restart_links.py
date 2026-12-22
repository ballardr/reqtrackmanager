"""
Module: services.restart_links

Carries the links of a Withdrawn record to the new record its Restart makes.

Responsibilities:
- `carry_links`: for every typed link the Withdrawn record has, in both directions, make the same link on the copy through the
  generic link-authoring service, so the link rules, the nesting scope, the link gate and the audit event apply as for a link
  a person adds by hand, and note on it where it was copied from (a carried-over link reads as inherited until a person confirms it).

Design decisions:
- Only links the person may see and make are carried: the far record must be visible to them, and a refusal of the
  authoring service (no link right, a rule that forbids the pair, a closed project) skips that link, never the Restart.
- A structural link (no link type, or a type with its own action such as Supersedes) is not carried: its own action owns it, and
  copying it would repeat a membership or a replacement that belongs to the old record.
- The Withdrawn record keeps its links and their review marks, so a record that depends on it is still told it was withdrawn.

Dependencies: `services.link_authoring`, `services.relationships`, `models.requirement_link_type`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.services.link_authoring import create_link_for_artefact


@dataclass(frozen=True)
class CarriedLinks:
    """How many links a Restart carried.

    Attributes:
        copied: Links made on the copy.
        skipped: Links not made (structural, or refused for this person).
    """

    copied: int
    skipped: int


def carry_links(
    db: Session, user: User, project: Project, artefact_type: str, source_id: uuid.UUID, copy_id: uuid.UUID, source_code: str,
) -> CarriedLinks:
    """Makes the Withdrawn record's typed links on its copy.

    Args:
        db: Active session (not committed).
        user: The person restarting the record.
        project: The record's project.
        artefact_type: The record type of both records.
        source_id: The Withdrawn record.
        copy_id: The new record.
        source_code: The Withdrawn record's code (bare), for the note.

    Returns:
        The counts of links made and skipped.
    """
    links = db.scalars(
        select(ArtefactLink).where(
            or_(
                (ArtefactLink.source_type == artefact_type) & (ArtefactLink.source_id == source_id),
                (ArtefactLink.target_type == artefact_type) & (ArtefactLink.target_id == source_id),
            )
        ).order_by(ArtefactLink.created_at, ArtefactLink.id)
    ).all()
    dedicated = {
        row.id for row in db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.dedicated_endpoint.is_(True))
        )
    }
    note = f"Copied from {source_code}"[:200]
    copied = skipped = 0
    for link in links:
        if link.link_type_id is None or link.link_type_id in dedicated:
            skipped += 1
            continue
        outgoing = link.source_type == artefact_type and link.source_id == source_id
        other_type, other_id = (link.target_type, link.target_id) if outgoing else (link.source_type, link.source_id)
        other_project_id = link.target_project_id if outgoing else link.source_project_id
        if (other_type, other_id) == (artefact_type, source_id):
            skipped += 1
            continue
        try:
            with db.begin_nested():
                created = create_link_for_artefact(
                    db, project=project, user_id=user.id, artefact_type=artefact_type, artefact_id=copy_id,
                    link_type_id=link.link_type_id, outgoing=outgoing, other_type=other_type, other_id=other_id,
                    other_project_id=other_project_id if other_project_id not in (None, project.id) else None,
                )
                created.link.note = note
        except HTTPException:
            skipped += 1
            continue
        copied += 1
    return CarriedLinks(copied=copied, skipped=skipped)
