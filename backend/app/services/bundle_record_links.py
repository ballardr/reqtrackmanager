"""
Module: services.bundle_record_links

Carries every link between records through a project bundle, an organisation bundle and a template copy, whichever
modules own the two ends.

Responsibilities:
- Export: each exporter stamps a record's entry with `link_key`; `export_record_links` then writes the links among the
  stamped records, and between them and records the organisation owns.
- Import: each importer reports the record it created with `restored_record`; `import_record_links` then recreates the
  links whose ends were both restored, once every module has run.
- A record that refers to another module's record in a field of its own writes it with `reference_to` and reads it back
  in a `when_restored` callback.

Design decisions:
- A key is the record's id in the source, read only as an opaque string. An importer maps it to the record it created,
  so no exporter or importer needs to know what another module's records are.
- A link a module's own section already restored is left alone, so one stored by both is created once. Links between
  two requirements are left to the project bundle's own section, which skips one whose type is unavailable.
- A bundle is untrusted input. A key resolves only to a record this import created, or (for an end marked as the
  organisation's) to a record that the target organisation itself owns. Each project of an organisation bundle has its
  own map, with the organisation's as its fallback, so one project cannot name another's records.
- Links across projects are not carried (`project_export.count_cross_project_links` reports them).
- Link types travel by name, as in `services.bundle_links`.

Dependencies: `modules.registry`, `services.relationships`, `link_types`, `link_type_scope`, `bundle_common`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.registry import get_linkable_artefact_types, read_artefact_summaries_for_bundle
from app.services import link_review
from app.services.bundle_common import BundleImportWarnings, UserResolver
from app.services.link_type_scope import resolve_link_type_scope
from app.services.link_types import ensure_org_link_type
from app.services.relationships import BUNDLE_LINK_COLUMNS, create_link

#: The key of a record's entry that names it for the links.
LINK_KEY = "link_key"
#: The section of `project.json` (and of `org.json`, for links among the organisation's own records).
PROJECT_SECTION = "record_links"
ORG_SECTION = "org_record_links"
_ORGANIZATION = "organization"
_NOTE_MAX = 200
_REQUIREMENT = "requirement"


@dataclass
class Collected:
    """The records one export has stamped, as `{artefact type: ids}`."""

    records: dict[str, set[uuid.UUID]] = field(default_factory=dict)


#: `(a `reference_to` entry from a bundle) -> the record it names here, or None`.
ReferenceLookup = Callable[[Any], uuid.UUID | None]


@dataclass
class Restored:
    """The records one import has created, as `{(artefact type, key): new id}`, falling back to `parent`'s.

    Attributes:
        waiting: What `when_restored` was given, run by `import_record_links`.
    """

    parent: Restored | None = None
    records: dict[tuple[str, str], uuid.UUID] = field(default_factory=dict)
    waiting: list[Callable[[ReferenceLookup], None]] = field(default_factory=list)

    def find(self, artefact_type: str, key: str) -> uuid.UUID | None:
        """The record created for `key`, here or in an enclosing import."""
        found = self.records.get((artefact_type, key))
        if found is None and self.parent is not None:
            return self.parent.find(artefact_type, key)
        return found


_collecting: ContextVar[Collected | None] = ContextVar("bundle_link_collecting", default=None)
_restoring: ContextVar[Restored | None] = ContextVar("bundle_link_restoring", default=None)


@contextmanager
def collecting() -> Iterator[Collected]:
    """Gathers the records stamped inside the block."""
    collected = Collected()
    token = _collecting.set(collected)
    try:
        yield collected
    finally:
        _collecting.reset(token)


@contextmanager
def restoring() -> Iterator[Restored]:
    """Gathers the records created inside the block; those of an enclosing block stay visible."""
    restored = Restored(parent=_restoring.get())
    token = _restoring.set(restored)
    try:
        yield restored
    finally:
        _restoring.reset(token)


def link_key(artefact_type: str, record_id: uuid.UUID) -> str:
    """The `link_key` of a record's bundle entry, noting the record for `export_record_links`.

    Args:
        artefact_type: The record's registered type.
        record_id: The record.

    Returns:
        The key to store under `LINK_KEY`.
    """
    collected = _collecting.get()
    if collected is not None:
        collected.records.setdefault(artefact_type, set()).add(record_id)
    return str(record_id)


def restored_record(artefact_type: str, entry: Mapping[str, Any], record_id: uuid.UUID, *, key: str = LINK_KEY) -> None:
    """Notes the record an importer created for a bundle entry. An entry with no key, and a call outside an import, are
    ignored.

    Args:
        artefact_type: The record's registered type.
        entry: The bundle entry it was created from.
        record_id: The new record.
        key: The entry's field holding the key, for an entry that names a second record.
    """
    restored = _restoring.get()
    value = entry.get(key)
    if restored is not None and isinstance(value, str) and value:
        restored.records[(artefact_type, value)] = record_id


def reference_to(artefact_type: str, record_id: uuid.UUID, *, organization: bool) -> dict[str, Any]:
    """How a bundle entry names another module's record in a field of its own (not a link).

    Args:
        artefact_type: The record's registered type.
        record_id: The record.
        organization: Whether the organisation owns it, so an import may find it already there.
    """
    entry: dict[str, Any] = {"type": artefact_type, "key": str(record_id)}
    if organization:
        entry[_ORGANIZATION] = True
    return entry


def when_restored(callback: Callable[[ReferenceLookup], None]) -> None:
    """Runs `callback` once every module of the import has written its records, with a lookup for the entries
    `reference_to` wrote. Ignored outside an import. The lookup answers only with a record this import created, or one
    the target organisation itself owns."""
    restored = _restoring.get()
    if restored is not None:
        restored.waiting.append(callback)


def _run_waiting(db: Session, restored: Restored, project: Project | None) -> None:
    def lookup(entry: Any) -> uuid.UUID | None:
        end = _end_of(entry)
        if end is None:
            return None
        found = restored.find(end[0], end[1])
        if found is not None:
            return found
        return _existing_organization_records(db, project, restored, [end]).get((end[0], end[1]))

    waiting, restored.waiting = restored.waiting, []
    for callback in waiting:
        callback(lookup)
    db.flush()


def _touching(records: Mapping[str, set[uuid.UUID]], side: str) -> list[Any]:
    """The conditions selecting links whose `side` end is one of `records`."""
    type_column = getattr(ArtefactLink, f"{side}_type")
    id_column = getattr(ArtefactLink, f"{side}_id")
    return [and_(type_column == kind, id_column.in_(ids)) for kind, ids in records.items() if ids]


def _organization_owned(
    db: Session, project: Project, artefact_type: str, ids: Sequence[uuid.UUID],
) -> set[uuid.UUID]:
    """The records among `ids` that the project's organisation itself owns."""
    return {
        summary.id
        for summary in read_artefact_summaries_for_bundle(db, project, artefact_type, ids)
        if summary.project_id is None and summary.organization_id == project.organization_id
    }


