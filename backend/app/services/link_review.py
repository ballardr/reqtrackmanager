"""
Module: services.link_review

Marks the links of a record that has left force, so the records that depend on it are reviewed instead of silently resting
on it, and clears the mark when it is handled or the record returns.

Responsibilities:
- `end_kind_of`: the reason a record is out of force from its state and archive flag (`withdrawn`, `rejected`,
  `cancelled` or `archived`), `None` while it is in force or completed.
- `mark_links_of` and `clear_marks_of`: set and clear the review mark (`ArtefactLink.review_*`) on every link a person can
  act on when a record enters or leaves an end state, in a fixed number of statements however many links it has.
- `mark_new_link`: mark a link made to a record that is already out of force, so a link to such a record is always marked
  or confirmed.
- `after_move` and `after_archive_change`: the two hooks the core paths call (`services.lifecycles.check_move`,
  `services.withdrawal.archive_record` and `unarchive_record`).
- `policy_for`: the project's `LinkReviewPolicy`, answered by the module that registers the `GovernanceSeam.LINK_REVIEW`
  resolver.
- `send_link_review_notices`: the deferred job that tells the owner and the project managers of each dependant.

Design decisions:
- A mark is a fact on the link, made whatever the policy says; the policy chooses the consequences (a refusal, a link that
  stops counting, whether anyone is told). One write path therefore covers every record type, which never needs its own.
- Only a typed link whose type is not dedicated is marked: a person can confirm, replace or remove exactly those, so a mark
  can always be handled. A structural link (an action's requirements) or a dedicated one (Supersedes) is managed by its own
  action.
- The mark names the end that left force, so the other end is the dependant. A link whose both ends are out of force keeps
  its first mark; when one returns, the mark moves to the end that is still out, and clears only when neither is.
- Completed is not an end that marks: a link to a completed record stays valid.
- The request pays a fixed number of statements (one select of the record's links, one update); recipients and policy are
  worked out after the commit in the job's own session, as `services.record_notices` does.

Dependencies: `models.relationship`, `modules.registry`, `modules.seams`, `services.after_commit`, `services.notifications`,
`services.record_notices`, `services.governance_seams`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Select, and_, or_, select, update
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.change_request import ChangeRequest
from app.models.enums import ArtefactType
from app.models.notification import NotificationType
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement
from app.models.requirement_action import RequirementAction
from app.models.requirement_link_type import RequirementLinkTypeDefinition
from app.modules.registry import (
    STATE_KIND_CANCELLED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    ArtefactSummary,
    LifecycleDefinition,
    get_artefact_summary,
    get_lifecycles,
)
from app.modules.seams import GovernanceSeam, LinkReviewEffect, LinkReviewPolicy
from app.services import after_commit, notifications, record_notices
from app.services.codes import qualified_label
from app.services.link_graph import core_summaries
from app.services.principals import principal_recipients, principal_ref
from app.services.rbac import get_effective_project_managers

logger = logging.getLogger(__name__)

KIND_ARCHIVED = "archived"
#: The end kinds that mark the links of a record, beside the archive flag.
MARKING_STATE_KINDS: tuple[str, ...] = (STATE_KIND_WITHDRAWN, STATE_KIND_REJECTED, STATE_KIND_CANCELLED)
_NO_POLICY = LinkReviewPolicy()


@dataclass(frozen=True)
class MarkedLink:
    """A link that has just been marked.

    Attributes:
        link_id: The link.
        dependant_type / dependant_id: The record at the end that did not leave force.
    """

    link_id: uuid.UUID
    dependant_type: str
    dependant_id: uuid.UUID


def end_kind_of(definition: LifecycleDefinition | None, state: str | None, is_archived: bool) -> str | None:
    """Why a record is out of force, from its state and archive flag.

    Args:
        definition: The type's lifecycle, `None` for a type with none.
        state: The record's state key, `None` for a type with none.
        is_archived: Whether the record carries the archive flag.

    Returns:
        `withdrawn`, `rejected` or `cancelled` for a state of that kind, else `archived` for an archived record, else `None`
        (in force, still a draft, or completed).
    """
    kind = None if definition is None or state is None else definition.state_kinds.get(state)
    if kind in MARKING_STATE_KINDS:
        return kind
    return KIND_ARCHIVED if is_archived else None


_CORE_RECORD_MODELS: dict[str, type[Requirement] | type[RequirementAction] | type[ChangeRequest]] = {
    ArtefactType.REQUIREMENT.value: Requirement,
    ArtefactType.REQUIREMENT_ACTION.value: RequirementAction,
    ArtefactType.CHANGE_REQUEST.value: ChangeRequest,
}


def summary_of(db: Session, artefact_type: str, record_id: uuid.UUID) -> ArtefactSummary | None:
    """The summary of one record of any registered type, wherever it lives.

    Args:
        db: Active session (read only).
        artefact_type: The registered record type, core or module.
        record_id: The record.

    Returns:
        Its summary (code, label, status, archive flag, project), or `None` when it does not exist or its module is off.
    """
    model = _CORE_RECORD_MODELS.get(artefact_type)
    if model is None:
        return get_artefact_summary(db, artefact_type, record_id)
    project_id = db.scalar(select(model.project_id).where(model.id == record_id))
    if project_id is None:
        return None
    return core_summaries(db, [project_id], artefact_type, [record_id]).get(record_id)


def end_kind_of_summary(artefact_type: str, summary: ArtefactSummary) -> str | None:
    """`end_kind_of` for a record's summary (its status and archive flag), for a record read through the link graph."""
    entry = get_lifecycles().get(artefact_type)
    return end_kind_of(None if entry is None else entry[1], summary.status, summary.is_archived)


