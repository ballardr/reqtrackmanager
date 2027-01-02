"""
Module: modules.decisions.comparisons.versions

The numbered versions of a comparison: a copy of everything a conclusion rests on, kept as it was.

Responsibilities:
- `store`: copies the comparison as it is concluded.
- `forget_record`: removes a record that is deleted for good from every version.
- `dumped`, `each_reference`, `record_ids_in`: the stored form, shared with `version_export`.

Design decisions:
- A version is copied from the same functions that answer a reader, with every named record written down whoever may view it. What
  a reader is told is decided when the version is read (`version_reading`).
- A record the concluding person may not view is written with the code and title it was named with.
- Each evaluator's own values are copied where the comparison is scored independently. Values an earlier independent scoring left
  behind are not part of a conclusion that does not use them.
- Options are copied in groups, so the identifiers in one statement stay within what the database accepts.
- Nothing here commits. The caller holds the lock on the comparison's row, so two conclusions cannot take one number.

Dependencies: `reading`, `evaluation_reading`, `matrix`, `references`, `submissions`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterator, Sequence
from typing import Any

from pydantic import BaseModel
from sqlalchemy import insert, or_, select
from sqlalchemy.orm import Session, undefer
from sqlalchemy.orm.attributes import flag_modified

from app.models.assessment import ScoringMode
from app.models.file import FileAsset
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import evaluation_reading, matrix, reading, submissions
from app.modules.decisions.comparisons.enforced import Standing
from app.modules.decisions.comparisons.evaluators import Reader
from app.modules.decisions.comparisons.models import (
    ComparisonFile,
    ComparisonOptionJudgement,
    ComparisonReference,
    ComparisonVersion,
    ComparisonVersionOption,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import ReferenceOut
from app.modules.decisions.comparisons.references import CRITERION_LABEL_LIMIT, Names, record_codes, split_label
from app.modules.decisions.comparisons.service import type_name_of
from app.modules.decisions.comparisons.version_schemas import (
    OPTION_LABEL_LIMIT,
    ConclusionWarning,
    StoredContent,
    StoredEvaluator,
    StoredJudgements,
    StoredOption,
    StoredPrincipal,
    VersionFile,
)
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import ArtefactSummary, get_artefact_type_label, read_artefact_summary
from app.services.audit import log_event
from app.services.principals import principal_ref

#: The most cells whose text one group of options holds.
_CELLS_PER_GROUP = 10_000
#: The header fields a version copies from the comparison under the same name.
_COPIED = (
    "title", "question", "scale_min", "scale_max", "weighting_method", "scoring_mode", "spread_threshold", "scoring_opened_at",
    "scoring_opened_by_id", "scoring_opened_reason", "rescored_after_opening", "summary", "recommendation", "recommendation_reason",
)
#: What a conclusion may show of evaluators' scores is decided when it is read, so it is copied as somebody who takes part.
_EVERYTHING = Reader(own=(), may_moderate=True, may_edit=True, sealed=False)


class _StoredNames(Names):
    """Every record the comparison names, written down whoever concludes it."""

    def __init__(self, db: Session, project: Project, user_id: uuid.UUID) -> None:
        super().__init__(db, project, user_id)
        self.labels: dict[uuid.UUID, list[str]] = {}

    def out(self, row: ComparisonReference, seen: ArtefactSummary | None, *, linked: bool | None, in_both_roles: bool) -> ReferenceOut:
        """The reference as a version holds it. Which project or organisation the record belongs to is read with the version."""
        if row.record_id is None:
            return ReferenceOut(is_readable=True, is_deleted=True, record_type=row.record_type, unique_code=row.label or None)
        held = self.labels.setdefault(row.record_id, [])
        if row.label not in held:
            held.append(row.label)
        if seen is None:
            code, title = split_label(row.label)
            return ReferenceOut(is_readable=True, record_type=row.record_type, record_id=row.record_id, unique_code=code, title=title)
        shown = super().out(row, seen, linked=None, in_both_roles=in_both_roles)
        return shown.model_copy(update={
            "record_type_label": None, "project_code": None, "organization_code": None, "in_both_roles": False,
        })


def _without_names(value: Any) -> Any:
    """Stored data without the display names of people."""
    if isinstance(value, list):
        return [_without_names(item) for item in value]
    if isinstance(value, dict):
        return {key: _without_names(item) for key, item in value.items() if not key.endswith("_by_name")}
    return value


def dumped(model: BaseModel) -> dict[str, Any]:
    """A model as it is stored: without the fields that hold their default, because a matrix has tens of thousands of cells."""
    found: dict[str, Any] = _without_names(model.model_dump(mode="json", exclude_defaults=True))
    return found


def each_reference(value: Any) -> Iterator[dict[str, Any]]:
    """Every named record in stored data, to read or to change in place."""
    if isinstance(value, list):
        for item in value:
            yield from each_reference(item)
    elif isinstance(value, dict):
        if "is_readable" in value:
            yield value
        else:
            for item in value.values():
                yield from each_reference(item)


def record_ids_in(value: Any) -> list[uuid.UUID]:
    """The records stored data names, in a fixed order."""
    return sorted({uuid.UUID(ref["record_id"]) for ref in each_reference(value) if ref.get("record_id")}, key=str)


# --- storing ----------------------------------------------------------------------------------------------------------


def _judgements(db: Session, comparison: OptionsComparison, grid: matrix.Matrix, independent: bool) -> list[StoredJudgements]:
    """Every set of pairwise answers the conclusion rests on."""
    weighted = [c.id for c in grid.criteria if c.is_weighted]
    about_weights = list(db.scalars(
        select(ComparisonWeightJudgement)
        .where(ComparisonWeightJudgement.preferred_id.in_(weighted), ComparisonWeightJudgement.other_id.in_(weighted))
        .order_by(ComparisonWeightJudgement.created_at, ComparisonWeightJudgement.id)
    )) if len(weighted) > 1 else []
    found = [
        StoredJudgements(answers=reading.judgement_set(comparison, weighted, about_weights, {}, about=None))
    ] if about_weights else []
    in_pairs = {c.id: c for c in grid.criteria if matrix.scored_in_pairs(c)}
    sets: dict[tuple[uuid.UUID, uuid.UUID | None], list[ComparisonOptionJudgement]] = {}
    table = ComparisonOptionJudgement
    whose = [] if independent else [table.evaluator_id.is_(None)]
    if not in_pairs:
        return found
    for row in db.scalars(select(table).where(table.criterion_id.in_(in_pairs), *whose).order_by(table.created_at, table.id)):
        sets.setdefault((row.criterion_id, row.evaluator_id), []).append(row)
    options = [option.id for option in grid.options]
    return found + [
        StoredJudgements(
            criterion_id=criterion_id, evaluator_id=evaluator_id,
            answers=reading.judgement_set(comparison, options, rows, {}, about=in_pairs[criterion_id]),
        )
        for (criterion_id, evaluator_id), rows in sets.items()
    ]


def _evaluators(db: Session, comparison: OptionsComparison, grid: matrix.Matrix) -> list[StoredEvaluator]:
    rows = submissions.evaluators_of(db, comparison.id)
    scored = submissions.assigned(db, rows, grid.criteria)
    return [
        StoredEvaluator(
            id=e.id, evaluator=StoredPrincipal.model_validate({"type": e.evaluator_type, "id": e.evaluator_id}), all_criteria=e.all_criteria,
            criterion_ids=[c.id for c in scored[e.id]], submitted_at=e.submitted_at, submitted_by_id=e.submitted_by_id,
            withdrawn_at=e.withdrawn_at, withdrawn_reason=e.withdrawn_reason,
        )
        for e in rows
    ]


def _files(db: Session, comparison: OptionsComparison) -> list[VersionFile]:
    return [
        VersionFile(file_id=file_id, filename=filename, option_id=option_id) for file_id, filename, option_id in db.execute(
            select(FileAsset.id, FileAsset.filename, ComparisonFile.option_id)
            .join(ComparisonFile, ComparisonFile.file_id == FileAsset.id).where(ComparisonFile.comparison_id == comparison.id)
            .order_by(FileAsset.created_at, FileAsset.id)
        ).tuples()
    ]


def _principal(type_value: str | None, principal_id: uuid.UUID | None) -> StoredPrincipal | None:
    ref = principal_ref(type_value, principal_id)
    return None if ref is None else StoredPrincipal(type=ref.type, id=ref.id)


def _option_rows(
    db: Session, project: Project, comparison: OptionsComparison, grid: matrix.Matrix, names: Names, version_id: uuid.UUID,
) -> Iterator[list[dict[str, Any]]]:
    """The rows of `ComparisonVersionOption`, a group of options at a time."""
    place = {option.id: n for n, option in enumerate(grid.ranked_order())}
    size = max(1, _CELLS_PER_GROUP // max(1, len(grid.criteria)))
    for start in range(0, len(grid.options), size):
        group = grid.options[start:start + size]
        moderated: dict[uuid.UUID, list[Any]] = {}
        if grid.stage is not None:
            cells = [(option, criterion) for option in group for criterion in grid.criteria if matrix.given_by_evaluators(criterion)]
            for cell in evaluation_reading.moderation_cells(db, project, comparison, _EVERYTHING, names, grid, cells):
                moderated.setdefault(cell.option_id, []).append(cell.model_copy(update={"option_label": "", "criterion_label": ""}))
        rows = []
        for option in reading.option_rows(db, project, comparison, names, grid, [o.id for o in group]):
            stored = dumped(StoredOption(option=option.model_copy(update={"label": ""}), moderation=moderated.get(option.id, [])))
            rows.append({
                "id": uuid.uuid4(), "version_id": version_id, "option_id": option.id, "label": option.label, "position": option.position,
                "place": place[option.id], "is_recommended": option.is_recommended, "content": stored,
                "named_record_ids": record_ids_in(stored),
            })
        yield rows


def store(
    db: Session, project: Project, comparison: OptionsComparison, actor: User, grid: matrix.Matrix,
    warnings: Sequence[ConclusionWarning], number: int, to_reassess: int, held: Standing,
) -> ComparisonVersion:
    """Copies the comparison, which has just been concluded, as its version `number`.

    Args:
        db: Active session.
        project / comparison: The comparison, with its conclusion set, and its project.
        actor: Who concluded it.
        grid: Its matrix, with the recommended options marked.
        warnings: What the person was told.
        number: `version_marks.next_number`.
        to_reassess: `scoring.reassessment_count`.
        held: What its type enforces, as it was checked for this conclusion.
    """
    names = _StoredNames(db, project, actor.id)
    independent = comparison.scoring_mode is ScoringMode.INDEPENDENT
    ranking = reading.ranking_out(db, comparison, grid, to_reassess)
    version_id = uuid.uuid4()
    options = [row for rows in _option_rows(db, project, comparison, grid, names, version_id) for row in rows]
    criteria = reading.criteria_out(db, project, comparison, names, grid, held)
    content = dumped(StoredContent(
        **{name: getattr(comparison, name) for name in _COPIED}, comparison_type_name=type_name_of(db, comparison),
        owner=_principal(comparison.owner_type, comparison.owner_id),
        moderator=_principal(comparison.moderator_type, comparison.moderator_id), warnings=list(warnings), files=_files(db, comparison),
        criteria=criteria,
        ranking=ranking.model_copy(update={"options": [o.model_copy(update={"label": ""}) for o in ranking.options]}),
        evaluators=_evaluators(db, comparison, grid) if independent else [],
        judgements=_judgements(db, comparison, grid, independent), record_labels=names.labels,
        record_codes=record_codes(db, [comparison.id]).get(comparison.id, []),
    ))
    assert comparison.concluded_at is not None
    version = ComparisonVersion(
        id=version_id, comparison_id=comparison.id, version_number=number, content=content, concluded_at=comparison.concluded_at,
        concluded_by_id=comparison.concluded_by_id,
        named_record_ids=sorted({*record_ids_in(content), *(i for row in options for i in row["named_record_ids"])}, key=str),
    )
    db.add(version)
    db.flush()
    if options:
        db.execute(insert(ComparisonVersionOption), options)
    return version


# --- erasure ----------------------------------------------------------------------------------------------------------


def _scrub(content: dict[str, Any], record_id: uuid.UUID, *, keeps_code: bool) -> str | None:
    """Removes a record from stored data in place.

    Args:
        content: The stored data.
        record_id: The record.
        keeps_code: The record belongs to the comparison's project, so its code may stay.

    Returns:
        The code kept, if any.
    """
    kept: str | None = None
    for ref in each_reference(content):
        if ref.get("record_id") == str(record_id):
            code = ref.get("unique_code") if keeps_code else None
            held = {"is_readable": True, "is_deleted": True, "record_type": ref.get("record_type"), "unique_code": code}
            ref.clear()
            ref.update({key: value for key, value in held.items() if value is not None})
            kept = code or kept
    return kept


def forget_record(
    db: Session, artefact_type: str, record_id: uuid.UUID, actor_id: uuid.UUID, *, logged: Collection[uuid.UUID],
) -> None:
    """Removes a record that is deleted for good from every version: its identifier and title, and the name of an option or
    criterion that was the record's own. Its code stays where the comparison's project owned it.

    Args:
        db: Active session.
        artefact_type / record_id: The record.
        actor_id: Who deletes it.
        logged: The comparisons whose audit trail already says so.
    """
    versions = db.execute(
        select(ComparisonVersion, OptionsComparison.project_id)
        .join(OptionsComparison, OptionsComparison.id == ComparisonVersion.comparison_id)
        .where(ComparisonVersion.named_record_ids.contains([record_id]))
        .options(undefer(ComparisonVersion.content)).order_by(ComparisonVersion.id)
    ).tuples().all()
    summary = read_artefact_summary(db, artefact_type, record_id) if versions else None
    noted = set(logged)
    for version, project_id in versions:
        labels = set((version.content.get("record_labels") or {}).pop(str(record_id), []))
        own = summary is not None and summary.project_id == project_id
        code = _scrub(version.content, record_id, keeps_code=own)
        options = list(db.scalars(
            select(ComparisonVersionOption).where(
                ComparisonVersionOption.version_id == version.id,
                or_(ComparisonVersionOption.named_record_ids.contains([record_id]), ComparisonVersionOption.label.in_(labels)),
            ).options(undefer(ComparisonVersionOption.content)).order_by(ComparisonVersionOption.id)
        ))
        for option in options:
            code = _scrub(option.content, record_id, keeps_code=own) or code
            option.named_record_ids = [i for i in option.named_record_ids if i != record_id]
            flag_modified(option, "content")
        shown = code or get_artefact_type_label(artefact_type)
        for option in options:
            if option.label in {label[:OPTION_LABEL_LIMIT] for label in labels}:
                option.label = shown
        for criterion in version.content["criteria"]["items"]:
            if criterion["label"] in {label[:CRITERION_LABEL_LIMIT] for label in labels}:
                criterion["label"] = shown
        version.named_record_ids = [i for i in version.named_record_ids if i != record_id]
        flag_modified(version, "content")
        if version.comparison_id not in noted:
            noted.add(version.comparison_id)
            log_event(
                db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=version.comparison_id, action="named_record_deleted",
                actor_id=actor_id, project_id=project_id, detail={"record_type": artefact_type, "record_id": str(record_id)},
            )
    db.flush()
