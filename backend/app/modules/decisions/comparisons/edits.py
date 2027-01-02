"""
Module: modules.decisions.comparisons.edits

The list query and the create and edit paths of an options comparison, shared by the HTTP endpoints and the record-table
export and import, so a rule added here reaches both.

Responsibilities:
- `filter_comparisons` and `search_comparisons`: the rows a list keeps.
- `stage_comparison` and `stage_comparison_update`: validate, check the person's right to a comparison of that type,
  write and record one audit event.
- `comparison_or_404` and `check_version`: finds a project's comparison, and refuses a save based on an earlier state of the record.

Design decisions:
- Nothing here commits.
- A refusal is an `HTTPException`: 403 for a right, 409 for a locked or changed record, 400 for an unusable type or
  person, 422 for text over its limit.
- Concluded and later comparisons are locked. The type of a comparison decides which limited permissions apply, so changing
  it needs the right to the new type as well, except by its owner.

Dependencies: `service` (types and rights), `services.principals`, `services.markdown_text`, `services.client_date`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import PrincipalType
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import service
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import OptionsComparison
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.schemas.principal import PrincipalRef
from app.services.audit import log_event
from app.services.client_date import effective_today
from app.services.ended_filter import live_flat, shows_ended
from app.services.markdown_text import MarkdownLimitError, validate_markdown
from app.services.principals import principal_filter_clause, validate_principal
from app.services.sequences import generate_unique_code

#: The states in which the content may be edited.
WORKING_STATUSES = frozenset({ComparisonStatus.DRAFT, ComparisonStatus.IN_PROGRESS})

#: The Markdown fields an edit may change, with the most characters each holds.
MARKDOWN_LIMITS: dict[str, int] = {"question": 50_000, "summary": 50_000, "recommendation": 50_000}


def comparison_or_404(db: Session, project_id: uuid.UUID, comparison_id: uuid.UUID, *, lock: bool = False) -> OptionsComparison:
    """The comparison of this project, with its row locked for a change.

    Raises:
        HTTPException: 404 when it is not one of the project's.
    """
    query = select(OptionsComparison).where(OptionsComparison.id == comparison_id, OptionsComparison.project_id == project_id)
    comparison = db.scalar(query.with_for_update() if lock else query)
    if comparison is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Comparison not found.")
    return comparison


def is_locked(comparison: OptionsComparison) -> bool:
    """Whether the content can no longer be edited in place."""
    return comparison.status not in WORKING_STATUSES


def is_overdue(comparison: OptionsComparison, today: date) -> bool:
    """Whether unfinished work is past its due date on the reader's day `today`."""
    return comparison.due_date is not None and comparison.due_date < today and comparison.status in WORKING_STATUSES


def require_unlocked(comparison: OptionsComparison) -> None:
    """Refuses a change to a comparison that is no longer being worked on.

    Raises:
        HTTPException: 409.
    """
    if is_locked(comparison):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This comparison is no longer in progress; reopen or restart it to change its content.",
        )


def check_version(comparison: OptionsComparison, row_version: int) -> None:
    """Refuses a save based on an earlier state of the record.

    Raises:
        HTTPException: 409.
    """
    if comparison.row_version != row_version:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This comparison was changed by someone else. Reload it and apply your change again.",
        )