def export_record_links(db: Session, collected: Collected, *, project: Project | None) -> list[dict[str, Any]]:
    """The links of the stamped records.

    Args:
        db: Active session (read only).
        collected: What the export stamped.
        project: The project being exported, which also keeps links to records its organisation owns; `None` for the
            organisation's own records, which keeps only links with both ends stamped.

    Returns:
        One entry per link, in a number of statements that depends on the types involved and not on the records.
    """
    linkable = get_linkable_artefact_types()
    records = {kind: ids for kind, ids in collected.records.items() if kind in linkable and ids}
    if not records:
        return []
    links = list(db.execute(
        select(*BUNDLE_LINK_COLUMNS)
        .where(
            or_(*_touching(records, "source"), *_touching(records, "target")), ArtefactLink.source_project_id.is_(None),
        )
        .order_by(ArtefactLink.created_at, ArtefactLink.id)
    ))
    if not links:
        return []

    def stamped(artefact_type: str, record_id: uuid.UUID) -> bool:
        return record_id in records.get(artefact_type, ())

    outside: dict[str, set[uuid.UUID]] = {}
    for link in links:
        for kind, record_id in ((link.source_type, link.source_id), (link.target_type, link.target_id)):
            if not stamped(kind, record_id):
                outside.setdefault(kind, set()).add(record_id)
    owned = {
        kind: _organization_owned(db, project, kind, sorted(ids)) for kind, ids in outside.items()
    } if project is not None else {}

    type_ids = {link.link_type_id for link in links if link.link_type_id}
    types = {
        t.id: t for t in db.scalars(
            select(RequirementLinkTypeDefinition).where(RequirementLinkTypeDefinition.id.in_(type_ids))
            .order_by(RequirementLinkTypeDefinition.id)
        )
    } if type_ids else {}
    creators = {link.created_by for link in links if link.created_by}
    emails = {
        u.id: u.email for u in db.scalars(select(User).where(User.id.in_(creators)).order_by(User.id))
    } if creators else {}

    def end(artefact_type: str, record_id: uuid.UUID) -> dict[str, Any] | None:
        if stamped(artefact_type, record_id):
            return {"type": artefact_type, "key": str(record_id)}
        if record_id in owned.get(artefact_type, ()):
            return {"type": artefact_type, "key": str(record_id), _ORGANIZATION: True}
        return None

    entries = []
    for link in links:
        if link.source_type == _REQUIREMENT and link.target_type == _REQUIREMENT:
            continue  # the project bundle's `requirement_links` section holds these
        source, target = end(link.source_type, link.source_id), end(link.target_type, link.target_id)
        if source is None or target is None:
            continue
        link_type = types.get(link.link_type_id) if link.link_type_id else None
        entries.append({
            "source": source, "target": target,
            "forward_name": link_type.forward_name if link_type else None,
            "reverse_name": link_type.reverse_name if link_type else None,
            "created_by_email": emails.get(link.created_by), "note": link.note,
            "review": link_review.mark_to_bundle(link),
        })
    return entries