def _markable_link_types() -> Select[tuple[uuid.UUID]]:
    """The link types a person can handle: not dedicated to another action (a subquery)."""
    return select(RequirementLinkTypeDefinition.id).where(RequirementLinkTypeDefinition.dedicated_endpoint.is_(False))


def mark_links_of(
    db: Session, artefact_type: str, record_id: uuid.UUID, *, kind: str, state: str, actor_id: uuid.UUID | None,
    except_record: tuple[str, uuid.UUID] | None = None, notify: bool = True,
) -> list[MarkedLink]:
    """Marks the unmarked links of a record that has left force and queues the notice to the dependants.

    Args:
        db: Active session (not committed).
        artefact_type: The record that left force.
        record_id: Its id.
        kind: `withdrawn`, `rejected`, `cancelled` or `archived`.
        state: The state it entered (its own key), kept to show.
        actor_id: Who caused it, never told.
        except_record: A record whose link is not marked (the successor a withdrawal names).
        notify: Whether to queue the notice (a link made to an already ended record queues none).

    Returns:
        The links marked, each with its dependant.
    """
    now = datetime.now(UTC)
    marked: list[MarkedLink] = []
    for end, own_type, own_id, other_type, other_id in (
        ("source", ArtefactLink.source_type, ArtefactLink.source_id, ArtefactLink.target_type, ArtefactLink.target_id),
        ("target", ArtefactLink.target_type, ArtefactLink.target_id, ArtefactLink.source_type, ArtefactLink.source_id),
    ):
        conditions = [
            own_type == artefact_type, own_id == record_id, ArtefactLink.review_end.is_(None),
            ArtefactLink.link_type_id.in_(_markable_link_types()),
        ]
        if except_record is not None:
            conditions.append(~and_(other_type == except_record[0], other_id == except_record[1]))
        rows = db.execute(
            update(ArtefactLink).where(*conditions)
            .values(review_end=end, review_kind=kind, review_state=state, review_marked_at=now)
            .returning(ArtefactLink.id, other_type, other_id)
            .execution_options(synchronize_session=False)
        ).all()
        marked.extend(MarkedLink(link_id, t, i) for link_id, t, i in rows)
    if marked and notify:
        after_commit.defer(db, send_link_review_notices, [m.link_id for m in marked], actor_id)
    return marked