def check_markdown(values: Mapping[str, Any], limits: Mapping[str, int] = MARKDOWN_LIMITS) -> None:
    """Refuses Markdown text over its limits.

    Args:
        values: Field names mapped to the submitted text; a blank value or a name not in `limits` is skipped.
        limits: The most characters of each field.

    Raises:
        HTTPException: 422 naming the field.
    """
    for field, limit in limits.items():
        text = values.get(field)
        if not text:
            continue
        try:
            validate_markdown(text, max_chars=limit, field=field.replace("_", " ").capitalize())
        except MarkdownLimitError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def filter_comparisons(
    db: Session, user: User, project_id: uuid.UUID, *, include_ended: bool = False, comparison_type_id: uuid.UUID | None = None,
    status_filter: ComparisonStatus | None = None, owner_type: PrincipalType = PrincipalType.USER,
    owner_id: uuid.UUID | None = None, owner_mine: bool = False, overdue: bool = False,
) -> list[OptionsComparison]:
    """The project's comparisons the list's filters keep, oldest first. The caller applies the tag filter and the search.

    Args:
        db: Active session (read only).
        user: The reader, for `owner_mine`.
        project_id: The project.
        include_ended: Withdrawn and abandoned comparisons too.
        comparison_type_id: An id of the project's type list (a project row, or an organisation type).
        status_filter: One state.
        owner_type / owner_id: One owner exactly.
        owner_mine: The reader's own and their groups'.
        overdue: Only unfinished comparisons past their due date on the reader's day.
    """
    query = select(OptionsComparison).where(OptionsComparison.project_id == project_id)
    if not shows_ended(COMPARISON_ARTEFACT_TYPE, include_ended, status_filter):
        query = query.where(live_flat(COMPARISON_ARTEFACT_TYPE, OptionsComparison.status))
    if comparison_type_id:
        query = query.where(OptionsComparison.comparison_type_id.in_(
            service.COMPARISON_TYPES.rows_standing_for(db, project_id, comparison_type_id)
        ))
    if status_filter:
        query = query.where(OptionsComparison.status == status_filter)
    if owner_id:
        query = query.where(OptionsComparison.owner_type == owner_type.value, OptionsComparison.owner_id == owner_id)
    if owner_mine:
        query = query.where(principal_filter_clause(
            db, user.id, OptionsComparison.owner_type, OptionsComparison.owner_id, project_id=project_id,
        ))
    if overdue:
        query = query.where(
            OptionsComparison.due_date < effective_today(), OptionsComparison.status.in_([s.value for s in WORKING_STATUSES]),
        )
    return list(db.scalars(query.order_by(OptionsComparison.created_at, OptionsComparison.id)).all())


def search_comparisons(comparisons: list[OptionsComparison], search: str | None) -> list[OptionsComparison]:
    """The comparisons whose code, title or question contains `search`, ignoring case; all of them when blank."""
    if not search:
        return comparisons
    needle = search.lower()
    return [
        c for c in comparisons
        if needle in c.title.lower() or needle in c.unique_code.lower() or needle in (c.question or "").lower()
    ]


def _resolve_type(db: Session, project: Project, type_id: uuid.UUID) -> uuid.UUID:
    """The project row to store for a type chosen from the project's list.

    Raises:
        HTTPException: 400 unless the id is an enabled type of the list.
    """
    try:
        return service.COMPARISON_TYPES.usable_row_id(db, project.id, project.organization_id, type_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"comparison_type_id: {exc}") from exc


def _type_name(db: Session, row_id: uuid.UUID) -> str | None:
    return service.comparison_type_names(db, [row_id]).get(row_id)


def _check_people(db: Session, project: Project, owner: PrincipalRef | None, moderator: PrincipalRef | None) -> None:
    """Refuses an owner or moderator (each optional) who is not a member or group of the project's organisation, or a
    group of this project.

    Raises:
        HTTPException: 400.
    """
    for ref, field in ((owner, "owner"), (moderator, "moderator")):
        validate_principal(db, ref, organization_id=project.organization_id, project_id=project.id, field=field)


def _moderator_columns(moderator: PrincipalRef | None) -> dict[str, Any]:
    return {
        "moderator_type": moderator.type.value if moderator else None, "moderator_id": moderator.id if moderator else None,
    }


