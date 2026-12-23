"""
Module: services.link_gate

Asks the governance policy whether a link that is being made may be made, for `services.link_authoring`, the one write path
of a generic link.

Responsibilities:
- `begin`: before the link exists, collect from each project that holds an end of it what the link could break.
- `LinkGate.assert_allowed`: after the link is flushed, refuse it (409) when a project's guard says so.

Design decisions:
- The policy comes from `GovernanceSeam.LINK` (`modules.seams.LinkGuard`); core names no module. A project whose module is
  off, and a project no module holds a refusing policy for, pays one cheap statement (`PolicyResolver.may_apply`).
- A guard judges a count (a rule's maximum), so it is asked twice: before the link, and with the link flushed. The
  caller wraps the link's creation in a savepoint so a refusal leaves nothing behind, whether or not its caller keeps going.
- Each end is judged by the guard of the project that holds it, so a link across nested projects follows each project's
  own policy.
- The refusal names the policy and the records the policy counts against its limit, only those the person may open
  (`services.refusal_detail`), so it discloses nothing the person could not already see.
- A refusal changes nothing, so it has no audit event. One application log line carries the project, the link type, the
  record types and the guard's keys and counts (never a record or its content); `LINK_REFUSAL_LOG_ENABLED=false` turns it off.

Dependencies: `config`, `services.governance_seams`, `modules.seams`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.project import Project
from app.modules.seams import GovernanceSeam, LinkGuard, ProposedLink
from app.services import governance_seams
from app.services.refusal_detail import RefusalItem, refusal_body

logger = logging.getLogger(__name__)

#: The path `PolicyResolver.may_apply` is asked about.
SCOPE = "link"


@dataclass(frozen=True)
class LinkGate:
    """The guards that apply to one proposed link, with what each read before the link existed.

    Attributes:
        link: The proposed link.
        checks: `(project id, guard, snapshot)` for each project whose guard found something to judge.
    """

    link: ProposedLink
    checks: tuple[tuple[uuid.UUID, LinkGuard, Any], ...] = ()

    def assert_allowed(self, db: Session) -> None:
        """Refuses the link when a project's guard says so.

        Args:
            db: Active session in which the link has been flushed.

        Raises:
            HTTPException: 409 with `{message, headline, kind, failures[]}` (`services.refusal_detail`): the guard's sentence
                and the records it counts against the limit that the person may open.
        """
        for project_id, guard, snapshot in self.checks:
            refusal = guard.refusal(db, project_id, self.link, snapshot)
            if refusal is not None:
                _log(project_id, self.link, refusal.log)
                project = db.get(Project, project_id)
                if project is None or refusal.record is None:
                    raise HTTPException(status.HTTP_409_CONFLICT, refusal.message)
                item = RefusalItem(
                    check_key="link", check_name=refusal.check_name, artefact_type=refusal.record[0], artefact_id=refusal.record[1],
                    message=refusal.message, blockers=refusal.blockers,
                )
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    refusal_body(db, project, kind="link", headline="The link was refused.", message=refusal.message, failures=[item]),
                )


def _log(project_id: uuid.UUID, link: ProposedLink, detail: Mapping[str, str | int]) -> None:
    """Writes the refusal's log line, unless `LINK_REFUSAL_LOG_ENABLED` is off.

    Args:
        project_id: The project whose guard refused.
        link: The refused link.
        detail: The guard's keys and counts.
    """
    if not get_settings().link_refusal_log_enabled:
        return
    logger.info(
        "link refused: project=%s link_type=%s source_type=%s target_type=%s %s", project_id, link.link_type_id,
        link.source_type, link.target_type, " ".join(f"{key}={value}" for key, value in sorted(detail.items())),
    )


def begin(db: Session, link: ProposedLink) -> LinkGate:
    """Reads, for each project that holds an end of `link`, what the link could break.

    Args:
        db: Active session (read only).
        link: The link about to be made.

    Returns:
        The gate to ask once the link exists; it holds no check when no project has a policy that applies.
    """
    checks: list[tuple[uuid.UUID, LinkGuard, Any]] = []
    for project_id in sorted({link.source_project_id, link.target_project_id}, key=str):
        if not governance_seams.policy_may_apply(db, project_id, GovernanceSeam.LINK, SCOPE):
            continue
        guard = governance_seams.resolve_project_policy(db, project_id, GovernanceSeam.LINK)
        if guard is None:
            continue
        snapshot = guard.before(db, project_id, link)
        if snapshot is not None:
            checks.append((project_id, guard, snapshot))
    return LinkGate(link, tuple(checks))
