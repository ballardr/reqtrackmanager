"""
Module: modules.decisions.comparisons.version_reading

The versions of an options comparison as one reader sees them.

Responsibilities:
- `versions_page`: the conclusions of a comparison, the latest first.
- `version_out`: what one version said, with its criteria, result and evaluators.
- `version_options`: a page of its options with their scores.
- `version_judgements`: one of its sets of pairwise answers.

Design decisions:
- A version keeps what was said and never who may read it. A record it names is shown, as it was then, only to a reader who may
  view the record now; another reader is told only that there is one.
- Each evaluator's scores are shown to those who may read the comparison's own. While the comparison is scored again and its scores
  are sealed they are withheld in every version too, so a new evaluator is not led by what others gave before.
- People's names are read when the version is, so none is kept in it.
- A picture or file that was removed from the comparison is gone from its versions: the picture becomes its alternative text and
  the file keeps its name.

Dependencies: `versions` (the stored form), `evaluators` (`Reader`), `references` (`Names`), `services.markdown_images`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterator, Mapping, Sequence
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.modules.decisions.comparisons.evaluators import Reader
from app.modules.decisions.comparisons.models import (
    ComparisonFile,
    ComparisonVersion,
    ComparisonVersionOption,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import JudgementsOut, ReferenceOut
from app.modules.decisions.comparisons.reading import OptionOrder, people
from app.modules.decisions.comparisons.references import Names
from app.modules.decisions.comparisons.version_schemas import (
    RecommendedOption,
    VersionOptionOut,
    VersionOptionsPage,
    VersionOut,
    VersionRow,
    VersionsPage,
)
from app.modules.decisions.comparisons.versions import each_reference
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactSummary, MarkdownImages, RecordRef, get_artefact_type_label
from app.services.markdown_images import carried_pictures
from app.services.principals import principal_labels, principal_ref

#: The lists of named records in stored data, with the field that counts those the reader may not view.
_REFERENCE_LISTS = {"evidence": "hidden_evidence", "sources": "hidden_sources"}
_IMAGES = MarkdownImages(COMPARISON_ARTEFACT_TYPE, OptionsComparison.id)
#: The texts of a version that may hold the comparison's pictures.
_ILLUSTRATED = ("question", "summary", "recommendation")


def version_or_404(db: Session, comparison: OptionsComparison, number: int, *, with_content: bool = False) -> ComparisonVersion:
    """A version of the comparison.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        number: The version's number.
        with_content: Read the stored content too.

    Raises:
        HTTPException: 404.
    """
    query = select(ComparisonVersion).where(
        ComparisonVersion.comparison_id == comparison.id, ComparisonVersion.version_number == number,
    )
    version = db.scalar(query.options(undefer(ComparisonVersion.content)) if with_content else query)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found.")
    return version


# --- what a reader is told --------------------------------------------------------------------------------------------


def _shown(stored: Mapping[str, Any], seen: Mapping[RecordRef, ArtefactSummary], names: Names) -> dict[str, Any]:
    """A named record as the reader may see it: its code, title and state are those of the version, and the owner it is qualified by
    is read now."""
    record_type = stored["record_type"]
    if stored.get("is_deleted"):
        if names.may_view_type(record_type):
            return {**stored, "record_type_label": get_artefact_type_label(record_type)}
    elif (summary := seen.get((record_type, uuid.UUID(stored["record_id"])))) is not None:
        project_code, organization_code = names.owner_codes(summary)
        return {
            **stored, "record_type_label": get_artefact_type_label(record_type), "project_id": summary.project_id,
            "project_code": project_code, "organization_id": summary.organization_id, "organization_code": organization_code,
        }
    return ReferenceOut(is_readable=False).model_dump()


def _each_person(value: Any) -> Iterator[uuid.UUID]:
    """Every person stored data names."""
    if isinstance(value, list):
        for item in value:
            yield from _each_person(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_by_id") and item:
                yield uuid.UUID(item)
            else:
                yield from _each_person(item)


def _answered(db: Session, names: Names, stored: Any) -> Any:
    """Stored data as a reader is told it: records through `_shown`, and people with their names.

    Args:
        db: Active session (read only).
        names: The reader's view of the records.
        stored: What the version holds. It is not changed.
    """
    seen = names.visible({
        (ref["record_type"], uuid.UUID(ref["record_id"])) for ref in each_reference(stored) if ref.get("record_id")
    })
    called = people(db, set(_each_person(stored)))

    def told(value: Any) -> Any:
        if isinstance(value, list):
            return [told(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "is_readable" in value:
            return _shown(value, seen, names)
        out: dict[str, Any] = {}
        for key, item in value.items():
            if key in _REFERENCE_LISTS:
                listed = told(item)
                out[key] = [ref for ref in listed if ref["is_readable"]]
                out[_REFERENCE_LISTS[key]] = len(listed) - len(out[key])
            else:
                out[key] = told(item)
                if key.endswith("_by_id") and item:
                    out[f"{key.removesuffix('_id')}_name"] = called.get(uuid.UUID(item))
        return out

    return told(stored)


# --- the versions -----------------------------------------------------------------------------------------------------


def _rows(db: Session, versions: Sequence[ComparisonVersion]) -> list[VersionRow]:
    """Versions without their content, in the order given."""
    ids = [version.id for version in versions]
    table = ComparisonVersionOption
    counts = {version_id: count for version_id, count in db.execute(  # query-order-ok: a map
        select(table.version_id, func.count()).where(table.version_id.in_(ids)).group_by(table.version_id)
    ).tuples()}
    recommended: dict[uuid.UUID, list[RecommendedOption]] = {}
    for version_id, option_id, label in db.execute(
        select(table.version_id, table.option_id, table.label).where(table.version_id.in_(ids), table.is_recommended.is_(True))
        .order_by(table.place, table.id)
    ).tuples():
        recommended.setdefault(version_id, []).append(RecommendedOption(id=option_id, label=label))
    codes = {i: found for i, found in db.execute(  # query-order-ok: a map
        select(ComparisonVersion.id, ComparisonVersion.content["record_codes"]).where(ComparisonVersion.id.in_(ids))
    ).tuples()}
    called = people(db, {i for v in versions for i in (v.concluded_by_id, v.approved_by_id, v.ended_by_id)})

    def name(user_id: uuid.UUID | None) -> str | None:
        return called.get(user_id) if user_id else None

    return [
        VersionRow(
            version_number=v.version_number, is_current=v.ended_as is None, option_count=counts.get(v.id, 0),
            recommended_options=recommended.get(v.id, []), record_codes=codes.get(v.id) or [],
            concluded_at=v.concluded_at, concluded_by_id=v.concluded_by_id,
            concluded_by_name=name(v.concluded_by_id), approved_at=v.approved_at, approved_by_id=v.approved_by_id,
            approved_by_name=name(v.approved_by_id), approval_comment=v.approval_comment, is_self_approved=v.is_self_approved,
            ended_as=v.ended_as, ended_at=v.ended_at, ended_by_id=v.ended_by_id, ended_by_name=name(v.ended_by_id),
            ended_reason=v.ended_reason,
        )
        for v in versions
    ]


def versions_page(db: Session, comparison: OptionsComparison, *, limit: int, offset: int) -> VersionsPage:
    """A page of the comparison's conclusions, the latest first."""
    held = ComparisonVersion.comparison_id == comparison.id
    versions = db.scalars(
        select(ComparisonVersion).where(held).order_by(ComparisonVersion.version_number.desc()).limit(limit).offset(offset)
    ).all()
    total = db.scalar(select(func.count()).select_from(ComparisonVersion).where(held)) or 0
    return VersionsPage(total_count=total, items=_rows(db, versions) if versions else [])