def stage_comparison(
    db: Session, project: Project, creator: User, *, title: str, comparison_type_id: uuid.UUID, question: str | None = None,
    owner: PrincipalRef | None = None, moderator: PrincipalRef | None = None, due_date: date | None = None,
) -> OptionsComparison:
    """Creates a draft comparison and records the `created` event.

    Args:
        db: Active session.
        project: The owning project.
        creator: The acting user, who is the owner when none is named.
        title / question: What has to be chosen.
        comparison_type_id: An id of the project's type list.
        owner / moderator: A user or a group.
        due_date: A calendar date.

    Returns:
        The comparison, flushed.

    Raises:
        HTTPException: 403 when the creator may not manage comparisons of the type; 400 for a type or person the project
            cannot use; 422 for text over its limit.
    """
    type_row_id = _resolve_type(db, project, comparison_type_id)
    service.require_manage(db, creator, project, _type_name(db, type_row_id))
    check_markdown({"question": question})
    owner = owner or PrincipalRef(type=PrincipalType.USER, id=creator.id)
    _check_people(db, project, owner, moderator)
    comparison = OptionsComparison(
        project_id=project.id, unique_code=generate_unique_code(db, project, COMPARISON_ARTEFACT_TYPE, service.COMPARISON_CODE_PREFIX),
        title=title, question=question, comparison_type_id=type_row_id, status=ComparisonStatus.DRAFT, due_date=due_date,
        owner_type=owner.type.value, owner_id=owner.id, creator_id=creator.id, **_moderator_columns(moderator),
    )
    db.add(comparison)
    db.flush()
    log_event(
        db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="created", actor_id=creator.id,
        project_id=project.id, detail={"title": comparison.title},
    )
    return comparison


def stage_comparison_update(
    db: Session, project: Project, comparison: OptionsComparison, actor: User, changes: Mapping[str, Any],
) -> None:
    """Applies `changes` and records the `updated` event with the names of the fields that differ. A new type brings the criteria it
    enforces and the comparison lacks.

    Args:
        db: Active session.
        project: The comparison's project.
        comparison: The comparison.
        actor: The acting user.
        changes: Any of `title`, `question`, `summary`, `recommendation`, `comparison_type_id`, `due_date`, `owner` and
            `moderator`; an absent key is kept.

    Raises:
        HTTPException: 403 when the actor may not edit it; 409 when it is locked; 400 for a type or person the project
            cannot use; 422 for text over its limit.
    """
    service.require_edit(db, actor, project, comparison)
    require_unlocked(comparison)
    values = {key: changes[key] for key in ("title", "question", "summary", "recommendation", "due_date") if key in changes}
    check_markdown(values)
    # A comparison keeps a type that has since been disabled or hidden; only a different choice is checked.
    if "comparison_type_id" in changes and changes["comparison_type_id"] != comparison.comparison_type_id:
        type_row_id = _resolve_type(db, project, changes["comparison_type_id"])
        if type_row_id != comparison.comparison_type_id and not service.is_owner(db, actor, comparison):
            service.require_manage(db, actor, project, _type_name(db, type_row_id))
        values["comparison_type_id"] = type_row_id
    owner = changes.get("owner")
    if "owner" in changes and owner is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A comparison needs an owner.")
    _check_people(db, project, owner, changes.get("moderator"))
    if owner is not None:
        values.update(owner_type=owner.type.value, owner_id=owner.id)
    if "moderator" in changes:
        values.update(_moderator_columns(changes["moderator"]))
    changed = sorted(key for key, value in values.items() if getattr(comparison, key) != value)
    if not changed:
        return
    for key in changed:
        setattr(comparison, key, values[key])
    comparison.row_version += 1
    log_event(
        db, entity_type=COMPARISON_ARTEFACT_TYPE, entity_id=comparison.id, action="updated", actor_id=actor.id,
        project_id=project.id, detail={"fields": changed},
    )
    if "comparison_type_id" in changed:
        # `template_use` builds on this module.
        from app.modules.decisions.comparisons.parts import Work
        from app.modules.decisions.comparisons.template_use import add_missing

        add_missing(Work(db, project, comparison, actor))
