"""
Module: modules.decisions.comparisons.part_export

The options, evaluation criteria, weights, scores, pairwise answers, evaluators and named records of a comparison as part of
its project bundle entry.

Responsibilities:
- `export_parts`: the parts of many comparisons, in a number of statements that does not depend on how many there are.
- `reset_parts`: what a project template does not carry.
- `PartImport`: recreates the parts, and names the records once every module has written its own.

Design decisions:
- Parts refer to each other by their place in the bundle's lists, so a bundle holds no identifier of a part.
- A named record travels as a reference that finds the copy this import made, or the organisation's own record. One that did
  not arrive is left out with a warning; an option keeps its name. A record deleted for good travels as its code.
- The links are the bundle's own; a reference holds the link it made again, so the link still goes with it.
- While evaluators' scores are sealed, no score goes into the bundle, agreed ones included, and neither does who has submitted:
  a bundle can be read by people who may not read them. Texts and numbers that are entered once do. The evaluators and what they are to score
  do travel.
- An evaluator's scores sit in the evaluator's entry. A group that did not arrive is kept as a deleted group when it gave
  scores, because they are part of the evidence, and is left out otherwise.
- A bundle is untrusted: text is cut to its column, an address that is not a web address and a value the comparison could not
  hold are left out with a warning, and the server's ceilings apply.
- The code of a named record is written for the project's own records only, for information.

Dependencies: `matrix`, `parts` (ceilings), `references`, `services.bundle_common`, `services.bundle_record_links`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, TypeVar

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.assessment import (
    AssessmentResult,
    CriterionType,
    ScoreMethod,
    ScoringMode,
    ValueBasis,
    ValueBasisMixin,
)
from app.models.enums import CORE_ARTEFACT_TYPES, PrincipalType
from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.models.user import User
from app.modules.decisions.comparisons import matrix
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonEvaluatorCriterion,
    ComparisonFile,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonReference,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import MAX_SCALE
from app.modules.decisions.comparisons.parts import check_criterion_count, check_option_count
from app.modules.decisions.comparisons.references import LINK_NAMES, Role, own_code, part_label_limit, record_label
from app.modules.decisions.comparisons.submissions import check_evaluator_count
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import (
    ArtefactSummary,
    RecordRef,
    get_all_registered_artefact_types,
    read_artefact_summaries_for_bundle,
)
from app.schemas.assessment import NumberScoring
from app.services.assessment import criterion_problem
from app.services.bundle_common import BundleImportWarnings, UserResolver, export_file_links, import_file_links, prime_file_links
from app.services.bundle_record_links import ReferenceLookup, reference_to, when_restored
from app.services.external_references import check_web_url
from app.services.link_graph import core_summaries
from app.services.principals import principal_from_bundle, principal_to_bundle

OPTIONS = "options"
CRITERIA = "criteria"
SCORES = "scores"
WEIGHT_JUDGEMENTS = "weight_judgements"
OPTION_JUDGEMENTS = "option_judgements"
EVALUATORS = "evaluators"
WITHHELD = "scores_withheld"

_Choice = TypeVar("_Choice", bound=Enum)
_LARGEST_WEIGHT = Decimal(1_000_000)
#: The size a number has to stay below.
_LARGEST_NUMBER = Decimal(10) ** 12
#: The types whose values are facts.
_INFORMATION = frozenset({CriterionType.TEXT.value, CriterionType.NUMBER.value})


# --- export -----------------------------------------------------------------------------------------------------------


def _text(value: datetime | Decimal | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else f"{value.normalize():f}"


def _filled(entry: dict[str, Any]) -> dict[str, Any]:
    """The entry without the fields that say nothing, because a matrix has tens of thousands of cells."""
    return {key: value for key, value in entry.items() if value not in (None, [], "")}


class _References:
    """The records named by the parts of the exported comparisons, by the part that names them."""

    def __init__(self, db: Session, project: Project, comparison_ids: Collection[uuid.UUID]) -> None:
        options = select(ComparisonOption.id).where(ComparisonOption.comparison_id.in_(comparison_ids))
        criteria = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id.in_(comparison_ids))
        rows = list(db.scalars(
            select(ComparisonReference).where(or_(
                ComparisonReference.option_id.in_(options), ComparisonReference.criterion_id.in_(criteria),
                ComparisonReference.score_id.in_(select(ComparisonScore.id).where(ComparisonScore.criterion_id.in_(criteria))),
            )).order_by(ComparisonReference.created_at, ComparisonReference.id)
        ))
        seen = summaries_for_bundle(db, project, {(row.record_type, row.record_id) for row in rows if row.record_id is not None})
        self._by_owner: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for row in rows:
            owner_id = row.option_id or row.criterion_id or row.score_id
            if owner_id is None:
                continue
            if row.record_id is None:
                entry = {"type": row.record_type, "deleted": True, "code": row.label}
            else:
                summary = seen.get((row.record_type, row.record_id))
                entry = reference_to(row.record_type, row.record_id, organization=summary is not None and summary.project_id is None)
                if summary is not None and summary.project_id == project.id:
                    entry["code"] = leading_code(summary.label)
                if row.link_id is not None:
                    entry["made_link"] = True
            self._by_owner.setdefault(owner_id, []).append(entry)

    def of(self, owner_id: uuid.UUID) -> list[dict[str, Any]]:
        """What a part names, in the order it was named."""
        return self._by_owner.get(owner_id, [])


def summaries_for_bundle(db: Session, project: Project, refs: Collection[RecordRef]) -> dict[RecordRef, ArtefactSummary]:
    """The summaries of those of `refs` that the project or its organisation holds."""
    by_type: dict[str, list[uuid.UUID]] = {}
    for artefact_type, record_id in refs:
        by_type.setdefault(artefact_type, []).append(record_id)
    return {
        (artefact_type, summary.id): summary for artefact_type, ids in sorted(by_type.items())
        for summary in (
            core_summaries(db, [project.id], artefact_type, ids).values() if artefact_type in CORE_ARTEFACT_TYPES
            else read_artefact_summaries_for_bundle(db, project, artefact_type, ids)
        )
    }


def export_parts(
    db: Session, project: Project, comparisons: Sequence[OptionsComparison], assets: dict[uuid.UUID, FileAsset],
) -> dict[uuid.UUID, dict[str, Any]]:
    """The parts of each comparison, for its bundle entry.

    Args:
        db: Active session (read only).
        project: The comparisons' project.
        comparisons: The comparisons.
        assets: Filled with the files the options hold, for the bundle to pack.
    """
    if not comparisons:
        return {}
    ids = [c.id for c in comparisons]
    readable = [c.id for c in comparisons if not matrix.is_withheld(c)]
    options = list(db.scalars(
        select(ComparisonOption).where(ComparisonOption.comparison_id.in_(ids))
        .order_by(ComparisonOption.comparison_id, ComparisonOption.position, ComparisonOption.id)
    ))
    criteria = list(db.scalars(
        select(ComparisonCriterion).where(ComparisonCriterion.comparison_id.in_(ids))
        .order_by(ComparisonCriterion.comparison_id, ComparisonCriterion.position, ComparisonCriterion.id)
    ))
    opened = set(readable)
    open_criteria = [c.id for c in criteria if c.comparison_id in opened or not matrix.given_by_evaluators(c)]
    scores = list(db.scalars(
        select(ComparisonScore).where(ComparisonScore.criterion_id.in_(open_criteria))
        .order_by(ComparisonScore.created_at, ComparisonScore.id)
    ))
    answers = list(db.scalars(
        select(ComparisonOptionJudgement)
        .where(ComparisonOptionJudgement.criterion_id.in_(open_criteria))
        .order_by(ComparisonOptionJudgement.created_at, ComparisonOptionJudgement.id)
    ))
    weight_answers = list(db.scalars(
        select(ComparisonWeightJudgement).where(ComparisonWeightJudgement.preferred_id.in_([c.id for c in criteria]))
        .order_by(ComparisonWeightJudgement.created_at, ComparisonWeightJudgement.id)
    ))
    evaluators = list(db.scalars(
        select(ComparisonEvaluator).where(ComparisonEvaluator.comparison_id.in_(ids))
        .order_by(ComparisonEvaluator.comparison_id, ComparisonEvaluator.created_at, ComparisonEvaluator.id)
    ))
    chosen: dict[uuid.UUID, set[uuid.UUID]] = {}
    for evaluator_id, criterion_id in db.execute(  # query-order-ok: a map of sets
        select(ComparisonEvaluatorCriterion.evaluator_id, ComparisonEvaluatorCriterion.criterion_id)
        .where(ComparisonEvaluatorCriterion.evaluator_id.in_([e.id for e in evaluators]))
    ).tuples():
        chosen.setdefault(evaluator_id, set()).add(criterion_id)
    valued: list[ValueBasisMixin] = [*criteria, *scores, *answers, *weight_answers]
    people = {user_id for row in valued for user_id in (row.recorded_by_id, row.confirmed_by_id) if user_id is not None}
    people |= {e.submitted_by_id for e in evaluators if e.submitted_by_id is not None}
    # query-order-ok: a map
    emails = {i: e for i, e in db.execute(select(User.id, User.email).where(User.id.in_(people))).tuples()} if people else {}
    references = _References(db, project, ids)
    prime_file_links(db, ComparisonFile, "option_id", [o.id for o in options])

    found: dict[uuid.UUID, dict[str, Any]] = {
        i: {OPTIONS: [], CRITERIA: [], SCORES: [], WEIGHT_JUDGEMENTS: [], OPTION_JUDGEMENTS: [], EVALUATORS: []} for i in ids
    }
    for comparison_id in set(ids) - set(readable):
        found[comparison_id][WITHHELD] = True
    place: dict[uuid.UUID, tuple[uuid.UUID, int]] = {}

    def put(comparison_id: uuid.UUID, key: str, entry: dict[str, Any], part_id: uuid.UUID | None = None) -> None:
        listed = found[comparison_id][key]
        if part_id is not None:
            place[part_id] = (comparison_id, len(listed))
        listed.append(_filled(entry))

    def basis(row: ValueBasisMixin) -> dict[str, Any]:
        return {
            "basis": row.basis.value, "recorded_by_email": emails.get(row.recorded_by_id) if row.recorded_by_id else None,
            "recorded_at": _text(row.recorded_at),
            "confirmed_by_email": emails.get(row.confirmed_by_id) if row.confirmed_by_id else None,
            "confirmed_at": _text(row.confirmed_at),
        }

    for option in options:
        put(option.comparison_id, OPTIONS, {
            "label": option.label, "description": option.description, "supplier": option.supplier,
            "external_reference": option.external_reference, "url": option.url, "is_recommended": option.is_recommended or None,
            "record": next(iter(references.of(option.id)), None),
            "attachments": export_file_links(db, ComparisonFile, "option_id", option.id, assets),
        }, option.id)
    for criterion in criteria:
        put(criterion.comparison_id, CRITERIA, {
            "label": criterion.label, "description": criterion.description, "criterion_type": criterion.criterion_type.value,
            "is_mandatory": criterion.is_mandatory, "minimum_score": _text(criterion.minimum_score), "is_weighted": criterion.is_weighted,
            "given_by_evaluators": criterion.given_by_evaluators, "unit": criterion.unit,
            "scale_min": criterion.scale_min, "scale_max": criterion.scale_max, "pass_score": _text(criterion.pass_score),
            "fail_score": _text(criterion.fail_score), "number_scoring": criterion.number_scoring,
            "score_method": criterion.score_method.value, "weight": _text(criterion.weight),
            "importance_rank": criterion.importance_rank, "lowest_meaning": criterion.lowest_meaning,
            "highest_meaning": criterion.highest_meaning, "sources": references.of(criterion.id),
            "importance_rationale": criterion.importance_rationale, **basis(criterion),
        }, criterion.id)
    given: dict[uuid.UUID, dict[str, list[dict[str, Any]]]] = {}
    for evaluator in evaluators:
        given[evaluator.id] = {SCORES: [], OPTION_JUDGEMENTS: []}
        readable_here = evaluator.comparison_id in set(readable)
        put(evaluator.comparison_id, EVALUATORS, {
            "evaluator": principal_to_bundle(db, evaluator.evaluator_type, evaluator.evaluator_id) or {"type": evaluator.evaluator_type},
            "criteria": None if evaluator.all_criteria else sorted(place[c][1] for c in chosen.get(evaluator.id, ())),
            "limited": None if evaluator.all_criteria else True,
            "submitted_at": _text(evaluator.submitted_at) if readable_here else None,
            "submitted_by_email": emails.get(evaluator.submitted_by_id) if readable_here and evaluator.submitted_by_id else None,
            "withdrawn_at": _text(evaluator.withdrawn_at), "withdrawn_reason": evaluator.withdrawn_reason,
        })
        found[evaluator.comparison_id][EVALUATORS][-1].update(given[evaluator.id])

    def give(row: ComparisonScore | ComparisonOptionJudgement, comparison_id: uuid.UUID, key: str, entry: dict[str, Any]) -> None:
        """Puts a value with the agreed ones, or in its evaluator's entry."""
        (found[comparison_id] if row.evaluator_id is None else given[row.evaluator_id])[key].append(_filled(entry))

    for score in scores:
        comparison_id, criterion_at = place[score.criterion_id]
        give(score, comparison_id, SCORES, {
            "option": place[score.option_id][1], "criterion": criterion_at, "score": _text(score.score),
            "result": score.result.value if score.result else None, "text_value": score.text_value,
            "number_value": _text(score.number_value), "rationale": score.rationale,
            "needs_reassessment_since": _text(score.needs_reassessment_since), "evidence": references.of(score.id), **basis(score),
        })
    for weight_answer in weight_answers:
        comparison_id, preferred = place[weight_answer.preferred_id]
        put(comparison_id, WEIGHT_JUDGEMENTS, {
            "preferred": preferred, "other": place[weight_answer.other_id][1], "strength": weight_answer.strength,
            "rationale": weight_answer.rationale, **basis(weight_answer),
        })
    for answer in answers:
        comparison_id, criterion_at = place[answer.criterion_id]
        give(answer, comparison_id, OPTION_JUDGEMENTS, {
            "criterion": criterion_at, "preferred": place[answer.preferred_id][1], "other": place[answer.other_id][1],
            "strength": answer.strength, "rationale": answer.rationale,
            "needs_reassessment_since": _text(answer.needs_reassessment_since), **basis(answer),
        })
    return found


