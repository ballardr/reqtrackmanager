"""
Module: services.artefact_changes

Tells interested modules that an artefact changed, so a dependent can be flagged for a human to re-judge
(detection and notification, not automatic rewriting). Risk Management uses it to mark a treatment verdict
for reassessment when the requirement mitigating a risk changes.

Responsibilities: `notify_record_deleted` tells modules a record is being deleted for good;
`notify_artefact_changed` hands an `ArtefactChange` to the
`on_artefact_changed` hook of each module concerned, inside the caller's transaction; `modules_affected` asks which modules have something resting
on a set of records; `requirement_content_changed` says whether a new requirement version altered what it says (not
owner, review date or status).

Design decisions:
- A generic hook on `ModuleDefinition`, not an import of a module (Modular Feature System Boundary).
- Hooks run synchronously and must not commit, so a change and its flags are one atomic unit. A hook that
  raises is logged and skipped, so a dependent's bookkeeping never fails the triggering edit.
- Content edits of every other type are found and announced by `services.content_changes`.
- Only content edits, archival, withdrawal and reinstatement raise the hook; status, owner and review-date edits do not, so flags stay
  rare enough to merit attention.

Dependencies: `app.modules.registry`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy.orm import Session

from app.modules.registry import ArtefactChange, RecordRef, get_module_registry

logger = logging.getLogger(__name__)

#: The requirement version fields whose change can invalidate something that depends on it.
REQUIREMENT_CONTENT_FIELDS: tuple[str, ...] = ("name", "description", "reasoning", "clarification", "level")


def modules_affected(db: Session, refs: set[RecordRef]) -> dict[str, set[RecordRef]]:
    """Which modules have something resting on which of `refs`, asked once per module however many records there are.

    Args:
        db: The changing session (read only).
        refs: The changed records, as `(artefact type, id)`.

    Returns:
        `{module key: its records}`; a module with a hook and no `artefact_dependents` gets every record, and one with
        nothing resting on them is left out.
    """
    affected: dict[str, set[RecordRef]] = {}
    for definition in get_module_registry().values():
        if definition.on_artefact_changed is None:
            continue
        found = refs if definition.artefact_dependents is None else definition.artefact_dependents(db, refs) & refs
        if found:
            affected[definition.key] = found
    return affected


def notify_artefact_changed(db: Session, change: ArtefactChange, only: Collection[str] | None = None) -> None:
    """Calls the `on_artefact_changed` hook of each module that has something resting on the changed record.

    Does not commit. A hook that raises is logged and skipped so the change that
    triggered it still goes through.

    Args:
        db: The caller's session (the hooks join its transaction).
        change: What changed.
        only: The keys of the modules to tell, when the caller has asked for many records at once (`modules_affected`);
            asked here when omitted.
    """
    if only is None:
        only = modules_affected(db, {(change.artefact_type, change.artefact_id)})
    for definition in get_module_registry().values():
        if definition.on_artefact_changed is None or definition.key not in only:
            continue
        try:
            with db.begin_nested():
                definition.on_artefact_changed(db, change)
        except Exception:  # noqa: BLE001 - a dependent's bookkeeping must not fail the triggering edit
            logger.exception("Module %r on_artefact_changed hook failed for %s %s",
                             definition.key, change.artefact_type, change.artefact_id)


def notify_record_deleted(db: Session, artefact_type: str, artefact_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """Calls every registered module's `on_record_deleted` hook for a record being deleted for good.

    Does not commit. A hook that raises fails the deletion, so no module is left referring to a record that is gone.

    Args:
        db: The deleting transaction's session.
        artefact_type: The deleted record's registered type.
        artefact_id: Its id.
        actor_id: Who deletes it.
    """
    for definition in get_module_registry().values():
        if definition.on_record_deleted is not None:
            definition.on_record_deleted(db, artefact_type, artefact_id, actor_id)


def requirement_content_changed(previous: Any, updated: Any) -> list[str]:
    """The `REQUIREMENT_CONTENT_FIELDS` that differ between two requirement versions.

    Args:
        previous: The version being replaced.
        updated: The new version.

    Returns:
        The names of the changed fields, in declaration order (empty if none).
    """
    return [f for f in REQUIREMENT_CONTENT_FIELDS if getattr(previous, f) != getattr(updated, f)]
