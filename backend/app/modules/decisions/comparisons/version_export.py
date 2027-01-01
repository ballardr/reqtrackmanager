"""
Module: modules.decisions.comparisons.version_export

The concluded versions of a comparison as part of its project bundle entry.

Responsibilities:
- `export_versions`: the versions of many comparisons, in a number of statements that does not depend on how many there are.
- `VersionImport`: recreates them once every module has written its records.

Design decisions:
- A version travels in its stored form with what belongs to one database replaced: people by e-mail address, groups by name, and
  named records by a reference that finds the copy the import made. The identifiers of its own options and criteria stay,
  because only the version refers to them.
- The title and state of a named record are written for records of the project and its organisation only.
- A record that did not arrive is shown as one that no longer exists, because the version has to keep saying that it named one.
- Each evaluator's scores in a version travel also while the comparison is being scored again: they were opened before that
  conclusion, and a bundle without them would lose the evidence of it.
- A bundle is untrusted: a version is checked against the stored form and left out with a warning when it does not fit, long text
  is cut, an address that is not a web address is removed, and the server's ceilings apply.

Dependencies: `versions` (the stored form), `part_export`, `services.bundle_record_links`, `services.markdown_images`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.models.assessment import CriterionKind, ScoreMethod, WeightingMethod
from app.models.enums import PrincipalType
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons.edits import WORKING_STATUSES
from app.modules.decisions.comparisons.enums import VersionEnd
from app.modules.decisions.comparisons.models import ComparisonVersion, ComparisonVersionOption, OptionsComparison
from app.modules.decisions.comparisons.part_export import summaries_for_bundle
from app.modules.decisions.comparisons.parts import check_criterion_count, check_option_count
from app.modules.decisions.comparisons.references import split_label
from app.modules.decisions.comparisons.schemas import REASON_LIMIT
from app.modules.decisions.comparisons.submissions import check_evaluator_count
from app.modules.decisions.comparisons.version_schemas import OPTION_LABEL_LIMIT, StoredContent, StoredOption
from app.modules.decisions.comparisons.versions import dumped, each_reference, record_ids_in
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactSummary, MarkdownImages, RecordRef, get_all_registered_artefact_types
from app.services.bundle_common import BundleImportWarnings, UserResolver
from app.services.bundle_record_links import ReferenceLookup, reference_to, when_restored
from app.services.external_references import check_web_url
from app.services.markdown_images import carried_file, carried_pictures
from app.services.principals import principal_from_bundle, principal_to_bundle

_IMAGES = MarkdownImages(COMPARISON_ARTEFACT_TYPE, OptionsComparison.id)
_ILLUSTRATED = ("question", "summary", "recommendation")
_PRINCIPALS = ("owner", "moderator", "evaluator")
_PEOPLE = ("concluded_by", "approved_by", "ended_by")
_INSTANTS = ("concluded_at", "approved_at", "ended_at")
_LONGEST_TEXT = 50_000
#: The field that holds the reference of a named record in a bundle.
_RECORD = "record_ref"
_Change = Callable[[str, Any], tuple[str, Any] | None]


def _rewritten(value: Any, change: _Change) -> Any:
    """A copy of stored data with every field passed through `change`.

    Args:
        value: The data.
        change: Answers `(name, value)` for a field it replaces, and `None` for one it leaves to be copied.
    """
    if isinstance(value, list):
        return [_rewritten(item, change) for item in value]
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for key, item in value.items():
        changed = change(key, item)
        if changed is None:
            out[key] = _rewritten(item, change)
        else:
            out[changed[0]] = changed[1]
    return out


# --- export -----------------------------------------------------------------------------------------------------------


def _people_in(value: Any) -> Iterable[str]:
    if isinstance(value, list):
        for item in value:
            yield from _people_in(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_by_id") and isinstance(item, str):
                yield item
            else:
                yield from _people_in(item)


class _Portable:
    """Writes stored data without what belongs to this database."""

    def __init__(self, db: Session, project: Project, stored: Collection[Any], user_ids: Collection[uuid.UUID]) -> None:
        refs: set[RecordRef] = {
            (ref["record_type"], uuid.UUID(ref["record_id"])) for value in stored for ref in each_reference(value) if ref.get("record_id")
        }
        wanted = {*user_ids, *(uuid.UUID(i) for value in stored for i in _people_in(value))}
        self._db, self._project = db, project
        self._seen: dict[RecordRef, ArtefactSummary] = summaries_for_bundle(db, project, refs)
        self._by_id = {record_id: ref for ref in refs for record_id in (ref[1],)}
        # query-order-ok: a map
        self._emails = {i: e for i, e in db.execute(select(User.id, User.email).where(User.id.in_(wanted))).tuples()} if wanted else {}

    def email(self, user_id: uuid.UUID | str | None) -> str | None:
        """The person's address."""
        return None if user_id is None else self._emails.get(uuid.UUID(str(user_id)))

    def _reference(self, stored: dict[str, Any]) -> dict[str, Any]:
        if stored.get("is_deleted"):
            return {_RECORD: {"type": stored["record_type"], "deleted": True, "code": stored.get("unique_code")}}
        ref = (stored["record_type"], uuid.UUID(stored["record_id"]))
        summary = self._seen.get(ref)
        entry = {_RECORD: reference_to(*ref, organization=summary is not None and summary.project_id is None)}
        if summary is not None:
            entry.update({name: stored[name] for name in ("unique_code", "title", "status", "is_ended") if name in stored})
        return entry

    def _change(self, key: str, value: Any) -> tuple[str, Any] | None:
        if isinstance(value, dict) and "is_readable" in value:
            return key, self._reference(value)
        if isinstance(value, list) and value and isinstance(value[0], dict) and "is_readable" in value[0]:
            return key, [self._reference(item) for item in value]
        if key in _PRINCIPALS and isinstance(value, dict):
            return key, principal_to_bundle(self._db, value["type"], uuid.UUID(value["id"])) or {"type": value["type"]}
        if key.endswith("_by_id"):
            return f"{key.removesuffix('_id')}_email", self.email(value)
        if key == "record_labels":
            return key, [
                {_RECORD: reference_to(*ref, organization=self._seen[ref].project_id is None), "labels": labels}
                for record_id, labels in value.items() if (ref := self._by_id.get(uuid.UUID(record_id))) in self._seen and ref is not None
            ]
        return None

    def written(self, stored: dict[str, Any]) -> dict[str, Any]:
        """Stored data as the bundle holds it."""
        found: dict[str, Any] = _rewritten(stored, self._change)
        return found