def reset_parts(entry: dict[str, Any]) -> None:
    """Takes out of a comparison's entry what belongs to the template's own history: which options were recommended, the marks
    for reassessment, who recorded and confirmed each value (that a proposal was confirmed stays), and every score of an
    independent scoring, though not the texts and numbers entered once. Its evaluators stay, with nothing submitted; those of a
    comparison that is scored directly are history and go."""
    entry.pop(WITHHELD, None)
    independent = entry.get("scoring_mode") == ScoringMode.INDEPENDENT.value
    if independent:
        once = {
            n for n, criterion in enumerate(entry.get(CRITERIA) or [])
            if criterion.get("criterion_type") in _INFORMATION and not criterion.get("given_by_evaluators")
        }
        entry[SCORES] = [score for score in entry.get(SCORES) or [] if score.get("criterion") in once]
        entry[OPTION_JUDGEMENTS] = []
    entry[EVALUATORS] = [
        {key: value for key, value in evaluator.items() if key in ("evaluator", "criteria", "limited")}
        for evaluator in entry.get(EVALUATORS) or [] if independent and not evaluator.get("withdrawn_at")
    ]
    for option in entry.get(OPTIONS) or []:
        option.pop("is_recommended", None)
    for key in (CRITERIA, SCORES, WEIGHT_JUDGEMENTS, OPTION_JUDGEMENTS):
        for value in entry.get(key) or []:
            for name in ("needs_reassessment_since", "recorded_by_email", "recorded_at", "confirmed_by_email"):
                value.pop(name, None)