def mark_new_link(db: Session, link: ArtefactLink, ends: Iterable[tuple[str, str | None, bool]]) -> None:
    """Marks a link just made when one of its ends is already out of force.

    Args:
        db: Active session (not committed).
        link: The new link (typed, not dedicated: the caller has checked).
        ends: `(end, state, is_archived)` for each end the caller has read, `end` being `source` or `target`.
    """
    for end, state, archived in ends:
        artefact_type = link.source_type if end == "source" else link.target_type
        entry = get_lifecycles().get(artefact_type)
        kind = end_kind_of(None if entry is None else entry[1], state, archived)
        if kind is not None:
            link.review_end, link.review_kind, link.review_state = end, kind, state or kind
            link.review_marked_at = datetime.now(UTC)
            return


def clear_marks_of(db: Session, artefact_type: str, record_id: uuid.UUID) -> int:
    """Clears the marks a record's leaving force made, now that it is back in force (or a draft again).

    A link whose other end is itself out of force keeps a mark, moved to that end.

    Args:
        db: Active session (not committed).
        artefact_type: The record that returned.
        record_id: Its id.

    Returns:
        The number of links cleared (a moved mark counts as not cleared).
    """
    links = list(db.scalars(
        select(ArtefactLink).where(
            ArtefactLink.review_end.is_not(None),
            or_(
                and_(ArtefactLink.review_end == "source", ArtefactLink.source_type == artefact_type, ArtefactLink.source_id == record_id),
                and_(ArtefactLink.review_end == "target", ArtefactLink.target_type == artefact_type, ArtefactLink.target_id == record_id),
            ),
        ).order_by(ArtefactLink.id)
    ))
    cleared = 0
    others: dict[tuple[str, uuid.UUID], tuple[str, str | None] | None] = {}
    for link in links:
        other_end = "target" if link.review_end == "source" else "source"
        other_type, other_id = (
            (link.target_type, link.target_id) if other_end == "target" else (link.source_type, link.source_id)
        )
        key = (other_type, other_id)
        if key not in others:
            summary = summary_of(db, other_type, other_id)
            kind = None if summary is None else end_kind_of_summary(other_type, summary)
            others[key] = None if kind is None or summary is None else (kind, summary.status)
        far = others[key]
        if far is None:
            link.review_end = link.review_kind = link.review_state = link.review_marked_at = None
            cleared += 1
        else:
            link.review_end, link.review_kind, link.review_state = other_end, far[0], far[1] or far[0]
            link.review_marked_at = datetime.now(UTC)
    db.flush()
    return cleared


def mark_to_bundle(link: ArtefactLink) -> dict[str, str] | None:
    """The link's review mark as a bundle entry (the end, the kind, the state and when), `None` for an unmarked link."""
    if link.review_end is None or link.review_kind is None or link.review_marked_at is None:
        return None
    return {
        "end": link.review_end, "kind": link.review_kind, "state": link.review_state or link.review_kind,
        "marked_at": link.review_marked_at.astimezone(UTC).isoformat(),
    }


def restore_mark(db: Session, link: ArtefactLink, data: object) -> None:
    """Gives an imported link the review mark its bundle entry carries, when the record at the named end is out of force in
    this project (an end that returned to a draft in the import, or a template copy, leaves the link unmarked).

    Args:
        db: Active session (read only here).
        link: The link just created.
        data: The bundle entry's `review` value; anything but a well-formed mark is ignored.
    """
    if not isinstance(data, dict) or data.get("end") not in ("source", "target"):
        return
    kind, when = data.get("kind"), data.get("marked_at")
    if kind not in (*MARKING_STATE_KINDS, KIND_ARCHIVED) or not isinstance(when, str):
        return
    try:
        marked_at = datetime.fromisoformat(when)
    except ValueError:
        return
    end = str(data["end"])
    artefact_type, artefact_id = (
        (link.source_type, link.source_id) if end == "source" else (link.target_type, link.target_id)
    )
    summary = summary_of(db, artefact_type, artefact_id)
    now_kind = None if summary is None else end_kind_of_summary(artefact_type, summary)
    if now_kind is None or summary is None:
        return
    link.review_end, link.review_kind = end, now_kind
    link.review_state = (summary.status or now_kind)[:64]
    link.review_marked_at = marked_at if marked_at.tzinfo else marked_at.replace(tzinfo=UTC)


