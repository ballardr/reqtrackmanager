"""
Module: services.link_ends

The far ends of many records' links, read together: for each record, what is at the other end of each of its links and
which of those records still exist.

Responsibilities:
- Return one `LinkEnd` per live link per record asked about (`link_ends`), dropping a cross-level link whose two
  projects are no longer in one nesting chain.
- Say which of those far records exist and are not archived (`existing_ends`).

Design decisions:
- One statement reads the links of every record, and one per far record type and project reads the far records, so
  the cost grows with the types and projects linked to and never with the records.
- A link to a record that is archived, removed or of a module that is off traces to nothing, so it counts as no link.
- Nothing here checks permissions: a caller that names a far record to a person authorises it first.

Dependencies: `services.relationships`, `services.link_nesting`, `services.record_summaries`.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.relationship import ArtefactLink
from app.services import record_summaries
from app.services.link_nesting import is_link_live
from app.services.relationships import get_links_touching_many


@dataclass(frozen=True)
class LinkEnd:
    """One link of one record, seen from that record.

    Attributes:
        record_id: The record asked about.
        outgoing: Whether the record is the link's source.
        other_type: The record type at the other end.
        other_id: The record at the other end.
        other_project_id: The project of the other end for a cross-level link, `None` for a link within one project.
        link: The stored link.
    """

    record_id: uuid.UUID
    outgoing: bool
    other_type: str
    other_id: uuid.UUID
    other_project_id: uuid.UUID | None
    link: ArtefactLink


def link_ends(db: Session, artefact_type: str, record_ids: Sequence[uuid.UUID]) -> list[LinkEnd]:
    """Every live link of the records, one entry per record and link (a link between two of them gives two).

    Args:
        db: Active session (read only).
        artefact_type: The type of every record.
        record_ids: The records.

    Returns:
        The entries in the order the links were made.
    """
    wanted = set(record_ids)
    if not wanted:
        return []
    chains: dict[uuid.UUID, list[uuid.UUID]] = {}
    found: list[LinkEnd] = []
    for link in get_links_touching_many(db, {artefact_type: sorted(wanted)}):
        if not is_link_live(db, link, chains):
            continue
        if link.source_type == artefact_type and link.source_id in wanted:
            found.append(
                LinkEnd(link.source_id, True, link.target_type, link.target_id, link.target_project_id, link)
            )
        if link.target_type == artefact_type and link.target_id in wanted:
            found.append(
                LinkEnd(link.target_id, False, link.source_type, link.source_id, link.source_project_id, link)
            )
    return found


def existing_ends(db: Session, project_id: uuid.UUID, ends: Collection[LinkEnd]) -> set[tuple[str, uuid.UUID]]:
    """The `(type, id)` pairs among the far ends that exist in their project and are not archived.

    Args:
        db: Active session (read only).
        project_id: The project of the records the links were read for.
        ends: The entries from `link_ends`.
    """
    grouped: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
    for end in ends:
        grouped[(end.other_type, end.other_project_id or project_id)].add(end.other_id)
    existing: set[tuple[str, uuid.UUID]] = set()
    for (other_type, other_project), ids in grouped.items():
        if not record_summaries.has_summaries(other_type):
            continue
        summaries = record_summaries.read_summaries(db, other_project, other_type, sorted(ids))
        existing.update((other_type, i) for i, summary in summaries.items() if not summary.is_archived)
    return existing