# --- import -----------------------------------------------------------------------------------------------------------


def _entries(entry: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    listed = entry.get(key)
    return [item for item in listed if isinstance(item, dict)] if isinstance(listed, list) else []


def _short(value: Any, limit: int) -> str | None:
    return value.strip()[:limit] or None if isinstance(value, str) else None


def _prose(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _choice(enum: type[_Choice], value: Any, default: _Choice) -> _Choice:
    try:
        return enum(value)
    except ValueError:
        return default


def _number(value: Any) -> Decimal | None:
    """A decimal a bundle holds as text, or `None` when it is not a finite number."""
    try:
        number = Decimal(str(value)) if value is not None else None
    except InvalidOperation:
        return None
    return number if number is not None and number.is_finite() else None


def _instant(value: Any) -> datetime | None:
    """An instant with its offset, or `None`."""
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return found if found is not None and found.tzinfo is not None else None


def _at(items: Sequence[uuid.UUID], place: Any) -> uuid.UUID | None:
    """The new id of the part a bundle names by its place."""
    return items[place] if isinstance(place, int) and not isinstance(place, bool) and 0 <= place < len(items) else None


@dataclass
class _Named:
    """A record a part names, waiting for the record to arrive."""

    comparison_id: uuid.UUID
    role: Role
    owner_id: uuid.UUID
    entry: dict[str, Any]


@dataclass
class PartImport:
    """Recreates the parts of the comparisons of one import.

    Attributes:
        db: Active session (the caller commits).
        project: The target project.
        file_bytes_by_ref: The bundle's files.
        current_user: The person importing.
        users: Resolves people by e-mail address.
        warnings: Collects what could not be placed.
    """

    db: Session
    project: Project
    file_bytes_by_ref: dict[str, bytes]
    current_user: User
    users: UserResolver
    warnings: BundleImportWarnings
    _named: list[_Named] = field(default_factory=list)
    _renumbered: set[uuid.UUID] = field(default_factory=set)

    def restore(self, comparison: OptionsComparison, entry: Mapping[str, Any], context: str) -> None:
        """Writes the parts of one comparison.

        Args:
            comparison: The comparison just created.
            entry: Its bundle entry.
            context: Prefix for warnings.

        Raises:
            HTTPException: 422 when it holds more options, criteria or evaluators than this server allows.
        """
        criteria_in, options_in = _entries(entry, CRITERIA), _entries(entry, OPTIONS)
        criteria = [self._criterion(comparison, found, n, context) for n, found in enumerate(criteria_in)]
        weighted = sum(c.is_weighted for c in criteria)
        check_criterion_count(len(criteria), weighted, comparison.weighting_method)
        check_option_count(len(options_in), in_pairs=any(matrix.scored_in_pairs(c) for c in criteria))
        options = [self._option(comparison, found, n, context) for n, found in enumerate(options_in)]
        self.db.add_all([*criteria, *options])
        self.db.flush()
        option_ids, criterion_ids = [o.id for o in options], [c.id for c in criteria]
        for option, found in zip(options, options_in, strict=True):
            self._name(comparison, Role.OPTION, option.id, [found.get("record")])
            import_file_links(
                self.db, organization_id=self.project.organization_id, file_model=ComparisonFile, fk="option_id", record_id=option.id,
                entries=_entries(found, "attachments"), file_bytes_by_ref=self.file_bytes_by_ref, current_user=self.current_user,
                users=self.users, context=context, columns={"comparison_id": comparison.id},
            )
        for criterion, found in zip(criteria, criteria_in, strict=True):
            self._name(comparison, Role.SOURCE, criterion.id, found.get("sources"))
        lost = self._scores(comparison, entry, criteria, option_ids, context)
        lost += self._judgements(entry, criteria, criterion_ids, option_ids, context)
        lost += self._evaluators(comparison, entry, criteria, option_ids, context)
        if entry.get(WITHHELD) is True:
            self.warnings.add(
                f"{context}: the scores were withheld when the bundle was made and are not in it, so they have to be given again."
            )
        self.db.flush()
        if lost:
            subject = "1 score or judgement was" if lost == 1 else f"{lost} scores or judgements were"
            self.warnings.add(f"{context}: {subject} left out, because the comparison cannot hold such a value.")

    def _basis(self, entry: Mapping[str, Any], context: str) -> dict[str, Any]:
        """The basis columns of a value."""
        return {
            "basis": _choice(ValueBasis, entry.get("basis"), ValueBasis.ENTERED),
            "recorded_by_id": self.users.resolve(entry.get("recorded_by_email"), required=False, context=f"{context} recorded by"),
            "recorded_at": _instant(entry.get("recorded_at")),
            "confirmed_by_id": self.users.resolve(entry.get("confirmed_by_email"), required=False, context=f"{context} confirmed by"),
            "confirmed_at": _instant(entry.get("confirmed_at")),
        }

    def _option(self, comparison: OptionsComparison, entry: Mapping[str, Any], place: int, context: str) -> ComparisonOption:
        url = _short(entry.get("url"), 900)
        try:
            check_web_url(url)
        except ValueError:
            self.warnings.add(f"{context}: an option's web address was left out, because it is not an http or https address.")
            url = None
        return ComparisonOption(
            id=uuid.uuid4(), comparison_id=comparison.id, label=_short(entry.get("label"), 500) or f"Option {place + 1}",
            description=entry.get("description") or None, position=place, supplier=_short(entry.get("supplier"), 200),
            external_reference=_short(entry.get("external_reference"), 200), url=url, is_recommended=entry.get("is_recommended") is True,
        )

    def _criterion(self, comparison: OptionsComparison, entry: Mapping[str, Any], place: int, context: str) -> ComparisonCriterion:
        criterion_type = _choice(CriterionType, entry.get("criterion_type"), CriterionType.SCALE)
        method = _choice(ScoreMethod, entry.get("score_method"), ScoreMethod.SCALE)
        is_scale, judged = criterion_type is CriterionType.SCALE, criterion_type.value not in _INFORMATION
        counting = self._counting(comparison, entry, criterion_type, context)
        low, high = (comparison.scale_min, comparison.scale_max) if counting["scale_min"] is None else (counting["scale_min"], counting["scale_max"])
        mandatory, minimum = entry.get("is_mandatory") is True, _number(entry.get("minimum_score")) if is_scale else None
        if is_scale and mandatory and (minimum is None or not low <= minimum <= high):
            self.warnings.add(f"{context}: a criterion is no longer mandatory, because its minimum score is missing or outside the scale.")
            mandatory = False
        weight, rank = _number(entry.get("weight")), entry.get("importance_rank")
        return ComparisonCriterion(
            id=uuid.uuid4(), comparison_id=comparison.id, label=_short(entry.get("label"), 300) or f"Criterion {place + 1}",
            description=entry.get("description") or None, criterion_type=criterion_type, is_mandatory=mandatory,
            minimum_score=minimum if mandatory else None, **counting,
            given_by_evaluators=not judged and entry.get("given_by_evaluators") is True,
            unit=_short(entry.get("unit"), 40) if criterion_type is CriterionType.NUMBER else None,
            score_method=method if is_scale else ScoreMethod.SCALE,
            weight=weight if weight is not None and 0 <= weight < _LARGEST_WEIGHT else Decimal(1),
            importance_rank=rank if isinstance(rank, int) and 1 <= rank <= 10_000 else None, position=place,
            lowest_meaning=_short(entry.get("lowest_meaning"), 500), highest_meaning=_short(entry.get("highest_meaning"), 500),
            importance_rationale=entry.get("importance_rationale") or None,
            **self._basis(entry, context),
        )

    def _counting(
        self, comparison: OptionsComparison, entry: Mapping[str, Any], criterion_type: CriterionType, context: str,
    ) -> dict[str, Any]:
        """Whether a criterion has a weight, its own scale and how its values become scores. Settings it cannot have are left out with a
        warning, and a number that nothing turns into a score loses its weight."""
        default = comparison.scale_min, comparison.scale_max
        weighted = criterion_type is not CriterionType.TEXT and entry.get("is_weighted") is True
        plain: dict[str, Any] = {"scale_min": None, "scale_max": None, "pass_score": None, "fail_score": None, "number_scoring": None}
        low, high = entry.get("scale_min"), entry.get("scale_max")
        whole = all(end is None or (isinstance(end, int) and 0 <= end <= MAX_SCALE) for end in (low, high))
        given = {
            **plain, "scale_min": low, "scale_max": high, "pass_score": _number(entry.get("pass_score")),
            "fail_score": _number(entry.get("fail_score")),
        }
        try:
            scoring = None if entry.get("number_scoring") is None else NumberScoring.model_validate(entry["number_scoring"])
            problem = None if whole else "its scale has no usable ends"
        except ValueError:
            scoring, problem = None, "its way to score a number is not usable"
        problem = problem or criterion_problem(
            criterion_type, score_method=ScoreMethod.SCALE, is_mandatory=False, minimum=None, is_weighted=weighted,
            given_by_evaluators=False, unit=None, own_scale=(low, high), pass_score=given["pass_score"], fail_score=given["fail_score"],
            number_scoring=scoring, default_scale=default,
        )
        if problem is None:
            return {**given, "is_weighted": weighted, "number_scoring": None if scoring is None else scoring.stored()}
        self.warnings.add(f"{context}: the scale of a criterion, or how it scores, was left out, because the comparison cannot hold it.")
        return {**plain, "is_weighted": weighted and criterion_type is not CriterionType.NUMBER}

    def _scores(
        self, comparison: OptionsComparison, entry: Mapping[str, Any], criteria: Sequence[ComparisonCriterion],
        option_ids: Sequence[uuid.UUID], context: str, evaluator_id: uuid.UUID | None = None,
        only: Collection[uuid.UUID] | None = None,
    ) -> int:
        """Writes the agreed scores, or an evaluator's under the criteria `only`; returns how many the comparison could not
        hold."""
        by_id = {c.id: c for c in criteria}
        criterion_ids = list(by_id)
        cells: set[tuple[uuid.UUID, uuid.UUID]] = set()
        lost = 0
        named: list[tuple[uuid.UUID, Any]] = []
        for found in _entries(entry, SCORES):
            option_id, criterion_id = _at(option_ids, found.get("option")), _at(criterion_ids, found.get("criterion"))
            if (
                option_id is None or criterion_id is None or (option_id, criterion_id) in cells
                or (only is not None and criterion_id not in only)
            ):
                lost += 1
                continue
            criterion = by_id[criterion_id]
            held = criterion.criterion_type
            score = _number(found.get("score")) if held is CriterionType.SCALE else None
            number = _number(found.get("number_value")) if held is CriterionType.NUMBER else None
            derived = evaluator_id is not None and matrix.scored_in_pairs(criterion)
            if (
                derived or (score is not None and not matrix.scale_of(comparison, criterion)[0] <= score <= matrix.scale_of(comparison, criterion)[1])
                or (number is not None and abs(number) >= _LARGEST_NUMBER)
            ):
                lost += 1
                continue
            cells.add((option_id, criterion_id))
            row = ComparisonScore(
                id=uuid.uuid4(), option_id=option_id, criterion_id=criterion_id, evaluator_id=evaluator_id, score=score,
                result=_choice(AssessmentResult, found.get("result"), AssessmentResult.NOT_ASSESSED)
                if held is CriterionType.PASS_FAIL and found.get("result") else None,
                text_value=_prose(found.get("text_value")) if held is CriterionType.TEXT else None, number_value=number,
                rationale=found.get("rationale") or None, needs_reassessment_since=_instant(found.get("needs_reassessment_since")),
                **self._basis(found, context),
            )
            self.db.add(row)
            named.append((row.id, found.get("evidence")))
        self.db.flush()
        for score_id, evidence in named:
            self._name(comparison, Role.EVIDENCE, score_id, evidence)
        return lost

    def _judgements(
        self, entry: Mapping[str, Any], criteria: Sequence[ComparisonCriterion], criterion_ids: Sequence[uuid.UUID],
        option_ids: Sequence[uuid.UUID], context: str, evaluator_id: uuid.UUID | None = None,
    ) -> int:
        """Writes the agreed pairwise answers, or an evaluator's about the options; returns how many the comparison could not hold.
        `criteria` are those that may be answered about."""
        lost = 0
        pairs: set[tuple[uuid.UUID | None, frozenset[uuid.UUID]]] = set()
        in_pairs = {c.id for c in criteria if matrix.scored_in_pairs(c)}
        about_weights = _entries(entry, WEIGHT_JUDGEMENTS) if evaluator_id is None else []
        listed = [(None, criterion_ids, found) for found in about_weights] + [
            (_at(criterion_ids, found.get("criterion")), option_ids, found) for found in _entries(entry, OPTION_JUDGEMENTS)
        ]
        weights = len(about_weights)
        for n, (criterion_id, items, found) in enumerate(listed):
            preferred, other, strength = _at(items, found.get("preferred")), _at(items, found.get("other")), found.get("strength")
            key = (criterion_id, frozenset(i for i in (preferred, other) if i is not None))
            if (
                preferred is None or other is None or preferred == other or key in pairs
                or not isinstance(strength, int) or not 1 <= strength <= 9 or (n >= weights and criterion_id not in in_pairs)
            ):
                lost += 1
                continue
            pairs.add(key)
            values: dict[str, Any] = {
                "preferred_id": preferred, "other_id": other, "strength": strength, "rationale": found.get("rationale") or None,
                **self._basis(found, context),
            }
            if criterion_id is None:
                self.db.add(ComparisonWeightJudgement(**values))
            else:
                self.db.add(ComparisonOptionJudgement(
                    **values, criterion_id=criterion_id, evaluator_id=evaluator_id,
                    needs_reassessment_since=_instant(found.get("needs_reassessment_since")),
                ))
        return lost

    def _evaluators(
        self, comparison: OptionsComparison, entry: Mapping[str, Any], criteria: Sequence[ComparisonCriterion],
        option_ids: Sequence[uuid.UUID], context: str,
    ) -> int:
        """Writes the evaluators with their scores; returns how many scores the comparison could not hold. Scores and submissions
        of a comparison whose scores are sealed are never read from a bundle."""
        listed = _entries(entry, EVALUATORS)
        check_evaluator_count(len(listed))
        sealed = matrix.is_withheld(comparison)
        criterion_ids = [c.id for c in criteria]
        present: set[tuple[str, uuid.UUID]] = set()
        now = datetime.now(UTC)
        lost = 0
        for n, found in enumerate(listed):
            named = found.get("evaluator")
            has_scores = not sealed and bool(_entries(found, SCORES) or _entries(found, OPTION_JUDGEMENTS))
            ref, warning = principal_from_bundle(
                self.db, named if isinstance(named, dict) and len(named) > 1 else None, organization_id=self.project.organization_id,
                project_id=self.project.id, fallback_user_id=self.current_user.id, required=False, users=self.users,
                user_cache=self.users.principal_user_cache, context=f"{context} evaluator",
            )
            if warning:
                self.warnings.add(warning)
            if ref is not None:
                key = (ref.type.value, ref.id)
            elif has_scores:
                kind = named.get("type") if isinstance(named, dict) else None
                key = (_choice(PrincipalType, kind, PrincipalType.ORG_GROUP).value, uuid.uuid4())
            else:
                continue
            if key in present:
                self.warnings.add(f"{context}: an evaluator who is listed twice was left out.")
                continue
            present.add(key)
            limited = found.get("limited") is True
            places = found.get("criteria")
            chosen = {c for p in places if (c := _at(criterion_ids, p)) is not None} if limited and isinstance(places, list) else set()
            evaluator = ComparisonEvaluator(
                id=uuid.uuid4(), comparison_id=comparison.id, evaluator_type=key[0], evaluator_id=key[1], all_criteria=not limited,
                submitted_at=None if sealed else _instant(found.get("submitted_at")),
                submitted_by_id=None if sealed else self.users.resolve(
                    found.get("submitted_by_email"), required=False, context=f"{context} submitted by",
                ),
                withdrawn_at=_instant(found.get("withdrawn_at")), withdrawn_reason=_short(found.get("withdrawn_reason"), 500),
                created_at=now + timedelta(microseconds=n), updated_at=now,
            )
            self.db.add(evaluator)
            self.db.flush()
            self.db.add_all([ComparisonEvaluatorCriterion(evaluator_id=evaluator.id, criterion_id=c) for c in chosen])
            if has_scores:
                scored = [c for c in criteria if matrix.given_by_evaluators(c) and (not limited or c.id in chosen)]
                lost += self._scores(
                    comparison, found, criteria, option_ids, context, evaluator.id, {c.id for c in scored},
                )
                lost += self._judgements(found, scored, criterion_ids, option_ids, context, evaluator.id)
        return lost

    # --- named records ------------------------------------------------------------------------------------------------

    def _name(self, comparison: OptionsComparison, role: Role, owner_id: uuid.UUID, entries: Any) -> None:
        """Notes the records a part names. One deleted for good is written at once, because nothing will arrive for it."""
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            code = _short(entry.get("code"), 64) or ""
            if entry.get("deleted") is not True:
                self._named.append(_Named(comparison.id, role, owner_id, entry))
            elif entry.get("type") in get_all_registered_artefact_types():
                self.db.add(ComparisonReference(
                    **{role.value: owner_id}, record_type=entry["type"], record_id=None, label=code, own_code=code or None,
                ))

    def finish(self) -> None:
        """Arranges for the parts to name the imported records once every module has run."""
        if self._named:
            when_restored(self._apply)

    def _apply(self, lookup: ReferenceLookup) -> None:
        resolved: list[tuple[_Named, RecordRef]] = []
        taken: set[tuple[uuid.UUID, RecordRef]] = set()
        lost = 0
        for named in self._named:
            record_id = lookup(named.entry)
            if record_id is None:
                lost += 1
                continue
            ref = (named.entry["type"], record_id)
            if (named.owner_id, ref) not in taken:
                taken.add((named.owner_id, ref))
                resolved.append((named, ref))
        seen = summaries_for_bundle(self.db, self.project, {ref for _, ref in resolved})
        organization = self.db.get(Organization, self.project.organization_id)
        links = self._links({named.comparison_id for named, _ in resolved})
        for named, ref in resolved:
            summary = seen.get(ref)
            if summary is None:
                lost += 1
                continue
            held = (named.comparison_id, LINK_NAMES.get(named.role), ref)
            self.db.add(ComparisonReference(
                **{named.role.value: named.owner_id}, record_type=ref[0], record_id=ref[1],
                label=record_label(
                    summary, self.project.id, None, organization.code if organization and summary.project_id is None else None,
                ),
                link_id=links.pop(held, None) if named.entry.get("made_link") is True else None, own_code=own_code(summary, self.project.id),
            ))
            self._renumber(named, own_code(summary, self.project.id))
        self.db.flush()
        if lost:
            subject = "1 record named by an options comparison was" if lost == 1 else f"{lost} records named by options comparisons were"
            self.warnings.add(f"{subject} left out: the record did not arrive here.")

    def _renumber(self, named: _Named, code: str | None) -> None:
        """Gives a part whose name starts with the code the record had the code it has here, where the old one may be another
        record's. A name is changed once: another of the criterion's records may have had the code it starts with by then."""
        before = _short(named.entry.get("code"), 64)
        if code is None or before is None or before == code or named.owner_id in self._renumbered:
            return
        part: ComparisonOption | ComparisonCriterion | None = None
        if named.role is Role.OPTION:
            part = self.db.get(ComparisonOption, named.owner_id)
        elif named.role is Role.SOURCE:
            part = self.db.get(ComparisonCriterion, named.owner_id)
        if part is not None and (part.label == before or part.label.startswith(f"{before} ")):
            part.label = f"{code}{part.label[len(before):]}"[:part_label_limit(part)]
            self._renumbered.add(named.owner_id)

    def _links(self, comparison_ids: Collection[uuid.UUID]) -> dict[tuple[uuid.UUID, str | None, RecordRef], uuid.UUID]:
        """The restored links of the comparisons, by comparison, link type and record."""
        return {
            (source_id, name, (target_type, target_id)): link_id
            for link_id, source_id, target_type, target_id, name in self.db.execute(  # query-order-ok: a map
                select(
                    ArtefactLink.id, ArtefactLink.source_id, ArtefactLink.target_type, ArtefactLink.target_id,
                    RequirementLinkTypeDefinition.forward_name,
                )
                .join(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == ArtefactLink.link_type_id)
                .where(ArtefactLink.source_type == COMPARISON_ARTEFACT_TYPE, ArtefactLink.source_id.in_(comparison_ids))
            ).tuples()
        }