def clear_mark_between(db: Session, artefact_type: str, record_id: uuid.UUID, other_type: str, other_id: uuid.UUID) -> None:
    """Clears the mark on the links between two records (a withdrawn record's successor is not a dependant)."""
    db.execute(
        update(ArtefactLink).where(
            or_(
                and_(
                    ArtefactLink.source_type == artefact_type, ArtefactLink.source_id == record_id,
                    ArtefactLink.target_type == other_type, ArtefactLink.target_id == other_id,
                ),
                and_(
                    ArtefactLink.target_type == artefact_type, ArtefactLink.target_id == record_id,
                    ArtefactLink.source_type == other_type, ArtefactLink.source_id == other_id,
                ),
            ),
            ArtefactLink.review_end.is_not(None),
        ).values(review_end=None, review_kind=None, review_state=None, review_marked_at=None)
        .execution_options(synchronize_session=False)
    )


def after_move(
    db: Session, artefact_type: str, record_id: uuid.UUID, definition: LifecycleDefinition, current: str, target: str,
) -> None:
    """Applies the link marks a state move earns: marks the links of a record entering a withdrawn, rejected or cancelled
    state and clears the marks of one leaving such a state for another that is not.

    Called by `services.lifecycles.check_move`; does nothing for a move between states that are both in force or both ended.

    Args:
        db: Active session (not committed).
        artefact_type: The registered record type.
        record_id: The record.
        definition: The type's lifecycle.
        current: The state it leaves.
        target: The state it enters.
    """
    entered = definition.state_kinds.get(target)
    left = definition.state_kinds.get(current)
    if entered in MARKING_STATE_KINDS:
        if left not in MARKING_STATE_KINDS:
            mark_links_of(db, artefact_type, record_id, kind=entered, state=target, actor_id=_acting_user(db))
    elif left in MARKING_STATE_KINDS:
        clear_marks_of(db, artefact_type, record_id)


def after_archive_change(db: Session, artefact_type: str, record_id: uuid.UUID, *, archived: bool, state: str, actor_id: uuid.UUID) -> None:
    """Marks the links of a record that is archived while it is not withdrawn, or clears them when it is restored.

    Args:
        db: Active session (not committed).
        artefact_type: The registered record type.
        record_id: The record.
        archived: Whether the archive flag was just set (`True`) or cleared.
        state: The record's state.
        actor_id: The person who archived or restored it.
    """
    entry = get_lifecycles().get(artefact_type)
    kind = None if entry is None else entry[1].state_kinds.get(state)
    if archived and kind not in MARKING_STATE_KINDS:
        mark_links_of(db, artefact_type, record_id, kind=KIND_ARCHIVED, state=state, actor_id=actor_id)
    elif not archived and kind not in MARKING_STATE_KINDS:
        clear_marks_of(db, artefact_type, record_id)


def _acting_user(db: Session) -> uuid.UUID | None:
    """The person acting on the session (`services.acting_user`), or `None`."""
    from app.services.acting_user import acting_user_id

    return acting_user_id(db)


def policy_for(db: Session, project_id: uuid.UUID) -> LinkReviewPolicy:
    """The link review policy of a project; an empty policy (nothing required, notice sent) when no module holds one.

    Args:
        db: Active session (read only).
        project_id: The project of the dependant.
    """
    from app.services.governance_seams import resolve_project_policy

    policy = resolve_project_policy(db, project_id, GovernanceSeam.LINK_REVIEW)
    return policy if isinstance(policy, LinkReviewPolicy) else _NO_POLICY


def effect_for(db: Session, project_id: uuid.UUID, artefact_type: str, link_type_id: uuid.UUID | None) -> LinkReviewEffect:
    """What the project's policy does with a marked link of a dependant of `artefact_type`."""
    return policy_for(db, project_id).effect(artefact_type, link_type_id)


