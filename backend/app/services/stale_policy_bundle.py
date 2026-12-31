"""
Module: services.stale_policy_bundle

Carries the stale record thresholds of a project and of an organisation through a project bundle, an organisation bundle and a
template copy.

Responsibilities:
- Export the tier's rows under `stale_policy`, each with its record type, thresholds, comment switch and the abandon reason by
  name.
- Import them: a row that fails the policy's own validation (a type that is no longer registered, an abandon not later than the
  reminder) is skipped with a warning, and a reason the target organisation lacks is left out with a warning.

Design decisions:
- The reason travels by name, not by id, because the importing organisation has its own list; a name that does not exist falls
  back to the Inactive reason rather than failing the import.
- An import replaces the tier's rows with the bundle's, so a re-import converges on the exported policy; an import into an
  organisation that already exists keeps the rows it has and adds the record types it lacks.
- A bundle is untrusted input: every value is validated by `services.stale_policy.validate_row`, never trusted.

Dependencies: `services.stale_policy`, `models.stale_policy`, `models.record_outcome`.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.record_outcome import EndReasonDefinition
from app.models.stale_policy import OrganizationStalePolicy, ProjectStalePolicy
from app.services import stale_policy
from app.services.bundle_common import BundleImportWarnings

#: The key of the section in `project.json` and `org.json`.
BUNDLE_KEY = "stale_policy"


def _export(
    db: Session, organization_id: uuid.UUID, rows: list[OrganizationStalePolicy | ProjectStalePolicy],
) -> dict[str, list[dict[str, Any]]]:
    """The rows as bundle entries, the abandon reason named."""
    ids = [r.abandon_reason_id for r in rows if r.abandon_reason_id is not None]
    names = {
        reason_id: name for reason_id, name in db.execute(
            select(EndReasonDefinition.id, EndReasonDefinition.name).where(EndReasonDefinition.id.in_(ids))
        )
    } if ids else {}
    return {BUNDLE_KEY: [
        {
            "artefact_type": r.artefact_type, "remind_after_days": r.remind_after_days,
            "abandon_after_days": r.abandon_after_days, "post_comment": r.post_comment,
            "abandon_reason": names.get(r.abandon_reason_id) if r.abandon_reason_id else None,
        }
        for r in rows
    ]}


def export_org(db: Session, organization_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    """The organisation's rows as `{"stale_policy": [...]}`, by record type."""
    return _export(db, organization_id, stale_policy.list_rows(db, organization_id, None))


def export_project(db: Session, project: Project) -> dict[str, list[dict[str, Any]]]:
    """The project's own rows as `{"stale_policy": [...]}`, by record type."""
    return _export(db, project.organization_id, stale_policy.list_rows(db, project.organization_id, project.id))


def _import(
    db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, data: dict[str, Any], actor_id: uuid.UUID,
    warnings: BundleImportWarnings | None, *, keep_existing: bool = False,
) -> None:
    """Writes the bundle's valid rows to the tier: replacing the tier's rows, or only adding for record types that have none
    when `keep_existing` is set."""
    entries = data.get(BUNDLE_KEY)
    if not isinstance(entries, list):
        return
    existing_rows = stale_policy.list_rows(db, organization_id, project_id)
    kept = {row.artefact_type for row in existing_rows} if keep_existing else set()
    if not keep_existing:
        for existing in existing_rows:
            db.delete(existing)
        db.flush()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        artefact_type = str(entry.get("artefact_type", ""))
        if artefact_type in kept:
            continue
        reason_id: uuid.UUID | None = None
        name = entry.get("abandon_reason")
        if name:
            reason_id = db.scalar(select(EndReasonDefinition.id).where(
                EndReasonDefinition.organization_id == organization_id, EndReasonDefinition.name == str(name),
            ))
            if reason_id is None and warnings is not None:
                warnings.add(f"The abandon reason {name!r} of the stale policy for {artefact_type} does not exist and was left out.")
        try:
            stale_policy.set_row(
                db, organization_id=organization_id, project_id=project_id, artefact_type=artefact_type,
                remind_after_days=_as_int(entry.get("remind_after_days")), abandon_after_days=_as_int(entry.get("abandon_after_days")),
                post_comment=bool(entry.get("post_comment")), abandon_reason_id=reason_id, actor_id=actor_id,
            )
        except (HTTPException, ValueError) as error:
            if warnings is not None:
                detail = error.detail if isinstance(error, HTTPException) else str(error)
                warnings.add(f"The stale policy for {artefact_type or 'an unnamed type'} was not imported: {detail}")


def _as_int(value: Any) -> int | None:
    """`value` as an integer; `None` for none or for something that is not a whole number."""
    if isinstance(value, bool):
        return None
    try:
        return None if value in (None, "") else int(value)
    except (TypeError, ValueError):
        return None


def import_org(
    db: Session, organization_id: uuid.UUID, data: dict[str, Any], actor_id: uuid.UUID,
    warnings: BundleImportWarnings | None, *, keep_existing: bool = False,
) -> None:
    """Writes the bundle's rows to the organisation (flushed, audited, not committed); `keep_existing` leaves the record
    types that already have a row as they are."""
    _import(db, organization_id, None, data, actor_id, warnings, keep_existing=keep_existing)


def import_project(
    db: Session, project: Project, data: dict[str, Any], actor_id: uuid.UUID, warnings: BundleImportWarnings | None,
) -> None:
    """Replaces the project's own rows with the bundle's (flushed, audited, not committed)."""
    _import(db, project.organization_id, project.id, data, actor_id, warnings)
