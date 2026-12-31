"""
Module: services.scheduled_runs

A stored schedule for recurring installation-wide work: the time of the last run is in the database, so a restart neither
restarts the wait nor skips a run, and one process at a time holds a run.

Responsibilities:
- `claim`: take a run that is due; `renew`: show progress and learn whether the claim still holds; `complete`: record it.

Design decisions:
- A claim is a conditional `UPDATE`, so two processes that ask together cannot both get it. It lapses `LEASE` after its
  last renewal, so a run whose process died is taken again.
- A run completed close to its due time counts from the due time, so the time of day does not move with each check.
- The first run of a piece of work with no history is due at once.

Dependencies: `models.scheduled_run`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.scheduled_run import ScheduledRun
from app.services.lookups import affected_rows

#: How long a claim holds after its last renewal.
LEASE = timedelta(minutes=15)
#: A run this close after its due time counts from the due time.
ON_TIME = timedelta(hours=1)


@dataclass
class Claim:
    """A run this process holds.

    Attributes:
        key: The work's name.
        counts_from: What `last_run_at` becomes when the run completes (UTC).
        claimed_at: The claim's current mark; a different stored value means another process took the run.
    """

    key: str
    counts_from: datetime
    claimed_at: datetime


def claim(db: Session, key: str, interval: timedelta, *, now: datetime | None = None) -> Claim | None:
    """Takes the run of `key` when it is due and nobody holds it. Commits.

    Args:
        db: Active session.
        key: The work's name.
        interval: The time between runs.
        now: The current time (UTC), for a test.

    Returns:
        The claim, or `None` when the work is not due or another process holds it.
    """
    now = now or datetime.now(UTC)
    db.execute(insert(ScheduledRun).values(key=key).on_conflict_do_nothing())
    row = db.execute(
        update(ScheduledRun)
        .where(
            ScheduledRun.key == key,
            or_(ScheduledRun.last_run_at.is_(None), ScheduledRun.last_run_at <= now - interval),
            or_(ScheduledRun.claimed_at.is_(None), ScheduledRun.claimed_at <= now - LEASE),
        )
        .values(claimed_at=now)
        .returning(ScheduledRun.last_run_at)
        .execution_options(synchronize_session=False)
    ).first()
    db.commit()
    if row is None:
        return None
    due = row.last_run_at + interval if row.last_run_at is not None else None
    counts_from = due if due is not None and now - due <= ON_TIME else now
    return Claim(key, counts_from=counts_from, claimed_at=now)


def renew(db: Session, held: Claim, *, now: datetime | None = None) -> bool:
    """Extends a claim. Commits.

    Args:
        db: Active session.
        held: The claim; its mark is updated.
        now: The current time (UTC), for a test.

    Returns:
        False when another process has taken the run, so the caller stops.
    """
    now = now or datetime.now(UTC)
    changed = affected_rows(db.execute(
        update(ScheduledRun).where(ScheduledRun.key == held.key, ScheduledRun.claimed_at == held.claimed_at)
        .values(claimed_at=now).execution_options(synchronize_session=False)
    ))
    db.commit()
    if changed:
        held.claimed_at = now
    return bool(changed)


def complete(db: Session, held: Claim) -> None:
    """Records a claimed run as done and releases it, unless another process has taken it. Commits."""
    db.execute(
        update(ScheduledRun).where(ScheduledRun.key == held.key, ScheduledRun.claimed_at == held.claimed_at)
        .values(last_run_at=held.counts_from, claimed_at=None).execution_options(synchronize_session=False)
    )
    db.commit()