def marked_links_of(
    db: Session, artefact_type: str, record_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, list[ArtefactLink]]:
    """The marked links each record depends on (the record is the end that did not leave force), in one statement.

    Args:
        db: Active session (read only).
        artefact_type: The dependants' type.
        record_ids: The dependants.

    Returns:
        `{record id: its marked links}` for the records that have any.
    """
    if not record_ids:
        return {}
    found: dict[uuid.UUID, list[ArtefactLink]] = {}
    links = db.scalars(
        select(ArtefactLink).where(
            ArtefactLink.review_end.is_not(None),
            or_(
                and_(ArtefactLink.review_end == "target", ArtefactLink.source_type == artefact_type, ArtefactLink.source_id.in_(record_ids)),
                and_(ArtefactLink.review_end == "source", ArtefactLink.target_type == artefact_type, ArtefactLink.target_id.in_(record_ids)),
            ),
        ).order_by(ArtefactLink.review_marked_at, ArtefactLink.id)
    )
    for link in links:
        record = link.source_id if link.review_end == "target" else link.target_id
        found.setdefault(record, []).append(link)
    return found


def dependant_of(link: ArtefactLink) -> tuple[str, uuid.UUID]:
    """The end of a marked link that did not leave force: the record to review."""
    return (link.source_type, link.source_id) if link.review_end == "target" else (link.target_type, link.target_id)


def ended_of(link: ArtefactLink) -> tuple[str, uuid.UUID]:
    """The end of a marked link that left force."""
    return (link.target_type, link.target_id) if link.review_end == "target" else (link.source_type, link.source_id)


# --- the notice ----------------------------------------------------------------------------------


def send_link_review_notices(link_ids: list[uuid.UUID], actor_id: uuid.UUID | None) -> None:
    """The deferred job of `mark_links_of`: tells the owner and the project managers of each dependant that links of
    theirs need review, one notice per dependant and person, when the project's policy asks for it.

    Opens its own session and does nothing for a link or record that no longer exists. The notice names the dependant by its
    code and how many of its links are marked, never the content of either record.

    Args:
        link_ids: The links that were marked.
        actor_id: The person who caused it, never told.
    """
    with SessionLocal() as db:
        links = list(db.scalars(select(ArtefactLink).where(ArtefactLink.id.in_(link_ids)).order_by(ArtefactLink.id)))
        grouped: dict[tuple[str, uuid.UUID], list[ArtefactLink]] = {}
        for link in links:
            if link.review_end is not None:
                grouped.setdefault(dependant_of(link), []).append(link)
        for (artefact_type, record_id), marked in grouped.items():
            summary = summary_of(db, artefact_type, record_id)
            if summary is None:
                continue
            _notify_dependant(db, artefact_type, record_id, summary, marked, actor_id)
        db.commit()


def _notify_dependant(
    db: Session, artefact_type: str, record_id: uuid.UUID, summary: ArtefactSummary, links: list[ArtefactLink],
    actor_id: uuid.UUID | None,
) -> None:
    """Stores the notifications of one dependant."""
    entry = get_lifecycles().get(artefact_type)
    row = None if entry is None or entry[1].record_model is None else db.get(entry[1].record_model, record_id)
    place = record_notices.place_of_row(db, row if row is not None else summary, summary.project_id)
    if place is None or place.project is None:
        return
    effects = [effect_for(db, place.project.id, artefact_type, link.link_type_id) for link in links]
    if not any(effect.notify for effect in effects):
        return
    people = [principal_ref("user", user_id) for user_id in sorted(get_effective_project_managers(db, place.project.id))]
    people.extend(record_notices.owner_refs(db, artefact_type, record_id))
    ended = ", ".join(sorted({kind for kind in (link.review_kind for link in links) if kind}))
    count = len(links)
    for user in record_notices.active_users(db, principal_recipients(db, people, exclude=[actor_id] if actor_id else [])):
        visible = record_notices.readable(db, place, user.id, artefact_type, record_id)
        if visible is None:
            continue
        notifications.notify(
            db, user, notification_type=NotificationType.LINK_REVIEW_REQUIRED,
            title=f"Link review: {qualified_label(visible.label, place.owner_code)}"[:255],
            body=f"{count} {'link needs' if count == 1 else 'links need'} review because a linked record left force ({ended}).",
            project_id=place.project.id, entity_type=artefact_type, entity_id=str(record_id), actor_id=actor_id,
        )
