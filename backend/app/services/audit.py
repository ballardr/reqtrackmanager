"""
Module: services.audit

Central helper for writing audit trail entries (C-A-01, C-A-03, C-A-05) and
login events (C-A-07). Every router that mutates organisational or project
structure calls `log_event` so the audit trail is consistent instead of
being reimplemented ad hoc per endpoint.

Design decisions:
- A configuration change records the values before and after (`change_detail`), so what a control required at a past
  time can be reconstructed from the trail alone.
- An organisation control that names a project (an exemption, a hidden default) is flagged
  `organization_control`, which places it in the organisation audit log as well as the project's change log.
- A value only the organisation may read (an exemption's reason) sits under `ORGANIZATION_ONLY_KEY`, which every
  project-level reader removes with `project_detail`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.metrics import count_login_attempt
from app.models.audit import AuditEvent, LoginEvent

#: The `detail` key holding values that project-level readers of an event are not shown.
ORGANIZATION_ONLY_KEY = "organization_only"

_SECRET_KEY = re.compile(r"password|secret|token|hash|api_key|totp", re.IGNORECASE)


def change_detail(before: Any, after: Any, **context: Any) -> dict[str, Any]:
    """The `detail` of a configuration change.

    Args:
        before: The values before the change, JSON-serialisable; `None` when nothing existed.
        after: The values after it; `None` when nothing is left.
        context: Keys identifying what changed (a record type, a name).

    Returns:
        `context` with `before` and `after`.
    """
    return {**context, "before": before, "after": after}


def project_detail(detail: dict[str, Any] | None) -> dict[str, Any] | None:
    """An event's `detail` as a project-level reader sees it: without the organisation-only values."""
    if not detail or ORGANIZATION_ONLY_KEY not in detail:
        return detail
    return {key: value for key, value in detail.items() if key != ORGANIZATION_ONLY_KEY}


def scrub_secrets(value: Any) -> Any:
    """`value` with every dict key that looks like a secret removed, recursively: a reader's second line of defence
    behind the rule that a secret is never written to the trail."""
    if isinstance(value, dict):
        return {k: scrub_secrets(v) for k, v in value.items() if not _SECRET_KEY.search(str(k))}
    if isinstance(value, list):
        return [scrub_secrets(v) for v in value]
    return value


def log_event(
    db: Session,
    *,
    entity_type: str,
    entity_id: UUID | str,
    action: str,
    actor_id: UUID | None,
    organization_id: UUID | None = None,
    project_id: UUID | None = None,
    detail: dict[str, Any] | None = None,
    organization_control: bool = False,
) -> AuditEvent:
    """Writes a single audit event row.

    Args:
        db: An active database session (event is added but not committed;
            callers commit as part of their own transaction).
        entity_type: Short entity name, e.g. "project", "requirement".
        entity_id: Primary key of the affected entity.
        action: What happened, e.g. "created", "updated", "approved".
        actor_id: The acting user, or None for system-initiated actions.
        organization_id: Owning organisation, if applicable.
        project_id: Owning project, if applicable.
        detail: Optional structured detail such as changed fields.
        organization_control: `True` for an organisation control that names a project, so the organisation audit log
            lists it too. An event with no project is listed there without it.

    Returns:
        The AuditEvent instance that was added to the session.
    """
    event = AuditEvent(
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        actor_id=actor_id,
        organization_id=organization_id,
        project_id=project_id,
        detail=detail,
        organization_control=organization_control,
        created_at=datetime.now(UTC),
    )
    db.add(event)
    return event


def log_login(
    db: Session,
    *,
    user_id: UUID | None,
    email_attempted: str,
    ip_address: str,
    success: bool,
    kind: str = "password",
) -> LoginEvent:
    """Writes a login attempt event (C-A-07) and counts it in `login_attempts_total`.

    Args:
        db: An active database session.
        user_id: The matched user id, if the email resolved to a user.
        email_attempted: The email address supplied at login.
        ip_address: The client IP address.
        success: Whether authentication succeeded.
        kind: `password`, `second_factor`, `sso` or `throttled` (refused by the progressive delay in
            `services.login_throttle` before the password was checked).

    Returns:
        The LoginEvent instance that was added to the session.
    """
    event = LoginEvent(
        user_id=user_id,
        email_attempted=email_attempted,
        ip_address=ip_address,
        location=None,
        success=success,
        kind=kind,
        created_at=datetime.now(UTC),
    )
    db.add(event)
    count_login_attempt(success=success, kind=kind)
    return event
