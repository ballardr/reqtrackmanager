"""
Module: modules.decisions.comparisons.baseline_snapshot

What a baseline (`services.baseline`) holds of the project's options comparisons: each as a self-contained copy of its content,
parts and conclusion.

Design decisions:
- A snapshot is the comparison's project bundle entry, so it cannot drift from the export, without the people it names and
  the keys a bundle uses to find records.
- A named record is written as its type, and its code when the project owns it, so a baseline never discloses a record that
  some of its readers may not view. A part named by a record's code and title keeps the code, because a baseline outlives the
  record and the title may name a person.
- Evaluators' scores that are withheld are not in the bundle entry, and so not in a baseline.
- A comparison belongs to no component, so a component's own baseline holds none.

Dependencies: `export`, `modules.registry`.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.project import Project
from app.modules.decisions.comparisons import export
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, COMPARISON_MANAGE_PERMISSION
from app.modules.registry import BaselineSnapshotContext, BaselineSnapshotProvider, BaselineSnapshotRecord
from app.services.ended_filter import live_flat

#: Keys of a bundle entry that may name a person, find a record in a bundle or say nothing about the content.
_DROPPED = frozenset({"ref", "owner", "moderator", "link_key", "created_at", "file_ref", "review", "evaluator", "withdrawn_reason", "versions"})
_NAMING = frozenset({"record", "sources", "evidence"})


def _named(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: entry[key] for key in ("type", "code") if entry.get(key)}


def _content(value: Any) -> Any:
    """A copy of exported data as a baseline holds it."""
    if isinstance(value, list):
        return [_content(item) for item in value]
    if not isinstance(value, dict):
        return value
    kept: dict[str, Any] = {}
    for key, item in value.items():
        if key in _DROPPED or key.endswith("_email"):
            continue
        if key in _NAMING:
            kept[key] = [_named(found) for found in item] if isinstance(item, list) else _named(item)
        else:
            kept[key] = _content(item)
    if any(value.get(key) for key in ("record", "sources")) and isinstance(kept.get("label"), str):
        kept["label"] = leading_code(kept["label"]) or kept["label"]
    return kept


def _live(project: Project) -> Any:
    return (
        select(OptionsComparison.id, OptionsComparison.unique_code)
        .where(OptionsComparison.project_id == project.id, live_flat(COMPARISON_ARTEFACT_TYPE, OptionsComparison.status))
        .order_by(OptionsComparison.unique_code, OptionsComparison.id)
    )


def _ids(db: Session, project: Project, context: BaselineSnapshotContext) -> list[UUID]:
    """The project's comparisons that are neither withdrawn nor abandoned."""
    return [] if context.component_id is not None else [record_id for record_id, _ in db.execute(_live(project))]


def _snapshot(db: Session, project: Project, context: BaselineSnapshotContext) -> list[BaselineSnapshotRecord]:
    """The content of the same comparisons."""
    if context.component_id is not None:
        return []
    entries = {entry["ref"]: entry for entry in export.export_project(db, project, {})[export.RECORDS_KEY]}
    return [
        BaselineSnapshotRecord(item_id=record_id, content={"unique_code": code, **_content(entries[code])})
        for record_id, code in db.execute(_live(project)) if code in entries
    ]


COMPARISON_SNAPSHOTS = BaselineSnapshotProvider(snapshot=_snapshot, ids=_ids, permission=COMPARISON_MANAGE_PERMISSION)
