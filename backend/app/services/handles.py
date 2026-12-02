"""
Module: services.handles

A person's handle (`@vanbergj`) in an organisation: generated when the person becomes a member, changed by the
person or an organisation administrator, regenerated for chosen people after a preview, and looked up from what a
person types.

Responsibilities:
- `ensure_handle`: the one place a handle is generated (name parts, the organisation's rule, a number on a clash).
  A session hook (`models.handle`) calls it for every new `UserOrgRole`, so every path that adds a member gets one.
- `set_handle`: a typed handle, validated, unique, audited. A released handle is never given to anyone else.
- `visible_handles`, `handle_for`, `find_user_ids`, `search_user_ids`: reads that return nothing while the
  organisation has turned handles off (they are kept, not shown).
- `preview_rule`, `regeneration_plan`, `apply_regeneration`: the administrator's live preview and bulk change.
- `erase_person`: removes a person's name parts and handles, keeping only the keyed hash.

Design decisions:
- Uniqueness is the database's: `handle_hash` is unique per organisation and covers current and released handles.
  A per-organisation advisory transaction lock serialises generation, so two people joining at once cannot be
  given the same candidate.
- A handle is personal data: the audit entry records the fact and its source, never the handle itself.
- A rule or a name change never rewrites an existing handle; regeneration is an explicit, previewed act.

Dependencies: `handle_rules`, `models.handle`, `services.audit`, `config` (the keyed hash secret).
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app import handle_rules
from app.config import get_settings
from app.handle_rules import NameParts
from app.models.handle import OrganizationHandle
from app.models.organization import Organization, UserOrgRole
from app.models.user import User
from app.services.audit import log_event

SOURCE_GENERATED = "generated"
SOURCE_GUESSED = "guessed"
SOURCE_MANUAL = "manual"

#: How many candidates are checked against the database in one query.
_BATCH = 12

#: Name used by the settings preview, so an administrator sees a double-barrelled family name handled.
PREVIEW_EXAMPLE = NameParts(given="Jane", family="van Berg", email="jane.vanberg@example.com")


def hash_handle(organization_id: uuid.UUID, handle: str) -> str:
    """The keyed hash that keeps a handle from being reissued after it is released or erased.

    Args:
        organization_id: The organisation the handle is unique in.
        handle: A normalised handle.

    Returns:
        A hex SHA-256 HMAC, keyed with the application's secret key.
    """
    message = f"handle:{organization_id}:{handle}".encode()
    return hmac.new(get_settings().app_secret_encryption_key.encode(), message, hashlib.sha256).hexdigest()


def lock_organization(db: Session, organization_id: uuid.UUID) -> None:
    """Takes the organisation's handle lock until the transaction ends, so generation is one at a time."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"handles:{organization_id}"})


def name_parts_of(user: User) -> tuple[NameParts, bool]:
    """The name parts a rule reads, and whether they were guessed.

    Args:
        user: The person.

    Returns:
        `(parts, guessed)`; `guessed` is true when no name part is stored and the display name was split instead.
    """
    given, family = (user.given_name or "").strip(), (user.family_name or "").strip()
    if given or family:
        return NameParts(given=given, family=family, email=user.email), False
    given, family = handle_rules.split_display_name(user.display_name)
    return NameParts(given=given, family=family, email=user.email), True


def _taken(db: Session, organization_id: uuid.UUID, handles: list[str], pending: set[str]) -> set[str]:
    """The handles among `handles` that cannot be used: held or released in the organisation, or pending in this flush."""
    hashes = {hash_handle(organization_id, h): h for h in handles}
    rows = set(db.scalars(select(OrganizationHandle.handle_hash).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.handle_hash.in_(hashes)
    )))
    return {h for digest, h in hashes.items() if digest in rows} | (set(handles) & pending)


def first_free(db: Session, organization_id: uuid.UUID, rule: str, parts: NameParts, pending: set[str] | None = None) -> str:
    """The first candidate the rule yields that no one holds or has held.

    Args:
        db: Active session.
        organization_id: The organisation.
        rule: The generation rule.
        parts: The person's name parts.
        pending: Handles already chosen in this unit of work but not yet written.

    Returns:
        A valid, unused handle.
    """
    used = pending or set()
    generator = handle_rules.candidates(rule, parts)
    while True:
        batch = [c for _, c in zip(range(_BATCH), generator, strict=False)]
        if not batch:
            raise HTTPException(status.HTTP_409_CONFLICT, "No free handle could be generated.")
        taken = _taken(db, organization_id, batch, used)
        for candidate in batch:
            if candidate not in taken:
                return candidate


def _current_row(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> OrganizationHandle | None:
    return db.scalar(select(OrganizationHandle).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.user_id == user_id,
        OrganizationHandle.released_at.is_(None),
    ))


