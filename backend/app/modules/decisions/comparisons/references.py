"""
Module: modules.decisions.comparisons.references

The records a comparison names: the record an option stands for, the sources of a criterion and the evidence for a score.

Responsibilities:
- `Names`: which records a reader may view from the comparison's project, and how each is shown.
- `set_references`: what a part names, with the ordinary links of options and criteria kept in step.
- `release_references`: hands over or removes those links before a part is deleted.
- `forget_record`: clears the id of a record that is being deleted for good.

Design decisions:
- A record may be named only by a person who can view it, in the project, its organisation, or an ancestor or descendant
  project they can open. A hidden record and a missing one get one answer.
- A reader who may not view a named record is told only that there is one: no type, code, title or state.
- An editor who may not view a record keeps it when they change the other sources or evidence, because they cannot know that
  they would remove it. An option names one record, so naming another replaces it whoever may view it.
- One link stands for every reference in the same role to the same record. The reference that made it holds its id and hands
  it to another when it goes; a link a person made is held by no reference, so it is never removed here.
- Evidence makes no link: a score is one cell of many, and its evidence is read there.
- Deleting a record for good may be the erasure of a person, so no title outlives it here: the reference keeps the code only,
  and so does the name of an option or criterion that was the record's own code and title. A record of another owner leaves
  its type alone. The code is shown only to a reader who may view records of the type.

Dependencies: `services.link_graph` (who may view), `services.reference_links` (links), `services.record_ratings`.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property

from fastapi import HTTPException, status
from sqlalchemy import Select, or_, select, union
from sqlalchemy.orm import Session

from app.code_rules import leading_code
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonOption,
    ComparisonReference,
    ComparisonScore,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import RecordRefIn, ReferenceOut
from app.modules.decisions.service import (
    COMPARISON_ARTEFACT_TYPE,
    EVALUATES_LINK_TYPE_FORWARD_NAME,
    USES_AS_CRITERION_LINK_TYPE_FORWARD_NAME,
)
from app.modules.registry import (
    ArtefactSummary,
    RecordRef,
    get_artefact_type_label,
    read_artefact_summary,
    summary_is_dropped,
)
from app.services.assessment import scores_sealed
from app.services.audit import log_event
from app.services.link_graph import ArtefactResolver
from app.services.record_ratings import rating_texts
from app.services.reference_links import add_links, remove_links

_LABEL_LIMIT = 500
#: The most characters of a criterion's name.
CRITERION_LABEL_LIMIT = 300


def part_label_limit(part: ComparisonOption | ComparisonCriterion) -> int:
    """The most characters of the part's name."""
    return _LABEL_LIMIT if isinstance(part, ComparisonOption) else CRITERION_LABEL_LIMIT


class Role(enum.Enum):
    """What a named record is to the comparison. The value is the reference's owner column."""

    OPTION = "option_id"
    SOURCE = "criterion_id"
    EVIDENCE = "score_id"


#: The link each role makes; evidence makes none.
LINK_NAMES = {Role.OPTION: EVALUATES_LINK_TYPE_FORWARD_NAME, Role.SOURCE: USES_AS_CRITERION_LINK_TYPE_FORWARD_NAME}

_NOT_FOUND = "A record named here was not found."


def _ref(row: ComparisonReference) -> RecordRef | None:
    return None if row.record_id is None else (row.record_type, row.record_id)


def split_label(label: str) -> tuple[str | None, str]:
    """A record's summary label as `(code, title)`, a requirement's composite code included; all title when it has no code."""
    code = leading_code(label)
    return code, label if code is None else label[len(code):].lstrip()


def record_label(summary: ArtefactSummary, own_project_id: uuid.UUID, project_code: str | None, organization_code: str | None) -> str:
    """A record's code and title as stored text: the code is qualified for a record another project or the organisation
    owns, because the text is read away from the record."""
    code, title = split_label(summary.label)
    owner = None if summary.project_id == own_project_id else project_code or organization_code
    return (summary.label if code is None or owner is None else f"{owner}-{code} {title}")[:_LABEL_LIMIT]