def export_versions(db: Session, project: Project, comparison_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The versions of each comparison, for its bundle entry.

    Args:
        db: Active session (read only).
        project: The comparisons' project.
        comparison_ids: The comparisons.
    """
    versions = list(db.scalars(
        select(ComparisonVersion).where(ComparisonVersion.comparison_id.in_(comparison_ids)).options(undefer(ComparisonVersion.content))
        .order_by(ComparisonVersion.comparison_id, ComparisonVersion.version_number)
    )) if comparison_ids else []
    if not versions:
        return {}
    options: dict[uuid.UUID, list[ComparisonVersionOption]] = {}
    for option in db.scalars(
        select(ComparisonVersionOption).where(ComparisonVersionOption.version_id.in_([v.id for v in versions]))
        .options(undefer(ComparisonVersionOption.content)).order_by(ComparisonVersionOption.version_id, ComparisonVersionOption.position)
    ):
        options.setdefault(option.version_id, []).append(option)
    portable = _Portable(
        db, project, [v.content for v in versions] + [o.content for listed in options.values() for o in listed],
        {i for v in versions for i in (v.concluded_by_id, v.approved_by_id, v.ended_by_id) if i is not None},
    )
    found: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for version in versions:
        found.setdefault(version.comparison_id, []).append({
            "version_number": version.version_number,
            **{name: value.isoformat() if (value := getattr(version, name)) else None for name in _INSTANTS},
            **{f"{name}_email": portable.email(getattr(version, f"{name}_id")) for name in _PEOPLE},
            "approval_comment": version.approval_comment, "is_self_approved": version.is_self_approved,
            "ended_as": version.ended_as.value if version.ended_as else None, "ended_reason": version.ended_reason,
            "content": portable.written(version.content),
            "options": [
                {
                    "option_id": str(o.option_id), "label": o.label, "position": o.position, "place": o.place,
                    "is_recommended": o.is_recommended, "content": portable.written(o.content),
                }
                for o in options.get(version.id, [])
            ],
        })
    return found


# --- import -----------------------------------------------------------------------------------------------------------


def _instant(value: Any) -> datetime | None:
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return found if found is not None and found.tzinfo is not None else None


def _text(value: Any, limit: int) -> str | None:
    return value.replace("\x00", "")[:limit] or None if isinstance(value, str) else None


def _place(value: Any, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1_000_000 else default


@dataclass
class _Waiting:
    """A version whose named records have not all arrived."""

    version: ComparisonVersion
    content: dict[str, Any]
    options: list[tuple[dict[str, Any], dict[str, Any]]]
    context: str


@dataclass
class VersionImport:
    """Recreates the versions of the comparisons of one import.

    Attributes:
        db: Active session (the caller commits).
        project: The target project.
        current_user: The person importing.
        users: Resolves people by e-mail address.
        warnings: Collects what could not be placed.
    """

    db: Session
    project: Project
    current_user: User
    users: UserResolver
    warnings: BundleImportWarnings
    _waiting: list[_Waiting] = field(default_factory=list)

    def _change(self, context: str) -> _Change:
        """Replaces people by those of this organisation and cuts long text. Named records wait for `_apply`."""

        def change(key: str, value: Any) -> tuple[str, Any] | None:
            if key.endswith("_by_email"):
                email = value if isinstance(value, str) else None
                user_id = self.users.resolve(email, required=False, context=f"{context} {key.removesuffix('_email').replace('_', ' ')}")
                return f"{key.removesuffix('_email')}_id", None if user_id is None else str(user_id)
            if key.endswith("_by_id"):
                return key, None
            if key in _PRINCIPALS:
                return key, self._principal(key, value, context)
            return (key, _text(value, _LONGEST_TEXT) or "") if isinstance(value, str) else None

        return change

    def _principal(self, role: str, value: Any, context: str) -> dict[str, str] | None:
        """A person or group of this organisation. One that did not arrive is kept as a group that no longer exists, because the
        version has to keep saying that there was one."""
        if not isinstance(value, dict):
            return None
        ref, warning = principal_from_bundle(
            self.db, value if len(value) > 1 else None, organization_id=self.project.organization_id, project_id=self.project.id,
            fallback_user_id=self.current_user.id, required=False, users=self.users, user_cache=self.users.principal_user_cache,
            context=f"{context} {role}",
        )
        if warning:
            self.warnings.add(warning)
        if ref is not None:
            return {"type": ref.type.value, "id": str(ref.id)}
        kinds = {PrincipalType.ORG_GROUP.value, PrincipalType.PROJECT_GROUP.value}
        kind = value.get("type")
        return {"type": kind if kind in kinds else PrincipalType.ORG_GROUP.value, "id": str(uuid.uuid4())}

    def restore(self, comparison: OptionsComparison, entries: Any, context: str) -> None:
        """Reads the versions of one comparison, whose files and parts are written. They are stored by `finish`.

        Args:
            comparison: The comparison just created.
            entries: The versions of its bundle entry.
            context: Prefix for warnings.

        Raises:
            HTTPException: 422 when a version holds more options, criteria or evaluators than this server allows.
        """
        taken: set[int] = set()
        for entry in entries if isinstance(entries, list) else []:
            number = entry.get("version_number") if isinstance(entry, dict) else None
            concluded_at = _instant(entry.get("concluded_at")) if isinstance(entry, dict) else None
            content, options = (entry.get("content"), entry.get("options")) if isinstance(entry, dict) else (None, None)
            if (
                not isinstance(number, int) or not 1 <= number < 1_000_000 or number in taken or concluded_at is None
                or not isinstance(content, dict) or not isinstance(options, list)
            ):
                self.warnings.add(f"{context}: a concluded version was left out, because it cannot be read.")
                continue
            taken.add(number)
            about = f"{context} version {number}"
            listed = [o for o in options if isinstance(o, dict) and isinstance(o.get("content"), dict)]
            self._check_size(content, len(listed))
            ended_as = entry.get("ended_as") if entry.get("ended_as") in {end.value for end in VersionEnd} else None
            people = {
                f"{name}_id": self.users.resolve(entry.get(f"{name}_email"), required=False, context=f"{about} {name.replace('_', ' ')}")
                for name in _PEOPLE
            }
            change = self._change(about)
            held = _rewritten(content, change)
            for name in _ILLUSTRATED:
                if held.get(name):
                    held[name] = carried_pictures(self.db, _IMAGES, comparison.id, held[name])
            held["files"] = [self._file(comparison, file) for file in held.get("files") or [] if isinstance(file, dict)]
            version = ComparisonVersion(
                id=uuid.uuid4(), comparison_id=comparison.id, version_number=number, concluded_at=concluded_at,
                concluded_by_id=people["concluded_by_id"], approved_at=_instant(entry.get("approved_at")),
                approved_by_id=people["approved_by_id"], approval_comment=_text(entry.get("approval_comment"), REASON_LIMIT),
                is_self_approved=entry.get("is_self_approved") is True, ended_as=VersionEnd(ended_as) if ended_as else None,
                ended_at=(_instant(entry.get("ended_at")) or concluded_at) if ended_as else None,
                ended_by_id=people["ended_by_id"] if ended_as else None,
                ended_reason=_text(entry.get("ended_reason"), REASON_LIMIT) if ended_as else None,
            )
            if version.ended_as is None and comparison.status in WORKING_STATUSES:
                version.ended_as, version.ended_at = VersionEnd.REOPENED, concluded_at
            self._waiting.append(_Waiting(version, held, [(o, _rewritten(o["content"], change)) for o in listed], about))

    def _check_size(self, content: Mapping[str, Any], options: int) -> None:
        found = content.get("criteria")
        criteria = [c for c in found.get("items") or [] if isinstance(c, dict)] if isinstance(found, dict) else []
        weighted = sum(c.get("kind") != CriterionKind.MANDATORY.value for c in criteria)
        in_pairs = content.get("weighting_method") == WeightingMethod.PAIRWISE.value
        check_criterion_count(len(criteria), weighted, WeightingMethod.PAIRWISE if in_pairs else WeightingMethod.DIRECT)
        check_option_count(options, in_pairs=any(c.get("score_method") == ScoreMethod.PAIRWISE.value for c in criteria))
        evaluators = content.get("evaluators")
        check_evaluator_count(len(evaluators) if isinstance(evaluators, list) else 0)

    def _file(self, comparison: OptionsComparison, file: dict[str, Any]) -> dict[str, Any]:
        """A file of the version as it arrived: its name only when the file itself did not."""
        try:
            held = carried_file(self.db, _IMAGES, comparison.id, uuid.UUID(str(file.get("file_id"))))
        except ValueError:
            held = None
        return {**file, "file_id": None if held is None else str(held)}

    def finish(self) -> None:
        """Arranges for the versions to be stored once every module has run."""
        if self._waiting:
            when_restored(self._apply)

    def _apply(self, lookup: ReferenceLookup) -> None:
        types = get_all_registered_artefact_types()
        lost = 0

        def wanted(value: Any) -> RecordRef | None:
            entry = value.get(_RECORD)
            record_id = lookup(entry) if isinstance(entry, dict) and entry.get("deleted") is not True else None
            return None if record_id is None else (entry["type"], record_id)

        references = [
            value for waiting in self._waiting for data in (waiting.content, *(held for _, held in waiting.options))
            for value in _each_entry(data)
        ]
        found = {id(value): ref for value in references if (ref := wanted(value)) is not None}
        seen = summaries_for_bundle(self.db, self.project, set(found.values()))

        def reference(value: dict[str, Any]) -> dict[str, Any] | None:
            nonlocal lost
            entry = value.get(_RECORD)
            if not isinstance(entry, dict) or entry.get("type") not in types:
                return None
            ref = found.get(id(value))
            summary = None if ref is None else seen.get(ref)
            code = _text(value.get("unique_code") or entry.get("code"), 64)
            if ref is None or summary is None:
                lost += entry.get("deleted") is not True
                return {"is_readable": True, "is_deleted": True, "record_type": entry["type"], "unique_code": code}
            own_code, own_title = split_label(summary.label)
            return {
                "is_readable": True, "record_type": ref[0], "record_id": str(ref[1]), "unique_code": code or own_code,
                "title": _text(value.get("title"), OPTION_LABEL_LIMIT) or own_title, "status": _text(value.get("status"), 64),
                "is_ended": value.get("is_ended") is True,
            }

        def change(key: str, value: Any) -> tuple[str, Any] | None:
            if key == "record_labels":
                listed = [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []
                return key, {
                    str(ref[1]): [label for label in item["labels"] if isinstance(label, str)]
                    for item in listed if (ref := found.get(id(item))) is not None and isinstance(item.get("labels"), list)
                }
            if isinstance(value, dict) and _RECORD in value:
                return key, reference(value)
            if isinstance(value, list) and any(isinstance(item, dict) and _RECORD in item for item in value):
                return key, [
                    shown for item in value if isinstance(item, dict) and _RECORD in item and (shown := reference(item)) is not None
                ]
            return None

        for waiting in self._waiting:
            self._store(waiting, change)
        self.db.flush()
        if lost:
            subject = "1 record" if lost == 1 else f"{lost} records"
            self.warnings.add(f"{subject} named in concluded versions did not arrive here and can no longer be opened from them.")

    def _store(self, waiting: _Waiting, change: _Change) -> None:
        """Writes one version, or leaves it out with a warning when it is not in the stored form."""
        version = waiting.version
        rows: list[ComparisonVersionOption] = []
        try:
            content = dumped(StoredContent.model_validate(_rewritten(waiting.content, change)))
            for n, (entry, held) in enumerate(waiting.options):
                stored = StoredOption.model_validate(_rewritten(held, change))
                try:
                    check_web_url(stored.option.url)
                except ValueError:
                    stored.option.url = None
                option = dumped(stored)
                rows.append(ComparisonVersionOption(
                    version_id=version.id, option_id=stored.option.id, label=_text(entry.get("label"), OPTION_LABEL_LIMIT) or f"Option {n + 1}",
                    position=_place(entry.get("position"), n), place=_place(entry.get("place"), n),
                    is_recommended=entry.get("is_recommended") is True, content=option, named_record_ids=record_ids_in(option),
                ))
        except ValidationError:
            self.warnings.add(f"{waiting.context} was left out, because it is not in a form this server can read.")
            return
        version.content = content
        version.named_record_ids = sorted({*record_ids_in(content), *(i for row in rows for i in row.named_record_ids)}, key=str)
        self.db.add(version)
        self.db.flush()
        self.db.add_all(rows)


def _each_entry(value: Any) -> Iterable[dict[str, Any]]:
    """Every entry of bundle data that refers to a record."""
    if isinstance(value, list):
        for item in value:
            yield from _each_entry(item)
    elif isinstance(value, dict):
        if _RECORD in value:
            yield value
        else:
            for item in value.values():
                yield from _each_entry(item)
