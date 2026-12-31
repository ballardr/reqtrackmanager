"""
Module: services.supersession_links

Records the typed "Supersedes" link between a record that has just ended and the successor named for it, so a withdrawal that
names a replacement leaves the same traceable fact as a supersession made with the type's own action.

Responsibilities:
- `ensure_supersession_link`: create the link from the successor to the ended record, or reuse the one that exists, with its
  audit event, inside the caller's transaction.
- Decide whether the pair has a supersession link type at all: only a pair the organisation's "Supersedes" link type allows
  (its registered seed restrictions, or an administrator's edited ones) is linked; any other pair keeps the successor stored
  on the end overlay only.

Design decisions:
- The link type is the dedicated "Supersedes" type that the modules seed (`ModuleDefinition.link_type_seeds`); this module
  names no module and no record type, so a type gains the link by its module seeding the pair.
- The link is a consequence of the end, which the person was already authorised to make, so it needs no Link permission and
  is not offered to the governance link gate or marked for review, as with every other dedicated Supersedes action.
- Only a successor of the same owner (the same project, or both owned by the organisation) is linked: a link to a record
  of another project of the organisation needs the nesting rules and a view of that project, which the end does not check.
- A link already present (made by the type's own action before the end) is returned unchanged, so a type that creates the
  link first never gets a second one.

Dependencies: `services.link_types`, `services.relationships`, `services.audit`, `modules.registry`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.registry import get_all_link_type_seeds, get_linkable_artefact_types
from app.services.audit import log_event
from app.services.link_type_scope import LinkRuleError
from app.services.link_types import ensure_org_link_type, get_org_link_type
from app.services.relationships import create_link, get_link_between

SUPERSEDES_FORWARD_NAME = "Supersedes"
SUPERSEDES_REVERSE_NAME = "Is superseded by"


@dataclass(frozen=True)
class SupersessionLink:
    """The link between a successor and the record it replaces.

    Attributes:
        link: The link row.
        created: `True` when the call made it, `False` when it already existed.
    """

    link: ArtefactLink
    created: bool


def _seed_allows(seed_types: tuple[str, ...] | None, artefact_type: str) -> bool:
    """Whether a seed restriction list admits a record type (`None` admits every type)."""
    return seed_types is None or artefact_type in seed_types


def _link_type_for(
    db: Session, organization_id: uuid.UUID, successor_type: str, record_type: str,
) -> RequirementLinkTypeDefinition | None:
    """The organisation's "Supersedes" link type when this pair may be linked with it, creating it from its seed on first use.

    An existing type is returned whatever its restrictions (the caller's `create_link` applies them); a missing type is created
    only when a registered seed admits the pair, so an organisation never gains the type for a pair no module declared."""
    existing = get_org_link_type(db, organization_id, SUPERSEDES_FORWARD_NAME)
    if existing is not None:
        return existing
    seed = get_all_link_type_seeds().get(SUPERSEDES_FORWARD_NAME)
    if seed is None or not _seed_allows(seed.allowed_source_types, successor_type) or not _seed_allows(
        seed.allowed_target_types, record_type,
    ):
        return None
    return ensure_org_link_type(db, organization_id, SUPERSEDES_FORWARD_NAME, SUPERSEDES_REVERSE_NAME)


def ensure_supersession_link(
    db: Session, *, actor_id: uuid.UUID, organization_id: uuid.UUID, project_id: uuid.UUID | None,
    record: tuple[str, uuid.UUID], successor: tuple[str, uuid.UUID],
) -> SupersessionLink | None:
    """Creates or reuses the link "successor Supersedes record".

    Args:
        db: Active session; the link and its audit event are added and flushed, not committed.
        actor_id: The person who ended the record.
        organization_id: The organisation that owns both records.
        project_id: The project that owns both records, `None` when the organisation owns them.
        record: `(type, id)` of the record that has ended.
        successor: `(type, id)` of the record named as its replacement.

    Returns:
        The link, or `None` when the pair has no supersession link type (the successor is then only stored on the overlay).
    """
    record_type, record_id = record
    successor_type, successor_id = successor
    linkable = get_linkable_artefact_types()
    if record_type not in linkable or successor_type not in linkable:
        return None
    link_type = _link_type_for(db, organization_id, successor_type, record_type)
    if link_type is None:
        return None
    existing = get_link_between(
        db, source_type=successor_type, source_id=successor_id, target_type=record_type, target_id=record_id,
        link_type_id=link_type.id,
    )
    if existing is not None:
        return SupersessionLink(link=existing, created=False)
    try:
        link = create_link(
            db, source_type=successor_type, source_id=successor_id, target_type=record_type, target_id=record_id,
            link_type_id=link_type.id, created_by=actor_id, project_id=project_id,
        )
    except LinkRuleError:
        return None
    log_event(
        db, entity_type="artefact_link", entity_id=link.id, action="created", actor_id=actor_id,
        organization_id=organization_id, project_id=project_id,
        detail={
            "source_type": link.source_type, "source_id": str(link.source_id), "target_type": link.target_type,
            "target_id": str(link.target_id), "via": "end_state", "link_type_id": str(link_type.id),
        },
    )
    return SupersessionLink(link=link, created=True)