def ensure_handle(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID, pending: set[str] | None = None) -> OrganizationHandle | None:
    """Gives a member a handle when they have none; a person who left and came back keeps theirs.

    Args:
        db: Active session; the row is added, not flushed.
        organization_id: The organisation.
        user_id: The member.
        pending: Handles chosen earlier in the same unit of work (updated with the one chosen here).

    Returns:
        The current handle row, or `None` when the person or the organisation no longer exists.
    """
    existing = _current_row(db, organization_id, user_id)
    if existing is not None:
        return existing
    org, user = db.get(Organization, organization_id), db.get(User, user_id)
    if org is None or user is None:
        return None
    lock_organization(db, organization_id)
    parts, guessed = name_parts_of(user)
    handle = first_free(db, organization_id, org.handle_rule, parts, pending)
    if pending is not None:
        pending.add(handle)
    row = OrganizationHandle(
        organization_id=organization_id, user_id=user_id, handle=handle,
        handle_hash=hash_handle(organization_id, handle), source=SOURCE_GUESSED if guessed else SOURCE_GENERATED,
    )
    db.add(row)
    return row


def backfill_organization(db: Session, organization_id: uuid.UUID) -> int:
    """Gives every member of the organisation without one a handle (for rows written without the session hook).

    Returns:
        How many handles were created.
    """
    db.flush()
    member_ids = list(db.scalars(select(UserOrgRole.user_id).where(UserOrgRole.organization_id == organization_id).distinct()))
    have = set(db.scalars(select(OrganizationHandle.user_id).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.released_at.is_(None)
    )))
    pending: set[str] = set()
    created = 0
    for user_id in sorted(set(member_ids) - have, key=str):
        if ensure_handle(db, organization_id, user_id, pending) is not None:
            created += 1
    db.flush()
    return created


def handles_enabled(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether the organisation shows handles (a missing organisation shows none)."""
    org = db.get(Organization, organization_id)
    return bool(org is not None and org.handles_enabled)


def current_handles(db: Session, organization_id: uuid.UUID, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The stored current handles of `user_ids`, whether or not the organisation shows them (for an administrator)."""
    ids = list(user_ids)
    if not ids:
        return {}
    db.flush()
    rows = db.execute(select(OrganizationHandle.user_id, OrganizationHandle.handle).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.user_id.in_(ids),
        OrganizationHandle.released_at.is_(None), OrganizationHandle.handle.is_not(None),
    ))
    return {user_id: handle for user_id, handle in rows if handle}


def visible_handles(db: Session, organization_id: uuid.UUID, user_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The handles to show for `user_ids`: empty while the organisation has turned handles off."""
    if not handles_enabled(db, organization_id):
        return {}
    return current_handles(db, organization_id, user_ids)


def handle_for(db: Session, organization_id: uuid.UUID | None, user_id: uuid.UUID) -> str | None:
    """One person's visible handle, or `None` (no organisation, handles off, or none generated yet)."""
    if organization_id is None:
        return None
    return visible_handles(db, organization_id, [user_id]).get(user_id)


def find_user_ids(db: Session, organization_id: uuid.UUID, typed: str) -> list[uuid.UUID]:
    """The members whose current handle is exactly `typed` (`@jsmith` or `jsmith`); empty while handles are off."""
    handle = handle_rules.normalise_handle(typed)
    if not handle or not handles_enabled(db, organization_id):
        return []
    return list(db.scalars(
        select(OrganizationHandle.user_id).join(UserOrgRole, UserOrgRole.user_id == OrganizationHandle.user_id).where(
            OrganizationHandle.organization_id == organization_id, UserOrgRole.organization_id == organization_id,
            OrganizationHandle.handle == handle, OrganizationHandle.released_at.is_(None),
        ).distinct().order_by(OrganizationHandle.user_id)
    ))


def search_user_ids(db: Session, organization_id: uuid.UUID, needle: str) -> set[uuid.UUID]:
    """The members whose current handle contains `needle`; empty while handles are off (they are not searchable)."""
    fragment = handle_rules.normalise_handle(needle)
    if not fragment or not handles_enabled(db, organization_id):
        return set()
    escaped = fragment.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return {uid for uid in db.scalars(select(OrganizationHandle.user_id).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.released_at.is_(None),
        OrganizationHandle.handle.like(f"%{escaped}%", escape="\\"),
    )) if uid is not None}


def _release(row: OrganizationHandle) -> None:
    """Retires a current row: the text is dropped, the hash stays."""
    row.handle = None
    row.released_at = datetime.now(UTC)