def _end_of(entry: Any) -> tuple[str, str, bool] | None:
    """`(type, key, the organisation's)` of a bundle's link end, or `None` when it is not one."""
    if not isinstance(entry, dict):
        return None
    artefact_type, key = entry.get("type"), entry.get("key")
    if not isinstance(artefact_type, str) or not isinstance(key, str) or not key:
        return None
    return artefact_type, key, entry.get(_ORGANIZATION) is True


def _existing_organization_records(
    db: Session, project: Project | None, restored: Restored, ends: list[tuple[str, str, bool]],
) -> dict[tuple[str, str], uuid.UUID]:
    """The ends marked as the organisation's that this import did not create but the target organisation already owns."""
    if project is None:
        return {}
    wanted: dict[str, set[uuid.UUID]] = {}
    for artefact_type, key, organization in ends:
        if not organization or restored.find(artefact_type, key) is not None:
            continue
        try:
            wanted.setdefault(artefact_type, set()).add(uuid.UUID(key))
        except ValueError:
            continue
    return {
        (artefact_type, str(record_id)): record_id
        for artefact_type, ids in wanted.items()
        for record_id in _organization_owned(db, project, artefact_type, sorted(ids))
    }


def import_record_links(
    db: Session, restored: Restored, entries: Any, *, organization_id: uuid.UUID, project: Project | None,
    current_user: User, users: UserResolver, warnings: BundleImportWarnings | None,
) -> None:
    """Recreates exported links against the records the import created, then runs what `when_restored` was given, so a
    module that keeps links of its own agrees with its own data last.

    Args:
        db: Active session; rows are flushed, not committed.
        restored: What the import created.
        entries: `export_record_links` output, untrusted.
        organization_id: The target organisation.
        project: The importing project, or `None` for the organisation's own links.
        current_user: The importing user (creator when the original cannot be matched).
        users: The import's user resolver.
        warnings: Told how many links could not be recreated; `None` where records are expected to be left out
            (a template copy).
    """
    _import_links(
        db, restored, entries, organization_id=organization_id, project=project, current_user=current_user,
        users=users, warnings=warnings,
    )
    _run_waiting(db, restored, project)


def _import_links(
    db: Session, restored: Restored, entries: Any, *, organization_id: uuid.UUID, project: Project | None,
    current_user: User, users: UserResolver, warnings: BundleImportWarnings | None,
) -> None:
    """The links of `import_record_links`."""
    if not isinstance(entries, list) or not entries:
        return
    linkable = get_linkable_artefact_types()
    parsed: list[tuple[dict[str, Any], tuple[str, str, bool], tuple[str, str, bool]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        source, target = _end_of(entry.get("source")), _end_of(entry.get("target"))
        if source is None or target is None or source[0] not in linkable or target[0] not in linkable:
            continue
        parsed.append((entry, source, target))
    db.flush()
    existing_owned = _existing_organization_records(
        db, project, restored, [end for _, source, target in parsed for end in (source, target)],
    )

    def resolve(end: tuple[str, str, bool]) -> uuid.UUID | None:
        artefact_type, key, organization = end
        found = restored.find(artefact_type, key)
        if found is None and organization:
            found = existing_owned.get((artefact_type, key))
        return found

    resolved = []
    missing = 0
    for entry, source, target in parsed:
        source_id, target_id = resolve(source), resolve(target)
        if source_id is None or target_id is None:
            missing += 1
            continue
        resolved.append((entry, source[0], source_id, target[0], target_id))
    if missing and warnings is not None:
        subject = "1 link was" if missing == 1 else f"{missing} links were"
        warnings.add(f"{subject} not restored: a record at one end did not arrive here.")
    if not resolved:
        return

    if project is not None:
        names = {
            s.link_type.forward_name: s.link_type.id
            for s in resolve_link_type_scope(db, project) if s.shadowed_by is None
        }
    else:
        names = {}
    source_ids = {source_id for _, _, source_id, _, _ in resolved}
    stored = {
        (row.source_type, row.source_id, row.target_type, row.target_id, row.link_type_id)
        for row in db.scalars(
            select(ArtefactLink).where(ArtefactLink.source_id.in_(source_ids)).order_by(ArtefactLink.id)
        )
    }
    for entry, source_type, source_id, target_type, target_id in resolved:
        forward = entry.get("forward_name")
        link_type_id = None
        if isinstance(forward, str) and forward:
            link_type_id = names.get(forward)
            if link_type_id is None:
                reverse = entry.get("reverse_name")
                link_type_id = ensure_org_link_type(
                    db, organization_id, forward, reverse if isinstance(reverse, str) else None,
                ).id
                names[forward] = link_type_id
        identity = (source_type, source_id, target_type, target_id, link_type_id)
        if identity in stored:
            continue
        stored.add(identity)
        email = entry.get("created_by_email")
        creator = users.resolve(email if isinstance(email, str) else None, required=False, context="Link creator")
        link = create_link(
            db, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id,
            link_type_id=link_type_id, created_by=creator or current_user.id,
            project_id=project.id if project is not None else None, enforce_rules=False,  # replaying existing data
        )
        note = entry.get("note")
        link.note = note[:_NOTE_MAX] if isinstance(note, str) and note else None
        link_review.restore_mark(db, link, entry.get("review"))
    db.flush()