def own_code(summary: ArtefactSummary, own_project_id: uuid.UUID) -> str | None:
    """The record's code when the comparison's project owns it (`ComparisonReference.own_code`)."""
    return split_label(summary.label)[0] if summary.project_id == own_project_id else None


def record_codes(db: Session, comparison_ids: Collection[uuid.UUID], *, recommended_only: bool = False) -> dict[uuid.UUID, list[str]]:
    """The codes of their own project's records that the options and criteria of comparisons name. A reader's screen shows a name
    that starts with one of them by the record code rule.

    Args:
        db: Active session (read only).
        comparison_ids: The comparisons.
        recommended_only: Only the codes of recommended options, for a list that shows no other part.
    """
    if not comparison_ids:
        return {}
    named = [
        select(ComparisonOption.comparison_id, ComparisonReference.own_code.label("code"))
        .join(ComparisonReference, ComparisonReference.option_id == ComparisonOption.id)
        .where(
            ComparisonOption.comparison_id.in_(comparison_ids), ComparisonReference.own_code.is_not(None),
            *([ComparisonOption.is_recommended.is_(True)] if recommended_only else []),
        )
    ]
    if not recommended_only:
        named.append(
            select(ComparisonCriterion.comparison_id, ComparisonReference.own_code.label("code"))
            .join(ComparisonReference, ComparisonReference.criterion_id == ComparisonCriterion.id)
            .where(ComparisonCriterion.comparison_id.in_(comparison_ids), ComparisonReference.own_code.is_not(None))
        )
    both = union(*named).subquery()
    found: dict[uuid.UUID, list[str]] = {}
    for comparison_id, code in db.execute(select(both.c.comparison_id, both.c.code).order_by(both.c.comparison_id, both.c.code)).tuples():
        found.setdefault(comparison_id, []).append(code)
    return found


class Names:
    """The records one reader may view from a comparison's project. Which projects those are is read when the first record is
    asked for, because many comparisons name none."""

    def __init__(self, db: Session, project: Project, user_id: uuid.UUID) -> None:
        self._db = db
        self._project = project
        self._user_id = user_id

    @cached_property
    def _resolver(self) -> ArtefactResolver:
        return ArtefactResolver(self._db, self._project, self._user_id, include_related=True)

    def visible(self, refs: Iterable[RecordRef]) -> dict[RecordRef, ArtefactSummary]:
        """The summaries of the `refs` the reader may view, in a number of statements set by the types and projects."""
        wanted: dict[str, set[uuid.UUID]] = {}
        for artefact_type, record_id in refs:
            wanted.setdefault(artefact_type, set()).add(record_id)
        if not wanted:
            return {}
        self._resolver.resolve(wanted)
        return {
            (artefact_type, record_id): seen for artefact_type, ids in wanted.items() for record_id in ids
            if (seen := self._resolver.visible((artefact_type, record_id))) is not None
        }

    def require(self, refs: Collection[RecordRef]) -> dict[RecordRef, ArtefactSummary]:
        """The summaries of `refs`, all of which the person must be able to view.

        Raises:
            HTTPException: 404 when any of them is hidden from the person or does not exist.
        """
        found = self.visible(refs)
        if len(found) != len(set(refs)):
            raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
        return found

    def may_view_type(self, artefact_type: str) -> bool:
        """Whether the reader may view records of the type in the comparison's project."""
        return self._resolver.holds(artefact_type, "view")

    def owner_codes(self, summary: ArtefactSummary) -> tuple[str | None, str | None]:
        """The codes of the project and the organisation that own a record found here, to qualify its own code."""
        return self._resolver.project_code(summary.project_id), self._resolver.organization_code(summary)

    def label(self, summary: ArtefactSummary) -> str:
        """`record_label` for a record found here."""
        return record_label(summary, self._project.id, *self.owner_codes(summary))

    def out(self, row: ComparisonReference, seen: ArtefactSummary | None, *, linked: bool | None, in_both_roles: bool) -> ReferenceOut:
        """How the reader sees a reference; `seen` is the record's summary when they may view it."""
        if seen is not None:
            code, title = split_label(seen.label)
            return ReferenceOut(
                is_readable=True, record_type=row.record_type, record_type_label=get_artefact_type_label(row.record_type),
                record_id=seen.id, unique_code=code, title=title, status=seen.status,
                is_ended=summary_is_dropped(row.record_type, seen), project_id=seen.project_id,
                project_code=self._resolver.project_code(seen.project_id), organization_id=seen.organization_id,
                organization_code=self._resolver.organization_code(seen), is_linked=linked, in_both_roles=in_both_roles,
            )
        if row.record_id is None and self.may_view_type(row.record_type):
            return ReferenceOut(
                is_readable=True, is_deleted=True, record_type=row.record_type,
                record_type_label=get_artefact_type_label(row.record_type), unique_code=row.label or None,
            )
        return ReferenceOut(is_readable=False)