def set_handle(
    db: Session, organization_id: uuid.UUID, user_id: uuid.UUID, typed: str, *, actor_id: uuid.UUID | None,
    source: str = SOURCE_MANUAL, audit: bool = True,
) -> OrganizationHandle:
    """Makes `typed` the person's current handle.

    Args:
        db: Active session; the change is flushed, not committed.
        organization_id: The organisation.
        user_id: The person (a member).
        typed: The handle, with or without a leading `@`.
        actor_id: Who changed it (the person or an administrator).
        source: `manual` for a typed handle.
        audit: Write the audit entry (a bulk caller writes one for the batch).

    Returns:
        The person's current handle row.

    Raises:
        HTTPException: 422 for a handle the rules refuse, 409 when it is held by someone else or was held by someone
            else in the past, 404 when the person is not a member.
    """
    handle = handle_rules.normalise_handle(typed)
    problem = handle_rules.handle_problem(handle)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    db.flush()
    if not db.scalar(select(UserOrgRole.id).where(UserOrgRole.organization_id == organization_id, UserOrgRole.user_id == user_id).limit(1)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    lock_organization(db, organization_id)
    current = _current_row(db, organization_id, user_id)
    if current is not None and current.handle == handle:
        return current
    digest = hash_handle(organization_id, handle)
    held = db.scalar(select(OrganizationHandle).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.handle_hash == digest
    ))
    if held is not None and held.user_id != user_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "This handle is already taken, or was taken before, in this organisation.")
    if current is not None:
        _release(current)
        db.flush()
    if held is not None:
        held.handle, held.released_at, held.source = handle, None, source
        row = held
    else:
        row = OrganizationHandle(
            organization_id=organization_id, user_id=user_id, handle=handle, handle_hash=digest, source=source
        )
        db.add(row)
    db.flush()
    if audit:
        log_event(
            db, entity_type="user", entity_id=user_id, action="handle_changed", actor_id=actor_id,
            organization_id=organization_id, detail={"source": source},
        )
    return row


def adopt_handle(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID, wanted: object, source: object) -> None:
    """Gives a person the handle an imported bundle carried, with a number added when it clashes.

    A bundle is untrusted: an invalid handle, or a person who already holds one that a person typed, changes nothing.

    Args:
        db: Active session; the membership must already be flushed so the generated handle exists.
        organization_id: The organisation the bundle is imported into.
        user_id: The person.
        wanted: The bundle's handle.
        source: The bundle's recorded source (`generated`, `guessed` or `manual`).
    """
    if not isinstance(wanted, str):
        return
    base = handle_rules.normalise_handle(wanted)
    if handle_rules.handle_problem(base):
        return
    kept = source if source in (SOURCE_GENERATED, SOURCE_GUESSED, SOURCE_MANUAL) else SOURCE_MANUAL
    db.flush()
    current = _current_row(db, organization_id, user_id)
    if current is not None and current.source == SOURCE_MANUAL:
        return
    lock_organization(db, organization_id)
    for number in range(1, handle_rules.MAX_NUMBER):
        candidate = base if number == 1 else handle_rules.with_number(base, number)
        if current is not None and current.handle == candidate:
            return
        if handle_rules.handle_problem(candidate) is None and not _taken(db, organization_id, [candidate], set()):
            break
    else:
        return
    if current is not None:
        _release(current)
        db.flush()
    db.add(OrganizationHandle(
        organization_id=organization_id, user_id=user_id, handle=candidate, handle_hash=hash_handle(organization_id, candidate),
        source=kept,
    ))
    db.flush()


def erase_person(db: Session, user: User) -> None:
    """Removes a person's name parts and every handle they hold, keeping only each handle's keyed hash.

    Args:
        db: Active session; flushed, not committed.
        user: The person being erased or anonymised.
    """
    user.given_name = None
    user.family_name = None
    db.execute(update(OrganizationHandle).where(OrganizationHandle.user_id == user.id).values(
        handle=None, user_id=None, released_at=datetime.now(UTC)
    ))
    db.flush()


@dataclass(frozen=True)
class PreviewRow:
    """One line of a rule preview or a regeneration plan.

    Attributes:
        user_id: The member, or `None` for the fixed example.
        display_name: The member's shown name.
        current: The member's current handle, if any.
        proposed: The handle the rule gives.
        manual: Whether the current handle was typed by a person (left alone unless chosen).
    """

    user_id: uuid.UUID | None
    display_name: str
    current: str | None
    proposed: str
    manual: bool


