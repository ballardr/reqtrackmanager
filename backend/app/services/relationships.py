"""
Module: services.relationships

Generic CRUD and query helpers over the polymorphic `ArtefactLink` table (`models.relationship`): "what does X link
to" and "what links to X" across every registered artefact type.

**Performs no authorization or tenant-scoping check.** Resolving a `(artefact_type, artefact_id)` pair to its owning
project belongs to each type's router, so every caller of `create_link` must already have authorized both ends
(see `routers.requirements` `create_link`/`list_links`/`delete_link`).

Cross-level links (`source_project_id`/`target_project_id` set) are excluded from every reader unless
`include_cross_project=True`, so a reader that assumes one project never shows an ancestor's record to someone who
cannot open it; only the link graph, link authoring and link-type usage ask for them.

A read that judges many records (rule evaluation, link columns, matrices, coverage) reads plain `LinkRow`s through
`link_rows_by_record`, which skips building ORM objects and, inside `memoize_module_state()`, reads each record's links
once however many rules and columns ask for them.

`source_type`/`target_type` are plain strings, validated by `create_link` against
`modules.registry.get_all_registered_artefact_types`, so a module needs no edit to a core enum and a typo fails fast.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Mapping, Sequence
from typing import NamedTuple

from sqlalchemy import and_, cast, delete, func, or_, select, true
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Session

from app.models.relationship import ArtefactLink
from app.modules.registry import module_state_memo
from app.services.lookups import affected_rows


def create_link(
    db: Session,
    *,
    source_type: str,
    source_id: uuid.UUID,
    target_type: str,
    target_id: uuid.UUID,
    link_type_id: uuid.UUID | None,
    created_by: uuid.UUID,
    enforce_rules: bool = True,
    project_id: uuid.UUID | None = None,
    enforce_offered: bool = False,
    source_project_id: uuid.UUID | None = None,
    target_project_id: uuid.UUID | None = None,
) -> ArtefactLink:
    """Creates and flushes a new `ArtefactLink` row. Does not commit; the caller commits once with its audit write.

    A typed link is checked against the link type's source/target restriction and both ends' artefact-type rules
    (`services.link_types.validate_link_allowed`), so every creator goes through one check. `enforce_rules` is false only
    for a fixed-semantic action (a "Supersedes" link that flips a status) and for replaying already-validated data (project
    import, approving a change request validated when proposed).

    `project_id` is the project the link is created in: with it the link type must also be usable there
    (`services.link_type_scope.assert_link_type_usable`) and project and ancestor artefact-type rules apply; omitting it checks
    organisation-level rules only. `enforce_offered` also rejects a type the project hides, for creators where a user picked
    the type.

    `source_project_id`/`target_project_id` are given only by the generic authoring service for a link between a project and
    its ancestor or descendant: when they differ the row is a cross-level link and the nesting check applies
    (`services.link_nesting`). Other callers omit them and get a same-project link.

    A former record type name (`ModuleDefinition.retired_artefact_types`) stands for the type that holds its records now.

    Raises:
        ValueError: `source_type`/`target_type` is not a registered artefact type (a caller typo, or a module that did not
            declare it in `ModuleDefinition.artefact_types`; never taken directly from request input), or the type takes no
            links (`ModuleDefinition.not_linkable`).
        sqlalchemy.exc.IntegrityError: this exact link exists (the typed unique constraint or the untyped partial unique
            index); callers wanting a clean 400 pre-check, as `routers.requirements.link_action` does.
        services.link_types.LinkRuleError: (a `ValueError`) a link type restriction or artefact-type rule forbids the pair.
    """
    from app.modules.registry import get_linkable_artefact_types, resolve_retired_type_name

    source_type, target_type = resolve_retired_type_name(source_type), resolve_retired_type_name(target_type)
    valid_types = get_linkable_artefact_types()
    for label, value in (("source_type", source_type), ("target_type", target_type)):
        if value not in valid_types:
            raise ValueError(f"{label} {value!r} is not a registered artefact type that can be linked.")
    if enforce_rules and link_type_id is not None:
        from app.models.requirement_link_type import RequirementLinkTypeDefinition
        from app.services.link_types import validate_link_allowed

        link_type = db.get(RequirementLinkTypeDefinition, link_type_id)
        if link_type is not None:
            validate_link_allowed(
                db, link_type=link_type, source_type=source_type, target_type=target_type,
                project_id=project_id, enforce_offered=enforce_offered,
                source_project_id=source_project_id, target_project_id=target_project_id,
            )
    cross = source_project_id is not None and target_project_id is not None and source_project_id != target_project_id
    link = ArtefactLink(
        source_type=source_type, source_id=source_id,
        target_type=target_type, target_id=target_id,
        link_type_id=link_type_id, created_by=created_by,
        source_project_id=source_project_id if cross else None,
        target_project_id=target_project_id if cross else None,
    )
    db.add(link)
    db.flush()
    return link


def _same_project_only(include_cross_project: bool) -> list:
    """The `where` clause that drops cross-level links unless they were asked for."""
    return [] if include_cross_project else [ArtefactLink.source_project_id.is_(None)]


class LinkRow(NamedTuple):
    """The columns of an `ArtefactLink` that judging and listing links need (`review_end` is set while the link is marked for
    review, `services.link_review`)."""

    source_type: str
    source_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    link_type_id: uuid.UUID | None
    note: str | None
    source_project_id: uuid.UUID | None
    target_project_id: uuid.UUID | None
    review_end: str | None = None


def link_rows_by_record(
    db: Session, artefact_type: str, record_ids: Collection[uuid.UUID],
) -> dict[uuid.UUID, list[tuple[bool, LinkRow]]]:
    """Every link of each record, cross-level links included, as `(the record is the source, row)` in the order the links
    were made. A link between two of the records is listed under both.

    Args:
        db: Active session (read only).
        artefact_type: The type of every record.
        record_ids: The records.

    Returns:
        `{record id: entries}` for every id asked, with an empty list for a record with no link.

    Inside `memoize_module_state()` the entries of a record already read are returned without another query, so the
    block must not create or remove links.
    """
    memo = module_state_memo()
    known: dict[uuid.UUID, list[tuple[bool, LinkRow]]] = (
        {} if memo is None else memo.setdefault(("link_rows", artefact_type), {})
    )
    missing = [i for i in dict.fromkeys(record_ids) if i not in known]
    if missing:
        wanted = set(missing)
        for record_id in missing:
            known[record_id] = []
        columns = [getattr(ArtefactLink, name) for name in LinkRow._fields]
        rows = db.execute(
            select(*columns).where(or_(
                and_(ArtefactLink.source_type == artefact_type, ArtefactLink.source_id.in_(missing)),
                and_(ArtefactLink.target_type == artefact_type, ArtefactLink.target_id.in_(missing)),
            )).order_by(ArtefactLink.created_at, ArtefactLink.id)
        )
        for found in rows:
            row = LinkRow._make(found)
            if row.source_type == artefact_type and row.source_id in wanted:
                known[row.source_id].append((True, row))
            if row.target_type == artefact_type and row.target_id in wanted:
                known[row.target_id].append((False, row))
    return {i: known[i] for i in record_ids}


def first_link_rows_by_record(
    db: Session, artefact_type: str, record_ids: Collection[uuid.UUID], *, first: int, other_types: Collection[str] | None = None,
) -> dict[uuid.UUID, list[tuple[bool, LinkRow]]]:
    """The first few links of each record, for a question one link can settle: reading them costs the records asked about,
    not the links they hold.

    Args:
        db: Active session (read only).
        artefact_type: The type of every record.
        record_ids: The records.
        first: The most links read per record in each direction, the oldest first.
        other_types: Only links whose other end is one of these types; `None` for any.

    Returns:
        `{record id: entries}` as `link_rows_by_record` gives them, for the records that have such a link. Inside
        `memoize_module_state()`, records whose links have all been read answer from those, with every link.
    """
    found: dict[uuid.UUID, list[tuple[bool, LinkRow]]] = {}
    if not record_ids:
        return found
    memo = module_state_memo()
    known = {} if memo is None else memo.get(("link_rows", artefact_type), {})
    if all(i in known for i in record_ids):
        return {i: known[i] for i in record_ids if known[i]}
    asked = select(func.unnest(cast(sorted(record_ids), ARRAY(UUID(as_uuid=True)))).label("id")).subquery("asked")
    columns = [getattr(ArtefactLink, name) for name in LinkRow._fields]
    for outgoing in (True, False):
        own_type, own_id, other_type = (
            (ArtefactLink.source_type, ArtefactLink.source_id, ArtefactLink.target_type) if outgoing
            else (ArtefactLink.target_type, ArtefactLink.target_id, ArtefactLink.source_type)
        )
        held = select(*columns, ArtefactLink.created_at, ArtefactLink.id).where(own_type == artefact_type, own_id == asked.c.id)
        if other_types is not None:
            held = held.where(other_type.in_(sorted(other_types)))
        oldest = held.order_by(ArtefactLink.created_at, ArtefactLink.id).limit(first).lateral("held")
        rows = db.execute(
            select(asked.c.id, *(oldest.c[name] for name in LinkRow._fields)).join(oldest, true())
            .order_by(asked.c.id, oldest.c.created_at, oldest.c.id)
        )
        for record_id, *values in rows:
            found.setdefault(record_id, []).append((outgoing, LinkRow._make(values)))
    return found


#: The columns of a link that a bundle entry is written from.
BUNDLE_LINK_COLUMNS = (
    ArtefactLink.source_type, ArtefactLink.source_id, ArtefactLink.target_type, ArtefactLink.target_id,
    ArtefactLink.link_type_id, ArtefactLink.created_by, ArtefactLink.note, ArtefactLink.review_end,
    ArtefactLink.review_kind, ArtefactLink.review_state, ArtefactLink.review_marked_at,
)


def get_links_from(
    db: Session, source_type: str, source_id: uuid.UUID, *, include_cross_project: bool = False
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row with the given artefact as its
    source (i.e. "what does X link to"). Cross-level links are left out unless
    `include_cross_project` (see this module's docstring)."""
    return list(
        db.scalars(
            select(ArtefactLink).where(
                ArtefactLink.source_type == source_type, ArtefactLink.source_id == source_id,
                *_same_project_only(include_cross_project),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        ).all()
    )


def get_links_to(
    db: Session, target_type: str, target_id: uuid.UUID, *, include_cross_project: bool = False
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row with the given artefact as its
    target (i.e. "what links to X"). Cross-level links are left out unless
    `include_cross_project`."""
    return list(
        db.scalars(
            select(ArtefactLink).where(
                ArtefactLink.target_type == target_type, ArtefactLink.target_id == target_id,
                *_same_project_only(include_cross_project),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        ).all()
    )


def get_links_to_many(
    db: Session, target_type: str, target_ids: Sequence[uuid.UUID], *, include_cross_project: bool = False
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row targeting any of `target_ids` (same
    `target_type`) in one query — the bulk counterpart of `get_links_to`,
    for callers building a report/export across many targets at once
    instead of running one query per target. Returns an empty list for an
    empty `target_ids`, without issuing a query. Cross-level links are left out
    unless `include_cross_project`."""
    if not target_ids:
        return []
    return list(
        db.scalars(
            select(ArtefactLink).where(
                ArtefactLink.target_type == target_type, ArtefactLink.target_id.in_(target_ids),
                *_same_project_only(include_cross_project),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        ).all()
    )


def get_links_from_many(
    db: Session, source_type: str, source_ids: Sequence[uuid.UUID], *, include_cross_project: bool = False
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row sourced from any of `source_ids`
    (same `source_type`) in one query — the mirror of `get_links_to_many`.
    Returns an empty list for an empty `source_ids`, without issuing a
    query. Cross-level links are left out unless `include_cross_project`."""
    if not source_ids:
        return []
    return list(
        db.scalars(
            select(ArtefactLink).where(
                ArtefactLink.source_type == source_type, ArtefactLink.source_id.in_(source_ids),
                *_same_project_only(include_cross_project),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        ).all()
    )


def get_links_touching_many(
    db: Session, frontier: Mapping[str, Sequence[uuid.UUID]], *, outgoing: bool = True, incoming: bool = True
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row with an artefact of `frontier` (a
    `{artefact_type: ids}` mapping, any mix of types) as its source
    (`outgoing`) and/or its target (`incoming`), in one query — the batched
    step a breadth-first traversal takes per level. A link between two
    frontier artefacts is returned once. Empty when nothing is requested.
    Cross-level links are included: this is the link graph's query, and the graph
    authorises every end against its own project.
    """
    clauses = []
    for artefact_type, ids in frontier.items():
        if not ids:
            continue
        if outgoing:
            clauses.append(and_(ArtefactLink.source_type == artefact_type, ArtefactLink.source_id.in_(ids)))
        if incoming:
            clauses.append(and_(ArtefactLink.target_type == artefact_type, ArtefactLink.target_id.in_(ids)))
    if not clauses:
        return []
    return list(db.scalars(select(ArtefactLink).where(or_(*clauses)).order_by(ArtefactLink.created_at, ArtefactLink.id)).all())


def get_link_between(
    db: Session,
    *,
    source_type: str,
    source_id: uuid.UUID,
    target_type: str,
    target_id: uuid.UUID,
    link_type_id: uuid.UUID | None = None,
) -> ArtefactLink | None:
    """Returns the `ArtefactLink` row for this exact
    `(source, target, link_type_id)` combination, if one exists — the
    "does this link already exist" pre-check every mutating caller in this
    codebase runs before creating a link, so a duplicate produces a clean
    400 rather than a raw `IntegrityError` from the unique
    constraint/partial index (mirrors `routers.requirements.link_action`'s
    pre-existing pattern, now shared rather than re-derived per call site
    across `routers.requirements`/`routers.change_requests`)."""
    return db.scalar(
        select(ArtefactLink).where(
            ArtefactLink.source_type == source_type, ArtefactLink.source_id == source_id,
            ArtefactLink.target_type == target_type, ArtefactLink.target_id == target_id,
            ArtefactLink.link_type_id == link_type_id,
        )
    )


def prime_links(db: Session, artefact_type: str, artefact_ids: Sequence[uuid.UUID]) -> None:
    """Reads the same-project links touching many records of one type in two statements, for `get_all_links` to
    answer from.

    A bundle export asks for each record's links one record at a time; priming the records it will export first
    makes that two statements. It only has an effect inside a `memoize_module_state()` block (an export, which does
    not change links between the read and its use); elsewhere it does nothing.
    """
    from app.modules.registry import module_state_memo

    memo = module_state_memo()
    if memo is None or not artefact_ids:
        return
    ids = list(artefact_ids)
    found: dict[uuid.UUID, dict[uuid.UUID, ArtefactLink]] = {i: {} for i in ids}
    for link in get_links_from_many(db, artefact_type, ids):
        found[link.source_id][link.id] = link
    for link in get_links_to_many(db, artefact_type, ids):
        found[link.target_id][link.id] = link
    for record_id, links in found.items():
        memo[("links", artefact_type, record_id)] = list(links.values())


def get_all_links(
    db: Session, artefact_type: str, artefact_id: uuid.UUID, *, include_cross_project: bool = False
) -> list[ArtefactLink]:
    """Returns every `ArtefactLink` row touching the given artefact, in
    either direction — the generic equivalent of
    `routers.requirements.list_links`'s old
    `(source_requirement_id == X) | (target_requirement_id == X)` query,
    now expressed once for any artefact type rather than re-derived per
    caller. Cross-level links are left out unless `include_cross_project`. Answers from `prime_links` when the
    record was primed (an export)."""
    if not include_cross_project:
        from app.modules.registry import module_state_memo

        memo = module_state_memo()
        if memo is not None and ("links", artefact_type, artefact_id) in memo:
            return list(memo[("links", artefact_type, artefact_id)])
    return list(
        db.scalars(
            select(ArtefactLink).where(
                ((ArtefactLink.source_type == artefact_type) & (ArtefactLink.source_id == artefact_id))
                | ((ArtefactLink.target_type == artefact_type) & (ArtefactLink.target_id == artefact_id)),
                *_same_project_only(include_cross_project),
            ).order_by(ArtefactLink.created_at, ArtefactLink.id)
        ).all()
    )


def delete_link(db: Session, link: ArtefactLink) -> None:
    """Deletes an `ArtefactLink` row. Does not commit — same convention as
    `create_link` above."""
    db.delete(link)


def delete_links_for_artefacts(db: Session, artefact_type: str, artefact_ids: Sequence[uuid.UUID]) -> int:
    """Deletes every `ArtefactLink` touching any of `artefact_ids` of `artefact_type`, in
    either direction and across projects, for an owner that hard-deletes records (most
    artefacts are only ever archived). Links are polymorphic, so no foreign key does this
    when the record goes. Does not commit.

    Returns:
        The number of links deleted.
    """
    if not artefact_ids:
        return 0
    result = db.execute(
        delete(ArtefactLink).where(
            or_(
                (ArtefactLink.source_type == artefact_type) & ArtefactLink.source_id.in_(artefact_ids),
                (ArtefactLink.target_type == artefact_type) & ArtefactLink.target_id.in_(artefact_ids),
            )
        )
    )
    return affected_rows(result)