@dataclass
class References:
    """What the parts of a page name, as one reader may see it.

    Attributes:
        by_owner: `{part id: its readable references}`, in the order they were named.
        hidden: `{part id: how many it names that the reader may not view}`.
        ratings: `{(type, id): the record's own rating}`, for options.
    """

    by_owner: dict[uuid.UUID, list[ReferenceOut]] = field(default_factory=dict)
    hidden: dict[uuid.UUID, int] = field(default_factory=dict)
    ratings: dict[RecordRef, str] = field(default_factory=dict)


def _rows_of(role: Role, owner_ids: Collection[uuid.UUID]) -> Select[tuple[ComparisonReference]]:
    column = getattr(ComparisonReference, role.value)
    return (
        select(ComparisonReference).where(column.in_(owner_ids))
        .order_by(ComparisonReference.created_at, ComparisonReference.record_type, ComparisonReference.id)
    )


def _roles_of(db: Session, comparison_id: uuid.UUID, refs: Collection[RecordRef]) -> dict[RecordRef, set[Role]]:
    """The roles, option and source, each of `refs` has in the comparison."""
    roles: dict[RecordRef, set[Role]] = {}
    if not refs:
        return roles
    options = select(ComparisonOption.id).where(ComparisonOption.comparison_id == comparison_id)
    criteria = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison_id)
    rows = db.execute(  # query-order-ok: a map of sets
        select(ComparisonReference.record_type, ComparisonReference.record_id, ComparisonReference.option_id).where(
            ComparisonReference.record_id.in_({record_id for _, record_id in refs}),
            or_(ComparisonReference.option_id.in_(options), ComparisonReference.criterion_id.in_(criteria)),
        )
    )
    for record_type, record_id, option_id in rows:
        if record_id is not None:
            roles.setdefault((record_type, record_id), set()).add(Role.SOURCE if option_id is None else Role.OPTION)
    return roles


def _linked(db: Session, comparison_id: uuid.UUID, role: Role, refs: Collection[RecordRef]) -> set[RecordRef]:
    """Which of `refs` the comparison is linked to in the way `role` links, whoever made the link."""
    if not refs or role not in LINK_NAMES:
        return set()
    rows = db.execute(  # query-order-ok: a set
        select(ArtefactLink.target_type, ArtefactLink.target_id)
        .join(RequirementLinkTypeDefinition, RequirementLinkTypeDefinition.id == ArtefactLink.link_type_id)
        .where(
            ArtefactLink.source_type == COMPARISON_ARTEFACT_TYPE, ArtefactLink.source_id == comparison_id,
            ArtefactLink.target_id.in_({record_id for _, record_id in refs}),
            RequirementLinkTypeDefinition.forward_name == LINK_NAMES[role],
        )
    ).tuples()
    return {(artefact_type, record_id) for artefact_type, record_id in rows}