def preview_rule(db: Session, organization_id: uuid.UUID, rule: str, *, sample: int = 5) -> list[PreviewRow]:
    """What `rule` would give, for the fixed example name and a few members, without changing anything.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        rule: A valid rule, not yet saved.
        sample: How many members to include.

    Returns:
        The example first, then members in name order.
    """
    db.flush()
    rows = [PreviewRow(None, "Jane van Berg", None, handle_rules.base_handle(rule, PREVIEW_EXAMPLE), False)]
    members = list(db.scalars(
        select(User).join(UserOrgRole, UserOrgRole.user_id == User.id)
        .where(UserOrgRole.organization_id == organization_id, User.is_archived.is_(False)).distinct().order_by(User.display_name).limit(sample)
    ))
    existing = current_handles(db, organization_id, [m.id for m in members])
    for member in members:
        parts, _ = name_parts_of(member)
        rows.append(PreviewRow(member.id, member.display_name, existing.get(member.id), handle_rules.base_handle(rule, parts), False))
    return rows


def regeneration_plan(db: Session, organization_id: uuid.UUID, user_ids: list[uuid.UUID] | None) -> list[PreviewRow]:
    """The before and after of regenerating handles with the organisation's saved rule.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        user_ids: The people chosen, or `None` for every member whose handle was not typed by a person.

    Returns:
        One row per person that would change; people whose handle would stay the same are omitted.
    """
    db.flush()
    org = db.get(Organization, organization_id)
    if org is None:
        return []
    members = list(db.scalars(
        select(User).join(UserOrgRole, UserOrgRole.user_id == User.id)
        .where(UserOrgRole.organization_id == organization_id, User.is_archived.is_(False)).distinct().order_by(User.display_name, User.id)
    ))
    rows = list(db.execute(select(OrganizationHandle.user_id, OrganizationHandle.handle, OrganizationHandle.source).where(
        OrganizationHandle.organization_id == organization_id, OrganizationHandle.released_at.is_(None)
    )))
    current = {uid: (handle, source) for uid, handle, source in rows if uid is not None}
    chosen = [m for m in members if (m.id in user_ids if user_ids is not None else current.get(m.id, (None, ""))[1] != SOURCE_MANUAL)]
    releasing = {current[m.id][0] for m in chosen if m.id in current and current[m.id][0]}
    # Handles about to be given up are held by the people being regenerated, so a clash with them is not a clash.
    pending: set[str] = set()
    plan: list[PreviewRow] = []
    for member in chosen:
        parts, _ = name_parts_of(member)
        own = current.get(member.id, (None, ""))[0]
        proposed = _first_free_excluding(db, organization_id, org.handle_rule, parts, pending, releasing - {own} if own else releasing, own)
        pending.add(proposed)
        if proposed != own:
            plan.append(PreviewRow(member.id, member.display_name, own, proposed, current.get(member.id, (None, ""))[1] == SOURCE_MANUAL))
    return plan


def _first_free_excluding(
    db: Session, organization_id: uuid.UUID, rule: str, parts: NameParts, pending: set[str], reserved: set[str | None], own: str | None,
) -> str:
    """`first_free`, treating `own` (the person's current handle) as available and `reserved` as unavailable."""
    used = pending | {h for h in reserved if h}
    for candidate in handle_rules.candidates(rule, parts):
        if candidate == own and candidate not in pending:
            return candidate
        if candidate in used:
            continue
        if not _taken(db, organization_id, [candidate], set()):
            return candidate
    raise HTTPException(status.HTTP_409_CONFLICT, "No free handle could be generated.")


def apply_regeneration(db: Session, organization_id: uuid.UUID, user_ids: list[uuid.UUID] | None, *, actor_id: uuid.UUID | None) -> int:
    """Regenerates the chosen people's handles with the saved rule and writes one audit entry for the batch.

    Args:
        db: Active session; flushed, not committed.
        organization_id: The organisation.
        user_ids: As `regeneration_plan`.
        actor_id: The administrator.

    Returns:
        How many handles changed.
    """
    lock_organization(db, organization_id)
    plan = regeneration_plan(db, organization_id, user_ids)
    # Release every old handle first so a swap between two people in the plan cannot meet the unique constraint.
    for row in plan:
        current = _current_row(db, organization_id, row.user_id) if row.user_id else None
        if current is not None:
            _release(current)
    db.flush()
    for row in plan:
        if row.user_id is None:
            continue
        digest = hash_handle(organization_id, row.proposed)
        held = db.scalar(select(OrganizationHandle).where(
            OrganizationHandle.organization_id == organization_id, OrganizationHandle.handle_hash == digest
        ))
        if held is not None and held.user_id == row.user_id:
            held.handle, held.released_at, held.source = row.proposed, None, SOURCE_GENERATED
        else:
            db.add(OrganizationHandle(
                organization_id=organization_id, user_id=row.user_id, handle=row.proposed, handle_hash=digest,
                source=SOURCE_GENERATED,
            ))
        db.flush()
    log_event(
        db, entity_type="organization", entity_id=organization_id, action="handles_regenerated", actor_id=actor_id,
        organization_id=organization_id, detail={"count": len(plan)},
    )
    return len(plan)
