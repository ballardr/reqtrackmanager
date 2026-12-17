"""
Module: services.record_ratings

The rating or score a module gives its records, for a report or screen in another module to show beside a linked record.

Responsibilities:
- `rating_texts`: a short rating text per record of one type, from the owning module's `RecordRatingProvider`.

Design decisions:
- The caller names only records the person may already view; this service adds no visibility rule.
- Nothing is shown for a type with no provider or a record with no rating, so a report degrades to "no rating" and a
  module's scoring stays its own concern (no import of one module's code by another).

Dependencies: `modules.registry` (`get_record_rating_providers`).
"""

from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.registry import get_record_rating_providers


def rating_texts(
    db: Session, project: Project, artefact_type: str, record_ids: Collection[uuid.UUID],
) -> dict[uuid.UUID, str]:
    """The rating text of each record that has one.

    Args:
        db: Database session (read only).
        project: The project the records belong to (the one the caller reads from).
        artefact_type: The registered type of every record.
        record_ids: Records the caller may view.

    Returns:
        `{record id: text}`; empty when the type has no provider or no record is rated.
    """
    provider = get_record_rating_providers().get(artefact_type)
    if provider is None or not record_ids:
        return {}
    return dict(provider(db, project, record_ids))