def read(
    db: Session, project: Project, comparison: OptionsComparison, names: Names, role: Role, owner_ids: Collection[uuid.UUID],
    *, ratings: bool = False,
) -> References:
    """What the parts `owner_ids` name, as the reader of `names` may see it.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        names: The reader.
        role: The kind of part.
        owner_ids: The parts.
        ratings: Read each record's own rating too.
    """
    found = References()
    if not owner_ids:
        return found
    rows = list(db.scalars(_rows_of(role, owner_ids)))
    seen = names.visible({ref for row in rows if (ref := _ref(row)) is not None})
    linked = _linked(db, comparison.id, role, seen)
    roles = {} if role is Role.EVIDENCE else _roles_of(db, comparison.id, seen)
    for row in rows:
        ref, owner_id = _ref(row), getattr(row, role.value)
        out = names.out(
            row, seen.get(ref) if ref else None, linked=ref in linked if role in LINK_NAMES else None,
            in_both_roles=ref is not None and len(roles.get(ref, ())) > 1,
        )
        if out.is_readable:
            found.by_owner.setdefault(owner_id, []).append(out)
        else:
            found.hidden[owner_id] = found.hidden.get(owner_id, 0) + 1
    if ratings:
        homes: dict[tuple[str, uuid.UUID], list[uuid.UUID]] = {}
        for (artefact_type, record_id), summary in seen.items():
            homes.setdefault((artefact_type, summary.project_id or project.id), []).append(record_id)
        for (artefact_type, home_id), ids in sorted(homes.items(), key=lambda item: (item[0][0], str(item[0][1]))):
            home = project if home_id == project.id else db.get(Project, home_id)
            if home is not None:
                found.ratings.update({(artefact_type, i): text for i, text in rating_texts(db, home, artefact_type, ids).items()})
    return found


# --- writing ----------------------------------------------------------------------------------------------------------


def _notice(names: Iterable[str], one: str, many: str) -> list[str]:
    """One sentence naming the first few of `names`, or nothing."""
    listed = sorted(set(names))
    if not listed:
        return []
    shown = ", ".join(listed[:5]) + (f" and {len(listed) - 5} more" if len(listed) > 5 else "")
    return [f"{shown} {one if len(listed) == 1 else many}"]


def _code_of(label: str) -> str:
    return split_label(label)[0] or label


def release_references(
    db: Session, project: Project, comparison: OptionsComparison, actor_id: uuid.UUID, role: Role,
    rows: Sequence[ComparisonReference],
) -> list[str]:
    """Deletes references and what follows from them: a link one of them made goes to another reference in the same role to
    the same record, and is removed when there is none.

    Args:
        db: Active session; nothing is committed.
        project / comparison: The comparison and its project.
        actor_id: Who removes them.
        role: The role of every row.
        rows: The references.

    Returns:
        Notices for the person, about a link that stays.
    """
    held = {row.link_id: row for row in rows if row.link_id is not None}
    gone = {row.id for row in rows}
    if held:
        part = ComparisonOption if role is Role.OPTION else ComparisonCriterion
        others = db.scalars(
            select(ComparisonReference).join(part, part.id == getattr(ComparisonReference, role.value))
            .where(
                part.comparison_id == comparison.id, ComparisonReference.id.not_in(gone),
                ComparisonReference.record_id.in_([row.record_id for row in held.values()]),
            )
            .order_by(ComparisonReference.created_at, ComparisonReference.id)
        )
        heirs: dict[RecordRef, ComparisonReference] = {}
        for other in others:
            if (ref := _ref(other)) is not None:
                heirs.setdefault(ref, other)
        for link_id, row in list(held.items()):
            ref = _ref(row)
            if ref is not None and ref in heirs:
                heirs[ref].link_id = link_id
                del held[link_id]
    labels = {ref: row.label for row in held.values() if (ref := _ref(row)) is not None}
    for row in rows:
        db.delete(row)
    db.flush()
    kept = remove_links(db, project=project, actor_id=actor_id, link_ids=list(held), via=COMPARISON_ARTEFACT_TYPE)
    return _notice(
        (_code_of(labels[ref]) for ref in kept),
        "stays linked, because its project requires a change request to change the links of an approved requirement.",
        "stay linked, because their project requires a change request to change the links of an approved requirement.",
    )


