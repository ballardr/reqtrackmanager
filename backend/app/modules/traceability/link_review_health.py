"""
Module: modules.traceability.link_review_health

The governance health figure for links marked for review: how many links of the project's records point at a record that
left force and have not been confirmed, replaced or removed.

Responsibilities:
- `measure_links_to_review`: the count, as an outstanding figure (`HealthProvider.kind == "outstanding"`).
- `PROVIDER`: the registration `module.py` lists.

Design decisions:
- The figure is a count only, never a code or a title, so it shows to every member of the project (`open_to_members`); the
  Links panel of each record names what is marked, under that record's own visibility rules.
- A link carries no project of its own when both ends share one, so the count goes through the project's records: the record
  types that hold a marked link anywhere are found first, and only those types are listed for the project.
- Nothing is read for a project when no link in the database is marked.

Dependencies: `models.relationship`, `services.link_review`, `services.record_summaries`, `modules.seams`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.relationship import ArtefactLink
from app.modules.registry import summary_is_dropped
from app.modules.seams import HealthMeasure, HealthProvider
from app.modules.traceability._shared import REVIEW_POLICIES
from app.services import link_review, record_summaries

#: The audit entity type whose events change the figure (a link confirmed, removed or made).
AUDIT_ENTITY_TYPE = "artefact_link"


def measure_links_to_review(db: Session, project_id: uuid.UUID) -> HealthMeasure | None:
    """The links of the project's records that wait for review.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        A measure whose `outstanding` is the number of marked links held by the project's own live records.
    """
    dependants: set[str] = set()
    for end, own_type, other_type in db.execute(  # query-order-ok: fills a set of types
        select(ArtefactLink.review_end, ArtefactLink.source_type, ArtefactLink.target_type)
        .where(ArtefactLink.review_end.is_not(None)).distinct()
    ):
        dependants.add(own_type if end == "target" else other_type)
    count = 0
    for artefact_type in sorted(dependants):
        ids = [s.id for s in record_summaries.list_summaries(db, project_id, artefact_type) if not summary_is_dropped(artefact_type, s)]
        count += sum(len(links) for links in link_review.marked_links_of(db, artefact_type, ids).values())
    return HealthMeasure(total=count, done=0)


PROVIDER = HealthProvider(
    key="links_to_review", label="Links to review", artefact_type=AUDIT_ENTITY_TYPE, kind="outstanding",
    measure=measure_links_to_review, sub_component=REVIEW_POLICIES, open_to_members=True,
)
