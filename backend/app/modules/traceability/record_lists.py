"""
Module: modules.traceability.record_lists

What traceability matrices add to every record type's lists, exports and record-list reports: one read-only column per
direction of each link type, and the **Orphans only** filter. Neither needs any traceability rule.

Responsibilities:
- Name the link columns a project could show (`columns`) and fill them for a page of records (`values`).
- Say which records are orphans (`orphans`).

Design decisions:
- A column is one phrase of a link type, as the Links panel reads it (a link type's forward name from its source, its
  reverse name from its target), so a renamed link type renames its columns and none is hard-coded. Two link types with
  one phrase share a column.
- A cell names records by code, and only records the viewer can open and may read (`ArtefactResolver`, the Links
  panel's own rule); the others are counted, never named.
- An orphan is a record with no link to any record that exists and is not archived, whatever the link type and whether
  or not it is typed. A link into a parent or child project counts, since it states something about the record and the
  answer names nothing.
- Link names come from every link type of the organisation, so a file exported where a project defines its own type is
  recognised on import wherever the type is used.

Dependencies: `services.link_ends`, `services.link_graph`, `services.codes`, `code_rules`, `modules.registry`,
`modules.seams`.
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.enums import CORE_ARTEFACT_TYPES
from app.models.organization import Organization
from app.models.project import Project
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules import registry
from app.modules.registry import summary_is_dropped
from app.modules.seams import (
    ContributedCell,
    ContributedColumn,
    ContributedReference,
    RecordColumnContributor,
    RecordListFilter,
)
from app.modules.traceability._shared import TRACEABILITY_MATRICES
from app.services.codes import display_code
from app.services.link_ends import LinkEnd, existing_ends, link_ends
from app.services.link_graph import ArtefactResolver
from app.services.list_sort import natural_key

ORPHANS_FILTER = "orphans"
COLUMN_PREFIX = "links_"


def column_key(phrase: str) -> str:
    """The stable column key of a link phrase: `links_derives_from` for **Derives from**."""
    return COLUMN_PREFIX + re.sub(r"[^\w]+", "_", phrase.casefold()).strip("_")


def link_types(db: Session, organization_id: uuid.UUID) -> list[RequirementLinkTypeDefinition]:
    """Every link type of the organisation, project-local ones included, in display order."""
    return list(db.scalars(
        select(RequirementLinkTypeDefinition)
        .where(RequirementLinkTypeDefinition.organization_id == organization_id)
        .order_by(RequirementLinkTypeDefinition.sort_order, RequirementLinkTypeDefinition.forward_name)
    ))


def columns(db: Session, project: Project) -> list[ContributedColumn]:
    """`RecordColumnContributor.columns`: one column per distinct phrase of the organisation's link types, each type's
    forward phrase before its reverse one."""
    found: dict[str, ContributedColumn] = {}
    for link_type in link_types(db, project.organization_id):
        for phrase in (link_type.forward_name, link_type.reverse_name):
            key = column_key(phrase)
            found.setdefault(key, ContributedColumn(key, phrase))
    return list(found.values())


def record_text(
    resolver: ArtefactResolver, project: Project, organization: Organization, summary: registry.ArtefactSummary,
) -> str:
    """A record as a cell names it: its code as this project shows it, or its name for a type with no code."""
    code = leading_code(summary.label)
    if code is None:
        return summary.label
    if summary.organization_id is not None:
        return display_code(code, resolver.organization_code(summary), organization_owned=True)
    return display_code(
        code, resolver.project_code(summary.project_id), own_project_code=project.code,
        enforced=organization.enforce_code_everywhere,
    )


def values(
    db: Session, project: Project, artefact_type: str, record_ids: Sequence[uuid.UUID], user_id: uuid.UUID,
) -> dict[uuid.UUID, dict[str, ContributedCell]]:
    """`RecordColumnContributor.values`: each record's linked records by link phrase, as `user_id` may see them.

    Args:
        db: Active session (read only).
        project: The request project.
        artefact_type: The type of every record.
        record_ids: The records.
        user_id: The viewer.

    Returns:
        `{record id: {column key: cell}}`, holding only records and columns with a typed link.
    """
    ends = [e for e in link_ends(db, artefact_type, record_ids) if e.link.link_type_id is not None]
    organization = db.get(Organization, project.organization_id)
    if not ends or organization is None:
        return {}
    types = {t.id: t for t in link_types(db, project.organization_id)}
    resolver = ArtefactResolver(db, project, user_id, include_related=True)
    wanted: dict[str, set[uuid.UUID]] = defaultdict(set)
    homes: dict[tuple[str, uuid.UUID], uuid.UUID] = {}
    for end in ends:
        wanted[end.other_type].add(end.other_id)
        homes[(end.other_type, end.other_id)] = end.other_project_id or project.id
    resolver.resolve(wanted, homes)

    named: dict[tuple[uuid.UUID, str], dict[tuple[str, uuid.UUID], ContributedReference]] = defaultdict(dict)
    hidden: dict[tuple[uuid.UUID, str], set[tuple[str, uuid.UUID]]] = defaultdict(set)
    for end in ends:
        link_type = types.get(end.link.link_type_id) if end.link.link_type_id is not None else None
        if link_type is None:
            continue
        slot = (end.record_id, column_key(link_type.forward_name if end.outgoing else link_type.reverse_name))
        other = (end.other_type, end.other_id)
        summary = resolver.visible(other)
        if summary is None:
            hidden[slot].add(other)
        elif not summary_is_dropped(artefact_type, summary):
            named[slot][other] = ContributedReference(
                end.other_type, end.other_id, record_text(resolver, project, organization, summary), summary.project_id,
            )

    found: dict[uuid.UUID, dict[str, ContributedCell]] = defaultdict(dict)
    for slot in {*named, *hidden}:
        record_id, key = slot
        references = sorted(named.get(slot, {}).values(), key=lambda r: natural_key(r.text))
        found[record_id][key] = ContributedCell(tuple(references), len(hidden.get(slot, ())))
    return dict(found)


#: The links of a record checked in each round of `orphans`; `None` checks all that are left.
_PROBE_ROUNDS = (1, 4, None)


def orphans(db: Session, project_id: uuid.UUID, artefact_type: str, record_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    """`RecordListFilter.matching`: the records with no link to a record that exists and is not archived."""
    unproven: dict[uuid.UUID, list[LinkEnd]] = defaultdict(list)
    for end in link_ends(db, artefact_type, record_ids):
        unproven[end.record_id].append(end)
    # One existing far record settles a record, so the far records are read a few links per record at a time, core
    # types (one query, no module visibility rules) first.
    for ends in unproven.values():
        ends.sort(key=lambda e: e.other_type not in CORE_ARTEFACT_TYPES)
    linked: set[uuid.UUID] = set()
    for take in _PROBE_ROUNDS:
        if not unproven:
            break
        existing = existing_ends(db, project_id, [e for ends in unproven.values() for e in ends[:take]])
        remaining: dict[uuid.UUID, list[LinkEnd]] = {}
        for record_id, ends in unproven.items():
            if any((e.other_type, e.other_id) in existing for e in ends[:take]):
                linked.add(record_id)
            elif take is not None and len(ends) > take:
                remaining[record_id] = ends[take:]
        unproven = remaining
    return set(record_ids) - linked


def takes_links(artefact_type: str) -> bool:
    """Whether records of the type can be linked at all."""
    return artefact_type in registry.get_linkable_artefact_types()


LINK_COLUMNS = RecordColumnContributor(
    key="link_columns", columns=columns, values=values, applies_to=takes_links, sub_component=TRACEABILITY_MATRICES,
)

ORPHAN_FILTER = RecordListFilter(
    key=ORPHANS_FILTER, label="Orphans only", badge="Orphan",
    description="Records with no link to any record that exists and is not archived.",
    matching=orphans, applies_to=takes_links, sub_component=TRACEABILITY_MATRICES,
)