def link_references(
    db: Session, project: Project, comparison: OptionsComparison, actor_id: uuid.UUID, role: Role,
    named: Sequence[tuple[ComparisonReference, ArtefactSummary]],
) -> list[str]:
    """Links the comparison to the records just named.

    Returns:
        Notices for the person, about a record that is named without a link.
    """
    if role not in LINK_NAMES or not named:
        return []
    created, refused = add_links(
        db, project=project, actor_id=actor_id, source=(COMPARISON_ARTEFACT_TYPE, comparison.id),
        source_state=comparison.status.value, link_name=LINK_NAMES[role],
        targets=[(row.record_type, summary) for row, summary in named], via=COMPARISON_ARTEFACT_TYPE,
    )
    for row, _ in named:
        if (ref := _ref(row)) in created:
            row.link_id = created.pop(ref)
    db.flush()
    return _notice(
        (_code_of(row.label) for row, _ in named if _ref(row) in refused),
        "is named here without a link, because a link rule or a required change request does not allow one.",
        "are named here without a link, because a link rule or a required change request does not allow one.",
    )


def set_references(
    db: Session, project: Project, comparison: OptionsComparison, actor_id: uuid.UUID, names: Names, role: Role,
    wanted: Mapping[uuid.UUID, Sequence[RecordRefIn]],
) -> tuple[bool, list[str]]:
    """Makes each part name exactly the given records, apart from those the person may not view and those deleted since,
    which a list of records cannot repeat and which stay. An option's one record is always replaced.

    Args:
        db: Active session; nothing is committed.
        project / comparison: The comparison and its project.
        actor_id: Who names them.
        names: The person's view of the records.
        role: The kind of part.
        wanted: `{part id: the records it names}`; an option names one at most.

    Returns:
        `(whether anything changed, notices for the person)`.

    Raises:
        HTTPException: 404 for a record the person may not view or that does not exist; 400 for the comparison itself.
    """
    if not wanted:
        return False, []
    asked = {owner_id: list(dict.fromkeys((r.type, r.id) for r in refs)) for owner_id, refs in wanted.items()}
    if any(ref == (COMPARISON_ARTEFACT_TYPE, comparison.id) for refs in asked.values() for ref in refs):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A comparison cannot name itself.")
    held: dict[uuid.UUID, dict[RecordRef | None, ComparisonReference]] = {}
    for row in db.scalars(_rows_of(role, list(wanted))):
        held.setdefault(getattr(row, role.value), {})[_ref(row)] = row
    seen = names.visible({ref for rows in held.values() for ref in rows if ref is not None} | {r for refs in asked.values() for r in refs})
    new = {(owner_id, ref) for owner_id, refs in asked.items() for ref in refs if ref not in held.get(owner_id, {})}
    if any(ref not in seen for _, ref in new):
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    removed = [
        row for owner_id, rows in held.items() for ref, row in rows.items()
        if ref not in asked[owner_id] and (role is Role.OPTION or ref in seen)
    ]
    notices = release_references(db, project, comparison, actor_id, role, removed) if removed else []
    added: list[tuple[ComparisonReference, ArtefactSummary]] = []
    for owner_id, refs in asked.items():
        for ref in refs:
            if (owner_id, ref) in new:
                row = ComparisonReference(
                    **{role.value: owner_id}, record_type=ref[0], record_id=ref[1], label=names.label(seen[ref]),
                    own_code=own_code(seen[ref], project.id),
                )
                db.add(row)
                added.append((row, seen[ref]))
    notices += link_references(db, project, comparison, actor_id, role, added)
    return bool(removed or added), notices


