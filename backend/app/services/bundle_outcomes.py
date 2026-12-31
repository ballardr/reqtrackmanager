"""
Module: services.bundle_outcomes

Carries how records left force (the `record_outcomes` overlay of `services.withdrawal`) through a project bundle and an
organisation bundle, whichever modules own the records.

Responsibilities:
- Export: the overlay of every record the export stamped for links (`bundle_record_links.link_key`), keyed by that key,
  with the reason, the note, the successor (named by key) and the state a Reinstate restores.
- Import: for each entry whose record this import created and which is in a state of the matching kind (Withdrawn, or
  Rejected with a successor), write the overlay again, with the successor resolved to the record this import created.

Design decisions:
- One generic section, never a per-module piece: the overlay table is shared, so a module adds nothing to carry it.
- An import never changes a record's state. An entry for a record that is not in a withdrawn (or rejected) state is
  ignored, so an imported overlay can neither bypass an approval gate nor describe a state the record is not in.
- A template copy does not carry it: its records start as drafts, so there is nothing to describe.
- The reason travels as its kind and the name it carried; the importing organisation's definitions are not matched, so a
  renamed or deleted reason cannot make an import fail. A bundle is untrusted input: a kind outside the closed set is dropped.

Dependencies: `models.record_outcome`, `modules.registry` (lifecycle definitions), `services.bundle_record_links`.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.record_outcome import OUTCOME_NOTE_LIMIT, RecordOutcome
from app.models.user import User
from app.modules.registry import STATE_KIND_ABANDONED, STATE_KIND_REJECTED, STATE_KIND_WITHDRAWN, get_lifecycles
from app.services.bundle_common import BundleImportWarnings
from app.services.bundle_record_links import Collected, Restored
from app.services.end_reasons import REASON_KINDS

#: The section of `project.json` and of `org.json`.
PROJECT_SECTION = "record_outcomes"
ORG_SECTION = "org_record_outcomes"
_END_KINDS = (STATE_KIND_WITHDRAWN, STATE_KIND_REJECTED, STATE_KIND_ABANDONED)


def export_record_outcomes(db: Session, collected: Collected) -> list[dict[str, Any]]:
    """The overlays of the stamped records.

    Args:
        db: Active session (read only).
        collected: What the export stamped, as `{artefact type: ids}`.

    Returns:
        One entry per overlay, in a number of statements that depends on the types involved and not on the records.
    """
    entries: list[dict[str, Any]] = []
    governed = get_lifecycles()
    for artefact_type in sorted(collected.records):
        ids = collected.records[artefact_type]
        if not ids or artefact_type not in governed:
            continue
        rows = db.scalars(
            select(RecordOutcome)
            .where(RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id.in_(ids))
            .order_by(RecordOutcome.created_at, RecordOutcome.id)
        )
        for row in rows:
            successor = None
            if row.successor_type and row.successor_id and row.successor_id in collected.records.get(row.successor_type, ()):
                successor = {"type": row.successor_type, "key": str(row.successor_id)}
            entries.append({
                "type": artefact_type, "key": str(row.artefact_id), "end_kind": row.end_kind,
                "reason_kind": row.reason_kind, "reason_name": row.reason_name, "note": row.note,
                "successor": successor, "previous_state": row.previous_state,
            })
    return entries


def _text(value: Any, limit: int) -> str | None:
    """`value` as a bounded string, or `None` for anything else."""
    return value[:limit] if isinstance(value, str) and value else None


def import_record_outcomes(
    db: Session, restored: Restored, entries: Any, *, project: Project | None, organization_id: uuid.UUID,
    current_user: User, warnings: BundleImportWarnings | None,
) -> None:
    """Writes the overlays of the records an import created.

    Args:
        db: Active session; rows are flushed, not committed.
        restored: What the import created.
        entries: `export_record_outcomes` output, untrusted.
        project: The importing project, or `None` for the organisation's own records.
        organization_id: The target organisation.
        current_user: The importing user, recorded as the person who made the move.
        warnings: Told how many entries described a record that is not in a matching state; `None` where that is expected.
    """
    if not isinstance(entries, list) or not entries:
        return
    lifecycles = get_lifecycles()
    skipped = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        artefact_type, key = entry.get("type"), entry.get("key")
        found = lifecycles.get(artefact_type) if isinstance(artefact_type, str) else None
        record_id = (
            restored.find(artefact_type, key)
            if found is not None and isinstance(artefact_type, str) and isinstance(key, str) else None
        )
        end_kind = entry.get("end_kind")
        if found is None or record_id is None or end_kind not in _END_KINDS:
            continue
        definition = found[1]
        access = definition.access
        state = access.current(db, record_id) if access is not None else None
        if state is None or definition.state_kinds.get(state) != end_kind:
            skipped += 1
            continue
        if db.scalar(select(RecordOutcome.id).where(
            RecordOutcome.artefact_type == artefact_type, RecordOutcome.artefact_id == record_id,
        )) is not None:
            continue
        successor = entry.get("successor")
        successor_type = successor_id = None
        if isinstance(successor, dict) and isinstance(successor.get("type"), str) and isinstance(successor.get("key"), str):
            successor_id = restored.find(successor["type"], successor["key"])
            successor_type = successor["type"] if successor_id is not None else None
        kind = entry.get("reason_kind")
        db.add(RecordOutcome(
            artefact_type=artefact_type, artefact_id=record_id,
            project_id=None if project is None else project.id, organization_id=organization_id if project is None else None,
            end_kind=end_kind, reason_kind=kind if kind in REASON_KINDS else None,
            reason_name=_text(entry.get("reason_name"), 100), note=_text(entry.get("note"), OUTCOME_NOTE_LIMIT),
            successor_type=successor_type, successor_id=successor_id,
            previous_state=_text(entry.get("previous_state"), 40), acted_by=current_user.id,
        ))
    db.flush()
    if skipped and warnings is not None:
        warnings.add(f"{skipped} withdrawal record(s) were not restored because the record is not withdrawn after the import.")