def _labels(db: Session, version_id: uuid.UUID, option_ids: Collection[uuid.UUID] | None = None) -> dict[str, str]:
    """The names of a version's options, by id as stored data holds it."""
    table = ComparisonVersionOption
    wanted = [] if option_ids is None else [table.option_id.in_(option_ids)]
    return {str(option_id): label for option_id, label in db.execute(  # query-order-ok: a map
        select(table.option_id, table.label).where(table.version_id == version_id, *wanted)
    ).tuples()}


def _files(db: Session, comparison: OptionsComparison, stored: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The files of a version, without the id of one that is no longer attached to the comparison."""
    if not stored:
        return []
    attached = {str(file_id) for file_id in db.scalars(  # query-order-ok: a set
        select(ComparisonFile.file_id).where(ComparisonFile.comparison_id == comparison.id)
    )}
    return [{**file, "file_id": file["file_id"] if file["file_id"] in attached else None} for file in stored]


def version_out(
    db: Session, comparison: OptionsComparison, version: ComparisonVersion, names: Names, reader: Reader,
) -> VersionOut:
    """What a version said, without its options and answers.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        version: The version, with its content.
        names: The reader's view of the records it names.
        reader: The reader's place in the scoring.
    """
    parts = ("criteria", "ranking", "evaluators", "owner", "moderator", "judgements", "record_labels", "record_codes", "files")
    header = {key: value for key, value in version.content.items() if key not in parts}
    told = _answered(db, names, {
        "header": header, "criteria": version.content["criteria"], "ranking": version.content["ranking"],
        "evaluators": version.content.get("evaluators", []),
    })
    for name in _ILLUSTRATED:
        if told["header"].get(name):
            told["header"][name] = carried_pictures(db, _IMAGES, comparison.id, told["header"][name])
    labels = _labels(db, version.id)
    for option in told["ranking"]["options"]:
        option["label"] = labels.get(option["option_id"], "")
    owner, moderator = version.content.get("owner"), version.content.get("moderator")
    principals = [ref for ref in (owner, moderator, *(e["evaluator"] for e in told["evaluators"])) if ref is not None]
    called = principal_labels(db, [principal_ref(ref["type"], uuid.UUID(ref["id"])) for ref in principals]) if principals else {}

    def person(ref: Mapping[str, Any] | None) -> Any:
        return None if ref is None else called[(ref["type"], uuid.UUID(ref["id"]))]

    own = {str(e.id) for e in reader.own}
    return VersionOut.model_validate({
        **_rows(db, [version])[0].model_dump(), **told["header"], "files": _files(db, comparison, version.content.get("files", [])),
        "criteria": told["criteria"], "ranking": told["ranking"], "owner": person(owner), "moderator": person(moderator),
        "shows_individual": reader.reads_individual,
        "evaluators": [
            {
                **e, "evaluator": person(e["evaluator"]), "is_own": e["id"] in own, "missing": None,
                "submitted_at": e.get("submitted_at"), "submitted_by_id": e.get("submitted_by_id"), "withdrawn_at": e.get("withdrawn_at"),
                "withdrawn_reason": e.get("withdrawn_reason") if reader.is_involved else None,
            }
            for e in told["evaluators"]
        ],
    }, from_attributes=True)


def version_options(
    db: Session, version: ComparisonVersion, names: Names, reader: Reader, *, limit: int, offset: int, order: OptionOrder,
) -> VersionOptionsPage:
    """A page of a version's options with their scores.

    Args:
        db: Active session (read only).
        version: The version, with its content.
        names: The reader's view of the records the options name.
        reader: The reader's place in the scoring.
        limit / offset: The page.
        order: The options' own order, or the result's.
    """
    table = ComparisonVersionOption
    held = table.version_id == version.id
    rows = db.scalars(
        select(table).where(held).options(undefer(table.content))
        .order_by(table.place if order == "rank" else table.position, table.id).limit(limit).offset(offset)
    ).all()
    told = _answered(db, names, [row.content for row in rows])
    criteria = {c["id"]: c["label"] for c in version.content["criteria"]["items"]}
    items = []
    for row, stored in zip(rows, told, strict=True):
        option = stored["option"]
        if not (option.get("record") or {}).get("is_readable"):
            option["record_rating"] = None
        for cell in stored.get("moderation", []):
            cell.update(option_label=row.label, criterion_label=criteria.get(cell["criterion_id"], ""))
            if not reader.reads_individual:
                cell.update(values=[], lowest=None, highest=None)
        items.append(VersionOptionOut.model_validate({**option, "label": row.label, "moderation": stored.get("moderation", [])}))
    total = db.scalar(select(func.count()).select_from(table).where(held)) or 0
    return VersionOptionsPage(total_count=total, shows_individual=reader.reads_individual, items=items)


def version_judgements(
    db: Session, version: ComparisonVersion, names: Names, reader: Reader, *, criterion_id: uuid.UUID | None,
    evaluator_id: uuid.UUID | None,
) -> JudgementsOut:
    """One of a version's sets of pairwise answers.

    Args:
        db: Active session (read only).
        version: The version, with its content.
        names: The reader's view of the records.
        reader: The reader's place in the scoring.
        criterion_id: The criterion the options were compared under; `None` for the criteria weights.
        evaluator_id: Whose answers; `None` for the agreed ones.

    Raises:
        HTTPException: 403 for an evaluator's answers the reader may not read, whether or not there are any; 404 when the version
            holds no such answers.
    """
    if evaluator_id is not None and not reader.reads_individual:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "An evaluator's answers can be read by moderators, editors and evaluators while the scores are open.",
        )
    wanted = (None if criterion_id is None else str(criterion_id), None if evaluator_id is None else str(evaluator_id))
    for held in version.content.get("judgements", []):
        if (held.get("criterion_id"), held.get("evaluator_id")) == wanted:
            return JudgementsOut.model_validate(_answered(db, names, held["answers"]))
    raise HTTPException(status.HTTP_404_NOT_FOUND, "This version holds no such pairwise answers.")