def forget_record(db: Session, artefact_type: str, record_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """`ModuleDefinition.on_record_deleted`: a reference to a record that is deleted for good loses its id and title and keeps
    its code. A comparison is evidence, so it still says that a criterion had a source. The comparison's versions follow."""
    rows = list(db.scalars(
        select(ComparisonReference)
        .where(ComparisonReference.record_type == artefact_type, ComparisonReference.record_id == record_id)
        .order_by(ComparisonReference.id)
    ))
    logged: set[uuid.UUID] = set()
    if rows:
        logged = _forget_references(db, rows, artefact_type, record_id, actor_id)
    # `versions` builds on this module.
    from app.modules.decisions.comparisons import versions

    versions.forget_record(db, artefact_type, record_id, actor_id, logged=logged)


def _forget_references(
    db: Session, rows: Sequence[ComparisonReference], artefact_type: str, record_id: uuid.UUID, actor_id: uuid.UUID,
) -> set[uuid.UUID]:
    """Clears the references `rows` to the record; returns the comparisons whose audit trail says so."""
    summary = read_artefact_summary(db, artefact_type, record_id)
    homes = comparisons_of(db, rows)
    option_ids = [row.option_id for row in rows if row.option_id is not None]
    criterion_ids = [row.criterion_id for row in rows if row.criterion_id is not None]
    parts: dict[uuid.UUID, ComparisonOption | ComparisonCriterion] = {
        # query-order-ok: a map
        **{o.id: o for o in db.scalars(select(ComparisonOption).where(ComparisonOption.id.in_(option_ids)))},
        **{c.id: c for c in db.scalars(select(ComparisonCriterion).where(ComparisonCriterion.id.in_(criterion_ids)))},
    }
    logged: set[uuid.UUID] = set()
    own_scores = set(db.scalars(  # query-order-ok: a set
        select(ComparisonScore.id).where(
            ComparisonScore.id.in_([row.score_id for row in rows if row.score_id is not None]), ComparisonScore.evaluator_id.is_not(None),
        )
    ))
    for row in rows:
        comparison = homes[row.id]
        own = summary is not None and summary.project_id == comparison.project_id
        code = split_label(row.label)[0] if own else None
        part = parts.get(row.option_id or row.criterion_id or row.id)
        if part is not None and part.label == row.label[:part_label_limit(part)]:
            part.label = code or get_artefact_type_label(artefact_type)
        row.label, row.record_id = code or "", None
        # An evaluator's evidence is not for others to know while the scores are sealed.
        withheld = row.score_id in own_scores and scores_sealed(comparison.scoring_mode, comparison.scoring_opened_at)
        if comparison.id not in logged and not withheld:
            logged.add(comparison.id)
            log_event(
                db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="named_record_deleted",
                actor_id=actor_id, project_id=comparison.project_id, detail={"record_type": artefact_type, "record_id": str(record_id)},
            )
    db.flush()
    return logged


def comparisons_of(db: Session, rows: Sequence[ComparisonReference]) -> dict[uuid.UUID, OptionsComparison]:
    """`{reference id: the comparison it belongs to}`, whichever kind of part holds it."""
    ids = [row.id for row in rows]
    if not ids:
        return {}
    return {
        reference_id: comparison for reference_id, comparison in db.execute(  # query-order-ok: a map
            select(ComparisonReference.id, OptionsComparison)
            .outerjoin(ComparisonScore, ComparisonScore.id == ComparisonReference.score_id)
            .outerjoin(ComparisonOption, ComparisonOption.id.in_((ComparisonReference.option_id, ComparisonScore.option_id)))
            .outerjoin(ComparisonCriterion, ComparisonCriterion.id == ComparisonReference.criterion_id)
            .join(OptionsComparison, OptionsComparison.id.in_((ComparisonOption.comparison_id, ComparisonCriterion.comparison_id)))
            .where(ComparisonReference.id.in_(ids))
        ).tuples()
    }
